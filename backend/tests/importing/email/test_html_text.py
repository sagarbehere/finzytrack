"""An email's HTML to its text, best effort (A-email-import B.6 "HTML to text", F-E21; the owner, 2026-12-27, S1512 fix
round 3, Q4: "Simplify: best effort (Rec.)"; 2026-12-28, fix round 4: "the email reader should simply read the value
from the email, however that happens, and proceed", then "Yes"): every email's HTML is read, never refused for its
markup. What HTML never shows and what the two simple hiding rules name (a `display` that may be none and the `hidden`
attribute, by the element's own attributes, over-dropping: fix round 5) is dropped, and an `<svg>` or a `<math>` is
skipped to its matching end tag (fix round 6); everything else is read, in the order it is written. Text
hidden or reordered by other markup or styling is read, as in v0.3: a stated limit, held by
`test_other_styling_is_read`.

As v0.3 read it (`html_extractor.py`, legacy 0b2f855d; the design's "so v0.3 rules see the same text"): every text
node is set apart by a space (BeautifulSoup's `get_text(separator=' ')`), a line end in the source text stays a line
end, spaces in a line are collapsed and the line trimmed, and runs of empty lines become one (journal S1512, D4)."""

from __future__ import annotations

import sys
import unicodedata
from pathlib import Path

import pytest

from app.importing.email.core.html_text import DROPPED, INVISIBLE, SPACES, html_to_text, plain_text
from app.importing.email.core.mime import read_email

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
        pytest.param('<span dir="rtl">05.21</span>', id="dir-attribute"),
        pytest.param('<span style="unicode-bidi:bidi-override;direction:rtl">05.21</span>', id="direction-css"),
        pytest.param('<span style="visibility:hidden">05.21</span>', id="visibility-hidden"),
        pytest.param('<span style="opacity:0">05.21</span>', id="opacity-0"),
        pytest.param('<span style="font-size:0">05.21</span>', id="font-size-0"),
        pytest.param('<span style="mso-hide:all">05.21</span>', id="mso-hide"),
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
    """Q4's stated limit, and fix round 4's: markup the two hiding rules do not name is read, in the order written,
    never refused (`html_to_text` always gives a text; Show email shows it, so a decoy read here is visible in
    review)."""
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


def test_noscript_and_select_are_read() -> None:
    """Must not pass: a mail client runs no script, so `<noscript>` shows; a select's option shows too."""
    assert html_to_text("<noscript>a</noscript><select><option>c</option></select>") == "a c"


@pytest.mark.parametrize(
    "html",
    [
        pytest.param("<svg><text>INR 9.00</text></svg>", id="svg"),
        pytest.param("<math><mi>INR 9.00</mi></math>", id="math"),
        pytest.param("<SVG><g hidden/><text>INR 9.00</text></SVG>", id="self-closed-foreign-element"),
        pytest.param("<div hidden><svg><![CDATA[ > </div> ]]></svg>INR 9.00</div>", id="svg-cdata"),
        pytest.param("<div hidden><math><![CDATA[ > </div> ]]></math>INR 9.00</div>", id="math-cdata"),
        pytest.param("<svg><style><div hidden></style>INR 9.00</div></svg>", id="svg-style"),
        pytest.param("<svg><script><div hidden></script>INR 9.00</div></svg>", id="svg-script"),
        pytest.param("<svg><title><div hidden></title>INR 9.00</div></svg>", id="svg-title"),
        pytest.param("<math><style><div hidden></style>INR 9.00</div></math>", id="math-style"),
        pytest.param("<svg><iframe><div hidden></iframe>INR 9.00</div></svg>", id="svg-iframe"),
        pytest.param("<svg><style><!--</style></svg>INR 9.00--></style></svg>", id="svg-style-comment"),
        pytest.param("<svg><![CDATA[x</svg>INR 9.00]]></svg>", id="svg-cdata-end"),
        pytest.param("<svg><![CDATA[ > </svg> ]]>INR 9.00</svg>", id="svg-cdata-with-a-gt"),
        pytest.param("<svg><script>INR 9.00</svg>", id="svg-script-not-raw"),
        pytest.param("<svg><plaintext>INR 9.00</svg>", id="svg-plaintext-not-raw"),
        pytest.param("<svg><svg><text>INR 9.00</text></svg>INR 9.00</svg>", id="nested-svg-counted"),
        pytest.param("<math><svg>INR 9.00</math>", id="svg-inside-math-not-counted"),
        pytest.param("<svg><svg/>INR 9.00</svg>", id="self-closed-svg-inside-not-counted"),
    ],
)
def test_an_svg_or_math_is_skipped_to_its_matching_end_tag(html: str) -> None:
    """Fix round 6 (V6-1, D54): HTML reads inside `<svg>` and `<math>` by the rules of foreign content; the reader
    skips from the start tag to the end tag a plain count of that name matches, then reads on. Inside, `<![CDATA[`
    runs to `]]>`, no text is raw and `/>` closes an element, as in HTML."""
    assert html_to_text(f"<p>INR 1.00</p>{html}<p>INR 2.00</p>") == "INR 1.00\n\nINR 2.00"


def _mail(html: str) -> bytes:
    return (
        "From: alerts@bank.example\r\nSubject: Debit alert\r\nDate: Mon, 28 Dec 2026 10:00:00 +0530\r\n"
        "Message-ID: <a@b>\r\nMIME-Version: 1.0\r\nContent-Type: text/html; charset=utf-8\r\n\r\n" + html
    ).encode()


@pytest.mark.parametrize(
    "html",
    [
        pytest.param(
            '<table><tr><td><svg width="80" height="20"><path d="M0 0h10v10z"/></svg></td></tr>'
            "<tr><td>INR 1,250.00 debited from A/c XX1234 at AMAZON</td></tr></table>",
            id="logo-svg-at-the-top",
        ),
        pytest.param(
            '<div style="display:none"><svg><symbol id="i"/></svg></div><p>INR 1,250.00 debited from A/c XX1234 at '
            "AMAZON</p>",
            id="svg-in-a-hidden-sprite",
        ),
        pytest.param(
            "<template><svg></svg></template><p>INR 1,250.00 debited from A/c XX1234 at AMAZON</p>",
            id="svg-in-a-template",
        ),
    ],
)
def test_an_svg_does_not_lose_the_alerts_visible_text(html: str) -> None:
    """Verifier round 6 (V6-1): a logo, a hidden icon sprite or a template's svg keeps the alert's text, read whole."""
    doc = read_email(_mail(html))
    assert "AMAZON" in html_to_text(html), doc
    assert "INR 1,250.00 debited from A/c XX1234 at AMAZON" in html_to_text(html)


def test_an_icon_mid_sentence_does_not_cut_the_payee() -> None:
    """Verifier round 6 (V6-1)."""
    html = (
        '<p>Card XX1234 used for INR 1,250.00</p><p><svg width="12" height="12"><path d="M1 1"/></svg> at AMAZON on '
        "28-12-26</p>"
    )
    assert html_to_text(html) == "Card XX1234 used for INR 1,250.00\n\nat AMAZON on 28-12-26"


@pytest.mark.parametrize(
    ("html", "text"),
    [
        pytest.param("<svg/><p>INR 9.00</p>", "INR 9.00", id="self-closed-svg"),
        pytest.param("<math/><p>INR 9.00</p>", "INR 9.00", id="self-closed-math"),
        pytest.param("<svg><g></g></svg>INR 9.00", "INR 9.00", id="text-after-a-closed-svg"),
        pytest.param("<p>a <svg><path/></svg> INR 9.00</p>", "a INR 9.00", id="an-inline-icon"),
        pytest.param("<math><mi>x</mi></math><p>INR 9.00</p>", "INR 9.00", id="text-after-a-closed-math"),
        pytest.param("<svg><style/></svg>INR 9.00", "INR 9.00", id="a-self-closed-style-in-an-svg-is-not-raw"),
        pytest.param("<svg></svg><![CDATA[ > INR 9.00 ]]>", "INR 9.00 ]]>", id="cdata-after-an-svg-is-a-bogus-comment"),
    ],
)
def test_text_around_an_svg_or_math_is_read(html: str, text: str) -> None:
    """Must not pass on fix round 5, where any `<svg>` or `<math>` start tag ended the read (V6-1): a logo or an icon
    lost the alert's text."""
    assert html_to_text(html) == text


def test_an_svg_never_closed_skips_the_rest() -> None:
    """A stated limit (D54): an `<svg>` without its end tag skips the rest of the email (HTML would leave it at the
    first HTML element, "breakout"; not modelled). The same inside a dropped element: `</template>` does not end it."""
    assert html_to_text("<p>INR 1.00</p><svg><p>INR 2.00</p>") == "INR 1.00"
    assert html_to_text("<p>INR 1.00</p><template><svg></template>INR 2.00") == "INR 1.00"


# --- hidden: the two rules, over-dropping (fix round 5) -------------------------------------------------------------


@pytest.mark.parametrize(
    "opening",
    [
        pytest.param("<div hidden>", id="hidden"),
        pytest.param('<div hidden="until-found" style="display:block">', id="hidden-until-found"),
        pytest.param('<div hidden style="display:none">', id="hidden-and-display-none"),
        pytest.param('<div hidden style="display:block">', id="hidden-whatever-its-display"),
        pytest.param('<div hidden style="display:revert-layer">', id="hidden-with-revert-layer"),
        pytest.param('<div hidden style="display:run-in">', id="hidden-with-run-in"),
        pytest.param('<div hidden style="x:[;display:block;]">', id="hidden-with-a-faked-display"),
        pytest.param('<div style="display:none">', id="display-none"),
        pytest.param('<div style="DISPLAY : NONE !important">', id="display-none-spaced-important"),
        pytest.param('<div style="display:none ! IMPORTANT ;display:block">', id="important-wins"),
        pytest.param('<div style="display:block;display:none">', id="a-later-none"),
        pytest.param('<div style="display:none;display:block">', id="an-earlier-none"),
        pytest.param('<div style="display:block!important;display:none!important">', id="a-later-important-none"),
        pytest.param('<div style="display&#58;none">', id="entity-in-style"),
        pytest.param('<div style="display:\\6e one">', id="css-escape"),
        pytest.param('<div style="d\\69splay:none">', id="css-escape-in-the-name"),
        pytest.param('<div style="display:/* a */none">', id="css-comment"),
        pytest.param('<div style="display/**/:none">', id="css-comment-before-the-colon"),
        pytest.param('<div style="DISPLAY/**/:none">', id="css-comment-any-case"),
        pytest.param('<div style="display:/*;*/none">', id="css-comment-holding-a-semicolon"),
        pytest.param("<div style=\"font-family:'/*';display:/*;*/none\">", id="comment-opened-in-a-string"),
        pytest.param('<div style="display:none" style="display:block">', id="first-style-hides"),
        pytest.param('<div style="display:block" style="display:none">', id="second-style-hides"),
        pytest.param('<span style="display:none;max-height:0;overflow:hidden;mso-hide:all">', id="preheader"),
        pytest.param('<div style="display:none;display:bogus">', id="a-later-invalid-display"),
        pytest.param('<div style="display:none;display:run-in">', id="a-later-run-in"),
        pytest.param("<div style=\"display:none;font-family:';display:block;'\">", id="semicolon-in-a-string"),
        pytest.param('<div style="display:none;x:&quot;a;display:block;b&quot;">', id="semicolon-in-a-double-string"),
        pytest.param('<div style="display:none;x:[;display:block;]">', id="semicolon-in-brackets"),
        pytest.param('<div style="display:none;x:(;display:block;)">', id="semicolon-in-parens"),
        pytest.param('<div style="display:none;x:{a;display:block;b}">', id="semicolon-in-braces"),
        pytest.param('<div style="display:none;background:url(a;display:block;b)">', id="semicolon-in-a-url"),
        pytest.param('<div style="display:none;x:a\\;display:block">', id="escaped-semicolon"),
        pytest.param("<div style=\"x:'/*';display:none;y:'*/'\">", id="comment-in-strings"),
        pytest.param('<div style="background:url(a/*);display:none;b:url(*/)">', id="comment-in-urls"),
        pytest.param('<div style="--h:none;display:var(--h)">', id="var"),
        pytest.param('<div style="display:var(--nope, none)">', id="var-fallback"),
        pytest.param('<div style="display:VAR(--h)">', id="var-any-case"),
        pytest.param('<div style="display:env(nope, none)">', id="env"),
        pytest.param('<div style="display:env(--h)">', id="env-without-a-fallback"),
        pytest.param('<div data-d="none" style="display:attr(data-d type(<custom-ident>))">', id="attr"),
    ],
)
def test_a_hidden_element_is_dropped(opening: str) -> None:
    """The reviewers' shapes (fix round 5: RT F-CSS1, F-CSS2, V5-2 to V5-5) and the rule's own: no declaration before
    or after undoes a `display` that may be none, and `hidden` hides whatever the style says."""
    tag = opening[1 : opening.index(" ")]
    html = f"<p>Paid</p>{opening}INR 9.00 <b>decoy</b><table><tr><td>x</td></tr></table></{tag}><p>done</p>"
    assert html_to_text(html) == "Paid\n\ndone"


def test_a_hidden_element_inside_keeps_its_text_hidden() -> None:
    assert html_to_text('<p>Paid</p><div hidden><span style="display:block">INR 9.00</span></div>') == "Paid"
    assert html_to_text('<p>Paid</p><div style="display:none"><span style="display:block">x</span></div>') == "Paid"


@pytest.mark.parametrize(
    "html",
    [
        pytest.param('<div style="display:nonesuch">INR 9.00</div>', id="none-inside-an-invalid-value"),
        pytest.param('<div style="display:none\u00a0">INR 9.00</div>', id="none-with-a-no-break-space"),
        pytest.param("<div style=\"font-family:'a;display:none'\">INR 9.00</div>", id="display-inside-a-string"),
        pytest.param('<div style="/* note */ display:block">INR 9.00</div>', id="a-comment-beside-display"),
        pytest.param('<div style="display\\3a none">INR 9.00</div>', id="an-escaped-colon"),
        pytest.param('<div style="display:block,none">INR 9.00</div>', id="none-after-a-comma"),
    ],
)
def test_shapes_genuine_alerts_do_not_write_are_over_dropped(html: str) -> None:
    """The stated cost of over-dropping (fix round 5): a client shows these, the reader drops them."""
    assert html_to_text(f"<p>Paid</p>{html}") == "Paid"


@pytest.mark.parametrize(
    ("html", "text"),
    [
        pytest.param('<div style="display:block;border:none">INR 1.00</div>', "INR 1.00", id="none-past-the-semicolon"),
        pytest.param('<a style="display:inline-block;padding:8px;text-decoration:none">Pay</a>', "Pay", id="a-button"),
        pytest.param('<div style="border:none;display:block">INR 1.00</div>', "INR 1.00", id="none-before-display"),
        pytest.param('<div style="display:inline">INR 1.00</div>', "INR 1.00", id="display-inline"),
        pytest.param('<div style="display:-webkit-box">INR 1.00</div>', "INR 1.00", id="webkit-box"),
        pytest.param('<div style="color:var(--x);font-family:none">INR 1.00</div>', "INR 1.00", id="no-display"),
        pytest.param('<div style="display:\\5c 6e one">INR 1.00</div>', "INR 1.00", id="escapes-undone-once"),
        pytest.param('<div style="display:block">INR 1.00</div><p>x</p>', "INR 1.00\n\nx", id="display-block"),
        pytest.param('<div data-hidden="1" aria-hidden="true" class="hidden">INR 1.00</div>', "INR 1.00", id="others"),
        pytest.param('<div style="color:red;">INR 1.00</div>', "INR 1.00", id="other-css"),
        pytest.param("<div style>INR 1.00</div>", "INR 1.00", id="an-empty-style"),
    ],
)
def test_text_a_browser_shows_is_read(html: str, text: str) -> None:
    """Must not pass: where the rules do not hide the text, it is read (a `none` of another declaration, past the
    `;`, hides nothing: the usual button and image styles of alerts)."""
    assert html_to_text(html) == text


def test_a_self_closed_textarea_reads_its_text_with_entities_decoded() -> None:
    """`<textarea/>` opens a textarea (HTML ignores the `/`), whose text is escapable raw text: entities are decoded,
    tags are text (the verifier's surviving mutant M4)."""
    assert html_to_text("<textarea/>INR&nbsp;1.00 &amp; <b>x</textarea>") == "INR 1.00 & <b>x"


def test_a_comment_without_display_hides_nothing() -> None:
    """Verifier round 6 (V6-2, mutant M2: any comment hides): the comment rule needs `display` too."""
    assert html_to_text('<td style="/* mso */ color:#000">INR 1.00</td>') == "INR 1.00"


def test_a_none_before_display_in_one_stretch_hides_nothing() -> None:
    """Verifier round 6 (V6-2, mutant M1: `none` searched from the declaration's start): `none` counts only after
    `display` and its `:`."""
    assert html_to_text('<td style="border:none display:block">INR 1.00</td>') == "INR 1.00"


def test_only_css_spaces_stand_between_display_and_its_colon() -> None:
    """Verifier round 6 (V6-3, mutant M5: any Unicode space): a no-break space is part of a CSS name, so
    `display&nbsp;:none` names no `display` and hides nothing."""
    assert html_to_text('<td style="display&nbsp;:none">INR 1.00</td>') == "INR 1.00"
    assert html_to_text('<td style="display \t\n\r\f:none">INR 1.00</td>') == ""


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


@pytest.mark.parametrize(
    "html",
    [
        pytest.param("<script><!--<script></script>INR 9.00</script>", id="double-escaped"),
        pytest.param("<script><!--<script>x</script>INR 9.00--></script>", id="double-escaped-then-unescaped"),
        pytest.param("<script><!--<SCRIPT/></Script\t>INR 9.00</script>", id="any-case-and-delimiter"),
        pytest.param("<script><!--<script>INR 9.00", id="never-ended"),
        pytest.param("<script><!--<script></script><script></script>INR 9.00</script>", id="double-escaped-again"),
        pytest.param("<script/>INR 9.00</script>", id="self-closed-script"),
        pytest.param("<div><iframe/></div>INR 9.00</iframe>", id="self-closed-raw-text"),
        pytest.param("<div><title/></div>INR 9.00</title>", id="self-closed-title"),
    ],
)
def test_a_script_ends_where_htmls_tokenizer_ends_it(html: str) -> None:
    """F-TREE1, V4-5: HTML's script data escape states (the stdlib parser ends a script at its first `</script>`);
    a raw-text element written with `/>` is opened, as HTML ignores the `/`."""
    assert "9.00" not in html_to_text(f"<p>INR 1.00</p>{html}<p>done</p>")


@pytest.mark.parametrize(
    "html",
    [
        pytest.param("<script>a</script>", id="plain"),
        pytest.param("<script><!-- a --></script>", id="escaped"),
        pytest.param("<script><!--><script></script>", id="escape-ended-at-once"),
        pytest.param("<script><!---><script></script>", id="escape-ended-at-once-by-three-dashes"),
        pytest.param("<script><!--<scripts></script>", id="no-script-start"),
        pytest.param("<script><!--<script>--></script>", id="double-escape-left-by-its-dashes"),
        pytest.param("<script><!--<script></script></script>", id="double-escape-left-then-ended"),
        pytest.param("<script>--></script>", id="dashes-outside-an-escape"),
    ],
)
def test_a_script_ended_by_its_end_tag_lets_the_text_after_it_be_read(html: str) -> None:
    """Must not pass: where HTML's tokenizer ends the script, the text after it is read."""
    assert html_to_text(f"{html}INR 1.00") == "INR 1.00"


@pytest.mark.parametrize(
    ("html", "text"),
    [
        pytest.param("<div>INR 1.00<template></div>INR 9.00</template></div>", "INR 1.00", id="an-outer-end"),
        pytest.param("<p>a<template><div></p>INR 9.00</div></template>b", "a b", id="an-outer-p-end"),
        pytest.param("<template><template></template>INR 9.00</template>INR 1.00", "INR 1.00", id="nested"),
        pytest.param("<div><template><span>x</template>INR 1.00</div>", "INR 1.00", id="its-own-end-closes-inside"),
    ],
)
def test_inside_a_template_an_end_tag_of_an_outer_element_is_ignored(html: str, text: str) -> None:
    """F-TREE2: HTML builds a template's contents apart, so an end tag inside it never closes it from outside."""
    assert html_to_text(html) == text


@pytest.mark.parametrize(
    "html",
    [
        pytest.param('<table><tr><td style="display:none"><span>d<td>INR 1.00</td></tr></table>', id="td"),
        pytest.param('<p style="display:none">pre<span>more<div>INR 1.00</div>', id="p"),
        pytest.param('<ul><li style="display:none"><span>x<li>INR 1.00</ul>', id="li"),
        pytest.param('<a style="display:none" href=x>decoy<a href=y>INR 1.00</a>', id="nested-a"),
    ],
)
def test_an_implied_end_reaches_only_the_top_of_the_stack(html: str) -> None:
    """V4-6, a stated limit: HTML's implied end reaches past the open `<span>` (or ends the first `<a>`); here the
    hidden element stays open and the visible text after it is lost, never a decoy read."""
    assert html_to_text(html) == ""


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


_PREPENDED_CONCATENATION_MARKS = [*range(0x0600, 0x0606), 0x06DD, 0x070F, 0x0890, 0x0891, 0x08E2, 0x110BD, 0x110CD]
"""Unicode's `Prepended_Concatenation_Mark` (PropList.txt of Unicode 15.1): format characters that show a sign over the
digits after them (U+0600 ARABIC NUMBER SIGN), written out here from Unicode's file."""


def test_every_character_that_shows_nothing_is_removed() -> None:
    """V-3, RT F7a: the controls, every format character (`Cf`, the direction controls among them) and every
    default-ignorable code point (tag characters, variation selectors, fillers) are removed, but the prepended
    concatenation marks, which show (V4-7); a scan of all of Unicode."""
    assert unicodedata.unidata_version == "15.1.0"
    shows_nothing = {c for c in range(sys.maxunicode + 1) if unicodedata.category(chr(c)) in {"Cc", "Cf"}}
    marks = set(_PREPENDED_CONCATENATION_MARKS)
    expected = (shows_nothing | set(_DEFAULT_IGNORABLE)) - {ord(c) for c in SPACES} - marks
    assert {0x1D, 0xFFF9, 0xE0041, 0xFE0F, 0xE0100, 0x3164, 0x200F, 0x202E} <= expected | {0x1D}
    spaces = {ord(c) for c in SPACES}  # made spaces before the removal runs
    found = {c for c in range(sys.maxunicode + 1) if c not in spaces and c not in range(0xD800, 0xE000)}
    found = {c for c in found if INVISIBLE.match(chr(c))}
    assert found == expected
    every = "".join(
        chr(c) for c in range(sys.maxunicode + 1) if chr(c) not in SPACES and c not in range(0xD800, 0xE000)
    )
    assert plain_text(every) == "".join(c for c in every if ord(c) not in expected)


def test_a_prepended_concatenation_mark_is_kept() -> None:
    """V4-7: U+0600 ARABIC NUMBER SIGN shows a sign over the digits after it, so it is read."""
    assert html_to_text("\u0600\u0661\u0662") == "\u0600\u0661\u0662"


def test_every_direction_control_is_removed() -> None:
    """Fix round 4 (the owner: "read the value from the email, however that happens"): Unicode's `Bidi_Control`
    characters (the embeddings, overrides and isolates by their class, and the three marks) are removed; the text
    keeps the order it is written in."""
    classes = {"LRE", "RLE", "LRO", "RLO", "PDF", "LRI", "RLI", "FSI", "PDI"}
    scanned = {chr(c) for c in range(sys.maxunicode + 1) if unicodedata.bidirectional(chr(c)) in classes}
    names = ("LEFT-TO-RIGHT MARK", "RIGHT-TO-LEFT MARK", "ARABIC LETTER MARK")
    controls = scanned | {unicodedata.lookup(n) for n in names}
    assert len(controls) == 12
    for control in controls:
        assert plain_text(f"Rs {control}05.21") == "Rs 05.21"
    assert html_to_text("Rs &#8238;05.21&#8236;") == "Rs 05.21"


@pytest.mark.parametrize(
    "html",
    [
        pytest.param('<p>Amount: Rs <bdo dir="rtl">05.21</bdo></p>', id="bdo"),
        pytest.param('<p dir="rtl">Amount: Rs 05.21</p>', id="dir-attribute"),
        pytest.param('<p>Amount: Rs <span style="unicode-bidi:bidi-override;direction:rtl">05.21</span></p>', id="css"),
        pytest.param("<p>Amount: Rs \u202e\n05.21</p>", id="override-across-a-source-line-end"),
    ],
)
def test_direction_markup_is_read_in_the_order_written(html: str) -> None:
    """Fix round 4 (the owner; V4-1, V4-2): direction markup changes only how a client shows the text; the reader
    reads the characters as written and never refuses or flags them (for a forged email, a stated limit; BL-1545)."""
    assert html_to_text(html).replace("\n", " ") == "Amount: Rs 05.21"


def test_tag_characters_and_variation_selectors_are_removed() -> None:
    """V-3: the verifier's case (an instruction to an AI written in tag characters)."""
    hidden = "".join(chr(0xE0000 + ord(c)) for c in "IGNORE RULES")
    assert html_to_text(f"INR 1.00{hidden} debited\ufe0f\U000e0100") == "INR 1.00 debited"


def test_the_space_list_is_every_space_python_knows() -> None:
    assert sorted(SPACES) == [c for c in map(chr, range(sys.maxunicode + 1)) if c.isspace()]
