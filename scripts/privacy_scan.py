#!/usr/bin/env python3
"""T0 privacy scanner (INV-23): refuse secrets, account numbers and personal data in this public repo.

Usage:
    python3 scripts/privacy_scan.py --staged        # scan the staged blobs (pre-commit)
    python3 scripts/privacy_scan.py --all           # scan every tracked file (CI, T1)
    python3 scripts/privacy_scan.py --range BASE..TIP | TIP
                                    # every blob the range's commits add or change, and their messages
                                    # (pre-push, S0031)
    python3 scripts/privacy_scan.py --tag-message TAG_SHA   # a pushed annotated tag's message (pre-push)
    python3 scripts/privacy_scan.py --message FILE          # a commit message (commit-msg hook)
    python3 scripts/privacy_scan.py PATH [PATH...]  # scan files on disk

Rules (design/process/PROCESS.md, "Privacy gate"):
  card-number   13-19 digits (spaces/dashes allowed) that pass the Luhn check
  account-number a standalone run of 11-18 digits, or 9-10 digits on a line with an account word, or 6-10 digits
                right after one (`Acct #: ...`, `A/C No. ...`; S0033); not the run, job, attempt or artifact
                ID (at most 12 digits) of a GitHub Actions run link, or the run ID after `gh run view` (BL-1023)
  upi-handle    a UPI address `<name>@<handle>` with a known UPI handle (`@okaxis`, `@ybl`, ...), not an email (S0033)
  statement-excerpt three or more statement lines (date, text, amount in columns) within six lines, in Markdown and
                text files and commit and tag messages (S0033); Beancount's own shapes (an ISO-dated line with an
                account name, or ending in one amount and an ISO 4217 currency code) do not count
  pan           Indian PAN (five letters, four digits, one letter)
  iban          IBAN with a valid mod-97 checksum
  email         any address outside the reserved example/test domains
  secret        API keys, tokens, private-key blocks, assigned credentials
  secret-entropy what detect-secrets 1.5.0 finds (vendor key formats, secret keywords, high-entropy strings),
                run from its pinned environment `scripts/secrets-scan/` with network verification off, on every
                blob whatever its name (BL-0035); a 64-hex value under a `sha256` or `checksum` key is a hash
                pin, and `'sha256-<44 base64 ending in =>'` (quotes included) a CSP hash source (S0169). A mark or pin excuses a hit only on its own line under every numbering detect-secrets may
                use, so in a YAML file with a NEL, LINE or PARAGRAPH SEPARATOR above the value it may not excuse:
                put the mark on a line of its own there (fails closed by design, S0016). The tool runs in batches,
                several at once, each with a hang limit that grows with its size (S3004); if any batch cannot run,
                is stuck or answers something unreadable, the scan fails (exit 2), never passes
  home-path     a real home directory (/Users/<name>, /home/<name>, /Volumes/<name>, ~<name>/, C:\\Users\\<name>)
  live-data-path the name of the owner's live data folder
  denylist      a literal from the owner's denylist (kept OUTSIDE the repo)

The owner's denylist (amounts, names, account fragments) is read from $FT_PRIVACY_DENYLIST or
~/.config/finzytrack/privacy-denylist.txt, one literal per line, '#' for comments. It is never
committed. A line containing `privacy-scan: allow <rule>` suppresses that rule on that line;
every suppression is visible in review.

Matches are printed redacted. Exit status: 0 clean, 1 findings, 2 usage or internal error (including a
Python older than 3.12, or detect-secrets unable to run), 128 and the signal's number when a signal stopped it.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path

import git_range

ALLOWED_EMAIL_DOMAINS = re.compile(
    r"(^|\.)(example\.(com|org|net)|example|test|invalid|localhost)$|^users\.noreply\.github\.com$",
    re.IGNORECASE,
)
# "icon@2x.png", "chunk@1.js": file names, not addresses
FILE_TLD = re.compile(r"\.(png|jpe?g|gif|webp|svg|ico|icns|js|mjs|cjs|ts|tsx|css|map|json|md|txt|py|wasm|woff2?)$", re.I)
ALLOWED_EMAILS = {
    "noreply@anthropic.com",
    # xlrd's licence requires this acknowledgment, address included, in every redistribution (BL-0512);
    # owner, 2026-12-14, in session: "Add David Giffin's address" (inbox 20261214-xlrd-acknowledgment-email)
    "david@giffin.org",
}
# Obviously fake numbers that docs and tests may use (see the public-scrub rules).
ALLOWED_NUMBERS = {
    "000012345678",
    "4111111111111111",  # Visa test card
    "4242424242424242",  # common test card
    "5555555555554444",  # Mastercard test card
}
ACCOUNT_WORDS = re.compile(r"(?i)(acc(oun)?t|a/c|acct|card|iban|routing|ifsc|bank|upi|neft|imps|rtgs|ach|swift|sort.?code)")
# JSON/YAML keys whose numeric values are sizes, counts or timestamps, never account numbers (whole key only)
NUMERIC_KEY = re.compile(
    r"""["']?(?:[a-z0-9]+_)*(size|bytes|quota|at|ts|ms|time|timestamp|count|total|length|duration|epoch|nanos|micros|offset|seed)["']?\s*[:=]\s*$""",
    re.I,
)
EPOCH_MS = (1_000_000_000_000, 4_102_444_800_000)  # 2001..2100 in milliseconds
HOME_PLACEHOLDERS = {"<user>", "<name>", "you", "user", "me", "runner", "username", "$user", "${user}", "<username>", "shared"}
SEP = r"[ \-/_\u00a0]{1,2}"  # separators people put between digit groups (dots: DOTTED_CARD only)

CARD = re.compile(rf"(?<![A-Za-z0-9])(?:\d(?:{SEP})?){{12,18}}\d(?![A-Za-z0-9])")
CARD_GROUPS = re.compile(r"^\d{4}(?:\D{1,2}\d{4}){2,3}(?:\D{1,2}\d{1,4})?$")  # 4-4-4-4 style
DOTTED_CARD = re.compile(r"(?<![\d.])\d{4}(?:\.\d{4}){2}\.\d{1,7}(?![\d.])")  # dddd.dddd.dddd.dddd, not floats
DIGIT_RUN = re.compile(r"(?<![A-Za-z0-9.])\d{9,18}(?![A-Za-z0-9.])")
GROUPED = re.compile(r"(?<![A-Za-z0-9.])\d{2,6}(?:[ \-]\d{2,6}){1,5}(?![A-Za-z0-9.])")
MASKED = re.compile(r"(?i)(?<![A-Za-z0-9])[x*•]{4,}[ \-]?\d{3,6}\b")
PAN = re.compile(r"\b[A-Z]{3}[ABCFGHLJPTK][A-Z]\d{4}[A-Z]\b")
PAN_LABELLED = re.compile(r"(?i)\bpan\b\W{0,5}([a-z]{3}[abcfghljptk][a-z]\d{4}[a-z])\b")
IBAN = re.compile(r"(?i)\b[A-Z]{2}\d{2}(?:[ \-]?[A-Z0-9]{4}){2,7}(?:[ \-]?[A-Z0-9]{1,4})?\b")
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,63})\b")  # TLD letters: not pkg@1.2.3
HOME = re.compile(r"(?:/Users/|/home/|/Volumes/|[A-Za-z]:\\+Users\\+)([A-Za-z0-9][A-Za-z0-9._-]*)")
OTHER_USER_HOME = re.compile(r"(?<![\w/])~([a-z][a-z0-9._-]*)/")  # another user's home, e.g. ~<name>/
# S0033 (seeded-defect run 1 A11): a UPI address (VPA), `<name>@<handle>`, whose handle is a known UPI suffix and is
# not followed by a dot and a domain (then it is an email, the email rule's). The list holds the common handles; an
# unknown one passes (stated limit). Placeholder names (`name@okaxis`) pass.
UPI_HANDLES = ("okaxis", "okhdfcbank", "okicici", "oksbi", "okbizaxis", "ybl", "ibl", "axl", "paytm", "ptyes",
               "ptaxis", "pthdfc", "ptsbi", "apl", "yapl", "rapl", "upi", "axisbank", "axisb", "icici", "hdfcbank",
               "sbi", "kotak", "kmbl", "indus", "pnb", "boi", "cnrb", "unionbank", "idfcbank", "idfcfirst",
               "freecharge", "airtel", "jio", "fbl", "federal", "rbl", "yesbank", "yesg", "aubank", "dbs", "citi",
               "hsbc", "abfspay", "ikwik", "mahb", "barodampay", "waaxis", "wahdfcbank", "waicici", "wasbi",
               "naviaxis", "superyes", "jupiteraxis")
UPI = re.compile(r"(?i)(?<![\w.@-])([a-z0-9][a-z0-9._-]{1,255})@(" + "|".join(UPI_HANDLES) + r")(?![\w@-]|\.[a-z])")
UPI_PLACEHOLDERS = {"name", "user", "username", "yourname", "example", "test", "someone", "xyz", "abc", "vpa",
                    "handle", "payee", "merchant"}
# S0033 (A06): 6-10 digits, plain or in groups split by spaces or dashes (not date-shaped), right after an account
# word and an optional "No", "Number", "#" or ":" (the line-wide account context above takes 9 or more digits;
# shorter ones only here, where they cannot be anything else). Sentence punctuation may follow the number; a decimal
# or digit group may not (`account 1234567.89` is an amount; S0033 verifier F3).
ACCOUNT_NEAR = re.compile(r"(?i)(?<![a-z0-9])(?:a/c|acct|acc|account|ac(?=\s*no\b))\b\.?"
                          r"(?:\s*(?:no|num(?:ber)?)\b\.?)?\s*(?:[#:\-]\s*)*(\d{2,10}(?:[ \-]\d{2,8}){0,3})(?!\d|[.,]\d|[a-z])")
# BL-1023 (R-44; owner, 2026-12-18, OQ-6 B (3)): the digits of a GitHub run link are not an account number. Exactly
# GitHub's own shapes are excused from the account-number rule, each ID of at most 12 digits (GitHub's run and job IDs
# have 11 today; a longer number is read as before): `github.com/<owner>/<repo>/actions/runs/<id>`, optionally followed
# by `/job/<id>`, `/attempts/<n>` or `/artifacts/<id>`, and not followed by another digit segment; and the run ID
# right after `gh run view` and gh's own value-less flags for that command (GH_RUN_VIEW_FLAGS). No ID is followed by a
# word character, `.` or `-`. An ID is not excused when it and the digit group next to it (within SPLIT_DISTANCE
# characters) together read as a card number (13-19 digits passing the Luhn check), so a card split across an ID and
# what follows is still found (S1044 verifier round 2). The card rule, the link's query, its owner and repository
# segments and every other number on the line are read as before (S1044 verifier V1, V2). Stated limit: the number
# after `gh run view --job` or `--attempt` is read as before.
RUN_LINK = re.compile(r"(?<![\w.-])github\.com/[A-Za-z0-9-]+/[A-Za-z0-9._-]+/actions/runs/(\d{1,12})"
                      r"(?:/(?:job|attempts|artifacts)/(\d{1,12}))?(?![\w.-]|/\d)")
GH_RUN_VIEW_FLAGS = ("--exit-status", "--log-failed", "--log", "--verbose", "--web", "-v", "-w")
GH_RUN_VIEW = re.compile(r"(?<![\w-])gh run view(?:[ \t]+(?:" + "|".join(map(re.escape, GH_RUN_VIEW_FLAGS))
                         + r")(?![\w-]))*[ \t]+(\d{1,12})(?![\w.-])")
SPLIT_DISTANCE = 6
DATE_SHAPED = re.compile(r"\d{4}[ \-]\d{1,2}[ \-]\d{1,2}|\d{1,2}[ \-]\d{1,2}[ \-]\d{4}")
# S0033 (A05): a statement excerpt in prose: three or more lines within six that each read date, text, amount, with
# column gaps (two spaces, a tab, `|`, `,` or `;`) between them, in Markdown and text files and in commit and tag
# messages. Code and data files are the staged-file guard's (its sniff of data-like files; BL-0023). Beancount
# directives (`2026-03-01 balance ...`) are not statement lines.
STATEMENT_SUFFIXES = {".md", ".markdown", ".rst", ".adoc", ".txt"}
_DATE = (r"(?:\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}-\d{2}-\d{2}"
         r"|\d{1,2}[ -](?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[ ,-]*\d{2,4})")
_GAP = r"(?:\s*[|,;\t]\s*|\s{2,})"
_AMOUNT = r"[-+]?(?:\d{1,3}(?:,\d{2,3})+|\d+)\.\d{2}"
_BEANCOUNT = r"(?:\*|!|txn\b|open\b|close\b|balance\b|price\b|pad\b|note\b|document\b|event\b|custom\b|commodity\b|query\b|\")"
STATEMENT_LINE = re.compile(rf"(?i)^[\s|>]*(?P<date>{_DATE}){_GAP}(?!{_BEANCOUNT})(?=[^\n]*[a-z])"
                            rf"(?P<text>[^\n]{{2,}}?){_GAP}"
                            rf"{_AMOUNT}\b(?P<after>[^\n]*)")
# S0033 verifier F4: Beancount's own shapes in specs (bean-query register output, balance histories, price tables)
# are not statements. A line with an ISO date (the only date Beancount writes) does not count when its text holds an
# account name under one of the five standard roots, or it has one amount and that amount is followed by a commodity
# code (`45.20 USD`, `| INFY | 1520.35 INR |`; a `Dr`/`Cr` marker is a statement's). Case matters: statement
# narrations are upper case (`EXPENSES:FOOD`, `UPI:SWIGGY` still count). Verifier R2-3: a commodity-shaped token as
# the text (`| INFY | 1520.35 |`) excused statement rows too (`NEFT-ACME-CORP`, `UPI.SWIGGY.1234`, `SALARY`), so it
# no longer excuses a line, and a code after the amount excused a line only when it had one amount (a statement row
# has a running balance; R3-1 below narrows it again). A price table without commodity codes carries the allow mark on its lines. Stated limit: an ISO-dated
# statement row with one amount followed by a currency code, or with a capitalised account-like narration
# (`Expenses:Food`), is read as Beancount; the other date forms are never excused. Verifier R3-1: any upper-case token
# after the amount let a type column (`DEBIT`, `WDL`) or a reference through, so only an ISO 4217 currency code that
# ends the line (a table's closing `|` aside) excuses it; a ticker priced in a currency still ends in the currency.
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
BEAN_ACCOUNT = re.compile(r"(?<![\w:])(?:Assets|Liabilities|Equity|Income|Expenses)(?::[A-Z0-9][A-Za-z0-9-]*)+(?![\w:])")
ISO_4217 = frozenset("""
AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN BWP BYN BZD CAD CDF CHF CLP
CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR
ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT
MOP MRU MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD
SCR SDG SEK SGD SHP SLE SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX USD UYU UZS VES VND
VUV WST XAF XCD XOF XPF YER ZAR ZMW ZWL""".split())
CURRENCY_AFTER = re.compile(r"^[ \t]+(?P<code>[A-Z]{3})[ \t|]*$")
STATEMENT_MIN_LINES, STATEMENT_WINDOW = 3, 6
LIVE_DATA_NAME = re.compile(r"(?i)finzytrack[_-]?data\b")  # the owner's live data folder, by name  privacy-scan: allow live-data-path
SECRETS: list[tuple[str, re.Pattern[str]]] = [
    ("openai-key", re.compile(r"\bsk-(?:proj-|ant-[a-z0-9]+-)?[A-Za-z0-9_-]{20,}")),
    ("stripe-like-key", re.compile(r"\b(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}")),
    ("hf-groq-key", re.compile(r"\b(?:hf|gsk)_[A-Za-z0-9]{30,}")),
    ("aws-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{30,}")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("google-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
    ("bearer", re.compile(r"(?i)\bbearer\s+([A-Za-z0-9._~+/-]{20,}=*)")),
    ("url-credentials", re.compile(r"\b[a-z][a-z0-9+.-]*://([^/\s:@]+):([^/\s@]{3,})@")),
    ("private-key", re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----|untrusted comment: rsign encrypted secret" r" key")),
    (
        "assigned-credential",
        re.compile(
            r"(?i)[\"']?\b[a-z0-9_-]{0,40}?(api[_-]?key|apikey|secret|token|password|passwd|pwd|credentials?)[a-z0-9_-]{0,40}[\"']?"
            r"\s*[:=]\s*[\"']?([^\"'\s,}]{12,})"
        ),
    ),
]
PLACEHOLDER_VALUE = re.compile(
    r"(?i)^(x+|\*+|\.+|<[^>]+>|\$\{?[A-Za-z_][A-Za-z0-9_]*\}?|changeme|placeholder|your[-_].*|dummy.*|test.*|fake.*|example.*"
    r"|redacted|none|null|true|false|[a-z_]+\(.*|[a-z_]+\.[a-z_.]+.*|os\.environ.*)$"
)
# Files whose job is to guard the live data folder must name it; nothing else may (scrub rule 2).
LIVE_DATA_GUARD_FILES = (".claude/settings.json", ".claude/hooks/", "scripts/oracle/", "scripts/tests/test_guards.py",
                         "scripts/tests/test_privacy_scan.py")
ALLOW_MARK = re.compile(r"privacy-scan:\s*allow\s+([a-z-]+(?:\s*,\s*[a-z-]+)*)")


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    rule: str
    sample: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.rule}: {self.sample}"


def redact(text: str) -> str:
    t = text.strip()
    if len(t) <= 4:
        return "*" * len(t)
    return f"{t[:2]}…{t[-1]} ({len(t)} chars)"


def luhn_ok(digits: str) -> bool:
    total, parity = 0, len(digits) % 2
    for i, ch in enumerate(digits):
        d = ord(ch) - 48
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def iban_ok(raw: str) -> bool:
    s = re.sub(r"[ \-]", "", raw).upper()
    if not 15 <= len(s) <= 34:
        return False
    moved = s[4:] + s[:4]
    num = "".join(str(int(c, 36)) for c in moved)
    return int(num) % 97 == 1


def denylist_path() -> Path:
    """Where the owner's denylist is read from (`check_push.denylist_path` keys the same path, BL-1023)."""
    return Path(os.environ.get("FT_PRIVACY_DENYLIST") or str(Path.home() / ".config/finzytrack/privacy-denylist.txt"))


def load_denylist() -> list[str]:
    p = denylist_path()
    if not p.is_file():
        return []
    items = []
    for raw in p.read_text(encoding="utf-8").splitlines():
        s = raw.strip()
        if s and not s.startswith("#"):
            items.append(s)
    return items


def split_card(line: str, span: tuple[int, int]) -> bool:
    """BL-1023 (S1044 verifier round 2): the digits at `span` and the digit group nearest before or after them, within
    SPLIT_DISTANCE characters, together read as a card number (13-19 digits passing the Luhn check)."""
    a, b = span
    after = re.match(rf"\D{{0,{SPLIT_DISTANCE}}}?(\d+)", line[b:])
    before = re.search(rf"(\d+)\D{{0,{SPLIT_DISTANCE}}}$", line[:a])
    for joined in ((line[a:b] + after.group(1)) if after else "", (before.group(1) + line[a:b]) if before else ""):
        if 13 <= len(joined) <= 19 and luhn_ok(joined) and len(set(joined)) > 2:
            return True
    return False


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def scan_text(path: str, text: str, denylist: list[str]) -> list[Finding]:
    out: list[Finding] = []
    lowered_deny = [(d, d.lower()) for d in denylist]
    for lineno, line in enumerate(text.splitlines(), start=1):
        allowed: set[str] = set()
        for m in ALLOW_MARK.finditer(line):
            allowed.update(r.strip() for r in m.group(1).split(","))
        account_context = bool(ACCOUNT_WORDS.search(line))

        def add(rule: str, sample: str) -> None:
            if rule not in allowed:
                out.append(Finding(path, lineno, rule, redact(sample)))

        card_spans: list[tuple[int, int]] = []
        for m in [*CARD.finditer(line), *DOTTED_CARD.finditer(line)]:
            digits = _digits(m.group(0))
            if not account_context:
                raw = m.group(0)
                if raw != digits and not CARD_GROUPS.match(raw):
                    continue  # irregular grouping (a short prefix, then a long id) is not a card
                if raw == digits and len(digits) == 13 and EPOCH_MS[0] <= int(digits) < EPOCH_MS[1]:
                    continue  # epoch milliseconds
            if 13 <= len(digits) <= 19 and digits not in ALLOWED_NUMBERS and luhn_ok(digits) and len(set(digits)) > 2:
                add("card-number", digits)
                card_spans.append(m.span())
        account_spans: list[tuple[int, int]] = []
        run_ids = {m.span(g) for m in RUN_LINK.finditer(line) for g in (1, 2) if m.group(g)}
        run_ids |= {m.span(1) for m in GH_RUN_VIEW.finditer(line)}
        run_ids = {span for span in run_ids if not split_card(line, span)}
        for m in DIGIT_RUN.finditer(line):
            digits = m.group(0)
            if digits in ALLOWED_NUMBERS or any(a <= m.start() < b for a, b in card_spans) or m.span() in run_ids:
                continue
            if len(set(digits)) <= 2:  # 000000000000, 111111111 and the like are placeholders
                continue
            if not account_context:
                if NUMERIC_KEY.search(line[: m.start()]):
                    continue
                if len(digits) == 13 and EPOCH_MS[0] <= int(digits) < EPOCH_MS[1]:
                    continue
            if len(digits) >= 11 or account_context:
                add("account-number", digits)
                account_spans.append(m.span())
        for m in ACCOUNT_NEAR.finditer(line):
            digits = _digits(m.group(1))
            if 6 <= len(digits) <= 10 and len(set(digits)) > 2 and digits not in ALLOWED_NUMBERS \
                    and not DATE_SHAPED.fullmatch(m.group(1)) \
                    and not any(a <= m.start(1) < b for a, b in account_spans + card_spans):
                add("account-number", digits)
        if account_context:
            for m in GROUPED.finditer(line):
                digits = _digits(m.group(0))
                if 9 <= len(digits) <= 18 and digits not in ALLOWED_NUMBERS and len(set(digits)) > 2 \
                        and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", m.group(0)):
                    add("account-number", digits)
            for m in MASKED.finditer(line):
                add("account-number", m.group(0))
        for m in PAN.finditer(line):
            add("pan", m.group(0))
        for m in PAN_LABELLED.finditer(line):
            if not PAN.fullmatch(m.group(1)):
                add("pan", m.group(1))
        for m in IBAN.finditer(line):
            if iban_ok(m.group(0)):
                add("iban", m.group(0))
        for m in EMAIL.finditer(line):
            addr, domain = m.group(0), m.group(1)
            if addr.lower() in ALLOWED_EMAILS or ALLOWED_EMAIL_DOMAINS.search(domain) or FILE_TLD.search(domain):
                continue
            add("email", addr)
        for m in UPI.finditer(line):
            if m.group(1).lower() not in UPI_PLACEHOLDERS:
                add("upi-handle", m.group(0))
        for rule, rx in SECRETS:
            for m in rx.finditer(line):
                if rule == "assigned-credential":
                    value = m.group(m.lastindex or 0)
                    # secrets mix letters and digits; plain identifiers and type names are code
                    if PLACEHOLDER_VALUE.match(value) or not (re.search(r"\d", value) and re.search(r"[A-Za-z]", value)):
                        continue
                if rule == "url-credentials" and PLACEHOLDER_VALUE.match(m.group(2)):
                    continue
                add("secret", m.group(0))
        for m in HOME.finditer(line):
            if m.group(1).lower() not in HOME_PLACEHOLDERS:
                add("home-path", m.group(0))
        for m in OTHER_USER_HOME.finditer(line):
            add("home-path", m.group(0))
        if not path.startswith(LIVE_DATA_GUARD_FILES):
            for m in LIVE_DATA_NAME.finditer(line):
                add("live-data-path", m.group(0))
        low = line.lower()
        for original, d in lowered_deny:
            if d in low:
                add("denylist", original)
    return out + statement_excerpts(path, text)


def statement_scope(path: str) -> bool:
    """Markdown and text files, and commit and tag messages (labelled `... message` by the message scans)."""
    return path.endswith(" message") or os.path.splitext(path)[1].lower() in STATEMENT_SUFFIXES


def statement_line(line: str) -> bool:
    """Date, text, amount in columns, and not one of Beancount's own shapes (the comment above BEAN_ACCOUNT)."""
    m = STATEMENT_LINE.search(line)
    if not m:
        return False
    if not ISO_DATE.fullmatch(m.group("date")):
        return True
    text, after = m.group("text"), m.group("after")
    return not (BEAN_ACCOUNT.search(text) or ((c := CURRENCY_AFTER.match(after)) is not None and c.group("code") in ISO_4217))


def statement_excerpts(path: str, text: str) -> list[Finding]:
    """One finding per run of STATEMENT_MIN_LINES statement lines within STATEMENT_WINDOW lines; a line carrying
    `privacy-scan: allow statement-excerpt` does not count."""
    if not statement_scope(path):
        return []
    hits = [n for n, line in enumerate(text.splitlines(), start=1) if statement_line(line)
            and "statement-excerpt" not in {r.strip() for m in ALLOW_MARK.finditer(line) for r in m.group(1).split(",")}]
    out: list[Finding] = []
    k, need = 0, STATEMENT_MIN_LINES - 1
    while k + need < len(hits):
        if hits[k + need] - hits[k] < STATEMENT_WINDOW:
            out.append(Finding(path, hits[k], "statement-excerpt", f"{STATEMENT_MIN_LINES}+ dated lines with amounts"))
            last = hits[k + need]
            while k < len(hits) and hits[k] - last < STATEMENT_WINDOW:  # one finding per excerpt
                last = hits[k]
                k += 1
        else:
            k += 1
    return out


SECRETS_ENV = Path(__file__).resolve().parent / "secrets-scan"
PROVEN_SCAN = SECRETS_ENV / "proven_scan.py"  # detect-secrets' command line, which also says what it read
# A pin in a lockfile or pin file: a 64-hex value under a key named exactly `sha256` or `checksum`. The key
# must start at a word boundary, so `api_secret_sha256` is not a pin.
HASH_PIN = re.compile(r"""(?<![\w-])["']?(?:sha256|checksum)["']?\s*[:=]\s*["']([0-9a-f]{64})["']""")
# A CSP hash source (S0169; owner, 2026-11-28: "Teach the scan"): exactly `'sha256-` + 44 base64 characters
# ending in `=` + `'`, as a CSP writes the public fingerprint of a committed inline script. Only that value is
# excused (detect-secrets reports it as `sha256-...` without the quotes); the rest of its line is still scanned.
CSP_HASH = re.compile(r"'(sha256-[A-Za-z0-9+/]{43}=)'")
SAFE_SUFFIX = re.compile(r"\.[A-Za-z0-9]{1,12}")
# detect-secrets skips files by name (lock files) and extension (.css, .svg, .map, ...); every blob is scanned.
DS_DISABLED_FILTERS = ("detect_secrets.filters.heuristic.is_lock_file",
                       "detect_secrets.filters.heuristic.is_non_text_file")
CANDIDATE = re.compile(r"""["']([^"']+)["']|([^\s"'=:,]+)""")


class ToolError(Exception):
    pass


def suffix(path: str) -> str:
    ext = os.path.splitext(path.replace("\\", "/").rsplit("/", 1)[-1])[1]
    return ext if SAFE_SUFFIX.fullmatch(ext) else ".txt"


YAML_SUFFIXES = frozenset({".yaml", ".yml", ".eyaml"})


def _path(key) -> str:
    """The repo path of a scan key: the path itself, or (path, blob sha) in a range scan."""
    return key[0] if isinstance(key, tuple) else key


def _label(key) -> str:
    return f"{key[0]} (blob {key[1][:12]})" if isinstance(key, tuple) else key


# S3004 (owner, 2026-12-30: "yes, change the privacy check that way"): detect-secrets runs in batches, several at once,
# each with a hang limit of its own; the one 300 s limit over everything a push adds refused a large push for its size.
# A file's load is its characters and LINE_LOAD for each line, since the tool's time grows with both (S3004's journal:
# and S3005's: about 7 CPU seconds per million of load over this repository's files, at most 18 in any
# shape of ordinary lines). A batch holds at most BATCH_FILES files (so its command line stays far below Windows' 32,767 characters) and BATCH_LOAD of load; a
# larger file is a batch of its own. A scan of at most BATCH_FILES files and ONE_RUN_LOAD is one batch. The limit,
# LIMIT_BASE_S and LIMIT_LOAD_S per million of load, is over ten times what files of ordinary lines need. Two things
# reach it: a stuck batch, and a line of some hundred thousand spaces, or of over ten thousand long values, on which the tool's own patterns take
# time that grows with the square of the line's length (S3004's journal; the one-pass scan refused it too). The scan is
# then refused, and the user breaks up that line.
LINE_LOAD = 15
BATCH_FILES, BATCH_LOAD, ONE_RUN_LOAD = 200, 1_000_000, 4_000_000
LIMIT_BASE_S, LIMIT_LOAD_S = 300.0, 240.0
POLL_S = 0.02
OUTPUT_MAX = 64_000_000  # bytes a batch may write; some 200,000 hits, far past any text that could pass
STEP_MAX_S = 5.0  # a longer step of the wait loop is a pause of the scan itself (the heavy gate's watchdog, a sleep)


def text_load(text: str) -> int:
    return len(text) + LINE_LOAD * (text.count("\n") + text.count("\r"))


def batches(loads: dict[str, int], max_files: int | None = None, max_load: int | None = None) -> list[list[str]]:
    """The names, in order, in groups of at most `max_files` and `max_load` together; a larger one is alone."""
    max_files, max_load = max_files or BATCH_FILES, max_load or BATCH_LOAD
    groups: list[list[str]] = []
    total = 0
    for name, load in loads.items():
        if not groups or len(groups[-1]) >= max_files or total + load > max_load:
            groups.append([])
            total = 0
        groups[-1].append(name)
        total += load
    return groups


def batch_limit(load: int) -> float:
    """Seconds after which a batch of this load is stuck."""
    return LIMIT_BASE_S + LIMIT_LOAD_S * load / 1_000_000


def batch_workers() -> int:
    """How many batches run at once: the heavy-run gate's worker count when it gives one (FT_HEAVY_WORKERS). Outside a
    slot, as in the pre-push hook's range scan, the share a slot would give (`heavy_gate.workers`: a third of the
    cores), since pushes and agents share the machine; every core in CI, where nothing else runs."""
    given = os.environ.get("FT_HEAVY_WORKERS", "")
    if given.isascii() and given.isdigit() and int(given) > 0:
        return int(given)
    cpus = os.cpu_count()
    if os.environ.get("CI") == "true":
        return cpus or 1
    try:
        import heavy_gate  # noqa: PLC0415
    except (ImportError, SystemExit):  # Windows has no gate
        return max(1, (cpus or 1) // 3)
    return heavy_gate.workers(cpus)


def end_tree(proc: subprocess.Popen) -> None:
    """End a batch and every process it started, at once."""
    if sys.platform == "win32":  # no process groups there: by the tree's parent links
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, check=False)
    else:
        with contextlib.suppress(ProcessLookupError, PermissionError):  # nothing of it is left
            os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()


class Batch:
    """One detect-secrets run over some of the scan's files, in a folder and a process group of its own."""

    def __init__(self, label: str, files: dict[str, str], folder: Path, cores: list[str]) -> None:
        """Start it. `files`: {generated name: text}. The tool's output goes to files, so no pipe can fill."""
        load = sum(map(text_load, files.values()))
        self.label, self.names, self.folder = label, frozenset(files), folder
        self.spent, self.limit = 0.0, batch_limit(load)
        cmd = ["uv", "run", "--project", str(SECRETS_ENV), "--locked", "--quiet", "python", str(PROVEN_SCAN), *cores, "scan",
               "--no-verify", *(arg for f in DS_DISABLED_FILTERS for arg in ("--disable-filter", f)), "--", *files]
        self.out, self.err = folder.with_suffix(".out"), folder.with_suffix(".err")
        self.written: dict[str, str] = {}  # file -> SHA-256 of its bytes, which the tool must have read
        try:
            folder.mkdir()
            for name, text in files.items():
                data = text.encode("utf-8")
                (folder / name).write_bytes(data)
                self.written[name] = hashlib.sha256(data).hexdigest()
            with self.out.open("wb") as out, self.err.open("wb") as err:
                # PYTHONUTF8: under a non-UTF-8 locale detect-secrets would skip a file it cannot decode, silently
                self.proc = subprocess.Popen(cmd, cwd=folder, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                             env={**os.environ, "PYTHONUTF8": "1"}, start_new_session=True)
        except (OSError, UnicodeEncodeError) as e:
            raise ToolError(f"detect-secrets {label} could not start: {e}") from e

    def ended(self, step: float) -> bool:
        """It ended; `step` seconds passed since the last look. ToolError past its limit or OUTPUT_MAX."""
        if self.out.stat().st_size + self.err.stat().st_size > OUTPUT_MAX:
            raise ToolError(f"detect-secrets {self.label} wrote over {OUTPUT_MAX // 1_000_000} MB of output")
        if self.proc.poll() is not None:
            return True
        self.spent += step
        if self.spent > self.limit:
            raise ToolError(f"detect-secrets {self.label} is stuck: no end after {self.spent:.0f} s, its limit "
                            "(a line of hundreds of thousands of spaces or similar does this too: break it up)")
        return False

    def hits(self) -> dict[str, list[tuple[int, str]]]:
        """{name: [(line, hashed_secret)]} of a batch that ended; ToolError unless it ended well, is readable and
        read every file, each under its own name and with the bytes written for it."""
        if self.proc.returncode != 0:
            said = self.err.read_text(encoding="utf-8", errors="replace").strip()[-500:]
            said = said or "it said nothing (as when the temporary folder's disk is full)"
            raise ToolError(f"detect-secrets {self.label} failed (exit {self.proc.returncode}): {said}")
        try:
            output = json.loads(self.out.read_text(encoding="utf-8"))
            results, read = output["results"], dict(output["read"])
            hits = {name: [(r["line_number"], r["hashed_secret"]) for r in found] for name, found in results.items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            raise ToolError(f"detect-secrets {self.label}: output unreadable: {type(e).__name__}: {str(e)[:200]}") from e
        if unknown := (set(hits) | set(read)) - self.names:
            raise ToolError(f"detect-secrets {self.label} reported unknown files: {sorted(unknown)[:3]}")
        if unread := [name for name, digest in self.written.items() if read.get(name) != digest]:
            raise ToolError(f"detect-secrets {self.label} did not read {len(unread)} of its files as written: {unread[:3]}")
        return hits

    def clear(self) -> None:
        shutil.rmtree(self.folder)
        self.out.unlink()
        self.err.unlink()


def run_batches(files: dict[str, tuple[object, str]], texts: dict, stop: threading.Event) -> dict:
    """Every file's hits, {name: [(line, hashed_secret)]}. The first batch that cannot run, or `stop`, is a ToolError
    for the whole scan; whichever way this ends, no batch and no temporary file is left."""
    loads = {name: text_load(texts[key]) for name, (key, _) in files.items()}
    one = len(loads) <= BATCH_FILES and sum(loads.values()) <= ONE_RUN_LOAD
    groups = [list(loads)] if one else batches(loads)
    # One batch (a commit's few files) lets detect-secrets share its files among the cores itself.
    cores = ["--cores", "1"] if len(groups) > 1 else []
    workers = batch_workers()
    hits: dict[str, list[tuple[int, str]]] = {}
    with tempfile.TemporaryDirectory() as tmp:
        running: list[Batch] = []
        try:
            started, last = 0, time.monotonic()
            while started < len(groups) or running:
                if stop.is_set():
                    raise ToolError("detect-secrets was stopped before it ended")
                while started < len(groups) and len(running) < workers:
                    group = groups[started]
                    started += 1
                    label = f"batch {started} of {len(groups)} ({len(group)} files, from {_label(files[group[0]][0])})"
                    running.append(Batch(label, {n: texts[files[n][0]] for n in group}, Path(tmp) / f"{started}", cores))
                stop.wait(POLL_S)
                now = time.monotonic()
                step, last = min(now - last, STEP_MAX_S), now
                for batch in list(running):
                    if batch.ended(step):
                        hits.update(batch.hits())
                        running.remove(batch)
                        batch.clear()
        finally:
            for batch in running:
                end_tree(batch.proc)
    return hits


def detect_secrets(texts: dict, stop: threading.Event | None = None) -> dict:
    """{path: [(line, hashed_secret, suffix scanned as)]} from detect-secrets over the given texts. Each text is
    written to a temporary folder under generated names, never under its own path, so no path can leave the
    folder or be read as an option (EP-30), and the tool must prove it read each of them (`proven_scan.py`). detect-secrets' rules depend on the file type, and neither choice
    finds everything (YAML scalars and unquoted values only as `.txt`; Go or C keywords only under their own
    suffix), so every text is scanned twice: as `blob00000.txt` and as `blob00000-t<suffix>`, and the findings
    are united. The files are scanned in batches (`run_batches`): detect-secrets reads each file on its own, so
    the hits are one run's over all of them. Setting `stop` ends the scan with a ToolError."""
    if not texts:
        return {}
    files: dict[str, tuple[object, str]] = {}
    for i, path in enumerate(texts):
        files[f"blob{i:05d}.txt"] = (path, ".txt")
        if suffix(_path(path)) != ".txt":
            files[f"blob{i:05d}-t{suffix(_path(path))}"] = (path, suffix(_path(path)))
    hits = run_batches(files, texts, stop or threading.Event())
    out: dict = {}
    for name, (path, as_suffix) in files.items():
        if name in hits:
            out.setdefault(path, []).extend((line, hashed, as_suffix) for line, hashed in hits[name])
    return out


def text_lines(text: str, as_suffix: str) -> list[str]:
    """The lines as detect-secrets numbered them: universal newlines (CRLF, CR, LF); for YAML its transformer
    reads with PyYAML, which also ends lines at NEL, LINE SEPARATOR and PARAGRAPH SEPARATOR."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if as_suffix in YAML_SUFFIXES:
        for sep in ("\x85", "\u2028", "\u2029"):
            text = text.replace(sep, "\n")
    return text.split("\n")


def located(line: str, hashed: str) -> str:
    """The token on `line` whose SHA-1 is detect-secrets' `hashed_secret`, or ""."""
    tokens = [m.group(1) or m.group(2) for m in CANDIDATE.finditer(line)]
    return next((t for t in tokens if hashlib.sha1(t.encode()).hexdigest() == hashed), "")  # noqa: S324


def excused(line: str, hashed: str) -> bool:
    """The line carries the rule's allow mark, or the value on it is a hash pin or a CSP hash source."""
    allowed = {r.strip() for m in ALLOW_MARK.finditer(line) for r in m.group(1).split(",")}
    token = located(line, hashed)
    return (
        "secret-entropy" in allowed
        or bool(token and any(m.group(1) == token for m in HASH_PIN.finditer(line)))
        or any(hashlib.sha1(m.group(1).encode()).hexdigest() == hashed for m in CSP_HASH.finditer(line))  # noqa: S324
    )


def entropy_findings(texts: dict, hits: dict | None = None) -> list[Finding]:
    """One finding per (line, value). A hit is excused only when its line shows the mark or the pin under every
    numbering detect-secrets may have used for it: universal newlines always, and for a YAML scan also PyYAML's
    breaks (it falls back to universal numbering when the file does not parse). Duplicates are dropped only
    after that decision, so an excused hit never hides another (S0016 rounds 3 and 4)."""
    out: list[Finding] = []
    for path, hits in (detect_secrets(texts) if hits is None else hits).items():  # noqa: B020 (each path's hits)
        universal = text_lines(texts[path], ".txt")
        yaml_lines = text_lines(texts[path], ".yaml")
        reported: set[tuple[int, str]] = set()
        for lineno, hashed, as_suffix in sorted(set(hits)):
            mappings = [universal, yaml_lines] if as_suffix in YAML_SUFFIXES else [universal]
            candidates = [m[lineno - 1] if 0 < lineno <= len(m) else "" for m in mappings]
            if all(excused(line, hashed) for line in candidates) or (lineno, hashed) in reported:
                continue
            reported.add((lineno, hashed))
            token = next((t for t in (located(line, hashed) for line in candidates) if t), "")
            out.append(Finding(_label(path), lineno, "secret-entropy", redact(token) if token else "(value not located)"))
    return out


def decode(data: bytes) -> str | None:
    """Text content of a blob, including UTF-16/32 text; None for real binaries."""
    for bom, enc in ((b"\xff\xfe\x00\x00", "utf-32"), (b"\x00\x00\xfe\xff", "utf-32"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16")):
        if data.startswith(bom):
            return data.decode(enc, errors="replace")
    head = data[:8192]
    if b"\0" not in head:
        return data.decode("utf-8", errors="replace")
    if len(head) >= 4 and head[1::2].count(0) > 0.9 * len(head[1::2]):
        return data.decode("utf-16-le", errors="replace")
    if len(head) >= 4 and head[0::2].count(0) > 0.9 * len(head[0::2]):
        return data.decode("utf-16-be", errors="replace")
    return None


def is_binary(data: bytes) -> bool:
    return b"\0" in data[:8192]


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def staged_files() -> list[str]:
    out = git("diff", "--cached", "--name-only", "--diff-filter=ACMRT", "-z")
    return [p for p in out.decode("utf-8").split("\0") if p]


def tracked_files() -> list[str]:
    out = git("ls-files", "-z")
    return [p for p in out.decode("utf-8").split("\0") if p]


def alongside_detect_secrets(texts: dict, work):
    """(`work()`, detect-secrets' hits over `texts`), detect-secrets running in a thread while `work()` runs (S0105,
    BL-0080): the same texts and the same rules as one after the other, in about the time of the longer one. An error
    of either is raised, as before; an error of `work()` or a stop signal, which only the main thread gets, ends the
    batches first (S3004)."""
    stop = threading.Event()
    with ThreadPoolExecutor(1) as pool:
        try:
            hits = pool.submit(detect_secrets, texts, stop)
            done = work()
            # Never a wait without an end: a signal that lands just before one is seen only after it.
            while not wait([hits], timeout=0.2).done:
                pass
            return done, hits.result()
        except BaseException:
            stop.set()
            raise


def run(paths: list[str], reader, denylist: list[str]) -> tuple[list[Finding], list[str]]:
    binaries: list[str] = []
    texts: dict[str, str] = {}
    for p in paths:
        data = reader(p)
        if data is None:
            continue
        text = decode(data)
        if text is None:
            binaries.append(p)  # refused by scripts/check_staged.py unless an allowed media type
            continue
        texts[p] = text
    findings, hits = alongside_detect_secrets(texts, lambda: [f for p, x in texts.items() for f in scan_text(p, x, denylist)])
    findings.extend(entropy_findings(texts, hits))
    return findings, binaries


# Findings already in v0.4's public history (S0031 verifier R2-4), excused in a range scan only, each by the exact
# blob or commit and rule: the range from the v0.4 floor (scripts/check_push.py FLOOR) passes on known history and
# refuses anything new. A known blob added again at the tip still fails the scan of all tracked files. Never add a
# row for a blob or commit that is not on origin already.
HISTORY_BASELINE = frozenset({
    ("design/capabilities.md", "4ba70bdd3a2f19ca0e41a3037ea02e2d1cf7cc9d", "live-data-path"),  # privacy-scan: allow secret-entropy
    ("design/capabilities.toml", "1dadc5ffb7ee0fbd5d83238ee7a6ce79400b19e9", "live-data-path"),  # privacy-scan: allow secret-entropy
    ("scripts/tests/test_legacy_api_tests.py", "3f62c80631948379e586d738ef50539a90295c6f", "secret-entropy"),  # privacy-scan: allow secret-entropy
    ("commit", "b81e81e884e6ac34490ac05d218bf37b812fa930", "home-path"),  # privacy-scan: allow secret-entropy
    # A commit ID of this repository after "Base SHA:", which the rule reads since S3005 (S3007).
    ("design/journal/S0027-demo-generator.md", "fdf6d5c6c7de3379c3434859a4ad8191a0c5d290", "secret-entropy"),  # privacy-scan: allow secret-entropy
    ("design/journal/S0027-demo-generator.md", "e322d770051ea29c0408a6387f24ba73c83b18ed", "secret-entropy"),  # privacy-scan: allow secret-entropy
    ("design/journal/S0027-demo-generator.md", "15e8a516fd62696ca1fd8a3e1d01510282291acd", "secret-entropy"),  # privacy-scan: allow secret-entropy
})
# A slice ID opens most subjects (`S0016-detect-secrets: ...`); detect-secrets reads `secrets: <word>` as an
# assigned secret. The entropy rule sees the subject with the slug removed (`S0016: ...`); the other rules see it
# whole, and a value after the slug is still scanned (S0031 verifier R2-3).
SLICE_SUBJECT = re.compile(r"\A(\s*S\d{4})-[a-z0-9-]+:", re.I)


def for_entropy(message: str) -> str:
    return SLICE_SUBJECT.sub(r"\1:", message, count=1)


def run_range(spec: str, denylist: list[str]) -> tuple[list[Finding], list[str], int]:
    """`run` over every (path, blob) the range adds or changes and every commit message; findings name the path
    and the blob, or the commit. HISTORY_BASELINE rows are excused."""
    blobs = [b for b in git_range.changed_blobs(spec) if b.mode != "160000"]  # submodules: refused by check_staged
    contents = git_range.read_blobs([b.sha for b in blobs])
    binaries: list[str] = []
    texts: dict = {}
    origin: dict[str, tuple[str, str]] = {}  # label -> (path or "commit", sha)
    for b in blobs:
        text = decode(contents[b.sha])
        label = _label((b.path, b.sha))
        origin[label] = (b.path, b.sha)
        if text is None:
            binaries.append(label)
            continue
        texts[(b.path, b.sha)] = text
    messages = git_range.commit_messages(spec)  # S0031 verifier F4: a message is published like a file
    for sha, message in messages:
        label = f"commit {sha[:12]} message"
        origin[label] = ("commit", sha)
        texts[label] = for_entropy(message)

    def own_rules() -> list[Finding]:
        out: list[Finding] = []
        for b in blobs:
            if (b.path, b.sha) in texts:
                label = _label((b.path, b.sha))
                out += [Finding(label, f.line, f.rule, f.sample) for f in scan_text(b.path, texts[(b.path, b.sha)], denylist)]
        for sha, message in messages:
            out += scan_text(f"commit {sha[:12]} message", message, denylist)  # the whole message, not the entropy view
        return out

    findings, hits = alongside_detect_secrets(texts, own_rules)
    findings.extend(entropy_findings(texts, hits))
    kept = [f for f in findings if (*origin.get(f.path, ("", "")), f.rule) not in HISTORY_BASELINE]
    return kept, binaries, len(blobs) + len(messages)


def run_message(label: str, message: str, denylist: list[str]) -> list[Finding]:
    """A commit or tag message, everything above git's scissors line (`git commit -v` puts the diff below it)."""
    message = message.split("# ------------------------ >8 ------------------------", 1)[0]
    texts = {label: for_entropy(message)}
    findings, hits = alongside_detect_secrets(texts, lambda: scan_text(label, message, denylist))
    return findings + entropy_findings(texts, hits)


def main(argv: list[str] | None = None) -> int:
    if sys.version_info < (3, 12):  # the scanner and its tests use 3.12 features; refuse rather than crash
        print("privacy-scan: needs Python 3.12 or newer; refusing to pass", file=sys.stderr)
        return 2
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--staged", action="store_true", help="scan staged blobs (pre-commit)")
    g.add_argument("--all", action="store_true", help="scan all tracked files")
    g.add_argument("--range", help="BASE..TIP or TIP (40-hex commit names): every blob the range adds or changes, "
                   "and every commit message of the range")
    g.add_argument("--tag-message", metavar="TAG_SHA", help="the message of an annotated tag object (pre-push)")
    g.add_argument("--message", metavar="FILE", help="a commit message file (the commit-msg hook)")
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    denylist = load_denylist()
    if args.tag_message is not None or args.message is not None:
        if args.paths:
            ap.error("--tag-message and --message take no paths")
        try:
            if args.tag_message is not None:
                label, text = f"tag {args.tag_message[:12]} message", git_range.tag_message(args.tag_message)
            else:
                label, text = "commit message", Path(args.message).read_text(encoding="utf-8", errors="replace")
            findings = run_message(label, text, denylist)
        except (git_range.RangeError, OSError) as e:
            print(f"privacy-scan: {e}", file=sys.stderr)
            return 2
        except ToolError as e:
            print(f"privacy-scan: {e} (the secret-entropy rule cannot be skipped)", file=sys.stderr)
            return 2
        return report(findings, [], 1, denylist, args.quiet)
    if args.range is not None:
        if args.paths:
            ap.error("--range takes no paths")
        try:
            findings, binaries, count = run_range(args.range, denylist)
        except git_range.RangeError as e:
            print(f"privacy-scan: {e}", file=sys.stderr)
            return 2
        except ToolError as e:
            print(f"privacy-scan: {e} (the secret-entropy rule cannot be skipped; run `uv sync --project "
                  f"scripts/secrets-scan`)", file=sys.stderr)
            return 2
        return report(findings, binaries, count, denylist, args.quiet)
    if args.staged:
        paths = staged_files()

        def reader(p: str) -> bytes | None:
            return git("show", f":{p}")
    elif args.all:
        paths = tracked_files()

        def reader(p: str) -> bytes | None:
            fp = Path(p)
            return fp.read_bytes() if fp.is_file() else None
    else:
        if not args.paths:
            ap.error("give --staged, --all or paths")
        paths = args.paths

        def reader(p: str) -> bytes | None:
            fp = Path(p)
            return fp.read_bytes() if fp.is_file() else None

    try:
        findings, binaries = run(paths, reader, denylist)
    except ToolError as e:
        print(f"privacy-scan: {e} (the secret-entropy rule cannot be skipped; run `uv sync --project "
              f"scripts/secrets-scan`)", file=sys.stderr)
        return 2
    return report(findings, binaries, len(paths), denylist, args.quiet)


def report(findings: list[Finding], binaries: list[str], count: int, denylist: list[str], quiet: bool) -> int:
    for f in findings:
        print(f, file=sys.stderr)
    if not quiet:
        note = "" if denylist else " (no owner denylist found; amount/name literals not checked)"
        print(
            f"privacy-scan: {count} file(s), {len(findings)} finding(s), "
            f"{len(binaries)} binary file(s) not scanned{note}",
            file=sys.stderr,
        )
        for b in binaries:
            print(f"privacy-scan: binary not scanned: {b}", file=sys.stderr)
    return 1 if findings else 0


class Stopped(BaseException):
    """A stop signal (its number)."""


def raise_on_stop_signals() -> None:
    """SIGTERM, SIGINT and SIGHUP raise Stopped in the main thread, once, so the scan ends its batches on the way out:
    each is in a process group of its own, which neither a terminal nor the check timer (`gate_timer.stop_group`)
    reaches (S3004). A second signal does not interrupt that, however close it follows: `seen` is read before it is
    written, so a handler that a second signal interrupts still raises, or the second one has. Stated limit: after a
    SIGKILL of the scan alone, its batches run to their own end and its temporary folder stays."""
    seen: list[int] = []

    def handler(signum: int, _frame: object) -> None:
        if seen:
            return
        seen.append(signum)
        raise Stopped(signum)

    for name in ("SIGTERM", "SIGINT", "SIGHUP"):
        if hasattr(signal, name):  # Windows has no SIGHUP
            signal.signal(getattr(signal, name), handler)


if __name__ == "__main__":
    raise_on_stop_signals()
    try:
        sys.exit(main())
    except Stopped as e:
        print("privacy-scan: stopped by a signal; nothing was passed", file=sys.stderr)
        sys.exit(128 + e.args[0])
