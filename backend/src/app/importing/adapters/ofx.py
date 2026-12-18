"""The OFX/QFX reader: a bank's or card's statement file into the import's buckets (A-import slice I3, S0304;
ADR-0027 "each adapter is pure bytes → statement"; INV-14, INV-06; CAP-IMP-OFX; F7, D10, D16; IR7).

**What ofxtools does here** (owner, IR7: "Use ofxtools (Recommended)"): its header classes (`OFXHeaderV1`,
`OFXHeaderV2`) check each header field's value and name the codec of the CHARSET the file states (`ISO-8859-1`,
`1252`, `NONE` as UTF-8; 2.x always UTF-8); `ofxtools.Types.DT_REGEX` says what an OFX date is. **The header** is
found by the reader's own patterns, not by `parse_header`, whose patterns backtrack (cubic on `<?xml` and a run of
spaces: 800 bytes took 20 s; quadratic on a long first line; S0304 verifier F1, red team F1 and F2): after white
space only, either the nine 1.x lines `OFXHEADER:` to `NEWFILEUID:` in their order (`COMPRESSION` optional, each
value bounded as OFX bounds it) or the 2.x `<?xml ...?>` declaration, white space and the `<?OFX ...?>` declaration
(its five fields, each once; `VERSION` required; white space, line breaks included, between attributes and around
`=`, values in double or single quotes; red team N3), each matched once at one place in linear time. A 1.x value
stands on its name's line (`NAME:value`, OFX 1.x's header; a value on the next line is refused). Anything else
before or between them refuses the file (ofxtools' `search` skipped it, a whole statement among it; verifier F3, red
team F9). A UTF-8 byte-order mark before the header is skipped. The body is tokenized with ofxtools' own pattern
(one regex for SGML and XML alike; no XML parser, so no entity is ever expanded and nothing is fetched: T9's
defusedxml has nothing to guard), with four checks its tokenizer lacks, each a refusal (journal S0304,
Characterisation):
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
(`CURDEF`: three capital letters, else the file is refused; absent, the file is refused too, since OFX requires it
and no amount could be checked without it: no default, F7; verifier R3-1), the period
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
  does not allow (`ofx_amount`, `ofx_date`), a day that does not exist (`date_no_such_day`), a payee, memo or
  reference over `TEXT_LIMIT` (`ofx_field_long`; "Bounds"). `raw_line` is the
  transaction's elements for the window only, bounded as every reader's (`buckets.raw_text`, A-import T15). A
  `PAYEE` holding two `NAME`s is listed as a field stated twice.

**The closing balance** (`ClosingBalance`, D16, ADR-0028): `BALAMT` in the file's sign and in the ledger's (the same
flip), as of the end of the day before `DTASOF`'s civil date (the last fully closed day: `DTASOF` is often the moment
of the download). Apart, the count and sum of the statement's lines dated on `DTASOF`'s day (which a ledger balance
taken that day holds so far) and of those dated after it (which it cannot hold; red team F3); what the screen says
about them is the owner's (inbox `20261212-ofx-closing-balance-meaning`). None when the statement has no
`LEDGERBAL`; an `Unreadable` when its amount or date cannot be read (or `DTASOF` is 0001-01-01, which has no day
before it). `stated_time` is DTASOF's time of day as the file writes it, None for a date-only DTASOF (verifier
R2-1: OFX reads that as 00:00, some banks mean the day's end, and the page must say it cannot tell). The statement's
`zones` are the offsets from UTC that DTASOF, DTEND and the read lines' DTPOSTED state (`[-5:EST]` is `-05:00`; a date
that states none adds nothing), and `zones_differ` says they do not prove one zone: the dates agree only when every
one of them states the same zone, or none states one (owner, 2026-12-16: "Only when they agree (Recommended)"; S1500
finance red team RF-2, verifier V3-3 and V4-1: OFX reads no zone as GMT, a bank may mean its local time), so the
closed day is otherwise not claimed; no date is moved through UTC. `BALAMT` and
`DTASOF` stated twice refuse the file.

**Amounts against their currency, one decimal mark per file** (red team F4, N1, N2; verifier R2-3): OFX allows `.` or
`,` as the decimal mark, so a thousands separator read as one writes three decimals (`1,500`). Every amount is read
against its statement's currency's ISO 4217 minor unit (`app.domain.minor_units`): one with more decimals than the
unit, or than two when the unit is smaller (a 0-decimal currency written `1500.00` reads), or with a non-zero digit
past the unit (`12.5` JPY), is not read: a line is listed (`ofx_minor_unit`), a BALAMT refuses the file. A currency
the table does not list (`app.domain.minor_units`: one with no minor unit, or not ISO 4217) is not checked; CLF and UYW
have four decimals. The marks of the amounts that fit (TRNAMT and BALAMT of every statement) must
then agree: a file that writes both refuses. An amount with no mark (`7`) says nothing about the mark.

**Refused** (`UnreadableFile`, each reason quoting nothing of the file), before any line is read: a file that is not
OFX or breaks the checks above; text not in the CHARSET it states, or a CHARSET ofxtools does not know; an
investment statement; a pending-transaction list (`BANKTRANLISTP`); a statement response with no statement (the bank
says it failed), or a sign-on or statement response whose STATUS says ERROR (red team F5); any other message set or
statement part; a part stated twice, and an account's `ACCTID`, `BANKID` or `ACCTTYPE` stated twice (verifier F4); a
`STMTTRN` anywhere but in a statement's transaction list; no statement at all; a `CURDEF` that is no currency code;
a file that writes both decimal marks; a BALAMT with more decimals than its currency has. A field stated twice is
refused with its own reason (verifier R2-6).

**Bounds** (the owner's rule: by ratio or format, never by file size): **the file is read whole**, not streamed: the
reader holds the file, its decoded text and its tree, about 12 to 25 times the file's size on statements, up to about
50 times on pathological markup (300,000 unclosed aggregates, refused after the build; measured by tracemalloc's peak,
S0304 and its red team F7); with the source's facts and drafts that `import.parse_file` builds from it, **about 30 to
40 times the file's size end to end** (S1500 fix round 2, security red team RS-1, verifier V3-6; measured as the
sidecar's peak resident memory: 22 times on a statement of about 160 bytes a transaction, about 30 times at 90 bytes,
about 38 times on lean SGML lines of about 58 bytes; 2 to 3.4 KB a transaction; streaming it is BL-1505, after v0.4;
owner, 2026-12-16: "Sniff + state the cost (Recommended)"). **The header lies within the file's first 64 KiB**
(`HEAD`, a format bound: a real header is a few hundred bytes): `check_head` reads only those bytes, so a file that is
not OFX is refused before the read-by-path port hashes it or the reader reads it whole, and the reader refuses a
header past them too, so the two never disagree. **A payee, memo or reference longer than `TEXT_LIMIT`** (1,024
characters as written, four times OFX's longest text field) lists its line (`ofx_field_long`, the field's position),
never cut, so no answer carries a megabyte payee (RS-3). Every pass is linear in the file, the header's included (a
test per pass: four times the input costs under eight times the time, each read repeated until it is measured, at a
size ofxtools' patterns fail in seconds and at a size where the work, not the call, is timed). No recursion: the walk
goes only through the parts it knows, a fixed depth.

Silent: nothing is logged (the reader calls none of ofxtools' logging code) and no warning is raised. Importing this
module loads nothing of ofxtools; the first read loads only its `header` and `Types` (`ofxtools_parts`, S1501), never
its package `__init__`, so neither its network client (`ofxtools.Client`: `urllib.request`, `http.client`, `ssl`) nor
`ofxtools.config` (which asks for the home folder) is loaded, and nothing opens a connection (tests).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, time, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, BinaryIO, Final
from xml.etree.ElementTree import Element, TreeBuilder
from xml.sax import saxutils

from app.domain.minor_units import fits_minor_unit, minor_unit
from app.domain.money import exact_sum, negated
from app.domain.parse import AMOUNT_EMPTY, DATE_EMPTY, DATE_NO_SUCH_DAY, DecimalMark, Unreadable, parse_amount
from app.domain.text import UntrustedText
from app.importing.adapters.ofxtools_parts import date_pattern, header_classes
from app.importing.core.buckets import Line, Rejected, RowOutcome, UnreadableFile, raw_text

if TYPE_CHECKING:
    from ofxtools.header import OFXHeaderV1, OFXHeaderV2

__all__ = [
    "HEAD",
    "INVESTMENT",
    "NOT_OFX",
    "OFX_AMOUNT",
    "OFX_DATE",
    "TEXT_LIMIT",
    "ClosingBalance",
    "OfxAccount",
    "OfxFile",
    "OfxStatement",
    "check_head",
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
_MINOR_UNIT: Final = Unreadable(
    "ofx_minor_unit",
    "The amount has more decimals than its currency has. The file may write a thousands separator as a decimal mark.",
)
_MARKS: Final = "The file writes its amounts with both a point and a comma as the decimal mark."
_BALANCE_UNIT: Final = (
    "A statement's balance has more decimals than its currency has. The file may write a thousands separator as a "
    "decimal mark."
)
_TWICE: Final = "The file states a field of one of its statements twice."
_SIGNON_TWICE: Final = "The file holds two sign-on responses where OFX has one."
_NO_CURDEF: Final = "A statement in the file states no currency (OFX's CURDEF), so its amounts cannot be checked."
_FIELD: Final = Unreadable("ofx_field", "A field of the transaction is not written as OFX writes it.")
_FIELD_LONG: Final = Unreadable("ofx_field_long", "A field of the transaction is longer than OFX allows.")

HEAD: Final = 1 << 16
"""The header lies within the file's first 64 KiB (a format bound: a real header is a few hundred bytes; byte-order
marks and white space before it count): what `check_head` reads, and where the reader looks for it too."""
TEXT_LIMIT: Final = 1024
"""The most characters a payee, memo or reference field may have as the file writes it: four times OFX's own longest
text field (`MEMO`, `FITID`: 255; `NAME` 32), so a bank that writes past the standard still reads."""

_BOM: Final = b"\xef\xbb\xbf"
_V2_FIELDS: Final = frozenset({"OFXHEADER", "VERSION", "SECURITY", "OLDFILEUID", "NEWFILEUID"})
# The header, each pattern matched once at one place, with every repeat bounded or followed by a character it cannot
# take, so each runs in time linear in the file (ofxtools' own header patterns backtrack: cubic on `<?xml` and spaces,
# quadratic on a long first line; S0304 verifier F1, red team F1, F2). The field names and value shapes are
# ofxtools' (`OFXHeaderV1.regex`, `OFXHeaderV2.regex`, `XML_REGEX`), the values bounded by OFX's header (2.2 §2.2).
_V1_HEADER: Final = re.compile(
    rb"OFXHEADER:[ \t]*(?P<ofxheader>[0-9]{1,3})\s*"
    rb"DATA:[ \t]*(?P<data>[A-Z]{1,16})\s*"
    rb"VERSION:[ \t]*(?P<version>[0-9]{1,3})\s*"
    rb"SECURITY:[ \t]*(?P<security>[A-Z0-9_]{1,16})\s*"
    rb"ENCODING:[ \t]*(?P<encoding>[A-Z0-9-]{1,16})\s*"
    rb"CHARSET:[ \t]*(?P<charset>[A-Za-z0-9_-]{1,16})\s*"
    rb"(?:COMPRESSION:[ \t]*(?P<compression>[A-Z]{1,16})\s*)?"
    rb"OLDFILEUID:[ \t]*(?P<oldfileuid>[A-Za-z0-9_-]{1,36})\s*"
    rb"NEWFILEUID:[ \t]*(?P<newfileuid>[A-Za-z0-9_-]{1,36})"
)
# A declaration's attributes as XML writes them (red team N3): white space of any kind between them and around `=`, the
# value in double or single quotes.
_XML_DECLARATION: Final = re.compile(
    rb"<\?xml(?:\s+[a-z]{1,16}\s*=\s*(?:\"[^\"<>?]{0,64}\"|'[^'<>?]{0,64}')){0,3}\s*\?>"
)
_OFX_DECLARATION: Final = re.compile(
    rb"<\?OFX(?P<attributes>(?:\s+[A-Z]{1,16}\s*=\s*(?:\"[^\"<>?]{0,64}\"|'[^'<>?]{0,64}')){0,8})\s*\?>"
)
_ATTRIBUTE: Final = re.compile(rb"([A-Z]{1,16})\s*=\s*(?:\"([^\"<>?]{0,64})\"|'([^'<>?]{0,64})')")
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
    `as_of`, the day before `stated` (`DTASOF`'s civil date). `day_lines` and `day_sum` (ledger sign) are the
    statement's lines dated on `stated`, which a ledger balance taken that day holds so far; `after_lines` and
    `after_sum` those dated after it, which it cannot hold (red team F3). Listed lines are not counted."""

    amount: Decimal
    statement_amount: Decimal
    as_of: date
    stated: date
    stated_time: time | None
    day_lines: int
    day_sum: Decimal
    after_lines: int
    after_sum: Decimal


@dataclass(frozen=True, slots=True)
class OfxStatement:
    """One statement (module docstring); `zones` the offsets from UTC (`±HH:MM`) that DTASOF, DTEND and the lines'
    DTPOSTED state, and `zones_differ` whether they fail to prove one zone, for the closed day's proof (S1500 finance
    red team RF-2, verifier V3-3); a date that states none adds no offset."""

    account: OfxAccount
    currency: str
    start: date | Unreadable | None
    end: date | Unreadable | None
    outcomes: tuple[RowOutcome, ...]
    closing: ClosingBalance | Unreadable | None
    zones: frozenset[str] = frozenset()
    zones_differ: bool = False


@dataclass(frozen=True, slots=True)
class OfxFile:
    statements: tuple[OfxStatement, ...]


def read_ofx(file: BinaryIO, *, flip: bool = False) -> OfxFile:
    """Every statement of the OFX file `file` (read from its start); raises `UnreadableFile` (module docstring)."""
    file.seek(0)
    data = file.read()
    root = _tree(_body(data))
    parts = _statement_parts(root)
    _check_marks(parts)
    statements = tuple(_statement(card, part, flip) for card, part in parts)
    if not statements:
        raise UnreadableFile(_NO_STATEMENT)
    if sum(len(s.outcomes) for s in statements) != sum(1 for _ in root.iter("STMTTRN")):
        raise UnreadableFile(_PARTS)  # a transaction outside a statement's transaction list
    return OfxFile(statements)


# --- the header ----------------------------------------------------------------------------------------------------


def check_head(file: BinaryIO) -> None:
    """Refuses (`UnreadableFile`, `NOT_OFX`) a file whose first `HEAD` bytes hold no OFX header, reading no more of
    it (S1500 security red team RS-1): the read-by-path port runs it before it hashes the file."""
    file.seek(0)
    _head(file.read(HEAD))


def _body(data: bytes) -> str:
    """The body after the header, decoded (module docstring, "The header")."""
    codec, end = _head(data)
    try:
        return data[end:].decode(codec)
    except UnicodeError:
        raise UnreadableFile(_CHARSET) from None


def _head(data: bytes) -> tuple[str, int]:
    """The header's codec and where it ends, the header found within the first `HEAD` bytes (module docstring, "The
    header")."""
    data = data[:HEAD]
    pos = 0
    while data.startswith(_BOM, pos):  # one or more (red team N3): each says only "UTF-8"
        pos += len(_BOM)
    pos = _spaces(data, pos)
    header_v1, header_v2 = header_classes()
    if (v1 := _V1_HEADER.match(data, pos)) is not None:
        f = {k: v.decode("ascii") for k, v in v1.groupdict().items() if v is not None}
        if f["charset"] not in header_v1.codecs:
            raise UnreadableFile(_CHARSET)
        header: OFXHeaderV1 | OFXHeaderV2 = _header(
            lambda: header_v1(
                f["version"],
                int(f["ofxheader"]),
                f["data"],
                f["security"],
                f["encoding"],
                f["charset"],
                f.get("compression"),
                f["oldfileuid"],
                f["newfileuid"],
            )
        )
        end = v1.end()
    elif (xml := _XML_DECLARATION.match(data, pos)) is not None:
        declaration = _OFX_DECLARATION.match(data, _spaces(data, xml.end()))
        if declaration is None:
            raise UnreadableFile(NOT_OFX)
        if not data[xml.start() : declaration.end()].isascii():  # a value OFX's header does not allow (V3-1)
            raise UnreadableFile(NOT_OFX)
        attributes = _ATTRIBUTE.findall(declaration["attributes"])
        f = {k.decode("ascii"): (double or single).decode("ascii") for k, double, single in attributes}
        if len(f) != len(attributes) or not f.keys() <= _V2_FIELDS or "VERSION" not in f:
            raise UnreadableFile(NOT_OFX)
        header = _header(
            lambda: header_v2(
                f["VERSION"],
                int(f.get("OFXHEADER", "200")),
                f.get("SECURITY"),
                f.get("OLDFILEUID"),
                f.get("NEWFILEUID"),
            )
        )
        end = declaration.end()
    else:
        raise UnreadableFile(NOT_OFX)
    if end >= HEAD:  # its last value may go on past the head
        raise UnreadableFile(NOT_OFX)
    return header.codec, end


def _spaces(data: bytes, pos: int) -> int:
    """Where the white space from `pos` ends."""
    while pos < len(data) and data[pos] in b" \t\r\n\f\v":
        pos += 1
    return pos


def _header[T](make: Callable[[], T]) -> T:
    """ofxtools' header classes check each field's value (`OFXHeaderError`, a `SyntaxError`, or a `TypeError` for a
    field they do not take)."""
    try:
        return make()
    except (SyntaxError, ValueError, TypeError):
        raise UnreadableFile(NOT_OFX) from None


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
    if root.tag != "OFX":  # a root holding a value has no statement: refused below
        raise UnreadableFile(NOT_OFX)
    out: list[tuple[bool, Element]] = []
    for message_set in root:
        match message_set.tag:
            case "SIGNONMSGSRSV1":
                _status(_only(message_set, "SONRS", _SIGNON_TWICE))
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
        _status(response)  # a response holding a value has no statement: refused below
        parts = [child for child in response if child.tag == statement]
        if any(child.tag not in _WRAPPER and child.tag != statement for child in response):
            raise UnreadableFile(_PARTS)
        if not parts:
            raise UnreadableFile(_FAILED)
        if len(parts) > 1:
            raise UnreadableFile(_PARTS)
        out.append(parts[0])
    return out


def _status(response: Element | None) -> None:
    """A response whose STATUS says ERROR is refused, statement or not (red team F5)."""
    if response is not None and any(_text(e).upper() == "ERROR" for e in response.findall("STATUS/SEVERITY")):
        raise UnreadableFile(_FAILED)


def _only(parent: Element, name: str, twice: str = "") -> Element | None:
    """The one `name` in `parent`; a second refuses the file, with `twice` or the field reason (verifier F4: never
    first-wins)."""
    found = parent.findall(name)
    if len(found) > 1:
        raise UnreadableFile(twice or _TWICE)
    return found[0] if found else None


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
        if child.tag not in allowed:
            raise UnreadableFile(_PARTS)
        if child.tag in seen:
            raise UnreadableFile(_TWICE)
        seen[child.tag] = child
    currency = _currency(seen.get("CURDEF"))
    account = _account(card, seen.get("CCACCTFROM" if card else "BANKACCTFROM"))
    ledgerbal = seen.get("LEDGERBAL")
    if ledgerbal is not None:
        _aggregate(ledgerbal)
    tranlist = seen.get("BANKTRANLIST")
    unit = minor_unit(currency)
    start = end = None
    outcomes: list[RowOutcome] = []
    if tranlist is not None:
        start, end, outcomes = _transactions(tranlist, currency, unit, flip)
    closing = _closing(ledgerbal, unit, outcomes, flip)
    zones, differ = _zones(ledgerbal, tranlist, outcomes)
    return OfxStatement(account, currency, start, end, tuple(outcomes), closing, zones, differ)


def _zones(
    ledgerbal: Element | None, tranlist: Element | None, outcomes: list[RowOutcome]
) -> tuple[frozenset[str], bool]:
    """The offsets DTASOF, DTEND and the read lines' DTPOSTED state, and whether they fail to prove one zone
    (`OfxStatement.zones`, `zones_differ`)."""
    stated = _offset(_value(ledgerbal.find("DTASOF")) if ledgerbal is not None else None)
    end: str | None = None
    lines: list[str | None] = []
    if tranlist is not None:
        end = _offset(_value(tranlist.find("DTEND")))
        trns = [child for child in tranlist if child.tag == "STMTTRN"]
        lines = [
            _offset(_value(t.find("DTPOSTED"))) for t, o in zip(trns, outcomes, strict=True) if isinstance(o, Line)
        ]
    dates = [stated, *lines] if tranlist is None or tranlist.find("DTEND") is None else [stated, end, *lines]
    zones = frozenset(z for z in dates if z is not None)
    # proven only when every date states the same zone, or none states one (owner, 2026-12-16: "Only when they agree
    # (Recommended)"; verifier V3-3, V4-1)
    return zones, bool(zones) and (len(zones) > 1 or None in dates)


def _offset(text: str | None) -> str | None:
    """The offset from UTC an OFX date states (`[-5:EST]`, `[5.45]`) as `±HH:MM`, its name aside; None when it states
    none. An offset that is no number is kept as written after a `?`, told apart from every other."""
    match = date_pattern().match(text) if text else None
    if match is None or match["gmt_offset_hours"] is None:
        return None
    hours = match["gmt_offset_hours"]
    try:
        size = abs(int(hours)) * 60 + int(match["gmt_offset_minutes"] or 0)
    except ValueError:
        return "?" + hours
    sign = "-" if hours.startswith("-") and size else "+"
    return f"{sign}{size // 60:02d}:{size % 60:02d}"


def _check_marks(parts: list[tuple[bool, Element]]) -> None:
    """One decimal mark per file (red team F4, verifier R2-3): the marks of every TRNAMT and BALAMT that OFX allows and
    that fits its statement's minor unit (an amount that does not fit is not read, `_amount`, so it says nothing about
    the mark); a file that writes both is refused."""
    marks: set[DecimalMark] = set()
    for _, part in parts:
        curdef = part.find("CURDEF")
        code = _text(curdef) if curdef is not None else ""
        unit = minor_unit(code) if _CODE.fullmatch(code) else None
        for element in (*part.iter("TRNAMT"), *part.findall("LEDGERBAL/BALAMT")):
            text = _text(element)
            if (mark := _mark(text)) is not None and _fits(text, unit):
                marks.add(mark)
    if len(marks) > 1:
        raise UnreadableFile(_MARKS)


def _fits(text: str, unit: int | None) -> bool:
    """Whether an amount OFX allows (`_AMOUNT`) fits its currency's minor unit (`app.domain.minor_units`, the one rule
    every reader applies), read by the kernel's parser; one it cannot read is `_amount`'s to refuse."""
    value = parse_amount(text, _mark(text) or ".")
    return isinstance(value, Unreadable) or fits_minor_unit(value, unit)


def _mark(text: str) -> DecimalMark | None:
    """The decimal mark of an amount OFX allows (`_AMOUNT`), else None."""
    if len(text) > _AMOUNT_LENGTH or not _AMOUNT.fullmatch(text):
        return None
    return "," if "," in text else "." if "." in text else None


def _currency(curdef: Element | None) -> str:
    """CURDEF, which OFX requires: without it no amount can be checked against its currency (verifier R3-1)."""
    if curdef is None:
        raise UnreadableFile(_NO_CURDEF)
    code = _text(curdef)
    if len(curdef) or not _CODE.fullmatch(code):
        raise UnreadableFile(_CURDEF)
    return code


def _account(card: bool, part: Element | None) -> OfxAccount:
    if part is None:
        return OfxAccount(card, None, None, None)
    _aggregate(part)
    return OfxAccount(
        card, _untrusted(_only(part, "ACCTID")), _untrusted(_only(part, "BANKID")), _untrusted(_only(part, "ACCTTYPE"))
    )


def _transactions(
    tranlist: Element, currency: str, unit: int | None, flip: bool
) -> tuple[date | Unreadable | None, date | Unreadable | None, list[RowOutcome]]:
    _aggregate(tranlist)
    dates: dict[str, date | Unreadable] = {}
    outcomes: list[RowOutcome] = []
    for child in tranlist:
        if child.tag == "STMTTRN":
            outcomes.append(_transaction(len(outcomes) + 1, child, currency, unit, flip))
        elif child.tag in ("DTSTART", "DTEND") and child.tag not in dates and not len(child):
            dates[child.tag] = _day(_text(child))
        else:
            raise UnreadableFile(_PARTS)
    return dates.get("DTSTART"), dates.get("DTEND"), outcomes


def _transaction(row: int, trn: Element, currency: str, unit: int | None, flip: bool) -> RowOutcome:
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
    amount = _amount(value, unit) if value is not None else AMOUNT_EMPTY
    if isinstance(amount, Unreadable):
        return _rejected(row, column, amount, trn)
    column, value = _field(fields, "DTPOSTED")
    day = _day(value) if value is not None else DATE_EMPTY
    if isinstance(day, Unreadable):
        return _rejected(row, column, day, trn)
    payee_at, payee = _field(fields, "NAME")
    if payee is None and "PAYEE" in fields:
        names = fields["PAYEE"][1].findall("NAME")
        if len(names) > 1:
            return _rejected(row, fields["PAYEE"][0], _REPEATED_FIELD, trn)
        payee_at, payee = fields["PAYEE"][0], _text(names[0]) if names else None
    memo_at, memo = _field(fields, "MEMO")
    if memo is None:
        memo_at, memo = _field(fields, "CHECKNUM")
    fitid_at, fitid = _field(fields, "FITID")
    for column, text in sorted(((payee_at, payee), (memo_at, memo), (fitid_at, fitid)), key=lambda f: f[0]):
        if text is not None and len(text) > TEXT_LIMIT:  # listed whole, never cut (S1500 red team RS-3)
            return _rejected(row, column, _FIELD_LONG, trn)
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


def _foreign(fields: dict[str, tuple[int, Element]], currency: str) -> tuple[int, Unreadable] | None:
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
            return column, Unreadable(
                "foreign_currency",
                f"In {code}, not in this account's {currency}: foreign-currency lines come later (with email import). "
                "Add it by hand with ⌥N.",
            )
    return None


def _field(fields: dict[str, tuple[int, Element]], name: str) -> tuple[int, str | None]:
    if name not in fields:
        return 0, None
    column, element = fields[name]
    return column, _text(element)


def _closing(
    ledgerbal: Element | None, unit: int | None, outcomes: list[RowOutcome], flip: bool
) -> ClosingBalance | Unreadable | None:
    if ledgerbal is None:
        return None
    text = _value(_only(ledgerbal, "BALAMT"))
    amount = _amount(text, unit) if text else AMOUNT_EMPTY
    if amount is _MINOR_UNIT:  # a balance the statement's currency does not post: its amounts may be grouped (N1, N2)
        raise UnreadableFile(_BALANCE_UNIT)
    if isinstance(amount, Unreadable):
        return amount
    text = _value(_only(ledgerbal, "DTASOF"))
    moment = _moment(text) if text else DATE_EMPTY
    if isinstance(moment, Unreadable):
        return moment
    stated, clock = moment
    if stated == date.min:  # no day before it
        return OFX_DATE
    day = [o.amount for o in outcomes if isinstance(o, Line) and o.date == stated]
    after = [o.amount for o in outcomes if isinstance(o, Line) and o.date > stated]
    return ClosingBalance(
        amount=_signed(amount, flip),
        statement_amount=amount,
        as_of=stated - timedelta(days=1),
        stated=stated,
        stated_time=clock,
        day_lines=len(day),
        day_sum=exact_sum(day),
        after_lines=len(after),
        after_sum=exact_sum(after),
    )


# --- values --------------------------------------------------------------------------------------------------------


def _amount(text: str, unit: int | None) -> Decimal | Unreadable:
    """An OFX amount, exact and with its written scale, within its currency's minor unit (module docstring)."""
    if not text:
        return AMOUNT_EMPTY
    if len(text) > _AMOUNT_LENGTH or not _AMOUNT.fullmatch(text):
        return OFX_AMOUNT
    if not _fits(text, unit):
        return _MINOR_UNIT
    # The kernel reads the number (`app.domain.parse`: exact, the written scale kept, a zero never negative); the shape
    # above has left one decimal mark at most and nothing to group.
    value = parse_amount(text, _mark(text) or ".")
    return OFX_AMOUNT if isinstance(value, Unreadable) else value


def _signed(amount: Decimal, flip: bool) -> Decimal:
    """`amount` in the ledger's sign, turned exactly (`negated`: unary minus rounds to 28 digits, and OFX allows 31; the
    broad review's E-6), a zero never negative."""
    return negated(amount) if flip else amount


def _day(text: str) -> date | Unreadable:
    """An OFX date's civil date as the file writes it (module docstring)."""
    moment = _moment(text)
    return moment if isinstance(moment, Unreadable) else moment[0]


def _moment(text: str) -> tuple[date, time | None] | Unreadable:
    """An OFX date as the file writes it: its civil date, and its time of day when it states one (its own zone; never
    moved through UTC)."""
    if not text:
        return DATE_EMPTY
    match = date_pattern().match(text)
    if match is None or match.end() != len(text):
        return OFX_DATE
    try:
        day = date(int(match["year"]), int(match["month"]), int(match["day"]))
    except ValueError:
        return DATE_NO_SUCH_DAY
    if match["hour"] is None:
        return day, None
    second = min(int(match["second"] or 0), 59)  # OFX allows a leap second, 60
    return day, time(int(match["hour"]), int(match["minute"]), second)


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
    """The transaction's elements, for the window only, bounded by `raw_text` (module docstring)."""
    return raw_text(piece for element in trn.iter() for piece in (f"<{element.tag}>", _text(element)))
