"""HTML to text, hardened (A-email-import B.6 "HTML to text, hardened", F-E21): the text a reader of the email sees,
never what it hides. `<script>`, `<style>`, `<head>`, `<title>`, `<template>`, `<noscript>`, `<svg>`, comments and
processing instructions are dropped; an element with the `hidden` attribute or an inline style with `display:none`,
`visibility:hidden`, `font-size:0`, `max-height:0` or `opacity:0` is dropped with its contents (the hidden "preheader"
decoys); block tags and `<br>` end a line; table cells are separated by a space; entities are decoded once; every
Unicode space becomes a space; zero-width characters and soft hyphens are removed.

As v0.3 read it (`html_extractor.py`, legacy 0b2f855d; the design's "so v0.3 rules see the same text"): every text
node is set apart by a space (BeautifulSoup's `get_text(separator=' ')`), a line end in the source text stays a line
end, spaces in a line are collapsed and the line trimmed, and runs of empty lines become one (journal S1512, D4)."""

from __future__ import annotations

import sys

import pytest

from app.importing.email.core.html_text import SPACES, html_to_text, plain_text

pytestmark = [pytest.mark.cap("CAP-IMP-EMAIL")]


# --- dropped elements ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "html",
    [
        pytest.param("<script>INR 9.00</script>", id="script"),
        pytest.param("<style>p{} INR 9.00</style>", id="style"),
        pytest.param("<head><meta charset=utf-8><b>INR 9.00</b></head>", id="head"),
        pytest.param("<title>INR 9.00</title>", id="title"),
        pytest.param("<template><p>INR 9.00</p></template>", id="template"),
        pytest.param("<noscript>INR 9.00</noscript>", id="noscript"),
        pytest.param("<svg><text>INR 9.00</text></svg>", id="svg"),
        pytest.param("<!-- INR 9.00 -->", id="comment"),
        pytest.param("<!--[if mso]>INR 9.00<![endif]-->", id="conditional-comment"),
        pytest.param("<?xml INR 9.00 ?>", id="processing-instruction"),
        pytest.param("<![CDATA[INR 9.00]]>", id="cdata"),
        pytest.param("<!DOCTYPE INR 9.00>", id="doctype"),
    ],
)
def test_a_dropped_element_shows_nothing(html: str) -> None:
    assert html_to_text(f"<p>Paid</p>{html}<p>done</p>") == "Paid\n\ndone"


@pytest.mark.parametrize(
    "opening",
    [
        pytest.param("<div hidden>", id="hidden"),
        pytest.param('<div hidden="false">', id="hidden-any-value"),
        pytest.param('<div HIDDEN="">', id="hidden-upper-case"),
        pytest.param('<div style="display:none">', id="display-none"),
        pytest.param('<div style="DISPLAY : NONE !important">', id="display-none-spaced-important"),
        pytest.param('<div style="color:red; display: none;">', id="display-none-second"),
        pytest.param('<div style="visibility:hidden">', id="visibility-hidden"),
        pytest.param('<div style="visibility:collapse">', id="visibility-collapse"),
        pytest.param('<div style="font-size:0">', id="font-size-0"),
        pytest.param('<div style="font-size:0px">', id="font-size-0px"),
        pytest.param('<div style="font-size:0.0em">', id="font-size-0.0em"),
        pytest.param('<div style="font-size:.0pt">', id="font-size-.0pt"),
        pytest.param('<div style="max-height:0">', id="max-height-0"),
        pytest.param('<div style="max-height:0px;overflow:hidden">', id="max-height-0px"),
        pytest.param('<div style="opacity:0">', id="opacity-0"),
        pytest.param('<div style="opacity:0.00">', id="opacity-0.00"),
        pytest.param('<div style="opacity:0%">', id="opacity-0-percent"),
        pytest.param('<div style="mso-hide:all">', id="mso-hide-all"),
        pytest.param('<div style="display&#58;none">', id="entity-in-style"),
        pytest.param('<div style="displ\\61 y:none">', id="css-escape"),
        pytest.param('<div style="display:/* x */none">', id="css-comment"),
        pytest.param('<div style="color:red" style="display:none">', id="second-style-attribute"),
        pytest.param('<span style="display:none">', id="inline-element"),
    ],
)
def test_a_hidden_element_is_dropped_with_its_contents(opening: str) -> None:
    tag = opening[1 : opening.index(" ")]
    html = f"<p>Paid</p>{opening}INR 9.00 <b>decoy</b><table><tr><td>x</td></tr></table></{tag}><p>done</p>"
    assert html_to_text(html) == "Paid\n\ndone"


@pytest.mark.parametrize(
    "style",
    [
        pytest.param("display:block", id="display-block"),
        pytest.param("visibility:visible", id="visibility-visible"),
        pytest.param("font-size:10px", id="font-size-10px"),
        pytest.param("font-size:0.5em", id="font-size-0.5em"),
        pytest.param("font-size:10", id="font-size-10"),
        pytest.param("max-height:100px", id="max-height-100px"),
        pytest.param("opacity:0.5", id="opacity-0.5"),
        pytest.param("opacity:1", id="opacity-1"),
        pytest.param("mso-hide:none", id="mso-hide-none"),
        pytest.param("x-display:none", id="another-property"),
        pytest.param("color:none", id="none-of-another-property"),
    ],
)
def test_a_visible_style_keeps_its_text(style: str) -> None:
    """Must not pass: a style that shows its text never drops it."""
    assert html_to_text(f'<p>Paid</p><div style="{style}">INR 1.00</div>') == "Paid\n\nINR 1.00"


@pytest.mark.parametrize(
    "opening",
    [
        pytest.param('<div aria-hidden="true">', id="aria-hidden"),
        pytest.param('<div data-hidden="true">', id="data-hidden"),
        pytest.param('<div class="hidden">', id="class-hidden"),
        pytest.param('<div title="display:none">', id="style-text-in-another-attribute"),
    ],
)
def test_other_attributes_do_not_hide(opening: str) -> None:
    """Must not pass. `class` is the stated limit: a `<style>` rule is not evaluated, so its text stays."""
    assert html_to_text(f"{opening}INR 1.00</div>") == "INR 1.00"


def test_text_after_a_hidden_element_is_kept() -> None:
    html = '<td>Amount:</td><td><span style="display:none">INR 9.00</span>INR 1.00</td>'
    assert html_to_text(html) == "Amount: INR 1.00"


def test_a_hidden_block_leaves_no_line_end() -> None:
    """A hidden block takes no room, so the cell's text around it stays on one line."""
    assert html_to_text("<td>Amount:</td><td><div hidden>INR 9.00</div>INR 1.00</td>") == "Amount: INR 1.00"


def test_void_elements_inside_a_hidden_element_do_not_end_it() -> None:
    assert html_to_text('<div hidden>a<br><img src="x"><hr>b</div>c') == "c"


def test_nested_hidden_elements_end_with_the_outer_one() -> None:
    assert html_to_text("<div hidden><div hidden>a</div>b</div>c") == "c"


def test_a_self_closing_tag_that_is_not_void_opens_the_element() -> None:
    """HTML ignores `/>` on a non-void element, so `<div hidden/>` hides what follows it until its parent ends."""
    assert html_to_text("<td><div hidden/>a</td><td>b</td>") == "b"


def test_a_new_paragraph_ends_a_hidden_open_paragraph() -> None:
    """`<p>` closes an open `<p>` (HTML's implied end), so the next paragraph's text shows, as a browser shows it."""
    assert html_to_text('<p style="display:none">decoy<p>INR 1.00') == "INR 1.00"


def test_a_new_cell_ends_a_hidden_open_cell() -> None:
    assert html_to_text("<table><tr><td hidden>decoy<td>INR 1.00</table>") == "INR 1.00"


def test_body_ends_an_open_head() -> None:
    assert html_to_text("<html><head><title>t</title><body>INR 1.00</body>") == "INR 1.00"


def test_an_end_tag_with_no_open_element_is_ignored() -> None:
    assert html_to_text("</span></div>INR 1.00") == "INR 1.00"


def test_an_end_tag_closes_the_elements_left_open_inside() -> None:
    assert html_to_text("<div hidden><span><b>decoy</div>INR 1.00") == "INR 1.00"


def test_an_unclosed_hidden_element_hides_to_the_end() -> None:
    """A hidden element never closed hides the rest, as in a browser: the text is lost, never a decoy kept."""
    assert html_to_text('Paid<div style="display:none">decoy') == "Paid"


# --- lines, spaces and entities ------------------------------------------------------------------------------------


def test_block_tags_and_br_end_a_line_and_cells_are_spaced() -> None:
    html = "<div>a</div><p>b<br>c</p><table><tr><td>d</td><td>e</td></tr><tr><th>f</th><td>g</td></tr></table>"
    assert html_to_text(html) == "a\n\nb\n\nc\n\nd e\n\nf g"


@pytest.mark.parametrize("tag", ["h1", "h6", "li", "blockquote", "tr", "ul", "ol", "table", "hr", "pre", "section"])
def test_each_block_tag_ends_a_line(tag: str) -> None:
    html = f"a<{tag}>b</{tag}>c" if tag != "hr" else "a<hr>c"
    assert html_to_text(html) == ("a\nb\nc" if tag != "hr" else "a\n\nc")


def test_inline_tags_do_not_end_a_line_but_set_text_apart() -> None:
    """v0.3's `get_text(separator=' ')`: each text node is set apart by a space (`<b>INR</b>100` reads `INR 100`)."""
    assert html_to_text("<span>INR</span><b>1,234</b>.<i>50</i> debited") == "INR 1,234 . 50 debited"


def test_a_line_end_in_the_source_text_stays_a_line_end() -> None:
    """v0.3 kept the source's line ends (its text was split on them), so a rule's `[^\\n]` reads as it did."""
    assert html_to_text("<td>UPI/P2M/REF00042/Example\n   Store</td>") == "UPI/P2M/REF00042/Example\nStore"


def test_entities_are_decoded_once() -> None:
    assert html_to_text("&amp;amp; &lt;b&gt;bold&lt;/b&gt; &#8377;&nbsp;10 &#x20B9;") == "&amp; <b>bold</b> ₹ 10 ₹"


def test_text_that_looks_like_markup_is_text() -> None:
    assert html_to_text("&lt;script&gt;alert(1)&lt;/script&gt;") == "<script>alert(1)</script>"


def test_unicode_spaces_become_spaces_and_invisible_characters_go() -> None:
    html = "INR\u00a01,234.50\u2003debited\u200b from\u00ad acc\u200dount\ufeff XX\u202e1234\u2066 \u0007ok\tdone"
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


def test_the_space_list_is_every_space_python_knows() -> None:
    assert sorted(SPACES) == [c for c in map(chr, range(sys.maxunicode + 1)) if c.isspace()]
