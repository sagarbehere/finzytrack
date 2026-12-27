"""An email's HTML to the plain text its reader sees, hardened (A-email-import B.6 "HTML to text, hardened"; F-E21).

The promise: **text is lost, never a decoy kept.** Where the walk cannot be sure an element ended where a browser
ends it, the element stays open, so hidden text stays hidden (journal S1512, fix round 1).

The stdlib `html.parser` tokenizes (no network, no entity fetching, no script; `<![CDATA[` in HTML is a bogus comment
that ends at the first `>`, as a browser reads it); a flat walk with a stack of open elements, no recursion, linear
time (an end tag finds its element, and what lies open above it, in constant time):

- dropped with their contents: `<script>`, `<style>`, `<head>`, `<title>`, `<template>`, `<noscript>`, `<svg>` and
  `<math>`; what a mail client never shows: `<iframe>`, `<noembed>`, `<noframes>`, `<object>`, `<video>`, `<audio>`,
  `<canvas>`, `<datalist>`, `<select>` with all its options, `<textarea>`, `<rp>`, a `<dialog>` without `open`, and a
  `<details>` without `open` but for its first `<summary>`; and an element with the `hidden` attribute or an inline
  style that hides it: `display:none`, `visibility:hidden` or `collapse`, `content-visibility:hidden`, `font-size:0`
  (or a zero size in the `font` shorthand), `max-height:0`, `opacity:0`, or Outlook's `mso-hide:all` (the "preheader"
  decoys); the style is read after HTML's entities, CSS escapes and CSS comments; one hiding declaration hides, even
  where a later one would show it;
- dropped: comments (Outlook's conditional ones too), processing instructions, declarations and CDATA sections;
- v0.3's layout (`html_extractor.py`, so v0.3 rules see the same text): each text node is set apart by a space (table
  cells too), a block element and `<br>` put a line end before and after themselves, a line end in the source text
  stays one, spaces in a line are collapsed and the line trimmed, runs of empty lines become one;
- where elements end, as HTML's tree builder ends them wherever a decoy could hide behind a difference:
  - a new `<p>`, `<li>`, `<td>`, `<th>`, `<tr>`, `<dt>`, `<dd>` or `<option>` ends the open one of its kind on top
    of the stack; a start tag that closes a paragraph in both of HTML's modes ends an open `<p>` in button scope with
    what is open above it (never `<table>`: in quirks mode, the mode of an email without a doctype, a table nests in
    the paragraph); a start tag or text that cannot be in `<head>` ends it; a table's part outside a table is ignored
    with its attributes, as HTML ignores it;
  - an end tag ends its element only where HTML does: the end tag of an ordinary element is ignored while a
    "special" element (`<div>`, `<p>`, `<td>`, ...) is open above it; the end tag of a special element is ignored
    while its scope is closed by an element open above it (a cell, a table, an object); the end tag of a formatting
    element (`<b>`, `<font>`, `<i>`, ...) is ignored while a special element is open above it (HTML's adoption agency
    would move it); `</body>` and `</html>` end nothing (HTML reads on into the body); a `<body>` or `<html>` start
    tag that hides drops the whole text (HTML adds its attributes to the one body);
  - **a hidden element ends only by its own end tag or an implied end of its own**: an end tag (or a closed paragraph)
    that would end a hidden element open above its own element is ignored, so a difference between this walk's stack
    and the browser's (a formatting element HTML reopens around the text after it, an element HTML closed earlier)
    can lose text but never show a hidden one;
  - a `<script>` whose end tag HTML reads as script text (the double-escaped state, `<!--<script>`) and an `<svg>`
    or `<math>` that HTML may leave before this walk does (an HTML element, a raw-text element, an integration point,
    a CDATA section, `</p>` or `</br>` inside it) drop the rest of the document; MathML's and SVG's special names are
    special only inside `<svg>` and `<math>`, where `<![CDATA[` is a CDATA section;
  - `/>` on an element that is not void is ignored, as HTML ignores it;
- entities decoded once (the parser's `convert_charrefs`); then `plain_text`'s clean-up.

`plain_text` is the clean-up every email text gets, HTML or plain: line ends to LF (CR LF, CR, U+2028 and U+2029),
every other Unicode space to a space, every character that shows nothing removed (`INVISIBLE`: the controls, every
format character and every default-ignorable code point: zero-width characters, soft hyphens, tag characters,
variation selectors, fillers), then v0.3's line rules. **Direction controls are kept** (`DIRECTION_CONTROLS`): they can
reorder what an amount reads, so the reader refuses an email that holds one rather than remove them silently.

Stated limits (text is lost, never a decoy kept): text hidden by a CSS class (a `<style>` rule) is not evaluated, so it
stays; so is text hidden by other inline means (`height:0` with `overflow:hidden`, a position off the screen, a
`transform` or `clip` to nothing, a colour on its own background, a tiny but non-zero font or opacity). Dropped though
a client may show it: the rest of the document after a hidden element never closed; a hidden element's run to its
parent's end where its implied end lies deeper than the top of the stack; the text after an end tag that HTML
applies to an element with a hidden one open inside it (`<div><span hidden>x</div>y` loses `y`); text inside
`<svg>`, `<math>`, `<noscript>`, `<select>`, `<textarea>`; an image's `alt`; text HTML moves out of a hidden table; an
element whose first `style` shows it and a second hides it."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import override

__all__ = ["DIRECTION_CONTROLS", "INVISIBLE", "SPACES", "html_to_text", "plain_text"]

_DROPPED = frozenset(
    {
        "script",
        "style",
        "head",
        "title",
        "template",
        "noscript",
        "svg",
        "math",
        "iframe",
        "noembed",
        "noframes",
        "object",
        "video",
        "audio",
        "canvas",
        "datalist",
        "select",
        "textarea",
        "rp",
    }
)
"""Dropped with their contents: never shown, or shown by a mail client only where it cannot show the element."""
_FOREIGN = frozenset({"svg", "math"})
_VOID = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
)
_BLOCK = frozenset(
    {
        "address",
        "article",
        "aside",
        "blockquote",
        "br",
        "center",
        "dd",
        "div",
        "dl",
        "dt",
        "fieldset",
        "figcaption",
        "figure",
        "footer",
        "form",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "main",
        "nav",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "tr",
        "ul",
    }
)
_HEADINGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
_CLOSES_P = _HEADINGS | frozenset(
    {
        "address",
        "article",
        "aside",
        "blockquote",
        "center",
        "details",
        "dialog",
        "dir",
        "div",
        "dl",
        "dd",
        "dt",
        "fieldset",
        "figcaption",
        "figure",
        "footer",
        "form",
        "header",
        "hgroup",
        "hr",
        "li",
        "listing",
        "main",
        "menu",
        "nav",
        "ol",
        "p",
        "plaintext",
        "pre",
        "search",
        "section",
        "summary",
        "ul",
        "xmp",
    }
)
"""Start tags that end an open `<p>` in both of HTML's modes (`<table>` is not one: in quirks mode it nests)."""
_IN_HEAD = frozenset(
    {"base", "basefont", "bgsound", "link", "meta", "title", "noscript", "noframes", "style", "script", "template"}
)
_SCOPE = frozenset({"applet", "caption", "html", "table", "td", "th", "marquee", "object", "template"})
"""HTML's "has an element in scope" closers among HTML elements."""
_FOREIGN_SPECIAL = frozenset({"mi", "mo", "mn", "ms", "mtext", "annotation-xml", "foreignobject", "desc", "title"})
"""MathML's and SVG's special elements, which also close every scope but a table's: only inside `<svg>` or `<math>`
(an HTML element of the name, outside them, is an ordinary one)."""
_TABLE_SCOPE = frozenset({"html", "table", "template"})
_TABLE_PARTS = frozenset({"table", "tbody", "thead", "tfoot", "tr", "td", "th", "caption"})
_SPECIAL = (
    _SCOPE
    | _HEADINGS
    | frozenset(
        {
            "address",
            "area",
            "article",
            "aside",
            "base",
            "basefont",
            "bgsound",
            "blockquote",
            "body",
            "br",
            "button",
            "center",
            "col",
            "colgroup",
            "dd",
            "details",
            "dir",
            "div",
            "dl",
            "dt",
            "embed",
            "fieldset",
            "figcaption",
            "figure",
            "footer",
            "form",
            "frame",
            "frameset",
            "head",
            "header",
            "hgroup",
            "hr",
            "iframe",
            "img",
            "input",
            "keygen",
            "li",
            "link",
            "listing",
            "main",
            "menu",
            "meta",
            "nav",
            "noembed",
            "noframes",
            "noscript",
            "ol",
            "p",
            "param",
            "plaintext",
            "pre",
            "script",
            "search",
            "section",
            "select",
            "source",
            "style",
            "summary",
            "tbody",
            "textarea",
            "tfoot",
            "thead",
            "tr",
            "track",
            "ul",
            "wbr",
            "xmp",
        }
    )
)
"""HTML's "special" HTML elements (the parsing spec's list)."""
_FORMATTING = frozenset(
    {"a", "b", "big", "code", "em", "font", "i", "nobr", "s", "small", "strike", "strong", "tt", "u"}
)
_FOREIGN_DOUBT = (
    _HEADINGS
    | frozenset(
        {
            "b",
            "big",
            "blockquote",
            "body",
            "br",
            "center",
            "code",
            "dd",
            "div",
            "dl",
            "dt",
            "em",
            "embed",
            "font",
            "head",
            "hr",
            "i",
            "img",
            "li",
            "listing",
            "menu",
            "meta",
            "nobr",
            "ol",
            "p",
            "pre",
            "ruby",
            "s",
            "small",
            "span",
            "strong",
            "strike",
            "sub",
            "sup",
            "table",
            "tt",
            "u",
            "ul",
            "var",
            "script",
            "style",
            "xmp",
            "iframe",
            "noembed",
            "noframes",
            "textarea",
            "title",
            "plaintext",
        }
    )
    | _FOREIGN_SPECIAL
)
"""Inside `<svg>` or `<math>`: HTML's breakout tags (which leave the foreign element), the elements this tokenizer
reads as raw text where HTML reads markup, and the integration points (where HTML is read inside): after one, where
HTML left the foreign element is not known here."""


def _ends(tag: str) -> frozenset[str]:
    """The open elements a start tag ends when one is on top of the stack (HTML's implied end tags)."""
    match tag:
        case "p" | "li" | "option":
            return frozenset({tag})
        case "td" | "th":
            return frozenset({"td", "th"})
        case "tr":
            return frozenset({"tr", "td", "th"})
        case "dt" | "dd":
            return frozenset({"dt", "dd"})
        case _:
            return frozenset()


_CSS_COMMENT = re.compile(r"/\*.*?(?:\*/|$)", re.DOTALL)
_CSS_ESCAPE = re.compile(r"\\(?:([0-9a-fA-F]{1,6})[ \t\r\n\f]?|(.))", re.DOTALL)
_ZERO = re.compile(r"[+-]?(?:0+(?:\.0*)?|\.0+)(?:[a-z]+|%)?")
"""A CSS length or number that is zero (`0`, `0px`, `0.0em`, `.0pt`, `-0`, `0%`)."""


def _css_unescape(match: re.Match[str]) -> str:
    hex_digits, char = match.group(1), match.group(2)
    if hex_digits is None:
        return char
    code = int(hex_digits, 16)
    return chr(code) if 0 < code <= sys.maxunicode and not 0xD800 <= code <= 0xDFFF else "\ufffd"


def _zero_font(value: str) -> bool:
    """Whether a `font` shorthand gives a zero size: one of its words (a size, or a size/line-height) is zero."""
    return any(_ZERO.fullmatch(word.partition("/")[0]) for word in value.replace("!important", " ").split())


def _hides(style: str) -> bool:
    """Whether an inline style hides its element (the module's list)."""
    style = _CSS_ESCAPE.sub(_css_unescape, _CSS_COMMENT.sub("", style)).lower()
    for declaration in style.split(";"):
        name, colon, written = declaration.partition(":")
        if not colon:
            continue
        name = "".join(name.split())
        value = "".join(written.split()).removesuffix("!important")
        match name:
            case "display":
                if value == "none":
                    return True
            case "visibility":
                if value in {"hidden", "collapse"}:
                    return True
            case "content-visibility":
                if value == "hidden":
                    return True
            case "font-size" | "max-height" | "opacity":
                if _ZERO.fullmatch(value):
                    return True
            case "font":
                if _zero_font(written):
                    return True
            case "mso-hide":
                if value == "all":
                    return True
            case _:
                pass
    return False


def _hidden(attrs: list[tuple[str, str | None]]) -> bool:
    """Whether an element's attributes hide it: `hidden`, or an inline style that hides."""
    return any(name == "hidden" or (name == "style" and value is not None and _hides(value)) for name, value in attrs)


def _closed(tag: str, attrs: list[tuple[str, str | None]]) -> bool:
    """A `<dialog>` or `<details>` without `open` (a closed details still shows its first summary)."""
    return tag in {"dialog", "details"} and all(name != "open" for name, _ in attrs)


@dataclass(slots=True)
class _Open:
    """One open element: whether its content is dropped, whether it hides itself, whether the content around it is
    dropped (`outer`, which a closed `<details>` gives its first `<summary>`), and the stack heights of the nearest
    special element and scope closers at or below it, so an end tag is checked in constant time."""

    tag: str
    drops: bool
    hides: bool
    outer: bool
    summary_due: bool
    special: int
    scope: int
    list_scope: int
    button_scope: int
    table_scope: int
    hider: int
    """The stack height of the nearest element at or below it that hides itself (-1 when none)."""


_ESCAPES = re.compile(r"<!--|-->|<script[\t\n\f\r />]|</script[\t\n\f\r />]")


def _double_escaped(script: str) -> bool:
    """Whether HTML's tokenizer is in a script's double-escaped state at its end, so that its end tag is script text:
    `<!--` escapes, `<script` inside that double-escapes, `</script` steps back, `-->` ends both."""
    escaped = double = False
    text = script.lower()
    for match in _ESCAPES.finditer(text):
        mark = match.group()
        if mark == "<!--":
            if not escaped:
                at = match.end()
                while at < len(text) and text[at] == "-":
                    at += 1
                escaped = not text.startswith(">", at)  # `<!-->` and `<!--->` end at once
        elif mark == "-->":
            escaped = double = False
        elif mark.startswith("</"):
            double = False
        elif escaped:
            double = True
    return double


class _Walk(HTMLParser):
    """The flat walk: the stack of open elements, the stack heights of each open element name, and whether the rest of
    the document is dropped."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        # In HTML `<![CDATA[` is a bogus comment (the parsing spec); 3.13.16's parser reads this flag.
        self._support_cdata = False
        self.out: list[str] = []
        self.stack: list[_Open] = []
        self.at: dict[str, list[int]] = {}
        self.foreign = 0
        self.foreign_doubt = False
        self.script: list[str] = []
        self.rest_dropped = False

    def _dropping(self) -> bool:
        return self.rest_dropped or (bool(self.stack) and self.stack[-1].drops)

    def _top(self) -> str | None:
        return self.stack[-1].tag if self.stack else None

    def _line_end(self, tag: str) -> None:
        if tag in _BLOCK and not self._dropping():
            self.out.append("\n")

    def _push(self, tag: str, hides: bool, *, summary_due: bool = False) -> None:
        below = self.stack[-1] if self.stack else None
        height = len(self.stack)
        foreign = self.foreign > 0
        special = tag in (_FOREIGN_SPECIAL if foreign else _SPECIAL)
        closes = tag in (_FOREIGN_SPECIAL if foreign else _SCOPE)
        outer = below is not None and below.drops
        if tag == "summary" and below is not None and below.summary_due:
            below.summary_due = False
            outer = below.outer

        def nearest(here: bool, previous: int | None) -> int:
            return height if here else -1 if previous is None else previous

        self.stack.append(
            _Open(
                tag=tag,
                drops=outer or hides,
                hides=hides,
                outer=outer,
                summary_due=summary_due,
                special=nearest(special, below and below.special),
                scope=nearest(closes, below and below.scope),
                list_scope=nearest(closes or (not foreign and tag in {"ol", "ul"}), below and below.list_scope),
                button_scope=nearest(closes or (not foreign and tag == "button"), below and below.button_scope),
                table_scope=nearest(not foreign and tag in _TABLE_SCOPE, below and below.table_scope),
                hider=nearest(hides, below and below.hider),
            )
        )
        self.at.setdefault(tag, []).append(height)
        if tag in _FOREIGN:
            self.foreign += 1
            self._support_cdata = True  # inside `<svg>` and `<math>`, `<![CDATA[` is a CDATA section

    def _pop(self) -> _Open:
        """The top element popped."""
        element = self.stack.pop()
        heights = self.at[element.tag]
        heights.pop()
        if not heights:
            del self.at[element.tag]
        if element.tag in _FOREIGN:
            self.foreign -= 1
            if self.foreign_doubt:
                self.rest_dropped = True
            if not self.foreign:
                self.foreign_doubt = False
                self._support_cdata = False
        if element.tag == "script":
            if _double_escaped("".join(self.script)):
                self.rest_dropped = True
            self.script.clear()
        return element

    def _pop_to(self, height: int) -> None:
        """The elements from the top down to `height` popped, each visible block leaving its line end."""
        while len(self.stack) > height:
            element = self._pop()
            if element.tag in _BLOCK and not element.drops and not self.rest_dropped:
                self.out.append("\n")

    def _end_top(self) -> None:
        """An implied end of the element on top."""
        self._pop_to(len(self.stack) - 1)

    def _close_p(self) -> None:
        """HTML's "close a p element" for a start tag that ends a paragraph: an open `<p>` in button scope ends, with
        what is open above it, unless an element above it hides itself (the walk never ends a hidden element but by
        its own end; text is lost, never a decoy kept)."""
        heights = self.at.get("p")
        if heights:
            top = self.stack[-1]
            if top.button_scope <= heights[-1] and top.hider <= heights[-1]:
                self._pop_to(heights[-1])

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.rest_dropped:
            return
        if tag in {"html", "body"} and _hidden(attrs):
            self.out.clear()  # HTML adds the attributes to the one body: everything is hidden
            self.rest_dropped = True
            return
        if self.foreign and tag in _FOREIGN_DOUBT:
            self.foreign_doubt = True
        if self._top() == "head" and tag not in _IN_HEAD:
            self._end_top()
        if tag in _TABLE_PARTS - {"table"} | {"col", "colgroup"} and "table" not in self.at:
            return  # HTML ignores a table's part outside a table, its attributes too
        if self._top() in _ends(tag):
            self._end_top()
        if tag in _CLOSES_P:
            self._close_p()
        if tag in _VOID:
            self._line_end(tag)
            self._line_end(tag)
            return
        by_attributes = _hidden(attrs)
        closed = _closed(tag, attrs)
        hides = tag in _DROPPED or by_attributes or closed
        if not (hides or self._dropping()):
            self._line_end(tag)
        self._push(tag, hides, summary_due=tag == "details" and closed and not by_attributes)

    @override
    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)  # `/>` means nothing on an element that is not void (HTML)

    def _ends_here(self, tag: str, height: int) -> bool:
        """Whether HTML ends the open `tag` at stack height `height` for its end tag (the module's rules)."""
        top = self.stack[-1]
        if height == len(self.stack) - 1:
            return True
        if tag in _FORMATTING or self.stack[height].special != height:
            return top.special < height
        if tag in _TABLE_PARTS:
            closer = top.table_scope
        elif tag == "li":
            closer = top.list_scope
        elif tag == "p":
            closer = top.button_scope
        else:
            closer = top.scope
        return closer <= height

    @override
    def handle_endtag(self, tag: str) -> None:
        if self.rest_dropped or tag in {"body", "html"}:
            return  # HTML reads on into the body after `</body>` and `</html>`
        if self.foreign and tag in {"p", "br"}:
            self.foreign_doubt = True  # HTML leaves the foreign element for these
        heights = self.at.get(tag)
        if not heights:
            return  # no such element open: ignored (`</br>` and stray end tags)
        height = heights[-1]
        if (tag == "head" and self._top() != "head") or not self._ends_here(tag, height):
            return
        if self.stack[-1].hider > height:
            return  # an element above it hides itself: the walk never ends a hidden element but by its own end
        self._pop_to(height)

    @override
    def unknown_decl(self, data: str) -> None:
        if self.foreign:
            self.foreign_doubt = True  # a CDATA section, which HTML reads as a comment in an integration point

    @override
    def handle_data(self, data: str) -> None:
        if self.rest_dropped:
            return
        top = self._top()
        if top == "script":
            self.script.append(data)
        elif top == "head" and data.strip(" \t\n\r\f"):
            self._end_top()  # text cannot be in <head>: it ends it
        if not self._dropping():
            self.out.append(" ")
            self.out.append(data)
            self.out.append(" ")


def html_to_text(html: str) -> str:
    """The text an HTML email shows its reader (the module's rules)."""
    walk = _Walk()
    walk.feed(html)
    walk.close()
    return plain_text("".join(walk.out))


DIRECTION_CONTROLS = "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
"""Unicode's `Bidi_Control` characters: marks, embeddings, overrides and isolates (a test holds the list to Python's
Unicode data). Kept by `plain_text`: they can make `12.50` read as `05.21`, so the reader refuses an email holding
one (`direction_controls`) rather than remove them silently."""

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
