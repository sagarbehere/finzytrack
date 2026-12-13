"""Invented OFX and QFX files for the OFX reader's tests (S0304; INV-23: every name, amount, date and account id here
is made up, and account ids are shaped `CHK-0042`, never a long run of digits). They live in test code, not as `.ofx`
files, so the staged-file guard's export rule never sees them (scripts/check_staged.py leaves source code to the
privacy scan).

A file is built from parts: `trn(...)` one transaction, `bank(...)` or `card(...)` one statement, then `v1(...)`
(OFX 1.x SGML with its header lines) or `v2(...)` (OFX 2.x XML) around them. Parts are text; `v1` encodes with the
charset it states unless told otherwise, so a test can make a file that lies about its charset.
"""

from __future__ import annotations

SIGNON_V1 = (
    "<SIGNONMSGSRSV1><SONRS><STATUS><CODE>0<SEVERITY>INFO</STATUS><DTSERVER>20260316"
    "091200[-5:EST]"
    "<LANGUAGE>ENG<FI><ORG>INVENTED BANK<FID>1234</FI></SONRS></SIGNONMSGSRSV1>"
)


def trn(
    amount: str = "-12.50",
    name: str | None = "CORNER BAKERY",
    posted: str = "20260304",
    fitid: str | None = "F-0304-1",
    *,
    memo: str | None = None,
    kind: str = "DEBIT",
    extra: str = "",
    close: bool = True,
) -> str:
    """One `<STMTTRN>` in SGML style (data elements without end tags); `extra` goes before the end tag."""
    out = f"<STMTTRN><TRNTYPE>{kind}<DTPOSTED>{posted}<TRNAMT>{amount}"
    if fitid is not None:
        out += f"<FITID>{fitid}"
    if name is not None:
        out += f"<NAME>{name}"
    if memo is not None:
        out += f"<MEMO>{memo}"
    out += extra
    return out + ("</STMTTRN>\r\n" if close else "\r\n")


def ledgerbal(amount: str = "1234.50", as_of: str = "20260316" + "091200[-5:EST]") -> str:
    return f"<LEDGERBAL><BALAMT>{amount}<DTASOF>{as_of}</LEDGERBAL>"


def bank(
    *trns: str,
    curdef: str | None = "EUR",
    acct: str = "CHK-0042",
    balance: str | None = None,
    start: str = "20260301",
    end: str = "20260316",
    extra: str = "",
) -> str:
    """One bank statement response (`<STMTTRNRS>`); `balance` defaults to `ledgerbal()`, "" leaves it out."""
    cur = f"<CURDEF>{curdef}" if curdef is not None else ""
    bal = ledgerbal() if balance is None else balance
    return (
        "<STMTTRNRS><TRNUID>1001<STATUS><CODE>0<SEVERITY>INFO</STATUS><STMTRS>"
        f"{cur}<BANKACCTFROM><BANKID>BANK-01<ACCTID>{acct}<ACCTTYPE>CHECKING</BANKACCTFROM>"
        f"<BANKTRANLIST><DTSTART>{start}<DTEND>{end}\r\n{''.join(trns)}</BANKTRANLIST>"
        f"{bal}{extra}</STMTRS></STMTTRNRS>\r\n"
    )


def card(*trns: str, curdef: str = "EUR", acct: str = "CARD-0007", balance: str | None = None) -> str:
    """One credit-card statement response (`<CCSTMTTRNRS>`)."""
    bal = ledgerbal("-142.50", "20260316") if balance is None else balance
    return (
        "<CCSTMTTRNRS><TRNUID>2001<STATUS><CODE>0<SEVERITY>INFO</STATUS><CCSTMTRS>"
        f"<CURDEF>{curdef}<CCACCTFROM><ACCTID>{acct}</CCACCTFROM>"
        f"<BANKTRANLIST><DTSTART>20260301<DTEND>20260316\r\n{''.join(trns)}</BANKTRANLIST>"
        f"{bal}</CCSTMTRS></CCSTMTTRNRS>\r\n"
    )


def header_v1(charset: str = "1252", encoding: str = "USASCII") -> str:
    return (
        "OFXHEADER:100\r\nDATA:OFXSGML\r\nVERSION:102\r\nSECURITY:NONE\r\n"
        f"ENCODING:{encoding}\r\nCHARSET:{charset}\r\nCOMPRESSION:NONE\r\nOLDFILEUID:NONE\r\nNEWFILEUID:NONE\r\n\r\n"
    )


_CODECS = {"1252": "cp1252", "ISO-8859-1": "latin-1", "NONE": "utf-8"}


def body(banks: str = "", cards: str = "", signon: str = SIGNON_V1, more: str = "") -> str:
    out = "<OFX>\r\n" + signon + "\r\n"
    if banks:
        out += "<BANKMSGSRSV1>\r\n" + banks + "</BANKMSGSRSV1>\r\n"
    if cards:
        out += "<CREDITCARDMSGSRSV1>\r\n" + cards + "</CREDITCARDMSGSRSV1>\r\n"
    return out + more + "</OFX>\r\n"


def v1(
    banks: str = "",
    cards: str = "",
    *,
    charset: str = "1252",
    codec: str | None = None,
    more: str = "",
) -> bytes:
    """An OFX 1.x file; its text encoded in `codec`, else in the codec its CHARSET names."""
    text = header_v1(charset) + body(banks, cards, more=more)
    return text.encode(codec or _CODECS.get(charset, "ascii"))


def to_xml(sgml: str) -> str:
    """SGML-style parts written as XML: every data element given its end tag."""
    import re

    return re.sub(r"<([A-Z0-9.]+)>([^<\s][^<]*?)(\r\n)?(?=<)", r"<\1>\2</\1>\3", sgml)


def v2(banks: str = "", cards: str = "", *, more: str = "") -> bytes:
    """An OFX 2.x file (XML, UTF-8), its parts' data elements closed."""
    head = (
        '<?xml version="1.0" encoding="UTF-8" standalone="no"?>\r\n'
        '<?OFX OFXHEADER="200" VERSION="220" SECURITY="NONE" OLDFILEUID="NONE" NEWFILEUID="NONE"?>\r\n'
    )
    return (head + to_xml(body(banks, cards, more=more))).encode("utf-8")
