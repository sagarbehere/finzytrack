"""An email's HTML to its plain text, best effort (A-email-import B.6 "HTML to text"; F-E21; the owner, 2026-12-27,
S1512 fix round 3, Q4: "Simplify: best effort (Rec.)").

`html_to_text(html)` reads every email's HTML; it never refuses one for its markup. It drops what HTML never shows
and what the simple hiding rules below name; everything else is read. It does not model a browser: text hidden by
any other styling (a colour on its own background, a tiny font, an element moved off the page or clipped, a style
sheet's rule) may be read, as in v0.3. Show email shows exactly the text read, so such a decoy is visible in review
(the owner's Q5, "The text as read (Rec.)").

**Dropped, with their contents:** `<script>`, `<style>`, `<template>`, `<head>`, `<title>`, `<iframe>`, `<noembed>`,
`<noframes>`, `<datalist>`, `<rp>` (`DROPPED`: HTML never shows their contents); comments (Outlook's conditional
ones too), processing instructions, the doctype, and `<![CDATA[` and other `<![` sections (a bogus comment to the
first `>`, as HTML reads one).

**Hidden**, by the element's own `hidden` attribute and inline `style` only: `display:none`, the `hidden` attribute
(unless the element's own `display` shows it; `hidden="until-found"` always hides) and an `opacity` of zero or less
hide the element and all inside it; `visibility:hidden` or `collapse` is inherited and undone by `visibility:visible`
inside; a `font-size` of zero hides the text it sizes, undone inside by a size that does not scale it (`14px`,
`small`, a number alone, read as px as quirks mode reads it), not by one that does (`2em`, `150%`). Within one `style`
the last declaration of a property wins, an `!important` one first; CSS comments and escapes are undone first; the
CSS spaces are the five ASCII ones, as CSS reads them (a no-break space does not end `none`). An attribute given twice
keeps its first value, as HTML does.

**The tree** is read best effort, with a stack of open elements and no recursion (linear time): an end tag closes the
nearest open element of its name and every element above it, and is ignored when none is open; `</body>` and
`</html>` are ignored, as HTML reads on after them; `</br>` is a `<br>`; `/>` on an element that is not void is
ignored, as HTML ignores it; a second `<html>` or `<body>` is ignored. HTML's common implied ends are applied to the
elements on top of the stack: a block start ends an open `<p>` (a `<table>` does not: most emails have no doctype,
and in quirks mode a table nests in the paragraph); `<li>`, `<dt>`, `<dd>`, `<option>`, a cell, a row or a table
section ends the open one of its kind and the cells and rows inside it; a heading ends an open heading; text or an
element that cannot stand in `<head>` ends it. Where HTML's tree builder repairs markup in other ways, the text read
may differ from what a client shows (a stated limit).

**Layout** (v0.3's `html_extractor.py`, so v0.3 rules see the same text): each text node is set apart by a space, a
block element and `<br>` put a line end before and after themselves, a line end in the source text stays one, spaces in
a line are collapsed and the line trimmed, runs of empty lines become one; entities are decoded once; then
`plain_text`.

`plain_text` is the clean-up every email text gets, HTML or plain: line ends to LF (CR LF, CR, U+2028 and U+2029),
every other Unicode space to a space, every character that shows nothing removed (`INVISIBLE`), then v0.3's line
rules. **Direction controls are kept** (`DIRECTION_CONTROLS`): the reader flags the ones next to a digit, then removes
them (`mime`)."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import override

__all__ = ["DIRECTION_CONTROLS", "DROPPED", "INVISIBLE", "SPACES", "html_to_text", "plain_text"]

DROPPED = frozenset({"script", "style", "template", "head", "title", "iframe", "noembed", "noframes"}) | frozenset(
    {"datalist", "rp"}
)
"""The elements whose contents HTML never shows."""
_IN_HEAD = frozenset({"head", "title", "meta", "link", "style", "script", "base", "noscript", "template"}) | frozenset(
    {"basefont", "bgsound", "html"}
)
"""What may stand in `<head>`; any other element, or text, ends it."""
_VOID = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source"}) | (
    frozenset({"track", "wbr"})
)
_HEADINGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
_BLOCK = (
    _HEADINGS
    | frozenset({"address", "article", "aside", "blockquote", "br", "center", "dd", "details", "dialog", "dir", "div"})
    | frozenset({"dl", "dt", "fieldset", "figcaption", "figure", "footer", "form", "header", "hgroup", "hr", "li"})
    | frozenset({"main", "menu", "nav", "ol", "p", "pre", "section", "summary", "table", "tr", "ul"})
)
"""What ends a line before and after itself (v0.3's block tags and HTML's other block elements)."""
_CLOSES_P = (_BLOCK - frozenset({"br", "table", "tr"})) | frozenset({"listing", "xmp", "plaintext"})
"""What ends an open `<p>` (a `<table>` does not: in quirks mode it nests in the paragraph)."""
_CELLS = frozenset({"td", "th"})
_ROWS = _CELLS | frozenset({"tr"})
_SECTIONS = _ROWS | frozenset({"thead", "tbody", "tfoot"})


def _ends(tag: str) -> frozenset[str]:
    """The elements a start tag ends while one of them is on top of the stack (HTML's common implied ends)."""
    match tag:
        case "li":
            return frozenset({"li", "p"})
        case "dt" | "dd":
            return frozenset({"dt", "dd", "p"})
        case "option":
            return frozenset({"option"})
        case "td" | "th":
            return _CELLS
        case "tr":
            return _ROWS
        case "thead" | "tbody" | "tfoot":
            return _SECTIONS
        case _ if tag in _HEADINGS:
            return _HEADINGS | frozenset({"p"})
        case _ if tag in _CLOSES_P:
            return frozenset({"p"})
        case _:
            return frozenset()


# --- the inline style, read as CSS reads it, for the few properties that hide -----------------------------------

_CSS_SPACE = " \t\n\r\f"
_CSS_SPACES = re.compile("[ \t\n\r\f]+")
_CSS_COMMENT = re.compile(r"/\*.*?(?:\*/|\Z)", re.DOTALL)
_CSS_ESCAPE = re.compile(r"\\(?:([0-9a-fA-F]{1,6})[ \t\n\r\f]?|(.))", re.DOTALL)
_IMPORTANT = re.compile(r"![ \t\n\r\f]*important[ \t\n\r\f]*\Z", re.IGNORECASE | re.ASCII)
_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?", re.ASCII)
_SCALING = frozenset({"em", "ex", "ch", "%", "cap", "ic", "lh"})
"""The font-size units that scale the parent's size (zero stays zero)."""
_UNITS = _SCALING | frozenset({"px", "pt", "pc", "in", "cm", "mm", "q", "rem", "rlh", "vw", "vh", "vmin", "vmax"})
_SIZE_KEYWORDS = frozenset({"xx-small", "x-small", "small", "medium", "large", "x-large", "xx-large", "xxx-large"})


def _css_unescape(match: re.Match[str]) -> str:
    hex_digits, char = match.group(1), match.group(2)
    if hex_digits is None:
        return char
    code = int(hex_digits, 16)
    return chr(code) if 0 < code <= sys.maxunicode and not 0xD800 <= code <= 0xDFFF else "\ufffd"


def _style(value: str) -> dict[str, str]:
    """An inline style's properties as its cascade leaves them: the last wins, an `!important` one first; names and
    values lower-cased, CSS spaces collapsed. (CSS matches keywords in ASCII only; Python's `lower` gives the same
    answer on every keyword these rules read, which hold no `k` that U+212A could be.)"""
    css = _CSS_ESCAPE.sub(_css_unescape, _CSS_COMMENT.sub(" ", value))
    won: dict[str, tuple[bool, str]] = {}
    for declaration in css.split(";"):
        name, colon, text = declaration.partition(":")
        if not colon:
            continue
        name = name.strip(_CSS_SPACE).lower()
        important = _IMPORTANT.search(text) is not None
        text = _CSS_SPACES.sub(" ", _IMPORTANT.sub("", text).lower()).strip(" ")
        if name not in won or important or not won[name][0]:
            won[name] = (important, text)
    return {name: text for name, (_, text) in won.items()}


def _number(value: str) -> tuple[float, str] | None:
    """A CSS number and its unit (`""` for none), or None."""
    match = _NUMBER.match(value)
    if match is None:
        return None
    return float(match.group()), value[match.end() :]  # not money: a CSS number


def _transparent(value: str | None) -> bool:
    """An opacity of zero or less (a negative one is clamped to zero)."""
    got = _number(value) if value is not None else None
    return got is not None and got[1] in {"", "%"} and got[0] <= 0


def _zero_font(value: str | None, parent: bool) -> bool:
    """Whether the text under a `font-size` has a size of zero: zero gives zero; a size that does not scale the
    parent's gives a size; one that scales it keeps the parent's; what is not a size is ignored, as CSS ignores it."""
    if value is None or value in {"smaller", "larger"}:
        return parent
    if value in _SIZE_KEYWORDS:
        return False
    got = _number(value)
    if got is None or got[0] < 0 or (got[1] and got[1] not in _UNITS):
        return parent
    if got[0] == 0:
        return True
    return parent if got[1] in _SCALING else False


@dataclass(frozen=True, slots=True)
class _Open:
    """One open element and what it gives the text inside it."""

    tag: str
    dropped: bool
    visible: bool
    zero_font: bool


def _hiding(tag: str, attrs: list[tuple[str, str | None]], parent: _Open) -> _Open:
    """What an element gives the text inside it (the module's hiding rules)."""
    attributes: dict[str, str] = {}
    for name, value in attrs:
        attributes.setdefault(name, value or "")  # HTML keeps an attribute's first value
    style = _style(attributes.get("style", ""))
    display = style.get("display")
    hidden = "hidden" in attributes and (display is None or attributes["hidden"].lower() == "until-found")
    dropped = parent.dropped or tag in DROPPED or display == "none" or hidden or _transparent(style.get("opacity"))
    visibility = style.get("visibility")
    visible = visibility == "visible" if visibility in {"visible", "hidden", "collapse"} else parent.visible
    return _Open(tag, dropped, visible, _zero_font(style.get("font-size"), parent.zero_font))


class _Walk(HTMLParser):
    """The flat walk: the stack of open elements, a count per open name (so an end tag finds its element in constant
    time), the `<html>` and `<body>` already seen, the text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._support_cdata = False  # in HTML `<![CDATA[` is a bogus comment (3.13.16's parser reads this flag)
        self.out: list[str] = []
        self.stack: list[_Open] = [_Open("#document", False, True, False)]
        self.open: dict[str, int] = {}
        self.seen: set[str] = set()

    def _pop(self) -> str:
        element = self.stack.pop()
        self.open[element.tag] -= 1
        if element.tag in _BLOCK and not element.dropped:
            self.out.append("\n")
        return element.tag

    def _end_head(self) -> None:
        if self.open.get("head"):
            while self._pop() != "head":
                pass

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in _IN_HEAD:
            self._end_head()
        ends = _ends(tag)
        while len(self.stack) > 1 and self.stack[-1].tag in ends:
            self._pop()
        if tag in {"html", "body"}:
            if tag in self.seen:
                return  # a second one adds its attributes to the first in HTML: not modelled
            self.seen.add(tag)
        element = _hiding(tag, attrs, self.stack[-1])
        line_end = tag in _BLOCK and not element.dropped
        if line_end:
            self.out.append("\n")
        if tag in _VOID:
            if line_end:
                self.out.append("\n")
            return
        self.stack.append(element)
        self.open[tag] = self.open.get(tag, 0) + 1

    @override
    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)  # `/>` means nothing on an element that is not void (HTML)

    @override
    def handle_endtag(self, tag: str) -> None:
        if tag == "br":
            self.handle_starttag("br", [])  # HTML reads `</br>` as `<br>`
            return
        if tag in {"body", "html"} or not self.open.get(tag):
            return  # HTML reads on into the body after `</body>`; an end tag with no element open is ignored
        while self._pop() != tag:
            pass

    @override
    def handle_data(self, data: str) -> None:
        top = self.stack[-1]
        if top.tag == "head" and data.strip(_CSS_SPACE):
            self._end_head()  # text cannot stand in `<head>`: it ends it
            top = self.stack[-1]
        if not top.dropped and top.visible and not top.zero_font:
            self.out.append(" ")
            self.out.append(data)
            self.out.append(" ")


def html_to_text(html: str) -> str:
    """The text of an email's HTML (the module's rules)."""
    walk = _Walk()
    walk.feed(html)
    walk.close()
    return plain_text("".join(walk.out))


DIRECTION_CONTROLS = "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
"""Unicode's `Bidi_Control` characters (a test holds the list to Python's Unicode data): kept by `plain_text` for the
reader's flag (A-email-import B.6)."""

_INVISIBLE_RANGES = (
    "\x00-\x09\x0b-\x1f\x7f-\x9f"
    "\u00ad\u034f\u0600-\u0605\u06dd\u070f\u0890\u0891\u08e2\u115f\u1160\u17b4\u17b5\u180b-\u180f"
    "\u200b-\u200d\u2060-\u2065\u206a-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffb"
    "\U000110bd\U000110cd\U00013430-\U0001343f\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff"
)
INVISIBLE = re.compile("[" + _INVISIBLE_RANGES + "]")
"""Every character that shows nothing: the controls but the line end (the spaces among them are spaces by the time it
runs), every format character (`Cf`) and every default-ignorable code point (Unicode's `Default_Ignorable_Code_Point`:
soft hyphen, joiners, zero-width spaces, fillers, variation selectors, tag characters), but the direction controls.
A test holds it to Python's Unicode data and to Unicode's list."""

_LINE_ENDS = "\r\n\u2028\u2029"
SPACES = (
    "\t\n\x0b\x0c\r\x1c\x1d\x1e\x1f \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009"
    "\u200a\u2028\u2029\u202f\u205f\u3000"
)
"""Every character Python's `str.isspace` knows (a test holds the list to a scan of all of Unicode)."""


_LINE_END = re.compile("\r\n|[" + _LINE_ENDS + "]")
_SPACE = re.compile("[" + "".join(c for c in SPACES if c not in _LINE_ENDS) + "]")
_SPACES = re.compile(r" +")
_EMPTY_LINES = re.compile(r"\n{3,}")


def plain_text(text: str) -> str:
    """An email text's clean-up (the module's docstring): line ends, spaces, invisible characters, v0.3's lines."""
    text = INVISIBLE.sub("", _SPACE.sub(" ", _LINE_END.sub("\n", text)))
    lines = (_SPACES.sub(" ", line).strip() for line in text.split("\n"))
    return _EMPTY_LINES.sub("\n\n", "\n".join(lines)).strip()
