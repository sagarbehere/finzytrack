"""The charsets an email may name: the labels of the WHATWG Encoding Standard, the one a mail client's HTML engine
reads (A-email-import B.6; S1512 fix round 2, V2-4), each with the Python codec that decodes its encoding.

A label is matched after ASCII spaces are stripped and letters lower-cased, as the standard matches it. Not here, so
`unknown_charset`: every name the standard does not label (`utf-7`, `hz`, `cp037`, `rot13`, ...: a client cannot
decode them, so it shows other text than Python would read), the labels of its replacement encoding (which shows one
U+FFFD), and `x-user-defined`. The table was taken from Chromium 1248, which accepted these 221 labels of 724
candidates (`new TextDecoder(label).encoding`, S1512 fix round 2, scratch); the codec of each encoding is the one whose
decoding the standard's matches (GBK reads as gb18030, Big5 with HKSCS, EUC-KR as windows-949, Shift_JIS as
windows-31j, ISO-8859-8-I as ISO-8859-8; stated limit: a few code points of the CJK tables may differ, and then the
strict decoding refuses or reads another character)."""

from __future__ import annotations

__all__ = ["CODECS", "codec_of"]

CODECS: tuple[tuple[str, frozenset[str]], ...] = (
    ("big5hkscs", frozenset({"big5", "big5-hkscs", "cn-big5", "csbig5", "x-x-big5"})),
    ("euc_jp", frozenset({"cseucpkdfmtjapanese", "euc-jp", "x-euc-jp"})),
    (
        "cp949",
        frozenset(
            {
                "cseuckr",
                "csksc56011987",
                "euc-kr",
                "iso-ir-149",
                "korean",
                "ks_c_5601-1987",
                "ks_c_5601-1989",
                "ksc5601",
                "ksc_5601",
                "windows-949",
            }
        ),
    ),
    (
        "gb18030",
        frozenset(
            {
                "gb18030",
                "chinese",
                "csgb2312",
                "csiso58gb231280",
                "gb2312",
                "gb_2312",
                "gb_2312-80",
                "gbk",
                "iso-ir-58",
                "x-gbk",
            }
        ),
    ),
    ("cp866", frozenset({"866", "cp866", "csibm866", "ibm866"})),
    ("iso2022_jp", frozenset({"csiso2022jp", "iso-2022-jp"})),
    ("iso8859_10", frozenset({"csisolatin6", "iso-8859-10", "iso-ir-157", "iso8859-10", "iso885910", "l6", "latin6"})),
    ("iso8859_13", frozenset({"iso-8859-13", "iso8859-13", "iso885913"})),
    ("iso8859_14", frozenset({"iso-8859-14", "iso8859-14", "iso885914"})),
    ("iso8859_15", frozenset({"csisolatin9", "iso-8859-15", "iso8859-15", "iso885915", "iso_8859-15", "l9"})),
    ("iso8859_16", frozenset({"iso-8859-16"})),
    (
        "iso8859_2",
        frozenset(
            {
                "csisolatin2",
                "iso-8859-2",
                "iso-ir-101",
                "iso8859-2",
                "iso88592",
                "iso_8859-2",
                "iso_8859-2:1987",
                "l2",
                "latin2",
            }
        ),
    ),
    (
        "iso8859_3",
        frozenset(
            {
                "csisolatin3",
                "iso-8859-3",
                "iso-ir-109",
                "iso8859-3",
                "iso88593",
                "iso_8859-3",
                "iso_8859-3:1988",
                "l3",
                "latin3",
            }
        ),
    ),
    (
        "iso8859_4",
        frozenset(
            {
                "csisolatin4",
                "iso-8859-4",
                "iso-ir-110",
                "iso8859-4",
                "iso88594",
                "iso_8859-4",
                "iso_8859-4:1988",
                "l4",
                "latin4",
            }
        ),
    ),
    (
        "iso8859_5",
        frozenset(
            {
                "csisolatincyrillic",
                "cyrillic",
                "iso-8859-5",
                "iso-ir-144",
                "iso8859-5",
                "iso88595",
                "iso_8859-5",
                "iso_8859-5:1988",
            }
        ),
    ),
    (
        "iso8859_6",
        frozenset(
            {
                "arabic",
                "asmo-708",
                "csiso88596e",
                "csiso88596i",
                "csisolatinarabic",
                "ecma-114",
                "iso-8859-6",
                "iso-8859-6-e",
                "iso-8859-6-i",
                "iso-ir-127",
                "iso8859-6",
                "iso88596",
                "iso_8859-6",
                "iso_8859-6:1987",
            }
        ),
    ),
    (
        "iso8859_7",
        frozenset(
            {
                "csisolatingreek",
                "ecma-118",
                "elot_928",
                "greek",
                "greek8",
                "iso-8859-7",
                "iso-ir-126",
                "iso8859-7",
                "iso88597",
                "iso_8859-7",
                "iso_8859-7:1987",
                "sun_eu_greek",
            }
        ),
    ),
    (
        "iso8859_8",
        frozenset(
            {
                "csiso88598e",
                "csisolatinhebrew",
                "hebrew",
                "iso-8859-8",
                "iso-8859-8-e",
                "iso-ir-138",
                "iso8859-8",
                "iso88598",
                "iso_8859-8",
                "iso_8859-8:1988",
                "visual",
                "csiso88598i",
                "iso-8859-8-i",
                "logical",
            }
        ),
    ),
    ("koi8_r", frozenset({"cskoi8r", "koi", "koi8", "koi8-r", "koi8_r"})),
    ("koi8_u", frozenset({"koi8-ru", "koi8-u"})),
    ("mac_roman", frozenset({"csmacintosh", "mac", "macintosh", "x-mac-roman"})),
    (
        "cp932",
        frozenset({"csshiftjis", "ms932", "ms_kanji", "shift-jis", "shift_jis", "sjis", "windows-31j", "x-sjis"}),
    ),
    ("utf_16_be", frozenset({"unicodefffe", "utf-16be"})),
    ("utf_16_le", frozenset({"csunicode", "iso-10646-ucs-2", "ucs-2", "unicode", "unicodefeff", "utf-16", "utf-16le"})),
    ("utf_8", frozenset({"unicode-1-1-utf-8", "unicode11utf8", "unicode20utf8", "utf-8", "utf8", "x-unicode20utf8"})),
    ("cp1250", frozenset({"cp1250", "windows-1250", "x-cp1250"})),
    ("cp1251", frozenset({"cp1251", "windows-1251", "x-cp1251"})),
    (
        "cp1252",
        frozenset(
            {
                "ansi_x3.4-1968",
                "ascii",
                "cp1252",
                "cp819",
                "csisolatin1",
                "ibm819",
                "iso-8859-1",
                "iso-ir-100",
                "iso8859-1",
                "iso88591",
                "iso_8859-1",
                "iso_8859-1:1987",
                "l1",
                "latin1",
                "us-ascii",
                "windows-1252",
                "x-cp1252",
            }
        ),
    ),
    ("cp1253", frozenset({"cp1253", "windows-1253", "x-cp1253"})),
    (
        "cp1254",
        frozenset(
            {
                "cp1254",
                "csisolatin5",
                "iso-8859-9",
                "iso-ir-148",
                "iso8859-9",
                "iso88599",
                "iso_8859-9",
                "iso_8859-9:1989",
                "l5",
                "latin5",
                "windows-1254",
                "x-cp1254",
            }
        ),
    ),
    ("cp1255", frozenset({"cp1255", "windows-1255", "x-cp1255"})),
    ("cp1256", frozenset({"cp1256", "windows-1256", "x-cp1256"})),
    ("cp1257", frozenset({"cp1257", "windows-1257", "x-cp1257"})),
    ("cp1258", frozenset({"cp1258", "windows-1258", "x-cp1258"})),
    ("cp874", frozenset({"dos-874", "iso-8859-11", "iso8859-11", "iso885911", "tis-620", "windows-874"})),
    ("mac_cyrillic", frozenset({"x-mac-cyrillic", "x-mac-ukrainian"})),
)
"""Each Python codec and the WHATWG labels (lower case, no spaces) of the encoding it decodes."""


def codec_of(label: str) -> str | None:
    """The Python codec of a WHATWG label, or None."""
    for codec, labels in CODECS:
        if label in labels:
            return codec
    return None
