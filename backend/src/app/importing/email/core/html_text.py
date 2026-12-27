"""An email's HTML to the plain text its reader sees, read only from known markup (A-email-import B.6 "HTML to text,
hardened"; F-E21; the owner, 2026-12-27, S1512 fix round 2, Q1: "Read only known markup (Rec.)").

`html_to_text(html)` gives the text, or None when the HTML uses anything outside the lists below; the reader then
answers `unsupported_markup`. A browser's display rules are too large to follow, so such an email is refused rather
than read where its text could differ from what a client shows. The lists are a policy, widened only from evidence
(EM3 measures how many real alerts they refuse).

**Elements** (`ELEMENTS`): `html`, `head`, `body`, `title`, `meta`, `style`; `p`, `div`, `span`, `br`, `hr`,
`center`, `blockquote`, `pre`, `h1`-`h6`, `ul`, `ol`, `li`; `table`, `caption`, `thead`, `tbody`, `tfoot`, `tr`, `td`,
`th`; `a`, `b`, `strong`, `i`, `em`, `u`, `small`, `big`, `font`, `code`, `sup`, `sub`; `img` (its `alt` is not read).
`head`, `title` and `style` show nothing (a `<style>` is read as a style sheet, below).

**Attributes** (`ATTRIBUTES`, and any `aria-*`, `data-*`, `xmlns:*`): presentational and inert ones; `dir` only as
`ltr`; colours (`bgcolor`, `color`) only as `#rgb`, `#rrggbb`, `rgb(r,g,b)` or a named colour of `_NAMED_COLOURS`;
`color`, `face` and `size` only on `<font>` and `<hr>`, `type` only on `<style>`; `hidden` hides. An attribute given
twice refuses (a browser keeps the first).

**Inline CSS** (`style`): the properties and values of `_valid`; a value with `url(`, `calc(`, `var(`, `expression(`,
a backslash or a brace, a negative length, an unknown property or value, or a declaration that does not parse refuses.
Hiding is read by the cascade of the element's own declarations (the last wins, `!important` first): `display:none`,
the `hidden` attribute (unless the element's own `display` shows it) and `opacity:0` hide the element and all inside
it; `visibility:hidden` or `collapse` is inherited and may be undone inside; a `font-size` of zero hides the text it
sizes. On a shown element, `mso-hide:all` (Outlook only), any other opacity and every property that moves, clips,
reorders or reverses text (`position`, `transform`, `float`, `overflow`, `direction`, `unicode-bidi`, `text-shadow`,
...: not on the list) refuse.

**Style sheets** (`<style>`): rules and `@media` blocks only (any other `@` rule refuses), with the inline list's
declarations but `display`, `visibility`, `opacity`, `font-size` and `mso-hide` (which elements a rule reaches is not
evaluated, so these could hide); a colour or background colour in a style sheet may reach any text, so it joins every
text's possible colours.

**What a reader can see:** each shown text is checked: a font size under 6 px refuses (0 hides it); a contrast ratio
under 1.5 between any of its possible colours and any of its possible backgrounds (WCAG's formula; the page white, the
text black, a link `#0000ee` or `#551a8b` unless coloured) refuses.

**Structure:** the stdlib `html.parser` tokenizes (no network, no entity fetching, no script; `<![CDATA[` is a bogus
comment, as HTML reads it); a flat walk with a stack, no recursion, linear time (each open element carries the stack
heights of the nearest formatting, special, cell-scope, list-scope and table element at or below it). The walk reads
only markup whose tree it knows to be HTML's; what HTML would repair refuses: an end tag whose element has a formatting
element open above it (HTML would reopen it), an ordinary element's end tag with a "special" element open above it, a
special element's end tag with a table or cell open above it, a table end tag with another table above it; a `<table>`
in an open `<p>`; text or a non-table element directly in a table or row (HTML moves it); a table's part outside a
table, or a cell outside a row; a heading's end tag while another heading is open (HTML ends any); a table part's end
tag that is not open inside a table (HTML may end an implied row or section); a `<li>` that would end one open deeper;
a nested `<a>`; a second `<html>`, `<head>` or `<body>` start tag, or one after body content; `</br>`; a `style` or
`hidden` on `head`, `title`, `style` or `meta` (a style could show a `<title>`'s raw text). HTML's implied ends are
applied: a new `<p>`, block or list item ends an open `<p>` (a formatting element open above it refuses), a new
`<li>`, cell, row or section ends the one on top, a heading ends a heading on top, text or a body element ends
`<head>`. Comments, Outlook's conditional comments and `<![if]>` sections, processing instructions and the doctype
show nothing.

Layout (v0.3's `html_extractor.py`, so v0.3 rules see the same text): each text node is set apart by a space, a block
element and `<br>` put a line end before and after themselves, a line end in the source text stays one, spaces in a
line are collapsed and the line trimmed, runs of empty lines become one; entities are decoded once; then `plain_text`.

`plain_text` is the clean-up every email text gets, HTML or plain: line ends to LF (CR LF, CR, U+2028 and U+2029),
every other Unicode space to a space, every character that shows nothing removed (`INVISIBLE`), then v0.3's line
rules. **Direction controls are kept** (`DIRECTION_CONTROLS`), for the reader's rule on them.

Stated limits: text in an image is not read; Outlook-only content (`<!--[if mso]>`, which Outlook shows) is not read; a
style sheet's colour is assumed to reach every text; a client's dark mode is not modelled."""

from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import override

__all__ = ["ATTRIBUTES", "DIRECTION_CONTROLS", "ELEMENTS", "INVISIBLE", "SPACES", "html_to_text", "plain_text"]

_HEADINGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
_FORMATTING = frozenset({"a", "b", "strong", "i", "em", "u", "small", "big", "font", "code"})
_INLINE = frozenset({"span", "sup", "sub"})
_TABLE_PARTS = frozenset({"caption", "thead", "tbody", "tfoot", "tr", "td", "th"})
_SPECIAL = (
    _HEADINGS
    | _TABLE_PARTS
    | frozenset({"html", "head", "body", "title", "meta", "style", "p", "div", "br", "hr", "center", "blockquote"})
    | frozenset({"pre", "ul", "ol", "li", "table", "img"})
)
ELEMENTS = _SPECIAL | _FORMATTING | _INLINE
"""The elements read (the module's list); any other refuses."""
_VOID = frozenset({"br", "hr", "img", "meta"})
_NOT_SHOWN = frozenset({"head", "title", "style"})
_IN_HEAD = frozenset({"title", "meta", "style"})
_BLOCK = _HEADINGS | frozenset({"br", "div", "p", "hr", "center", "blockquote", "pre", "ul", "ol", "li", "table", "tr"})
_CLOSES_P = _HEADINGS | frozenset({"p", "div", "hr", "center", "blockquote", "pre", "ul", "ol", "li"})
_CELL_SCOPE = frozenset({"html", "table", "td", "th", "caption"})
"""What ends the scope in which a start tag looks for an open `<p>` (with `ul` and `ol`, for an open `<li>`)."""
_LIST_SCOPE = _CELL_SCOPE | frozenset({"ul", "ol"})
_TABLE_CONTEXT = frozenset({"table", "thead", "tbody", "tfoot", "tr"})
_ROW_PARENTS = frozenset({"table", "tbody", "thead", "tfoot"})
_CELL_PARENTS = frozenset({"tr"})
"""Where each table part may start (after the open cell, row or section on top is ended): HTML adds an implied row or
section where one is missing, which changes nothing read."""

ATTRIBUTES = (
    frozenset({"style", "class", "id", "lang", "title", "align", "valign", "width", "height", "border"})
    | frozenset({"cellpadding", "cellspacing", "bgcolor", "color", "face", "size", "noshade", "href", "target", "rel"})
    | frozenset({"name", "src", "alt", "colspan", "rowspan", "nowrap", "hidden", "role", "dir", "xmlns", "type"})
    | frozenset({"media", "charset", "content", "http-equiv", "bordercolor"})
)
"""The attributes read (the module's list), with any `aria-*`, `data-*` and `xmlns:*`; any other refuses."""
_ATTRIBUTE_PREFIXES = ("aria-", "data-", "xmlns:")

type Rgb = tuple[int, int, int]

_NAMED_COLOURS: tuple[tuple[str, Rgb], ...] = (
    ("black", (0, 0, 0)),
    ("silver", (192, 192, 192)),
    ("gray", (128, 128, 128)),
    ("grey", (128, 128, 128)),
    ("white", (255, 255, 255)),
    ("maroon", (128, 0, 0)),
    ("red", (255, 0, 0)),
    ("purple", (128, 0, 128)),
    ("fuchsia", (255, 0, 255)),
    ("green", (0, 128, 0)),
    ("lime", (0, 255, 0)),
    ("olive", (128, 128, 0)),
    ("yellow", (255, 255, 0)),
    ("navy", (0, 0, 128)),
    ("blue", (0, 0, 255)),
    ("teal", (0, 128, 128)),
    ("aqua", (0, 255, 255)),
    ("orange", (255, 165, 0)),
)
"""HTML 4's sixteen colours, `grey` and `orange`; any other colour name refuses."""

_WHITE: Rgb = (255, 255, 255)
_BLACK: Rgb = (0, 0, 0)
_LINKS: tuple[Rgb, ...] = ((0, 0, 238), (85, 26, 139))
MIN_SIZE = 6.0
"""Text under this size in px (but 0, which hides it) refuses."""
MIN_CONTRAST = 1.5
"""Text under this contrast ratio against its background refuses."""


class _Unsupported(Exception):
    """Markup outside the lists: the walk stops and the email is refused."""


_HEX = re.compile(r"#([0-9a-f]{3}|[0-9a-f]{6})")
_RGB = re.compile(r"rgb\((\d{1,3}),(\d{1,3}),(\d{1,3})\)")


def _colour(value: str) -> Rgb:
    """A colour (`#rgb`, `#rrggbb`, `rgb(r,g,b)`, a named colour), or a refusal."""
    value = value.strip().lower()
    if match := _HEX.fullmatch(value):
        digits = match.group(1)
        if len(digits) == 3:
            digits = "".join(d * 2 for d in digits)
        return int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16)
    if (match := _RGB.fullmatch("".join(value.split()))) and all(int(p) <= 255 for p in match.groups()):
        return int(match.group(1)), int(match.group(2)), int(match.group(3))
    for name, rgb in _NAMED_COLOURS:
        if value == name:
            return rgb
    raise _Unsupported


def _luminance(rgb: Rgb) -> float:
    """WCAG 2's relative luminance."""

    def channel(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: Rgb, b: Rgb) -> float:
    """WCAG 2's contrast ratio of two colours (1 to 21)."""
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


_NUMBER = r"(?:\d+(?:\.\d*)?|\.\d+)"
_LENGTH = re.compile(rf"\+?({_NUMBER})(px|pt|em|rem|%|ex|ch|cm|mm|in|pc)?")
_SIZE_KEYWORDS = (
    ("xx-small", 9.0),
    ("x-small", 10.0),
    ("small", 13.0),
    ("medium", 16.0),
    ("large", 18.0),
    ("x-large", 24.0),
    ("xx-large", 32.0),
)


def _length(value: str) -> bool:
    """A non-negative length (a number without a unit only as 0, as CSS reads one), `auto`, `none` or `normal`."""
    if value in {"auto", "none", "normal"}:
        return True
    match = _LENGTH.fullmatch(value)
    return match is not None and (match.group(2) is not None or float(match.group(1)) == 0)  # not money: a CSS length


def _lengths(value: str, most: int) -> bool:
    words = value.split()
    return 1 <= len(words) <= most and all(_length(w) for w in words)


def _font_size(value: str, parent: float) -> float:
    """The size in px a `font-size` gives, or a refusal."""
    for keyword, size in _SIZE_KEYWORDS:
        if value == keyword:
            return size
    if value == "smaller":
        return parent / 1.2
    if value == "larger":
        return parent * 1.2
    match = _LENGTH.fullmatch(value)
    if match is None:
        raise _Unsupported
    number = float(match.group(1))  # not money: a CSS font size
    match match.group(2):
        case "px":
            return number
        case "pt":
            return number * 4 / 3
        case "em":
            return number * parent
        case "rem":
            return number * 16
        case "%":
            return number * parent / 100
        case None if number == 0:
            return 0.0
        case _:
            raise _Unsupported


_KEYWORDS: tuple[tuple[str, frozenset[str]], ...] = (
    (
        "font-weight",
        frozenset(
            {"normal", "bold", "bolder", "lighter", "100", "200", "300", "400", "500", "600", "700", "800", "900"}
        ),
    ),
    ("font-style", frozenset({"normal", "italic", "oblique"})),
    ("font-variant", frozenset({"normal", "small-caps"})),
    ("text-align", frozenset({"left", "right", "center", "justify", "start", "end"})),
    ("text-transform", frozenset({"none", "uppercase", "lowercase", "capitalize"})),
    ("vertical-align", frozenset({"baseline", "top", "middle", "bottom", "sub", "super", "text-top", "text-bottom"})),
    ("white-space", frozenset({"normal", "nowrap", "pre", "pre-wrap", "pre-line"})),
    ("border-collapse", frozenset({"collapse", "separate"})),
    ("table-layout", frozenset({"auto", "fixed"})),
    ("box-sizing", frozenset({"content-box", "border-box"})),
    ("word-break", frozenset({"normal", "break-all", "keep-all", "break-word"})),
    ("word-wrap", frozenset({"normal", "break-word", "anywhere"})),
    ("overflow-wrap", frozenset({"normal", "break-word", "anywhere"})),
    ("list-style-type", frozenset({"none", "disc", "circle", "square", "decimal"})),
    ("list-style-position", frozenset({"inside", "outside"})),
    ("-webkit-text-size-adjust", frozenset({"none", "auto", "100%"})),
    ("-ms-text-size-adjust", frozenset({"none", "auto", "100%"})),
    (
        "display",
        frozenset({"none", "block", "inline", "inline-block", "table", "table-row", "table-cell", "list-item"})
        | frozenset({"table-row-group", "table-header-group", "table-footer-group"}),
    ),
    ("visibility", frozenset({"visible", "hidden", "collapse"})),
)
"""The properties that take one of a few keywords, and the keywords on the list."""
_BORDER_WORDS = frozenset({"none", "hidden", "solid", "dashed", "dotted", "double", "groove", "ridge", "inset"}) | (
    frozenset({"outset", "thin", "medium", "thick"})
)
_DECORATION_WORDS = frozenset({"none", "underline", "overline", "line-through", "solid", "double", "dotted"})
_FONT_NAMES = re.compile(r"""(?:[a-z0-9 _-]+|'[^']*'|"[^"]*")(?:,(?:[a-z0-9 _-]+|'[^']*'|"[^"]*"))*""")
_SHEET_REFUSED = frozenset({"display", "visibility", "opacity", "font-size", "mso-hide"})
"""Properties a style sheet may not set: which elements a rule reaches is not evaluated, so these could hide."""


def _words(value: str, words: frozenset[str]) -> bool:
    """Each word a keyword of `words`, a length, or a colour (a refusal otherwise)."""
    for word in value.split():
        if word not in words and not _length(word):
            _colour(word)
    return True


def _valid(name: str, value: str) -> bool:
    """Whether a declaration is on the module's list (a bad colour or size refuses here too)."""
    for keyword, values in _KEYWORDS:
        if name == keyword:
            return value in values
    if name.startswith("mso-"):
        return name != "mso-hide" or value == "none"
    if name.startswith(("padding-", "margin-")) and name.count("-") == 1:
        return _lengths(value, 1)
    if name == "border" or (name.startswith("border-") and name not in {"border-radius", "border-spacing"}):
        return _words(value, _BORDER_WORDS)
    match name:
        case "font-family":
            return _FONT_NAMES.fullmatch(value) is not None
        case "color":
            _colour(value)
            return True
        case "background-color" | "background":
            if value != "transparent":
                _colour(value)
            return True
        case "font-size":
            return _font_size(value, 16.0) >= 0
        case "opacity":
            return re.fullmatch(_NUMBER, value) is not None and float(value) in {0.0, 1.0}  # not money: CSS opacity
        case "line-height":
            return re.fullmatch(_NUMBER, value) is not None or _length(value)
        case "letter-spacing" | "word-spacing" | "text-indent":
            return _lengths(value, 1)
        case "border-spacing":
            return _lengths(value, 2)
        case "padding" | "margin" | "border-radius":
            return _lengths(value, 4)
        case "width" | "min-width" | "max-width" | "height" | "min-height" | "max-height":
            return _lengths(value, 1)
        case "text-decoration" | "text-decoration-line":
            return _words(value, _DECORATION_WORDS)
        case _:
            return False


_UNSAFE = re.compile(r"url\(|calc\(|var\(|expression\(|attr\(|env\(|\\|[{}<>]")
_QUOTED = re.compile(r"""'[^']*'|"[^"]*\"""")
_CSS_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_IMPORTANT = re.compile(r"\s*!\s*important\s*$")
_PROPERTY = re.compile(r"-?[a-z][a-z0-9-]*")


def _declarations(css: str) -> list[tuple[str, str, bool]]:
    """`name: value` declarations (lower-cased, spaces collapsed), each with whether it is `!important`; whatever does
    not parse as one refuses (a quote around a `;` or `:`, a lone quote, a backslash, a brace, an open comment)."""
    css = _CSS_COMMENT.sub(" ", css)
    if "/*" in css or _UNSAFE.search(css):
        raise _Unsupported
    quoted = _QUOTED.findall(css)
    if any(";" in q or ":" in q for q in quoted) or re.search("['\"]", _QUOTED.sub("", css)):
        raise _Unsupported
    out: list[tuple[str, str, bool]] = []
    for part in css.split(";"):
        if not part.strip():
            continue
        name, colon, value = part.partition(":")
        name = name.strip().lower()
        if not colon or not _PROPERTY.fullmatch(name):
            raise _Unsupported
        important = _IMPORTANT.search(value) is not None
        value = " ".join(_IMPORTANT.sub("", value).lower().split())
        if not value:
            raise _Unsupported
        out.append((name, value, important))
    return out


def _cascade(declarations: list[tuple[str, str, bool]]) -> dict[str, str]:
    """Each property's value by the cascade within one declaration list: the last wins, `!important` first."""
    won: dict[str, tuple[bool, str]] = {}
    for name, value, important in declarations:
        if name not in won or important or not won[name][0]:
            won[name] = (important, value)
    return {name: value for name, (_, value) in won.items()}


_RULE = re.compile(r"\s*([^{}@;]+)\{([^{}]*)\}")
_MEDIA = re.compile(r"\s*@media\b[^{}@;]*\{")
_CLOSE = re.compile(r"\s*\}")
_END = re.compile(r"\s*\Z")


def _style_sheet(css: str) -> tuple[set[Rgb], set[Rgb]]:
    """A `<style>`'s possible text colours and backgrounds; a rule outside the module's list refuses."""
    css = _CSS_COMMENT.sub(" ", css).replace("<!--", " ").replace("-->", " ")  # the old hiding from old browsers
    colours: set[Rgb] = set()
    backgrounds: set[Rgb] = set()
    at, in_media = 0, False
    while not _END.match(css, at):
        if media := _MEDIA.match(css, at):
            if in_media:
                raise _Unsupported
            in_media, at = True, media.end()
        elif in_media and (close := _CLOSE.match(css, at)):
            in_media, at = False, close.end()
        elif rule := _RULE.match(css, at):
            for name, value in _cascade(_declarations(rule.group(2))).items():
                if name in _SHEET_REFUSED or not _valid(name, value):
                    raise _Unsupported
                if name == "color":
                    colours.add(_colour(value))
                elif name in {"background-color", "background"} and value != "transparent":
                    backgrounds.add(_colour(value))
            at = rule.end()
        else:
            raise _Unsupported
    if in_media:
        raise _Unsupported
    return colours, backgrounds


_FONT_SIZES = (10.0, 13.0, 16.0, 18.0, 24.0, 32.0, 48.0)
"""The px of `<font size>` 1 to 7."""
_HEADING_SIZES = (2.0, 1.5, 1.17, 1.0, 0.83, 0.67)
"""The em of `<h1>` to `<h6>`."""


def _font_attribute(value: str) -> float:
    """A `<font size>` in px (1 to 7, or 3 plus or minus n), or a refusal."""
    match = re.fullmatch(r"\s*([+-]?)(\d)\s*", value)
    if match is None:
        raise _Unsupported
    sign, digit = match.group(1), int(match.group(2))
    size = 3 + digit if sign == "+" else 3 - digit if sign == "-" else digit
    return _FONT_SIZES[min(7, max(1, size)) - 1]


@dataclass(frozen=True, slots=True)
class _Open:
    """One open element: what it gives the text inside it, and the stack heights of the nearest formatting, special,
    cell-scope, list-scope and table element at or below it (-1 for none)."""

    tag: str
    dropped: bool
    visible: bool
    colours: tuple[Rgb, ...]
    background: Rgb
    size: float
    formatting: int
    special: int
    cell: int
    list: int
    table: int


class _Walk(HTMLParser):
    """The flat walk (the module's rules): the stack of open elements, the stack heights of each open element name,
    the style sheets' colours, every shown text's colours and background, the text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._support_cdata = False  # in HTML `<![CDATA[` is a bogus comment (3.13.16's parser reads this flag)
        self.out: list[str] = []
        self.stack: list[_Open] = [_Open("#document", False, True, (_BLACK,), _WHITE, 16.0, -1, -1, -1, -1, -1)]
        self.at: dict[str, list[int]] = {}
        self.sheet_colours: set[Rgb] = set()
        self.sheet_backgrounds: set[Rgb] = set()
        self.seen: set[tuple[tuple[Rgb, ...], Rgb]] = set()
        self.started: set[str] = set()
        self.body_content = False
        self.style: list[str] = []

    def _top(self) -> _Open:
        return self.stack[-1]

    def _height(self, tag: str) -> int:
        heights = self.at.get(tag)
        return heights[-1] if heights else -1

    def _push(self, element: _Open) -> None:
        self.at.setdefault(element.tag, []).append(len(self.stack))
        self.stack.append(element)

    def _pop_to(self, height: int) -> None:
        """The elements from the top down to `height` ended, each visible block leaving its line end."""
        while len(self.stack) > max(height, 1):
            element = self.stack.pop()
            self.at[element.tag].pop()
            if element.tag == "style":
                colours, backgrounds = _style_sheet("".join(self.style))
                self.sheet_colours |= colours
                self.sheet_backgrounds |= backgrounds
                self.style.clear()
            if element.tag in _BLOCK and not element.dropped:
                self.out.append("\n")

    def finish(self) -> None:
        """The elements left open ended (an unclosed style sheet still applies)."""
        self._pop_to(1)

    def _end_top(self) -> None:
        self._pop_to(len(self.stack) - 1)

    def _attributes(self, tag: str, attrs: list[tuple[str, str | None]]) -> dict[str, str]:
        out: dict[str, str] = {}
        for name, value in attrs:
            if name in out or (name not in ATTRIBUTES and not name.startswith(_ATTRIBUTE_PREFIXES)):
                raise _Unsupported
            out[name] = value or ""
        if "dir" in out and out["dir"].strip().lower() != "ltr":
            raise _Unsupported
        if any(name in out for name in ("color", "face", "size", "noshade")) and tag not in {"font", "hr"}:
            raise _Unsupported
        if "type" in out and tag != "style":
            raise _Unsupported
        if tag in _NOT_SHOWN | {"meta"} and ("style" in out or "hidden" in out):
            raise _Unsupported  # a style could show what a browser never shows (a `<title>`'s raw text)
        return out

    def _start(self, tag: str) -> None:
        """HTML's implied ends for a start tag, and the start tags HTML would repair (refused)."""
        if self._top().tag == "head" and tag not in _IN_HEAD:
            self._end_top()
        if tag in {"html", "head", "body"}:
            if (
                tag in self.started
                or self.body_content
                or (tag == "html" and self.started)
                or (tag == "head" and "body" in self.started)
            ):
                raise _Unsupported  # HTML adds a late one's attributes to the element it already has
            self.started.add(tag)
            return
        if tag not in _IN_HEAD:
            self.body_content = True
        top = self._top().tag
        if top in _TABLE_CONTEXT and tag not in _TABLE_PARTS and tag != "style":
            raise _Unsupported  # HTML moves it out of the table
        if tag in _TABLE_PARTS:
            self._table_part(tag)
            return
        if tag == "table" and self._in_scope("p", "cell") >= 0:
            raise _Unsupported  # in quirks mode a table nests in the paragraph; otherwise it ends it
        if tag in _CLOSES_P and (height := self._in_scope("p", "cell")) >= 0:
            if self._top().formatting > height:
                raise _Unsupported  # HTML would reopen the formatting element after the paragraph
            self._pop_to(height)
        if tag == "li" and (height := self._in_scope("li", "list")) >= 0:
            if height != len(self.stack) - 1:
                raise _Unsupported
            self._end_top()
        if tag in _HEADINGS and self._top().tag in _HEADINGS:
            self._end_top()
        if tag == "a" and self._height("a") >= 0:
            raise _Unsupported

    def _in_scope(self, tag: str, scope: str) -> int:
        """The topmost open `tag` with no closer of the scope above it, or -1."""
        height = self._height(tag)
        closer = self._top().cell if scope == "cell" else self._top().list
        return height if height >= 0 and closer < height else -1

    def _table_part(self, tag: str) -> None:
        if tag != "caption" and self._top().tag in {"td", "th"}:
            self._end_top()
        if tag in {"tr", "thead", "tbody", "tfoot"} and self._top().tag == "tr":
            self._end_top()
        if tag in {"thead", "tbody", "tfoot"} and self._top().tag in {"thead", "tbody", "tfoot"}:
            self._end_top()
        parents = _CELL_PARENTS if tag in {"td", "th"} else _ROW_PARENTS if tag == "tr" else frozenset({"table"})
        if self._top().tag not in parents:
            raise _Unsupported

    def _element(self, tag: str, attributes: dict[str, str]) -> _Open:
        """What the element gives the text inside it (the module's CSS rules)."""
        parent = self._top()
        height = len(self.stack)
        style = _cascade(_declarations(attributes.get("style", "")))
        display = style.get("display")
        opacity = style.get("opacity", "1")
        hidden = "hidden" in attributes and (display in {None, "none"} or attributes["hidden"].lower() == "until-found")
        dropped = (
            parent.dropped
            or tag in _NOT_SHOWN
            or display == "none"
            or hidden
            or (re.fullmatch(_NUMBER, opacity) is not None and float(opacity) == 0)  # not money: CSS opacity
        )
        visible, colours, background, size = parent.visible, parent.colours, parent.background, parent.size
        if not dropped:
            for name, value in style.items():
                if not _valid(name, value):
                    raise _Unsupported
            if "visibility" in style:
                visible = style["visibility"] == "visible"
            if tag in _HEADINGS:
                size *= _HEADING_SIZES[int(tag[1]) - 1]
            elif tag in {"small", "sup", "sub"}:
                size /= 1.2
            elif tag == "big":
                size *= 1.2
            if tag == "font" and "size" in attributes:
                size = _font_attribute(attributes["size"])
            if "font-size" in style:
                size = _font_size(style["font-size"], parent.size)
            if tag == "a" and "href" in attributes:
                colours = _LINKS
            if tag == "font" and "color" in attributes:
                colours = (_colour(attributes["color"]),)
            if "color" in style:
                colours = (_colour(style["color"]),)
            if "bgcolor" in attributes:
                background = _colour(attributes["bgcolor"])
            for name in ("background-color", "background"):
                if name in style and style[name] != "transparent":
                    background = _colour(style[name])
        return _Open(
            tag,
            dropped,
            visible,
            colours,
            background,
            size,
            height if tag in _FORMATTING else parent.formatting,
            height if tag in _SPECIAL else parent.special,
            height if tag in _CELL_SCOPE else parent.cell,
            height if tag in _LIST_SCOPE else parent.list,
            height if tag == "table" else parent.table,
        )

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in ELEMENTS:
            raise _Unsupported
        attributes = self._attributes(tag, attrs)
        self._start(tag)
        element = self._element(tag, attributes)
        if tag in _BLOCK and not element.dropped:
            self.out.append("\n")
        if tag in _VOID:
            if tag in _BLOCK and not element.dropped:
                self.out.append("\n")
            return
        self._push(element)

    @override
    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)  # `/>` means nothing on an element that is not void (HTML)

    @override
    def handle_endtag(self, tag: str) -> None:
        if tag not in ELEMENTS or tag == "br":
            raise _Unsupported  # an unknown element, or `</br>`, which HTML reads as `<br>`
        if tag in {"body", "html"}:
            return  # HTML reads on into the body after `</body>` and `</html>`
        if tag in _HEADINGS and max(self._height(h) for h in _HEADINGS) > self._height(tag):
            raise _Unsupported  # HTML ends any open heading for a heading's end tag
        height = self._height(tag)
        if height < 0 and tag in _TABLE_PARTS and self._height("table") >= 0:
            raise _Unsupported  # HTML may have an implied row or section open that this end tag ends
        if height < 0:
            return  # no such element open: HTML ignores the end tag (`</p>` adds an empty paragraph)
        top = self._top()
        if tag == "table" or tag in _TABLE_PARTS:
            ok = top.table <= height
        elif tag in _FORMATTING:
            ok = height == len(self.stack) - 1
        elif tag in _SPECIAL:
            ok = top.formatting < height and top.cell <= height
        else:
            ok = top.formatting < height and top.special < height
        if not ok:
            raise _Unsupported  # HTML would end it otherwise, or not at all
        self._pop_to(height)

    @override
    def handle_data(self, data: str) -> None:
        top = self._top()
        if top.tag == "style":
            self.style.append(data)
            return
        if not data.strip(" \t\n\r\f"):
            if not top.dropped:
                self.out.append(data)
            return
        if top.tag == "head":
            self._end_top()  # text cannot be in <head>: it ends it
            top = self._top()
        if top.tag != "title":
            self.body_content = True
        if top.tag in _TABLE_CONTEXT:
            raise _Unsupported  # HTML moves text out of a table
        if top.dropped or not top.visible or top.size == 0:
            return
        if top.size < MIN_SIZE:
            raise _Unsupported
        self.seen.add((top.colours, top.background))
        self.out.append(" ")
        self.out.append(data)
        self.out.append(" ")

    def readable(self) -> bool:
        """Whether every shown text has its contrast against every background it may have."""
        for colours, background in self.seen:
            for colour in (*colours, *self.sheet_colours):
                for ground in (background, *self.sheet_backgrounds):
                    if contrast(colour, ground) < MIN_CONTRAST:
                        return False
        return True


def html_to_text(html: str) -> str | None:
    """The text an HTML email shows its reader, or None when it uses markup outside the module's lists."""
    walk = _Walk()
    try:
        walk.feed(html)
        walk.close()
        walk.finish()
    except _Unsupported:
        return None
    if not walk.readable():
        return None
    return plain_text("".join(walk.out))


DIRECTION_CONTROLS = "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
"""Unicode's `Bidi_Control` characters (a test holds the list to Python's Unicode data): kept by `plain_text` for the
reader's rule on them (A-email-import B.6)."""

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
