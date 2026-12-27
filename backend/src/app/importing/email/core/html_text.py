"""An email's HTML to the plain text its reader sees, hardened (A-email-import B.6 "HTML to text, hardened"; F-E21).

The stdlib `html.parser` tokenizes (no network, no entity fetching, no script); a flat walk with a stack of open
elements, no recursion, linear time:

- dropped with their contents: `<script>`, `<style>`, `<head>`, `<title>`, `<template>`, `<noscript>`, `<svg>`, and an
  element with the `hidden` attribute or an inline style that hides it: `display:none`, `visibility:hidden` or
  `collapse`, `font-size:0`, `max-height:0`, `opacity:0`, or Outlook's `mso-hide:all` (the hidden "preheader"
  decoys); the style is read after HTML's entities, CSS escapes and CSS comments; one hiding declaration hides, even
  where a later one would show it (a decoy is never kept);
- dropped: comments (Outlook's conditional ones too), processing instructions, declarations and CDATA sections;
- v0.3's layout (`html_extractor.py`, so v0.3 rules see the same text): each text node is set apart by a space (table
  cells too), a block element and `<br>` put a line end before and after themselves, a line end in the source text
  stays one, spaces in a line are collapsed and the line trimmed, runs of empty lines become one;
- HTML's implied ends where a browser would end an element and a decoy could hide behind it: a new `<p>`, `<li>`,
  `<td>`, `<th>`, `<tr>`, `<dt>`, `<dd>` or `<option>` ends the open one of its kind on top of the stack, a block start
  ends an open `<p>` on top, and `<body>` ends an open `<head>`; `/>` on an element that is not void is ignored, as
  HTML ignores it;
- entities decoded once (the parser's `convert_charrefs`); then `plain_text`'s clean-up.

`plain_text` is the clean-up every email text gets, HTML or plain: line ends to LF (CR LF, CR, U+2028 and U+2029),
every other Unicode space to a space, zero-width characters, soft hyphens, direction marks and controls removed, then
v0.3's line rules.

Stated limits: text hidden by a CSS class (a `<style>` rule) is not evaluated, so it stays; so is text hidden by
other inline means (`height:0` with `overflow:hidden`, a colour on its own background, a tiny but non-zero font);
an element hidden but never closed hides the rest of the document; an implied end deeper than the top of the stack
(a cell left open under an open inline element) is not applied, so the hidden element runs on to its parent's end
(text is lost, never a decoy kept)."""

from __future__ import annotations

import re
import sys
from html.parser import HTMLParser
from typing import override

__all__ = ["SPACES", "html_to_text", "plain_text"]

_DROPPED = frozenset({"script", "style", "head", "title", "template", "noscript", "svg"})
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


def _hides(style: str) -> bool:
    """Whether an inline style hides its element (the module's list)."""
    style = _CSS_ESCAPE.sub(_css_unescape, _CSS_COMMENT.sub("", style)).lower()
    for declaration in style.split(";"):
        name, colon, value = declaration.partition(":")
        if not colon:
            continue
        name = "".join(name.split())
        value = "".join(value.split()).removesuffix("!important")
        match name:
            case "display":
                if value == "none":
                    return True
            case "visibility":
                if value in {"hidden", "collapse"}:
                    return True
            case "font-size" | "max-height" | "opacity":
                if _ZERO.fullmatch(value):
                    return True
            case "mso-hide":
                if value == "all":
                    return True
            case _:
                pass
    return False


def _hidden(attrs: list[tuple[str, str | None]]) -> bool:
    return any(name == "hidden" or (name == "style" and value is not None and _hides(value)) for name, value in attrs)


class _Walk(HTMLParser):
    """The flat walk: a stack of open element names, a count per name (so an end tag finds its element in constant
    time), and the stack height at which a dropped element began (None when nothing is being dropped)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.stack: list[str] = []
        self.open: dict[str, int] = {}
        self.dropped_at: int | None = None

    def _push(self, tag: str) -> None:
        self.stack.append(tag)
        self.open[tag] = self.open.get(tag, 0) + 1

    def _pop(self) -> str:
        tag = self.stack.pop()
        self.open[tag] -= 1
        if self.dropped_at is not None and len(self.stack) <= self.dropped_at:
            self.dropped_at = None
        return tag

    def _line_end(self, tag: str) -> None:
        if self.dropped_at is None and tag in _BLOCK:
            self.out.append("\n")

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if (self.stack and self.stack[-1] in _ends(tag)) or (
            tag in _BLOCK and tag not in _VOID and self.stack and self.stack[-1] == "p"
        ):
            self._close_top()
        if tag == "body" and self.open.get("head"):
            self.handle_endtag("head")
        if tag in _VOID:
            self._line_end(tag)
            self._line_end(tag)
            return
        drops = self.dropped_at is None and (tag in _DROPPED or _hidden(attrs))
        if not drops:
            self._line_end(tag)
        self._push(tag)
        if drops:
            self.dropped_at = len(self.stack) - 1

    @override
    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)  # `/>` means nothing on an element that is not void (HTML)

    def _close_top(self) -> None:
        dropping = self.dropped_at is not None
        tag = self._pop()
        if not dropping:
            self._line_end(tag)

    @override
    def handle_endtag(self, tag: str) -> None:
        if not self.open.get(tag):
            return  # no such element open: ignored (`</br>` and stray end tags)
        dropping = self.dropped_at is not None
        while self._pop() != tag:
            pass
        if not dropping:
            self._line_end(tag)

    @override
    def handle_data(self, data: str) -> None:
        if self.dropped_at is None:
            self.out.append(" ")
            self.out.append(data)
            self.out.append(" ")


def html_to_text(html: str) -> str:
    """The text an HTML email shows its reader (the module's rules)."""
    walk = _Walk()
    walk.feed(html)
    walk.close()
    return plain_text("".join(walk.out))


_REMOVED = (
    "\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b\u180c\u180d\u180e\u200b\u200c\u200d\u200e\u200f"
    "\u202a\u202b\u202c\u202d\u202e\u2060\u2061\u2062\u2063\u2064\u2066\u2067\u2068\u2069\u206a\u206b\u206c\u206d"
    "\u206e\u206f\u3164\ufeff\ufff9\ufffa\ufffb"
)
"""Characters that show nothing: soft hyphen, joiners and zero-width spaces, direction marks and isolates, invisible
operators, fillers, the byte order mark."""

_LINE_ENDS = "\r\n\u2028\u2029"
SPACES = (
    "\t\n\x0b\x0c\r\x1c\x1d\x1e\x1f \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009"
    "\u200a\u2028\u2029\u202f\u205f\u3000"
)
"""Every character Python's `str.isspace` knows (a test holds the list to a scan of all of Unicode)."""


_LINE_END = re.compile("\r\n|[" + _LINE_ENDS + "]")
_SPACE = re.compile("[" + "".join(c for c in SPACES if c not in _LINE_ENDS) + "]")
_INVISIBLE = re.compile("[\x00-\x09\x0b-\x1f\x7f-\x9f" + _REMOVED + "]")
"""Controls (but the line end; the other spaces among them are spaces by then) and the characters that show nothing."""
_SPACES = re.compile(r" +")
_EMPTY_LINES = re.compile(r"\n{3,}")


def plain_text(text: str) -> str:
    """An email text's clean-up (the module's docstring): line ends, spaces, invisible characters, v0.3's lines."""
    text = _INVISIBLE.sub("", _SPACE.sub(" ", _LINE_END.sub("\n", text)))
    lines = (_SPACES.sub(" ", line).strip() for line in text.split("\n"))
    return _EMPTY_LINES.sub("\n\n", "\n".join(lines)).strip()
