"""An email's HTML to its plain text, best effort (A-email-import B.6 "HTML to text"; F-E21; the owner, 2026-12-27,
S1512 fix round 3, Q4: "Simplify: best effort (Rec.)"; 2026-12-28, fix round 4: "the email reader should simply read
the value from the email, however that happens, and proceed", then "Yes" to the simplest hiding).

`html_to_text(html)` reads every email's HTML; it never refuses one for its markup. It drops what HTML never shows and
what the two simple hiding rules below name; everything else is read. It does not model a browser: text hidden or
reordered by any other markup or styling (`visibility:hidden`, an opacity or a font size of zero, a colour on its own
background, an element moved off the page or clipped, a style sheet's rule, direction markup such as `<bdo dir=rtl>`
or `direction:rtl`) is read, in the order it is written, as in v0.3. Show email shows exactly the text read, so such a
decoy is visible in review (the owner's Q5, "The text as read (Rec.)").

**Dropped, with their contents:** `<script>`, `<style>`, `<template>`, `<head>`, `<title>`, `<iframe>`, `<noembed>`,
`<noframes>`, `<datalist>`, `<rp>` (`DROPPED`: HTML never shows their contents); comments (Outlook's conditional
ones too), processing instructions, the doctype, and `<![CDATA[` and other `<![` sections (a bogus comment to the
first `>`, as HTML reads one). **A script's text ends where HTML's tokenizer ends it** (its escape states: inside
`<!--`, a `<script>` starts a part that the next `</script>` only leaves, so `<script><!--<script></script>x</script>`
is one script), and a raw-text element written `<script/>` opens it, as HTML ignores the `/`. **Inside an open
`<template>`** an end tag of an element opened outside it is ignored (HTML builds a template's contents apart).

**Hidden**, by the element's own attributes only, over-dropping rather than parsing CSS (S1512 fix round 5): an
element with the `hidden` attribute (any value, whatever its `display`), or with a `style` attribute that may set
`display` to none, is dropped with all inside it. A style may set it when, its CSS escapes undone (the parser has
decoded its entities), it holds `display`, CSS spaces, `:`, then `none`, `var(`, `env(` or `attr(` before the next `;`
(a valid `display:none` has only spaces or comments between them), or when it holds a CSS comment (`/*`) and `display`
anywhere. No cascade is read: an earlier or later declaration never undoes this, and `display:block;border:none` does
not hide (the `none` is past the `;`). Over-dropped, in shapes genuine alerts do not write: a `none` or a function
inside a `display` value that CSS rejects (`display:nonesuch`), a `;` inside a string or block, a comment beside
`display`, a second `style` attribute (HTML ignores it).

**`<svg>` and `<math>` are skipped to their matching end tag** (S1512 fix round 6, D54): from the start tag, nothing is
read until the end tag of the same name that a plain count of that name's start and end tags (written inside it)
matches; then reading goes on. A self-closed `<svg/>` or `<math/>` skips nothing. Inside, the walk follows three of
HTML's foreign-content rules: `<![CDATA[` opens a section to `]]>`, no element's text is raw (`<style>`, `<title>`,
`<script>` are plain elements), `/>` closes any element; every other tag but the count's is ignored. **Stated
limits:** HTML's other foreign-content rules are not modelled, so the text read may differ from what a client shows,
either way: an HTML element such as `<p>`, `<div>` or `<table>` inside an `<svg>` leaves it in HTML ("breakout") and
shows, but is skipped here (text lost), and markup HTML reads differently there may let a decoy be read (Low by
policy); an `<svg>` never closed skips the rest of the email; the text of an svg's own `<text>` and of a
`<foreignObject>` is not read.

**The tree** is read best effort, with a stack of open elements and no recursion (linear time): an end tag closes the
nearest open element of its name and every element above it, and is ignored when none is open; `</body>` and
`</html>` are ignored, as HTML reads on after them; `</br>` is a `<br>`; `/>` on an element that is not void is
ignored, as HTML ignores it; a second `<html>` or `<body>` is ignored. HTML's common implied ends are applied to the
elements on top of the stack: a block start ends an open `<p>` (a `<table>` does not: most emails have no doctype,
and in quirks mode a table nests in the paragraph); `<li>`, `<dt>`, `<dd>`, `<option>`, a cell, a row or a table
section ends the open one of its kind and the cells and rows inside it; a heading ends an open heading; text or an
element that cannot stand in `<head>` ends it. **Stated limits:** an implied end reaches only elements on top of the
stack (`<li hidden><span>x<li>y` keeps `y` inside the hidden item: text lost); where HTML's tree builder repairs markup
in other ways (an end tag it ignores under a block, a formatting element it reopens), the text read may differ from
what a client shows, a hidden decoy included; `<select>` options, `<noscript>` in the body, `<textarea>`, the fallback
text of `<object>`, `<video>`, `<audio>` and `<canvas>`, what a closed `<details>` hides behind its summary, a
`<dialog>` without `open`, a `popover` element and the text of a page that has a `<frameset>` are read (a client hides
them); a `<noscript>` in `<head>` is dropped with the head, though a
client with scripts off shows its text.

**Layout** (v0.3's `html_extractor.py`, so v0.3 rules see the same text): each text node is set apart by a space, a
block element and `<br>` put a line end before and after themselves, a line end in the source text stays one, spaces in
a line are collapsed and the line trimmed, runs of empty lines become one; entities are decoded once; then
`plain_text`.

`plain_text` is the clean-up every email text gets, HTML or plain: line ends to LF (CR LF, CR, U+2028 and U+2029),
every other Unicode space to a space, every character that shows nothing removed (`INVISIBLE`, the direction controls
among them), then v0.3's line rules. The text is kept in the order it is written (its logical order): a direction
control or direction markup changes only how a client displays it, never the characters, so the digits read are the
digits written."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import override

__all__ = ["DROPPED", "INVISIBLE", "SPACES", "html_to_text", "plain_text"]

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
_HTML_SPACE = " \t\n\r\f"
_FOREIGN = frozenset({"svg", "math"})
"""What is skipped to its matching end tag: HTML reads inside them by other rules (foreign content)."""
_RAW_TEXT = frozenset({"script", "style", "xmp", "iframe", "noembed", "noframes", "plaintext", "textarea", "title"})
"""The elements whose text HTML's tokenizer reads raw (the stdlib parser's two lists and `<plaintext>`)."""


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


# --- a script's end, as HTML's tokenizer finds it (script data and its escape states) --------------------------------

_END_DELIMITER = r"[\t\n\r\f />]"
_SCRIPT_DATA = re.compile(r"<!--|</script" + _END_DELIMITER, re.IGNORECASE | re.ASCII)
_SCRIPT_ESCAPED = re.compile(r"-->|</?script" + _END_DELIMITER, re.IGNORECASE | re.ASCII)
_SCRIPT_DOUBLE_ESCAPED = re.compile(r"-->|</script" + _END_DELIMITER, re.IGNORECASE | re.ASCII)


def _script_end(raw: str, at: int) -> int:
    """Where a script that starts at `at` ends: the index of the `</script` that ends it, or the end of `raw`. HTML's
    script data states: `<!--` escapes, `-->` unescapes; escaped, `<script` starts a double-escaped part, which
    `</script` (back to escaped) or `-->` (back to data) leaves; `</script` ends the script in data or escaped. One
    forward scan, linear."""
    state = _SCRIPT_DATA
    while (found := state.search(raw, at)) is not None:
        mark = found.group()
        if mark == "-->":
            state, at = _SCRIPT_DATA, found.end()
        elif mark == "<!--":
            state, at = _SCRIPT_ESCAPED, found.start() + 2  # its `--` may end it at once: `<!-->`
        elif state is _SCRIPT_DOUBLE_ESCAPED:
            state, at = _SCRIPT_ESCAPED, found.end()
        elif mark[1] == "/":
            return found.start()
        else:
            state, at = _SCRIPT_DOUBLE_ESCAPED, found.end()
    return len(raw)


# --- the two hiding rules: the `hidden` attribute, and a `display` that may be none --------------------------------

_CSS_ESCAPE = re.compile(r"\\(?:([0-9a-fA-F]{1,6})[ \t\n\r\f]?|(.))", re.DOTALL)
_DISPLAY = re.compile(r"display[ \t\n\r\f]*:", re.IGNORECASE)
_MAY_BE_NONE = re.compile(r"none|var\(|env\(|attr\(", re.IGNORECASE)


def _css_unescape(match: re.Match[str]) -> str:
    hex_digits, char = match.group(1), match.group(2)
    if hex_digits is None:
        return char
    code = int(hex_digits, 16)
    return chr(code) if 0 < code <= sys.maxunicode and not 0xD800 <= code <= 0xDFFF else "\ufffd"


def _style_hides(style: str) -> bool:
    """Whether an inline style may set `display` to none (the module's docstring): over-dropping, never parsed. A
    declaration that hides is `display`, spaces or comments, `:`, spaces or comments, then `none` or a substitution
    function, so without a comment it is a stretch of the style without a `;`; a style with a comment and `display`
    anywhere hides. Split at every `;` (one pass, so linear); entities are decoded by the parser, escapes here."""
    css = _CSS_ESCAPE.sub(_css_unescape, style)
    if "/*" in css:
        return "display" in css.lower()
    for declaration in css.split(";"):
        name = _DISPLAY.search(declaration)
        if name is not None and _MAY_BE_NONE.search(declaration, name.end()) is not None:
            return True
    return False


@dataclass(frozen=True, slots=True)
class _Open:
    """One open element and whether the text inside it is dropped."""

    tag: str
    dropped: bool


def _hides(attrs: list[tuple[str, str | None]]) -> bool:
    """The `hidden` attribute, whatever its value and whatever the style says, or any `style` attribute that may
    set `display` to none (a second `style` too, which HTML ignores: over-dropping)."""
    return any(name == "hidden" or (name == "style" and _style_hides(value or "")) for name, value in attrs)


class _Walk(HTMLParser):
    """The flat walk: the stack of open elements, a count per open name for each open `<template>` and the document
    (so an end tag finds its element in constant time and never reaches past a template), the `<html>` and `<body>`
    already seen, the text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._support_cdata = False  # in HTML `<![CDATA[` is a bogus comment (3.13.16's parser reads this flag)
        self.out: list[str] = []
        self.stack: list[_Open] = [_Open("#document", False)]
        self.open: list[dict[str, int]] = [{}]
        self.seen: set[str] = set()
        self.foreign: str | None = None
        """The `svg` or `math` being skipped, if any (the module's docstring), and its open count."""
        self.depth = 0

    def _pop(self) -> str:
        element = self.stack.pop()
        if element.tag == "template":
            self.open.pop()
        self.open[-1][element.tag] -= 1
        if element.tag in _BLOCK and not element.dropped:
            self.out.append("\n")
        return element.tag

    def _end_head(self) -> None:
        if self.open[-1].get("head"):
            while self._pop() != "head":
                pass

    @override
    def parse_starttag(self, i: int) -> int:
        end = super().parse_starttag(i)
        if end >= 0 and self.foreign is not None:
            self.clear_cdata_mode()  # in foreign content no element's text is raw, and `/>` closes any element
            return end
        if end >= 0 and self.cdata_elem == "script":
            return _script_end(self.rawdata, end)  # the parser then ends the script at the `</script` found
        return end

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.foreign is not None:
            if tag == self.foreign:
                self.depth += 1
            return
        if tag not in _IN_HEAD:
            self._end_head()
        ends = _ends(tag)
        while len(self.stack) > 1 and self.stack[-1].tag in ends:
            self._pop()
        if tag in {"html", "body"}:
            if tag in self.seen:
                return  # a second one adds its attributes to the first in HTML: not modelled
            self.seen.add(tag)
        if tag in _FOREIGN:
            self.foreign, self.depth = tag, 1  # skipped to its matching end tag (the module's docstring)
            self._set_support_cdata(True)  # in foreign content `<![CDATA[` opens a section to `]]>`
            return
        parent = self.stack[-1]
        element = _Open(tag, parent.dropped or tag in DROPPED or _hides(attrs))
        line_end = tag in _BLOCK and not element.dropped
        if line_end:
            self.out.append("\n")
        if tag in _VOID:
            if line_end:
                self.out.append("\n")
            return
        self.stack.append(element)
        self.open[-1][tag] = self.open[-1].get(tag, 0) + 1
        if tag == "template":
            self.open.append({})

    @override
    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _FOREIGN:
            self._end_head()  # `<svg/>` skips nothing, inside a skipped one too; it cannot stand in `<head>`
            return
        self.handle_starttag(tag, attrs)  # `/>` means nothing on an element that is not void (HTML)
        if tag in _RAW_TEXT:
            self.set_cdata_mode(tag, escapable=tag in {"textarea", "title"})  # its text is raw, as after `<tag>`

    @override
    def handle_endtag(self, tag: str) -> None:
        if self.foreign is not None:
            if tag == self.foreign:
                self.depth -= 1
                if self.depth == 0:
                    self.foreign = None
                    self._set_support_cdata(False)  # in HTML `<![CDATA[` is a bogus comment again
            return
        if tag == "br":
            self.handle_starttag("br", [])  # HTML reads `</br>` as `<br>`
            return
        if tag == "template" and len(self.open) > 1:
            while self._pop() != "template":
                pass
            return
        if tag in {"body", "html"} or not self.open[-1].get(tag):
            return  # after `</body>` HTML reads on; no element open (inside the template): ignored
        while self._pop() != tag:
            pass

    @override
    def handle_data(self, data: str) -> None:
        if self.foreign is not None:
            return  # inside a skipped `svg` or `math`
        top = self.stack[-1]
        if top.tag == "head" and data.strip(_HTML_SPACE):
            self._end_head()  # text cannot stand in `<head>`: it ends it
            top = self.stack[-1]
        if not top.dropped:
            self.out.append(" ")
            self.out.append(data)
            self.out.append(" ")


def html_to_text(html: str) -> str:
    """The text of an email's HTML (the module's rules)."""
    walk = _Walk()
    walk.feed(html)
    walk.close()
    return plain_text("".join(walk.out))


_INVISIBLE_RANGES = (
    "\x00-\x09\x0b-\x1f\x7f-\x9f"
    "\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f"
    "\u200b-\u200f\u202a-\u202e\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffb"
    "\U00013430-\U0001343f\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff"
)
INVISIBLE = re.compile("[" + _INVISIBLE_RANGES + "]")
"""Every character that shows nothing: the controls but the line end (the spaces among them are spaces by the time it
runs), every format character (`Cf`), the twelve direction controls among them, and every default-ignorable code point
(Unicode's `Default_Ignorable_Code_Point`: soft hyphen, joiners, zero-width spaces, fillers, variation selectors, tag
characters). Not the thirteen prepended concatenation marks (`Cf`, such as U+0600 ARABIC NUMBER SIGN): they show a sign
over the digits after them. Not U+2800 BRAILLE PATTERN BLANK either: a visible pattern character (`So`), kept. A test
holds it to Python's Unicode data and to Unicode's lists."""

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
