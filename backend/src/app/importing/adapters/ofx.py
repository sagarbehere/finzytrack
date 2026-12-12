"""The OFX/QFX reader: a bank's or card's statement file into the import's buckets (A-import slice I3, S0304;
ADR-0027 "each adapter is pure bytes → statement"; INV-14, INV-06; CAP-IMP-OFX; F7, D10, D16; IR7).

**What ofxtools does here** (owner, IR7: "Use ofxtools (Recommended)"): `ofxtools.header.parse_header` reads the
header, tells OFX 1.x (SGML, its header lines) from 2.x (XML, its `<?OFX?>` declaration) and decodes the body in the
CHARSET the file states (`ISO-8859-1`, `1252`, `NONE` as UTF-8; 2.x always UTF-8); `ofxtools.Types.DT_REGEX` says
what an OFX date is. The body is tokenized with ofxtools' own pattern (one regex for SGML and XML alike; no XML
parser, so no entity is ever expanded and nothing is fetched: T9's defusedxml has nothing to guard), with four checks
its tokenizer lacks, each a refusal (journal S0304, Characterisation):
- nothing is skipped: the body is matched element after element, so a comment, a DOCTYPE, a processing instruction,
  a lowercase tag or text between elements refuses the file (ofxtools' `finditer` dropped them silently);
- every end tag closes the element open, and every element is closed at the end (ofxtools popped whatever was open
  and accepted a truncated file);
- a CDATA section ends at its first `]]>` (ofxtools' greedy pattern ran to the last one on its line, merging two
  sections and the elements between them), and every opener has its `]]>` before the next opener, checked by one
  linear scan before tokenizing (ofxtools spent quadratic time on unclosed openers: 7.9 s on 176 KB);
- a data element the reader knows (`_DATA`) is a leaf even with no value: SGML's `<MEMO>` followed by the next tag
  is an empty memo, as the OFX DTD says, not an aggregate swallowing what follows.
ofxtools' models (`convert()`) are not used: they read `NaN`, `1E+3` and `1_000` as amounts, move a date across a
day through UTC, and refuse a whole file for one missing or over-long field that the buckets list as one line.

**What is read.** Every bank (`STMTRS`) and card (`CCSTMTRS`) statement of the file, in file order (v0.3 read the
first only). Per statement: the account (`BANKID`, `ACCTID`, `ACCTTYPE`; `ACCTID` alone for a card), its currency
(`CURDEF`: three capital letters, else the file is refused; absent, None: no default, F7), the period
(`DTSTART`, `DTEND`), the lines, and the closing balance (`LEDGERBAL`). Each `STMTTRN` is one row, numbered from 1
in the statement's order, and lands in exactly one bucket (`tally` holds; there are no recognised skips in OFX):
- a `Line`: `date` is `DTPOSTED`'s civil date as the file writes it (its first eight digits, in the file's own
  zone; never moved through UTC); `statement_amount` is `TRNAMT` exactly as written (OFX 2.2 §3.2.9: digits, an
  optional leading sign, `.` or `,` as the decimal mark, no grouping; at most 32 characters; the written scale kept,
  INV-06); `amount` is the same in the ledger's sign: turned when the caller's `flip` says so (L4.M4; the flip's
  storage comes with the session), a zero never negative; `payee` is `NAME`, else the `PAYEE` aggregate's `NAME`;
  `memo` is `MEMO`, else `CHECKNUM` (as v0.3); `reference` is `FITID`; entities unescaped as ofxtools does
  (`&amp;`, `&lt;`, `&gt;`, `&nbsp;`, `&apos;`, `&quot;`; a numeric reference stays as written);
- a `Rejected` row, with the 1-based position of the field at fault among the transaction's elements (0 when a
  field is missing) and its reason: a field the reader does not know (`ofx_unknown_field`: never dropped, so a
  misspelt currency can never be read past), a field stated twice (`ofx_repeated_field`), a correction of an
  earlier transaction (`ofx_correction`: `CORRECTACTION` or `CORRECTFITID`, added by hand), a currency that is no
  code (`ofx_currency`), a transaction in another currency than the statement's (`foreign_currency`, D10: `CURRENCY`
  names it; `ORIGCURRENCY` only records where a line in the statement's currency came from, so that line reads), an
  aggregate written as a value (`ofx_field`), no amount or date (`amount_empty`, `date_empty`), an amount or date OFX
  does not allow (`ofx_amount`, `ofx_date`), a day that does not exist (`date_no_such_day`). `raw_line` is the
  transaction's elements for the window only, up to 128 Ki characters (A-import T15).

**The closing balance** (`ClosingBalance`, D16, ADR-0028): `BALAMT` in the file's sign and in the ledger's (the same
flip), as of the end of the day before `DTASOF`'s civil date (the last fully closed day: `DTASOF` is often the moment
of the download), with the count and sum of the statement's lines dated on or after `DTASOF`'s day, which that
figure already holds (what the screen says about them is the owner's: inbox `20261212-ofx-closing-balance-meaning`).
None when the statement has no `LEDGERBAL`; an `Unreadable` when its amount or date cannot be read.

**Refused** (`UnreadableFile`, each reason quoting nothing of the file), before any line is read: a file that is not
OFX or breaks the checks above; text not in the CHARSET it states, or a CHARSET ofxtools does not know; an
investment statement; a pending-transaction list (`BANKTRANLISTP`); a statement response with no statement (the
bank says it failed); any other message set or statement part; a part stated twice; a `STMTTRN` anywhere but in a
statement's transaction list; no statement at all; a `CURDEF` that is no currency code.

**Bounds** (the owner's rule: by ratio or format, never by file size): the reader holds the file, its decoded text
and its tree, about 12 times the file's size (measured on 1 and 4 MB files); every pass is linear in the file. No
recursion: the walk goes only through the parts it knows, a fixed depth.

Silent: nothing is logged (ofxtools' parse logs only the header; its per-element debug lines are in the tokenizer this
reader replaces) and no warning is raised.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import BinaryIO, Final
from xml.etree.ElementTree import Element, TreeBuilder
from xml.sax import saxutils

from ofxtools.header import parse_header
from ofxtools.Types import DT_REGEX

from app.domain.parse import AMOUNT_EMPTY, DATE_EMPTY, DATE_NO_SUCH_DAY, Unreadable, parse_amount
from app.domain.text import UntrustedText
from app.importing.core.buckets import Line, Rejected, RowOutcome, UnreadableFile

__all__ = [
    "INVESTMENT",
    "NOT_OFX",
    "OFX_AMOUNT",
    "OFX_DATE",
    "ClosingBalance",
    "OfxAccount",
    "OfxFile",
    "OfxStatement",
    "read_ofx",
]

NOT_OFX: Final = "The file is not an OFX or QFX file Finzytrack can read: it is damaged, or holds markup OFX does not."
_CHARSET: Final = "The file's text is not in the character set it states, or it states one Finzytrack does not know."
INVESTMENT: Final = (
    "The file holds an investment statement. Finzytrack reads bank and card statements from OFX files; investments "
    "come later."
)
_PENDING: Final = "The file holds a list of pending transactions, which Finzytrack does not read yet."
_FAILED: Final = "The file says the bank could not make one of its statements. Download the file again."
_PARTS: Final = "The file holds parts of an OFX file that Finzytrack does not read."
_NO_STATEMENT: Final = "The file holds no bank or card statement."
_CURDEF: Final = "A statement in the file states a currency that is not a currency code."

OFX_AMOUNT: Final = Unreadable("ofx_amount", "The amount is not written as OFX writes amounts.")
OFX_DATE: Final = Unreadable("ofx_date", "The date is not written as OFX writes dates.")
_UNKNOWN_FIELD: Final = Unreadable("ofx_unknown_field", "The transaction holds a field Finzytrack does not read.")
_REPEATED_FIELD: Final = Unreadable("ofx_repeated_field", "The transaction states a field more than once.")
_CORRECTION: Final = Unreadable(
    "ofx_correction", "The transaction corrects an earlier one. Make the change by hand with ⌥N."
)
_CURRENCY: Final = Unreadable("ofx_currency", "The transaction states a currency that is not a currency code.")
_FIELD: Final = Unreadable("ofx_field", "A field of the transaction is not written as OFX writes it.")

_BOM: Final = b"\xef\xbb\xbf"
_TOKEN: Final = re.compile(
    # ofxtools 1.0.1's pattern (`Parser.TreeBuilder.regex`) with tag names as OFX writes them and a CDATA section ended
    # at its first `]]>`, across lines (module docstring).
    r"<(?P<tag>/?[A-Z0-9._]+)>"
    r"(?:<!\[CDATA\[(?P<cdata>.*?)\]\]>|(?P<text>[^<]+))?"
    r"(?:</(?P<close>(?P=tag))>)?"
    r"(?P<tail>[^<]*)",
    re.DOTALL,
)
_CDATA_OPEN: Final = "<![CDATA["
_CDATA_CLOSE: Final = "]]>"
_AMOUNT: Final = re.compile(r"[+-]?(?:[0-9]+(?:[.,][0-9]+)?|[.,][0-9]+)")
_AMOUNT_LENGTH: Final = 32  # OFX 2.2 §3.2.9: an amount is at most 32 characters (a format limit)
_CODE: Final = re.compile(r"[A-Z]{3}")
_RAW_LIMIT: Final = 131_072  # what the tabular reader keeps of a row (`tabular._RAW_LIMIT`)
_CUT_SHORT: Final = " [cut short]"

# fmt: off
# Data elements (leaves) of the parts this reader walks, and of the envelope around them (OFX 2.2's DTD).
_DATA: Final = frozenset({
    "TRNTYPE", "DTPOSTED", "DTUSER", "DTAVAIL", "TRNAMT", "FITID", "CORRECTFITID", "CORRECTACTION", "SRVRTID",
    "CHECKNUM", "REFNUM", "SIC", "PAYEEID", "NAME", "EXTDNAME", "MEMO", "INV401KSOURCE", "CURRATE", "CURSYM",
    "CURDEF", "BANKID", "BRANCHID", "ACCTID", "ACCTTYPE", "ACCTKEY", "DTSTART", "DTEND", "BALAMT", "DTASOF",
    "TRNUID", "CLTCOOKIE", "CODE", "SEVERITY", "MESSAGE", "DTSERVER", "LANGUAGE", "DTPROFUP", "DTACCTUP", "ORG",
    "FID", "SESSCOOKIE", "USERKEY", "TSKEYEXPIRE", "ACCESSKEY", "ADDR1", "ADDR2", "ADDR3", "CITY", "STATE",
    "POSTALCODE", "COUNTRY", "PHONE", "INTRATE", "INTRATEPURCH", "INTRATECASH", "INTRATEXFER", "CASHADVBALAMT",
    "MKTGINFO", "DESC", "BALTYPE", "VALUE", "REWARDBAL", "REWARDEARNED", "IMAGETYPE", "IMAGEREF", "IMAGEREFTYPE",
    "IMAGEDELAY", "DTIMAGEAVAIL", "IMAGETTL", "CHECKSUP"
})
_FIELDS: Final = frozenset({
    "TRNTYPE", "DTPOSTED", "DTUSER", "DTAVAIL", "TRNAMT", "FITID", "CORRECTFITID", "CORRECTACTION", "SRVRTID",
    "CHECKNUM", "REFNUM", "SIC", "PAYEEID", "NAME", "EXTDNAME", "PAYEE", "BANKACCTTO", "CCACCTTO", "MEMO",
    "IMAGEDATA", "CURRENCY", "ORIGCURRENCY", "INV401KSOURCE"
})
_AGGREGATE_FIELDS: Final = frozenset({"PAYEE", "BANKACCTTO", "CCACCTTO", "IMAGEDATA", "CURRENCY", "ORIGCURRENCY"})
_WRAPPER: Final = frozenset({"TRNUID", "STATUS", "CLTCOOKIE"})
_BANK_PARTS: Final = frozenset({
    "CURDEF", "BANKACCTFROM", "BANKTRANLIST", "LEDGERBAL", "AVAILBAL", "CASHADVBALAMT", "INTRATE", "BALLIST",
    "MKTGINFO"
})
_CARD_PARTS: Final = frozenset({
    "CURDEF", "CCACCTFROM", "BANKTRANLIST", "LEDGERBAL", "AVAILBAL", "CASHADVBALAMT", "INTRATEPURCH", "INTRATECASH",
    "INTRATEXFER", "REWARDINFO", "BALLIST", "MKTGINFO"
})
# fmt: on


@dataclass(frozen=True, slots=True)
class OfxAccount:
    """The statement's account as the file names it (for detection later, CAP-IMP-OFX-DETECT)."""

    card: bool
    account_id: UntrustedText | None
    bank_id: UntrustedText | None
    account_type: UntrustedText | None


@dataclass(frozen=True, slots=True)
class ClosingBalance:
    """`LEDGERBAL` (module docstring): `amount` in the ledger's sign, `statement_amount` in the file's, at the end of
    `as_of`, the day before `stated` (`DTASOF`'s civil date); `later_lines` and `later_sum` (ledger sign) are the
    statement's lines dated on or after `stated`."""

    amount: Decimal
    statement_amount: Decimal
    as_of: date
    stated: date
    later_lines: int
    later_sum: Decimal


@dataclass(frozen=True, slots=True)
class OfxStatement:
    account: OfxAccount
    currency: str | None
    start: date | Unreadable | None
    end: date | Unreadable | None
    outcomes: tuple[RowOutcome, ...]
    closing: ClosingBalance | Unreadable | None


@dataclass(frozen=True, slots=True)
class OfxFile:
    statements: tuple[OfxStatement, ...]


def read_ofx(file: BinaryIO, *, flip: bool = False) -> OfxFile:
    """Every statement of the OFX file `file` (read from its start); raises `UnreadableFile` (module docstring)."""
    file.seek(0)
    data = file.read()
    if data.startswith(_BOM):
        data = data[len(_BOM) :]
    try:
        _, message = parse_header(io.BytesIO(data))
    except UnicodeError:
        raise UnreadableFile(_CHARSET) from None
    except (SyntaxError, ValueError):  # ofxtools' OFXHeaderError (a SyntaxError) and its type checks (ValueError)
        raise UnreadableFile(NOT_OFX) from None
    root = _tree(message)
    statements = tuple(_statement(card, part, flip) for card, part in _statement_parts(root))
    if not statements:
        raise UnreadableFile(_NO_STATEMENT)
    if sum(len(s.outcomes) for s in statements) != sum(1 for _ in root.iter("STMTTRN")):
        raise UnreadableFile(_PARTS)  # a transaction outside a statement's transaction list
    return OfxFile(statements)


# --- the tree ------------------------------------------------------------------------------------------------------


def _tree(message: str) -> Element:
    """The body as a tree, by ofxtools' pattern with the four checks (module docstring)."""
    _check_cdata(message)
    builder = TreeBuilder()
    open_tags: list[str] = []
    roots = 0
    pos = len(message) - len(message.lstrip())
    end = len(message)
    while pos < end:
        token = _TOKEN.match(message, pos)
        if token is None or token["tail"].strip():
            raise UnreadableFile(NOT_OFX)
        tag: str = token["tag"]
        cdata: str | None = token["cdata"]
        text = cdata if cdata is not None else (token["text"] or "").strip()
        if tag.startswith("/"):
            if text or not open_tags or open_tags[-1] != tag[1:]:
                raise UnreadableFile(NOT_OFX)
            builder.end(open_tags.pop())
        else:
            if not open_tags:
                roots += 1
                if roots > 1:
                    raise UnreadableFile(NOT_OFX)
            builder.start(tag, {})
            if text or token["close"] is not None or cdata is not None or tag in _DATA:
                builder.data(text)
                builder.end(tag)
            else:
                open_tags.append(tag)
        pos = token.end()
    if open_tags or roots != 1:
        raise UnreadableFile(NOT_OFX)
    return builder.close()


def _check_cdata(message: str) -> None:
    """Every CDATA opener has its `]]>` before the next opener (module docstring); one linear scan."""
    pos = message.find(_CDATA_OPEN)
    while pos != -1:
        close = message.find(_CDATA_CLOSE, pos + len(_CDATA_OPEN))
        if close == -1:
            raise UnreadableFile(NOT_OFX)
        following = message.find(_CDATA_OPEN, pos + len(_CDATA_OPEN), close)
        if following != -1:
            raise UnreadableFile(NOT_OFX)
        pos = message.find(_CDATA_OPEN, close + len(_CDATA_CLOSE))


# --- the envelope --------------------------------------------------------------------------------------------------


def _statement_parts(root: Element) -> list[tuple[bool, Element]]:
    """Every statement's `STMTRS` or `CCSTMTRS`, in file order, with whether it is a card's."""
    if root.tag != "OFX" or _text(root):
        raise UnreadableFile(NOT_OFX)
    out: list[tuple[bool, Element]] = []
    for message_set in root:
        match message_set.tag:
            case "SIGNONMSGSRSV1":
                continue
            case "BANKMSGSRSV1":
                out.extend((False, part) for part in _responses(message_set, "STMTTRNRS", "STMTRS"))
            case "CREDITCARDMSGSRSV1":
                out.extend((True, part) for part in _responses(message_set, "CCSTMTTRNRS", "CCSTMTRS"))
            case "INVSTMTMSGSRSV1":
                raise UnreadableFile(INVESTMENT)
            case _:
                raise UnreadableFile(_PARTS)
    return out


def _responses(message_set: Element, wrapper: str, statement: str) -> list[Element]:
    out: list[Element] = []
    _aggregate(message_set)
    for response in message_set:
        if response.tag != wrapper:
            raise UnreadableFile(_PARTS)
        _aggregate(response)
        parts = [child for child in response if child.tag == statement]
        if any(child.tag not in _WRAPPER and child.tag != statement for child in response):
            raise UnreadableFile(_PARTS)
        if not parts:
            raise UnreadableFile(_FAILED)
        if len(parts) > 1:
            raise UnreadableFile(_PARTS)
        out.append(parts[0])
    return out


def _aggregate(element: Element) -> None:
    """An aggregate the reader walks holds elements, never a value."""
    if _text(element):
        raise UnreadableFile(NOT_OFX)


# --- a statement ---------------------------------------------------------------------------------------------------


def _statement(card: bool, part: Element, flip: bool) -> OfxStatement:
    _aggregate(part)
    allowed = _CARD_PARTS if card else _BANK_PARTS
    seen: dict[str, Element] = {}
    for child in part:
        if child.tag == "BANKTRANLISTP":
            raise UnreadableFile(_PENDING)
        if child.tag not in allowed or child.tag in seen:
            raise UnreadableFile(_PARTS)
        seen[child.tag] = child
    currency = _currency(seen.get("CURDEF"))
    account = _account(card, seen.get("CCACCTFROM" if card else "BANKACCTFROM"))
    start = end = None
    outcomes: list[RowOutcome] = []
    if (tranlist := seen.get("BANKTRANLIST")) is not None:
        start, end, outcomes = _transactions(tranlist, currency, flip)
    closing = _closing(seen.get("LEDGERBAL"), outcomes, flip)
    return OfxStatement(account, currency, start, end, tuple(outcomes), closing)


def _currency(curdef: Element | None) -> str | None:
    if curdef is None:
        return None
    code = _text(curdef)
    if len(curdef) or not _CODE.fullmatch(code):
        raise UnreadableFile(_CURDEF)
    return code


def _account(card: bool, part: Element | None) -> OfxAccount:
    if part is None:
        return OfxAccount(card, None, None, None)
    _aggregate(part)
    return OfxAccount(
        card, _untrusted(part.find("ACCTID")), _untrusted(part.find("BANKID")), _untrusted(part.find("ACCTTYPE"))
    )


def _transactions(
    tranlist: Element, currency: str | None, flip: bool
) -> tuple[date | Unreadable | None, date | Unreadable | None, list[RowOutcome]]:
    _aggregate(tranlist)
    dates: dict[str, date | Unreadable] = {}
    outcomes: list[RowOutcome] = []
    for child in tranlist:
        if child.tag == "STMTTRN":
            outcomes.append(_transaction(len(outcomes) + 1, child, currency, flip))
        elif child.tag in ("DTSTART", "DTEND") and child.tag not in dates and not len(child):
            dates[child.tag] = _date(_text(child))
        else:
            raise UnreadableFile(_PARTS)
    return dates.get("DTSTART"), dates.get("DTEND"), outcomes


def _transaction(row: int, trn: Element, currency: str | None, flip: bool) -> RowOutcome:
    fields: dict[str, tuple[int, Element]] = {}
    for column, child in enumerate(trn, 1):
        if child.tag not in _FIELDS:
            return _rejected(row, column, _UNKNOWN_FIELD, trn)
        if child.tag in fields:
            return _rejected(row, column, _REPEATED_FIELD, trn)
        if child.tag in _AGGREGATE_FIELDS and _text(child):  # an aggregate written as a value (`<CURRENCY>USD`)
            fault = _CURRENCY if child.tag in ("CURRENCY", "ORIGCURRENCY") else _FIELD
            return _rejected(row, column, fault, trn)
        fields[child.tag] = (column, child)
    for name in ("CORRECTACTION", "CORRECTFITID"):
        if name in fields:
            return _rejected(row, fields[name][0], _CORRECTION, trn)
    if (fault := _foreign(fields, currency)) is not None:
        return _rejected(row, fault[0], fault[1], trn)
    column, value = _field(fields, "TRNAMT")
    amount = _amount(value) if value is not None else AMOUNT_EMPTY
    if isinstance(amount, Unreadable):
        return _rejected(row, column, amount, trn)
    column, value = _field(fields, "DTPOSTED")
    day = _date(value) if value is not None else DATE_EMPTY
    if isinstance(day, Unreadable):
        return _rejected(row, column, day, trn)
    payee = _field(fields, "NAME")[1]
    if payee is None and "PAYEE" in fields:
        payee = _value(fields["PAYEE"][1].find("NAME"))
    memo = _field(fields, "MEMO")[1]
    if memo is None:
        memo = _field(fields, "CHECKNUM")[1]
    fitid = _field(fields, "FITID")[1]
    return Line(
        row=row,
        date=day,
        amount=_signed(amount, flip),
        statement_amount=amount,
        payee=UntrustedText(_unescape(payee or "")),
        narration=UntrustedText(""),
        memo=UntrustedText(_unescape(memo or "")),
        balance=None,
        reference=UntrustedText(_unescape(fitid)) if fitid else None,
    )


def _foreign(fields: dict[str, tuple[int, Element]], currency: str | None) -> tuple[int, Unreadable] | None:
    """D10: a transaction in another currency than the statement's (module docstring)."""
    if "CURRENCY" in fields and "ORIGCURRENCY" in fields:
        return fields["ORIGCURRENCY"][0], _CURRENCY
    for name in ("CURRENCY", "ORIGCURRENCY"):
        if name not in fields:
            continue
        column, aggregate = fields[name]
        symbols = aggregate.findall("CURSYM")
        code = _text(symbols[0]) if len(symbols) == 1 else ""
        if not _CODE.fullmatch(code):
            return column, _CURRENCY
        if name == "CURRENCY" and code != currency:
            stated = f"this account's {currency}" if currency else "a statement that states no currency"
            return column, Unreadable(
                "foreign_currency",
                f"In {code}, not in {stated}: foreign-currency lines come later (with email import). "
                "Add it by hand with ⌥N.",
            )
    return None


def _field(fields: dict[str, tuple[int, Element]], name: str) -> tuple[int, str | None]:
    if name not in fields:
        return 0, None
    column, element = fields[name]
    return column, _text(element)


def _closing(ledgerbal: Element | None, outcomes: list[RowOutcome], flip: bool) -> ClosingBalance | Unreadable | None:
    if ledgerbal is None:
        return None
    _aggregate(ledgerbal)
    text = _value(ledgerbal.find("BALAMT"))
    amount = _amount(text) if text else AMOUNT_EMPTY
    if isinstance(amount, Unreadable):
        return amount
    text = _value(ledgerbal.find("DTASOF"))
    stated = _date(text) if text else DATE_EMPTY
    if isinstance(stated, Unreadable):
        return stated
    if stated == date.min:
        return OFX_DATE
    later = [o.amount for o in outcomes if isinstance(o, Line) and o.date >= stated]
    return ClosingBalance(
        amount=_signed(amount, flip),
        statement_amount=amount,
        as_of=stated - timedelta(days=1),
        stated=stated,
        later_lines=len(later),
        later_sum=sum(later, Decimal(0)),
    )


# --- values --------------------------------------------------------------------------------------------------------


def _amount(text: str) -> Decimal | Unreadable:
    """An OFX amount, exact and with its written scale (module docstring)."""
    if not text:
        return AMOUNT_EMPTY
    if len(text) > _AMOUNT_LENGTH or not _AMOUNT.fullmatch(text):
        return OFX_AMOUNT
    # The kernel reads the number (`app.domain.parse`: exact, the written scale kept, a zero never negative); the shape
    # above has left one decimal mark at most and nothing to group.
    value = parse_amount(text, "," if "," in text else ".")
    return OFX_AMOUNT if isinstance(value, Unreadable) else value


def _signed(amount: Decimal, flip: bool) -> Decimal:
    """`amount` (never a negative zero, `_amount`) in the ledger's sign; Decimal's negation of a zero is a zero."""
    return -amount if flip else amount


def _date(text: str) -> date | Unreadable:
    """An OFX date's civil date as the file writes it (module docstring)."""
    if not text:
        return DATE_EMPTY
    match = DT_REGEX.match(text)
    if match is None or match.end() != len(text):
        return OFX_DATE
    try:
        return date(int(match["year"]), int(match["month"]), int(match["day"]))
    except ValueError:
        return DATE_NO_SUCH_DAY


def _text(element: Element) -> str:
    return element.text or ""


def _value(element: Element | None) -> str | None:
    return None if element is None else _text(element)


def _untrusted(element: Element | None) -> UntrustedText | None:
    return None if element is None else UntrustedText(_unescape(_text(element)))


def _unescape(text: str) -> str:
    # ofxtools' `Types.String`: saxutils' `&amp;`, `&lt;` and `&gt;`, and these three.
    return saxutils.unescape(text, {"&nbsp;": " ", "&apos;": "'", "&quot;": '"'})


def _rejected(row: int, column: int, why: Unreadable, trn: Element) -> Rejected:
    return Rejected(row, column, why.why, why.message, _raw_line(trn))


def _raw_line(trn: Element) -> UntrustedText:
    """The transaction's elements, for the window only, up to `_RAW_LIMIT` characters (module docstring)."""
    out = io.StringIO()
    for element in trn.iter():
        out.write(f"<{element.tag}>")
        out.write(_text(element)[: _RAW_LIMIT + 1])
        if out.tell() > _RAW_LIMIT:
            return UntrustedText(out.getvalue()[:_RAW_LIMIT] + _CUT_SHORT)
    return UntrustedText(out.getvalue())
