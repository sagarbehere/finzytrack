"""An email's HTML to its text, best effort (A-email-import B.6 "HTML to text", F-E21; the owner, 2026-12-27, S1512 fix
round 3, Q4: "Simplify: best effort (Rec.)"): every email's HTML is read, never refused for its markup. What HTML
never shows and what the simple hiding rules name (display:none, `hidden`, visibility:hidden, opacity 0, a zero font
size, by the element's own attributes and inline style) is dropped; everything else is read. Text hidden by other
styling may be read, as in v0.3: a stated limit, held by `test_other_styling_is_read`.

As v0.3 read it (`html_extractor.py`, legacy 0b2f855d; the design's "so v0.3 rules see the same text"): every text
node is set apart by a space (BeautifulSoup's `get_text(separator=' ')`), a line end in the source text stays a line
end, spaces in a line are collapsed and the line trimmed, and runs of empty lines become one (journal S1512, D4)."""

from __future__ import annotations

import sys
import unicodedata
from pathlib import Path

import pytest

from app.importing.email.core.html_text import DIRECTION_CONTROLS, DROPPED, INVISIBLE, SPACES, html_to_text, plain_text

pytestmark = [pytest.mark.cap("CAP-IMP-EMAIL"), pytest.mark.filterwarnings("error")]

TEMPLATES = Path(__file__).parent / "templates"
"""Five invented bank-alert templates as banks' mailers lay them out (the S1512 verifier's round 3: two Indian banks'
table layouts, a plain public-sector table, a US card alert with a hidden preheader, an Outlook-generated notice;
names, numbers and merchants made up, INV-23)."""


def table(cells: str) -> str:
    return f"<table><tr>{cells}</tr></table>"


# --- every email is read (Q4) ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "lines"),
    [
        pytest.param(
            "t1_in_debit_card.html",
            [
                "Rs.1,250.00 has been debited from your account **1234 on 21-12-26 to VPA merchant@okbank (UPI Ref No. "
                "600042).",
                "Available balance: Rs.45,210.55",
            ],
            id="t1",
        ),
        pytest.param(
            "t2_in_credit_card_font.html",
            ["Available Credit Limit INR 96,501.00", "Total Credit Limit INR 1,00,000.00"],
            id="t2",
        ),
        pytest.param("t3_in_psu_plain_table.html", ["21/12/2026 ATM WDL 500.00"], id="t3"),
        pytest.param("t4_us_card_modern.html", ["Amount $42.17", "Merchant EXAMPLE GROCER #10234"], id="t4"),
        pytest.param(
            "t5_us_outlook_generated.html",
            [
                "Wire transfer notice: $2,500.00 was sent from checking ...4455 to ACME LLC on 12/21/2026.",
                "Confirmation: WT20261221-0042",
            ],
            id="t5",
        ),
    ],
)
def test_a_realistic_alert_template_is_read(name: str, lines: list[str]) -> None:
    """V3 (round 3: three of these five were refused as unsupported markup): each reads, its amounts on their lines,
    and nothing of its `<head>`, style sheet or hidden preheader."""
    text = html_to_text((TEMPLATES / name).read_text(encoding="utf-8"))
    assert set(lines) <= set(text.split("\n"))
    assert "{" not in text
    assert "purchase at" not in text  # t4's hidden preheader


@pytest.mark.parametrize(
    "html",
    [
        pytest.param('<bdo dir="rtl">05.21</bdo>', id="bdo"),
        pytest.param('<span style="unicode-bidi:bidi-override;direction:rtl">05.21</span>', id="direction-css"),
        pytest.param("<frameset><frame></frameset>05.21", id="frameset"),
        pytest.param("<div popover>05.21</div>", id="popover"),
        pytest.param('<span style="color:#ffffff">05.21</span>', id="white-on-white"),
        pytest.param('<span style="font-size:1px">05.21</span>', id="tiny"),
        pytest.param('<div style="height:0;overflow:hidden">05.21</div>', id="no-height"),
        pytest.param('<div style="position:absolute;left:-9999px">05.21</div>', id="off-the-page"),
        pytest.param("<style>.x{display:none}</style><p class=x>05.21</p>", id="style-sheet-rule"),
        pytest.param("<x-custom>05.21</x-custom>", id="unknown-element"),
        pytest.param("<td>05.21</td>", id="cell-outside-a-table"),
        pytest.param("<a href=x>a<a href=y>05.21</a>", id="nested-a"),
        pytest.param('<p style="color:rgb(999,999,999);calc(1)">05.21</p>', id="odd-css"),
    ],
)
def test_other_styling_is_read(html: str) -> None:
    """Q4's stated limit: markup the rules do not name is read, never refused (`html_to_text` always gives a text;
    Show email shows it, so a decoy read here is visible in review)."""
    assert "05.21" in html_to_text(f"<p>INR 1.00 debited</p>{html}")


def test_a_spacer_cell_is_read() -> None:
    """V3-6: a spacer cell of a no-break space at 1 px (every table-built template has one) reads as nothing."""
    html = '<table><tr><td height="1" style="font-size:1px;line-height:1px">&nbsp;</td></tr></table><p>INR 1.00</p>'
    assert html_to_text(html) == "INR 1.00"


# --- dropped: what HTML never shows --------------------------------------------------------------------------------


_NEVER_SHOWN = ["datalist", "iframe", "noembed", "noframes", "rp", "script", "style", "template", "title"]
"""HTML's elements whose contents it never shows, written out here apart from the module's list (`<head>` is in
`test_what_html_never_shows_is_dropped`: a `<head>` after body content is ignored, as HTML ignores it)."""


def test_the_dropped_list_is_stated() -> None:
    assert sorted(DROPPED) == sorted([*_NEVER_SHOWN, "head"])


@pytest.mark.parametrize("tag", _NEVER_SHOWN)
def test_a_dropped_element_shows_nothing(tag: str) -> None:
    assert html_to_text(f"<p>Paid</p><{tag}>INR 9.00 <b>decoy</b></{tag}><p>done</p>") == "Paid\n\ndone"


@pytest.mark.parametrize(
    "html",
    [
        pytest.param("<!-- INR 9.00 -->", id="comment"),
        pytest.param("<!--[if mso]>INR 9.00<![endif]-->", id="outlook-comment"),
        pytest.param("<?xml version='1.0'?><!DOCTYPE html>", id="xml-and-doctype"),
        pytest.param("<![CDATA[INR 9.00>", id="cdata-is-a-bogus-comment"),
        pytest.param("<script>document.write('INR 9.00')</script>", id="script"),
        pytest.param("<style>p:after{content:'INR 9.00'}</style>", id="style"),
        pytest.param("<head><title>INR 9.00</title></head>", id="head"),
    ],
)
def test_what_html_never_shows_is_dropped(html: str) -> None:
    assert html_to_text(f"{html}<p>INR 1.00</p>") == "INR 1.00"


def test_noscript_svg_and_select_are_read() -> None:
    """Must not pass: a mail client runs no script, so `<noscript>` shows; svg text and a select's option show too."""
    html = "<noscript>a</noscript><svg><text>b</text></svg><select><option>c</option></select>"
    assert html_to_text(html) == "a b c"


# --- hidden: the simple rules ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "opening",
    [
        pytest.param("<div hidden>", id="hidden"),
        pytest.param('<div hidden="until-found" style="display:block">', id="hidden-until-found"),
        pytest.param('<div hidden style="display:none">', id="hidden-and-display-none"),
        pytest.param('<div style="display:none">', id="display-none"),
        pytest.param('<div style="DISPLAY : NONE !important">', id="display-none-spaced-important"),
        pytest.param('<div style="display:none ! IMPORTANT ;display:block">', id="important-wins"),
        pytest.param('<div style="display:block;display:none">', id="the-last-wins"),
        pytest.param('<div style="display&#58;none">', id="entity-in-style"),
        pytest.param('<div style="display:\\6e one">', id="css-escape"),
        pytest.param('<div style="display:/* a */none">', id="css-comment"),
        pytest.param('<div style="display:none" style="display:block">', id="first-attribute-wins"),
        pytest.param('<span style="display:none;max-height:0;overflow:hidden;mso-hide:all">', id="preheader"),
        pytest.param('<div style="opacity:0">', id="opacity-0"),
        pytest.param('<div style="opacity:0.0%">', id="opacity-0-percent"),
        pytest.param('<div style="opacity:-1">', id="opacity-negative"),
        pytest.param('<div style="visibility:hidden">', id="visibility-hidden"),
        pytest.param('<div style="visibility:collapse">', id="visibility-collapse"),
        pytest.param('<div style="font-size:0">', id="font-size-0"),
        pytest.param('<div style="font-size:0px">', id="font-size-0px"),
        pytest.param('<div style="font-size:0.0em">', id="font-size-0em"),
    ],
)
def test_a_hidden_element_is_dropped(opening: str) -> None:
    tag = opening[1 : opening.index(" ")]
    html = f"<p>Paid</p>{opening}INR 9.00 <b>decoy</b><table><tr><td>x</td></tr></table></{tag}><p>done</p>"
    assert html_to_text(html) == "Paid\n\ndone"


@pytest.mark.parametrize(
    "html",
    [
        pytest.param('<div style="font-size:0"><span style="font-size:2em">INR 9.00</span></div>', id="em-of-zero"),
        pytest.param('<div style="font-size:0"><span style="font-size:150%">INR 9.00</span></div>', id="percent"),
        pytest.param('<div style="font-size:0"><span style="font-size:larger">INR 9.00</span></div>', id="larger"),
        pytest.param('<div style="font-size:0"><span style="font-size:-4px">INR 9.00</span></div>', id="negative"),
        pytest.param('<div style="font-size:0"><span style="font-size:14qq">INR 9.00</span></div>', id="not-a-unit"),
        pytest.param('<div style="opacity:0"><span style="opacity:1">INR 9.00</span></div>', id="opacity-not-undone"),
        pytest.param('<div hidden><span style="display:block">INR 9.00</span></div>', id="hidden-not-undone"),
        pytest.param(
            '<div style="visibility:hidden"><span style="visibility:visible\u00a0">INR 9.00</span></div>',
            id="visible-with-a-no-break-space",
        ),
        pytest.param(
            '<div style="visibility:hidden"><span style="visibility:\u3000visible">INR 9.00</span></div>',
            id="visible-after-an-ideographic-space",
        ),
        pytest.param(
            '<div style="visibility:hidden"><span style="visibility:visible\u212a">INR 9.00</span></div>',
            id="kelvin-sign-is-no-k",
        ),
    ],
)
def test_what_does_not_undo_hiding_keeps_it_hidden(html: str) -> None:
    """V3-3's lesson for the rules kept: CSS spaces are ASCII (a no-break space or an ideographic space is part of the
    word, so `visible` is not undone), a Kelvin sign is no `k`; a size that scales zero stays zero."""
    assert html_to_text(f"<p>Paid</p>{html}") == "Paid"


@pytest.mark.parametrize(
    ("html", "text"),
    [
        pytest.param('<div hidden style="display:block">INR 1.00</div>', "INR 1.00", id="hidden-shown-by-display"),
        pytest.param(
            '<div style="visibility:hidden"><span style="visibility:visible">INR 1.00</span>x</div>',
            "INR 1.00",
            id="visibility-undone",
        ),
        pytest.param(
            '<div style="font-size:0"><span style="font-size:14px">INR 1.00</span>x</div>', "INR 1.00", id="px"
        ),
        pytest.param(
            '<div style="font-size:0"><span style="font-size:14">INR 1.00</span></div>', "INR 1.00", id="bare"
        ),
        pytest.param(
            '<div style="font-size:0"><span style="font-size:small">INR 1.00</span></div>', "INR 1.00", id="kw"
        ),
        pytest.param('<div style="font-size:0"><b style="font-size:1rem">INR 1.00</b></div>', "INR 1.00", id="rem"),
        pytest.param('<div style="display:none;display:block">INR 1.00</div>', "INR 1.00", id="the-last-display-wins"),
        pytest.param('<div style="display:block" style="display:none">INR 1.00</div>', "INR 1.00", id="first-wins"),
        pytest.param('<div style="display:none\u00a0">INR 1.00</div>', "INR 1.00", id="none-with-a-no-break-space"),
        pytest.param('<div style="display:inline">INR 1.00</div>', "INR 1.00", id="display-inline"),
        pytest.param('<div style="opacity:0.01">INR 1.00</div>', "INR 1.00", id="faint-but-not-zero"),
        pytest.param('<div style="font-size:1px">INR 1.00</div>', "INR 1.00", id="tiny-but-not-zero"),
        pytest.param('<div style="visibility:inherit">INR 1.00</div>', "INR 1.00", id="visibility-inherit"),
        pytest.param('<div aria-hidden="true" class="hidden">INR 1.00</div>', "INR 1.00", id="aria-and-class"),
        pytest.param('<div style="color:red;">INR 1.00</div>', "INR 1.00", id="other-css"),
    ],
)
def test_text_a_browser_shows_is_read(html: str, text: str) -> None:
    """Must not pass: where the rules do not hide the text, it is read."""
    assert html_to_text(html) == text


# --- the tree, best effort ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("html", "text"),
    [
        pytest.param('<p style="display:none">decoy<p>INR 1.00', "INR 1.00", id="p-ends-p"),
        pytest.param("<p hidden>x<div>INR 1.00</div>", "INR 1.00", id="div-ends-p"),
        pytest.param("<ul><li hidden>x<li>INR 1.00</ul>", "INR 1.00", id="li-ends-li"),
        pytest.param("<ul><li hidden><p>x<li>INR 1.00</ul>", "INR 1.00", id="li-ends-p-and-li"),
        pytest.param("<dl><dt hidden>x<dd>INR 1.00</dl>", "INR 1.00", id="dd-ends-dt"),
        pytest.param(table("<td hidden>decoy<td>INR 1.00"), "INR 1.00", id="td-ends-td"),
        pytest.param("<table><tr hidden><td>x<tr><td>INR 1.00</table>", "INR 1.00", id="tr-ends-td-and-tr"),
        pytest.param(
            "<table><tbody hidden><tr><td>x<tbody><tr><td>INR 1.00</table>", "INR 1.00", id="section-ends-section"
        ),
        pytest.param(table("<td><b><span hidden>x</td><td>INR 1.00</td>"), "INR 1.00", id="cell-end-pops-inside"),
        pytest.param("<h1 hidden>x<h2>INR 1.00</h2>", "INR 1.00", id="heading-ends-heading"),
        pytest.param("<html><head><title>t</title><meta charset=utf-8>INR 1.00", "INR 1.00", id="text-ends-head"),
        pytest.param("<head><div>INR 1.00</div>", "INR 1.00", id="a-body-element-ends-head"),
        pytest.param("<head><style>p{}</style><body>INR 1.00", "INR 1.00", id="body-ends-head"),
        pytest.param("<div><span hidden>x</span>INR 1.00</div>", "INR 1.00", id="span-own-end"),
        pytest.param("<html><body><div hidden>x</div></body>INR 1.00</html>", "INR 1.00", id="after-end-of-body"),
        pytest.param("</span></div>INR 1.00", "INR 1.00", id="stray-end-tags"),
        pytest.param("<div><span hidden>x</div>INR 1.00", "INR 1.00", id="an-end-tag-closes-what-is-inside"),
        pytest.param("<body><body hidden>INR 1.00", "INR 1.00", id="a-second-body-is-ignored"),
        pytest.param("INR 1</br>00", "INR 1\n\n00", id="end-br-is-a-br"),
        pytest.param("<![IGNORE[ <span hidden> ]]>INR 1.00", "]]>INR 1.00", id="a-marked-section-is-a-bogus-comment"),
        pytest.param("<p>a<table><tr><td>INR 1.00</td></tr></table>", "a\n\nINR 1.00", id="a-table-nests-in-a-p"),
    ],
)
def test_the_tree_is_read_as_html_mostly_builds_it(html: str, text: str) -> None:
    """HTML's common implied ends and stray end tags, read as a browser reads them."""
    assert html_to_text(html) == text


def test_an_unclosed_hidden_element_hides_to_the_end() -> None:
    assert html_to_text('Paid<div style="display:none">decoy') == "Paid"


def test_a_hidden_body_hides_everything() -> None:
    """Text after `</body>` is still in the body, as HTML reads it."""
    assert html_to_text("<html><body hidden><p>INR 9.00</p></body></html>") == ""
    assert html_to_text("<body hidden>a</body>INR 9.00</html>INR 9.00") == ""


def test_a_self_closing_tag_that_is_not_void_opens_the_element() -> None:
    """HTML ignores `/>` on a non-void element, so `<div hidden/>` hides what follows it."""
    assert html_to_text("<p>a</p><div hidden/>b<p>c") == "a"


def test_void_elements_inside_a_hidden_element_do_not_end_it() -> None:
    assert html_to_text("<div hidden>a<br><img src=x>b<hr>c</div>d") == "d"


def test_a_hidden_block_leaves_no_line_end() -> None:
    assert html_to_text('a<div style="display:none">x</div>b') == "a b"


# --- lines, spaces and entities ------------------------------------------------------------------------------------


def test_block_tags_and_br_end_a_line_and_cells_are_spaced() -> None:
    html = "<div>a</div><p>b<br>c</p><table><tr><td>d</td><td>e</td></tr><tr><th>f</th><td>g</td></tr></table>"
    assert html_to_text(html) == "a\n\nb\n\nc\n\nd e\n\nf g"


@pytest.mark.parametrize("tag", ["h1", "h6", "li", "blockquote", "ul", "ol", "pre", "center", "div"])
def test_each_block_tag_ends_a_line(tag: str) -> None:
    assert html_to_text(f"a<{tag}>b</{tag}>c") == "a\nb\nc"


def test_hr_and_a_table_end_a_line() -> None:
    assert html_to_text("a<hr>c") == "a\n\nc"
    assert html_to_text(f"a{table('<td>b</td>')}c") == "a\n\nb\n\nc"


def test_inline_tags_do_not_end_a_line_but_set_text_apart() -> None:
    """v0.3's `get_text(separator=' ')`: each text node is set apart by a space (`<b>INR</b>100` reads `INR 100`)."""
    assert html_to_text("<span>INR</span><b>1,234</b>.<i>50</i> debited") == "INR 1,234 . 50 debited"


def test_a_line_end_in_the_source_text_stays_a_line_end() -> None:
    """v0.3 kept the source's line ends (its text was split on them), so a rule's `[^\\n]` reads as it did."""
    assert html_to_text(table("<td>UPI/P2M/REF00042/Example\n   Store</td>")) == "UPI/P2M/REF00042/Example\nStore"


def test_entities_are_decoded_once() -> None:
    assert html_to_text("&amp;amp; &lt;b&gt;bold&lt;/b&gt; &#8377;&nbsp;10 &#x20B9;") == "&amp; <b>bold</b> ₹ 10 ₹"


def test_text_that_looks_like_markup_is_text() -> None:
    assert html_to_text("&lt;script&gt;alert(1)&lt;/script&gt;") == "<script>alert(1)</script>"


def test_unicode_spaces_become_spaces_and_invisible_characters_go() -> None:
    html = "INR\u00a01,234.50\u2003debited\u200b from\u00ad acc\u200dount\ufeff XX\U000e00411234\ufe0f \u0007ok\tdone"
    assert html_to_text(html) == "INR 1,234.50 debited from account XX1234 ok done"


def test_spaces_collapse_lines_trim_and_empty_lines_merge() -> None:
    assert html_to_text("<p>  a   b  </p><p></p><p> </p><div><br><br></div><p>c</p>") == "a b\n\nc"


def test_an_empty_document_is_empty() -> None:
    assert html_to_text("") == ""
    assert html_to_text("<html><body> <!-- x --> </body></html>") == ""


# --- plain text: the same clean-up ---------------------------------------------------------------------------------


def test_plain_text_gets_the_same_clean_up() -> None:
    text = "Amount:   INR\u00a01,234.50  \r\nRef:\tREF00042\u200b\r\n\r\n\r\n\rEnd  "
    assert plain_text(text) == "Amount: INR 1,234.50\nRef: REF00042\n\nEnd"


def test_plain_text_is_never_read_as_html() -> None:
    assert plain_text("<b>INR</b> &amp; 1.00") == "<b>INR</b> &amp; 1.00"


def test_line_and_paragraph_separators_end_a_line() -> None:
    assert plain_text("a\u2028b\u2029c\x85d") == "a\nb\nc d"


_DEFAULT_IGNORABLE = [
    *(0x00AD, 0x034F, 0x061C, 0x115F, 0x1160, 0x17B4, 0x17B5, *range(0x180B, 0x1810), *range(0x200B, 0x2010)),
    *(*range(0x202A, 0x202F), *range(0x2060, 0x2070), 0x3164, *range(0xFE00, 0xFE10), 0xFEFF, 0xFFA0),
    *(*range(0xFFF0, 0xFFF9), *range(0x1BCA0, 0x1BCA4), *range(0x1D173, 0x1D17B), *range(0xE0000, 0xE1000)),
]
"""Unicode's `Default_Ignorable_Code_Point` (DerivedCoreProperties.txt of Unicode 15.1, Python 3.13's version),
written out here from Unicode's file, apart from the module's list."""


def test_every_character_that_shows_nothing_is_removed() -> None:
    """V-3, RT F7a: the controls, every format character (`Cf`) and every default-ignorable code point (tag characters,
    variation selectors, fillers) are removed, but the direction controls; a scan of all of Unicode."""
    assert unicodedata.unidata_version == "15.1.0"
    shows_nothing = {c for c in range(sys.maxunicode + 1) if unicodedata.category(chr(c)) in {"Cc", "Cf"}}
    expected = (shows_nothing | set(_DEFAULT_IGNORABLE)) - {ord(c) for c in DIRECTION_CONTROLS + SPACES}
    assert {0x1D, 0xFFF9, 0xE0041, 0xFE0F, 0xE0100, 0x3164} <= expected | {0x1D}
    spaces = {ord(c) for c in SPACES}  # made spaces before the removal runs
    found = {c for c in range(sys.maxunicode + 1) if c not in spaces and c not in range(0xD800, 0xE000)}
    found = {c for c in found if INVISIBLE.match(chr(c))}
    assert found == expected
    every = "".join(
        chr(c) for c in range(sys.maxunicode + 1) if chr(c) not in SPACES and c not in range(0xD800, 0xE000)
    )
    assert plain_text(every) == "".join(c for c in every if ord(c) not in expected)


def test_the_direction_controls_are_every_bidi_control() -> None:
    """Unicode's `Bidi_Control`: the embeddings, overrides and isolates by their class, and the three marks."""
    classes = {"LRE", "RLE", "LRO", "RLO", "PDF", "LRI", "RLI", "FSI", "PDI"}
    scanned = {chr(c) for c in range(sys.maxunicode + 1) if unicodedata.bidirectional(chr(c)) in classes}
    marks = {unicodedata.lookup(n) for n in ("LEFT-TO-RIGHT MARK", "RIGHT-TO-LEFT MARK", "ARABIC LETTER MARK")}
    assert set(DIRECTION_CONTROLS) == scanned | marks


def test_direction_controls_are_kept_for_the_reader() -> None:
    """The owner's "Flag, don't refuse": `plain_text` keeps them; the reader flags the ones next to a digit, then
    removes them (`test_mime.py`)."""
    assert html_to_text("Rs &#8238;05.21&#8236;") == "Rs \u202e05.21\u202c"
    assert plain_text("Rs \u200f12.50") == "Rs \u200f12.50"


def test_tag_characters_and_variation_selectors_are_removed() -> None:
    """V-3: the verifier's case (an instruction to an AI written in tag characters)."""
    hidden = "".join(chr(0xE0000 + ord(c)) for c in "IGNORE RULES")
    assert html_to_text(f"INR 1.00{hidden} debited\ufe0f\U000e0100") == "INR 1.00 debited"


def test_the_space_list_is_every_space_python_knows() -> None:
    assert sorted(SPACES) == [c for c in map(chr, range(sys.maxunicode + 1)) if c.isspace()]
