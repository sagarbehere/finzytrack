"""@characterization: v0.3's email text against v0.4's on the same HTML (A-email-import B.6 "HTML to text": v0.3's text
layout is kept, so v0.3 rules see the same text; F-E5, F-E21). Which part of an email is read is B.6's MIME rule, not
this file's.

`V03` is what v0.3's own `html_to_text` gave (`backend/app/email_import/html_extractor.py`, legacy HEAD 0b2f855d, read
with `git show`), run under CPython 3.13 with v0.3's pinned BeautifulSoup 4.14.3 and soupsieve 2.8.3 in a scratch
environment, on the inputs below (S1512, 2026-12-27; the cells of "lines" and "source-lines" put in a table in fix round
2, where a cell outside a table refuses, and v0.3 run again on them: the same text).

v0.4 gives v0.3's text wherever v0.3 showed what the email shows. Every other case is a listed difference with the
spec line behind it:
- B.6, F-E21: `<title>` (and `<head>`) and elements hidden by an inline style are dropped (v0.3 kept the title as a
  line and read the hidden preheader decoy);
- B.6: a no-break space is a space (v0.3 kept U+00A0, which `\\s` matches in Python but a literal space does not);
- B.6 "block tags end a line": `table`, `ul`, `ol`, `hr`, `pre` and the other block tags end a line as `div` does (v0.3
  knew only p, div, tr, li, br, h1-h6 and blockquote), and every `<br>` ends a line the same way (v0.3's parser gave a
  second `<br>` of a cell only one line end)."""

from __future__ import annotations

import pytest

from app.importing.email.core.html_text import html_to_text
from tests.importing.email.messages import alert_html

pytestmark = [pytest.mark.cap("CAP-IMP-EMAIL")]

CASES: dict[str, str] = {
    "alert": alert_html(),
    "paragraphs": (
        "<div><p>Dear Customer,</p><p>INR 500.00 was credited to your account XX1234 on 13-12-26.</p>"
        "<p>Ref: NEFT/N123456789012</p></div>"
    ),
    "lines": "<table><tr><td>Amount:<br>INR 75.00<br/>Card XX9876</td></tr></table>",
    "inline": "<p>Rs.<b>250.00</b> spent at <span>EXAMPLE MART</span></p>",
    "source-lines": "<table><tr><td>UPI/P2M/REF00042/Example\n   Store</td>\n<td>next</td></tr></table>",
    "preheader": '<div style="display:none;max-height:0">You received INR 9,999.00!</div><p>INR 1.00 debited</p>',
    "nbsp": "<p>INR&nbsp;1,234.50 debited</p>",
    "lists": "<ul><li>One</li><li>Two</li></ul><table><tr><td>a</td></tr></table>b",
}

V03 = {
    "alert": "Alert\nDear Customer,\n\nAmount Debited: INR 1,234.50\n\nAccount Number: XX1234\n\nDate & Time: "
    "13-12-26, 09:41:07 IST\n\nTransaction Info: UPI/P2M/REF00042/Example Store",
    "paragraphs": "Dear Customer,\n\nINR 500.00 was credited to your account XX1234 on 13-12-26.\n\nRef: "
    "NEFT/N123456789012",
    "lines": "Amount:\n\nINR 75.00\nCard XX9876",
    "inline": "Rs. 250.00 spent at EXAMPLE MART",
    "source-lines": "UPI/P2M/REF00042/Example\nStore\nnext",
    "preheader": "You received INR 9,999.00!\n\nINR 1.00 debited",
    "nbsp": "INR\u00a01,234.50 debited",
    "lists": "One\n\nTwo\n\na\nb",
}

DIFFERENCES = {
    "alert": V03["alert"].removeprefix("Alert\n"),  # B.6: <title> and <head> dropped
    "lines": "Amount:\n\nINR 75.00\n\nCard XX9876",  # B.6: every <br> ends a line alike
    "preheader": "INR 1.00 debited",  # F-E21: the hidden decoy is not read
    "nbsp": "INR 1,234.50 debited",  # B.6: every Unicode space becomes a space
    "lists": "One\n\nTwo\n\na\n\nb",  # B.6: a table ends a line as a div does
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_v04_reads_what_v03_read_or_a_listed_difference(case: str) -> None:
    assert html_to_text(CASES[case]) == DIFFERENCES.get(case, V03[case])


def test_the_listed_differences_are_differences() -> None:
    assert all(DIFFERENCES[case] != V03[case] for case in DIFFERENCES)
