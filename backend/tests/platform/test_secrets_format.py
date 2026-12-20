"""The secrets file's format and the mailbox sign-in's normal form (`app.platform.secrets`; A-email-import B.2
"Secrets", Q16, T38; ADR-0021 and its amendment of 2026-12-17; INV-22; S1506 D5, D6).

Spec: one file per workspace holds `${NAME}` secrets by name and email passwords by mailbox sign-in (server, port,
user name). A password is found only for the very sign-in it was typed for: the server's case and one trailing dot do
not matter (DNS names are case-blind), the port and the user name do, exactly. Fail closed (INV-22): anything that is
not exactly the format, a key written twice, a bound passed, is damaged, and a file of a newer format is newer (never
read as ours, never rewritten, INV-17). Every value below is invented (INV-23).
"""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain.text import Secret
from app.platform.secrets import (
    HEADER,
    MAX_BYTES,
    MAX_ENTRIES,
    MAX_SECRET,
    Damaged,
    Entries,
    Newer,
    SignIn,
    TooLarge,
    encode,
    parse,
    sign_in,
)

pytestmark = [pytest.mark.cap("CAP-WS-SECRETS")]

MAIL = SignIn("imap.example.org", 993, "someone")
OTHER = SignIn("imap.example.org", 993, "someone-else")


def entries(names: dict[str, str] | None = None, passwords: dict[SignIn, str] | None = None) -> Entries:
    return Entries(
        {k: Secret(v) for k, v in (names or {}).items()},
        {k: Secret(v) for k, v in (passwords or {}).items()},
    )


def revealed(e: Entries) -> tuple[dict[str, str], dict[SignIn, str]]:
    return ({k: v.reveal() for k, v in e.names.items()}, {k: v.reveal() for k, v in e.passwords.items()})


# --- the sign-in's normal form ----------------------------------------------------------------------------------------


def test_the_server_is_case_blind_and_loses_one_trailing_dot() -> None:
    assert sign_in("IMAP.Example.ORG.", 993, "someone") == MAIL
    assert sign_in("  imap.example.org ", 993, "someone") == MAIL


def test_the_port_and_the_user_name_decide() -> None:
    assert sign_in("imap.example.org", 143, "someone") != MAIL
    assert sign_in("imap.example.org", 993, "Someone") != MAIL  # never case-folded: fail safe
    assert sign_in("imap.example.org", 993, "someone ") != MAIL


@pytest.mark.parametrize(
    ("server", "port", "user"),
    [
        ("", 993, "someone"),
        (".", 993, "someone"),
        ("imap example.org", 993, "someone"),
        ("imap.example.org\n", 993, "someone\n"),
        ("imap.\x00example.org", 993, "someone"),
        ("a" * 254, 993, "someone"),
        ("imap.example.org", 0, "someone"),
        ("imap.example.org", 65536, "someone"),
        ("imap.example.org", -1, "someone"),
        ("imap.example.org", 993, ""),
        ("imap.example.org", 993, "some\none"),
        ("imap.example.org", 993, "u" * 321),
    ],
)
def test_a_sign_in_out_of_form_is_none(server: str, port: int, user: str) -> None:
    assert sign_in(server, port, user) is None


def test_a_bool_is_no_port() -> None:
    assert sign_in("imap.example.org", True, "someone") is None


# --- the file ---------------------------------------------------------------------------------------------------------


def test_nothing_there_reads_as_empty_and_an_empty_file_is_empty() -> None:
    assert revealed(parse(b"")) == ({}, {})  # type: ignore[arg-type]
    assert revealed(parse(HEADER)) == ({}, {})  # type: ignore[arg-type]


def test_a_round_trip_keeps_every_value() -> None:
    names = {"IMAP_USER": "someone", "_X9": 'quote " back \\ slash, = sign, # hash, ünï'}
    passwords = {MAIL: "pw one", OTHER: "pw two \u2028"}
    data = encode(entries(names, passwords))
    assert data.startswith(HEADER)
    back = parse(data)
    assert isinstance(back, Entries)
    assert revealed(back) == (names, passwords)
    assert encode(back) == data  # one canonical form


def test_the_written_form_is_one_line_per_entry_sorted_and_ascii() -> None:
    data = encode(entries({"B": "2", "A": "1"}, {OTHER: "y", MAIL: "x"}))
    assert data.decode("ascii").splitlines()[1:] == [
        'A="1"',
        'B="2"',
        'imap ["imap.example.org",993,"someone"]="x"',
        'imap ["imap.example.org",993,"someone-else"]="y"',
    ]


def test_a_line_separator_in_a_value_stays_inside_its_line() -> None:
    data = encode(entries({"A": "one\u2028two\u2029"}))
    assert len(data.split(b"\n")) == 3  # the header, the entry, the empty rest
    assert revealed(parse(data))[0] == {"A": "one\u2028two\u2029"}  # type: ignore[arg-type]


def test_comments_and_blank_lines_are_skipped() -> None:
    data = HEADER + b'\n# a note\n\nA="1"\n'
    assert revealed(parse(data))[0] == {"A": "1"}  # type: ignore[arg-type]


def test_a_file_without_the_header_is_format_one() -> None:
    assert revealed(parse(b'A="1"\n'))[0] == {"A": "1"}  # type: ignore[arg-type]


@pytest.mark.parametrize("header", [b"# finzytrack-secrets format 2\n", b"# finzytrack-secrets format 17\n"])
def test_a_newer_format_is_newer(header: bytes) -> None:
    assert isinstance(parse(header + b'A="1"\n'), Newer)
    assert isinstance(parse(header + b"anything at all\n\x00"), Newer)


@pytest.mark.parametrize(
    "data",
    [
        b"# finzytrack-secrets format 0\n",
        b"# finzytrack-secrets format x\n",
        b"# finzytrack-secrets format 01\n",
        b"\xef\xbb\xbf" + b'A="1"\n',  # a byte order mark
        b'A="1"',  # no line end
        b'A="1"\r\n',  # CR
        b"\xff\n",  # not UTF-8
        b"A=1\n",  # a bare value
        b"A='1'\n",
        b'A="1" \n',
        b' A="1"\n',
        b'A ="1"\n',
        b'A="1"x\n',
        b'A=""\n',  # an empty value is no secret
        b'1A="1"\n',
        b'A-B="1"\n',
        b'A="1"\nA="2"\n',  # a name twice
        b'imap ["imap.example.org",993,"someone"]="x"\nimap ["imap.example.org",993,"someone"]="y"\n',
        b'imap ["IMAP.example.org",993,"someone"]="x"\n',  # not the normal form
        b'imap ["imap.example.org.",993,"someone"]="x"\n',
        b'imap ["imap.example.org","993","someone"]="x"\n',
        b'imap ["imap.example.org",993.0,"someone"]="x"\n',
        b'imap ["imap.example.org",true,"someone"]="x"\n',
        b'imap ["imap.example.org",993]="x"\n',
        b'imap ["imap.example.org",993,"someone",1]="x"\n',
        b'imap {"server":"imap.example.org"}="x"\n',
        b'imap  ["imap.example.org",993,"someone"]="x"\n',
        b'imap ["imap.example.org", 993, "someone"]="x"\n',
        b'imap ["imap.example.org",993,"someone"] ="x"\n',
        b'imap ["imap.example.org",993,"someone"]=x\n',
        b'smtp ["imap.example.org",993,"someone"]="x"\n',
        b'A="\\u0000"\n',  # a control character in a value
        b'A="a\\nb"\n',
        b'A="a\\tb"\n',
        b'A="1\\ud800"\n',  # a lone surrogate
        b'A="1"\x00\n',
    ],
)
def test_every_other_shape_is_damaged(data: bytes) -> None:
    assert isinstance(parse(data), Damaged)


def test_the_bounds() -> None:
    longest = "v" * MAX_SECRET
    assert revealed(parse(encode(entries({"A": longest}))))[0] == {"A": longest}  # type: ignore[arg-type]
    assert isinstance(parse(b'A="' + b"v" * (MAX_SECRET + 1) + b'"\n'), Damaged)
    many = b"".join(b'A%d="1"\n' % n for n in range(MAX_ENTRIES))
    assert isinstance(parse(many), Entries)
    assert isinstance(parse(many + b'Z="1"\n'), Damaged)
    assert isinstance(parse(b"#" * (MAX_BYTES + 1) + b"\n"), Damaged)


def test_the_encoder_refuses_what_the_reader_would() -> None:
    with pytest.raises(ValueError, match="bound"):
        encode(entries({f"A{n}": "1" for n in range(MAX_ENTRIES + 1)}))
    with pytest.raises(ValueError, match="name"):
        encode(entries({"1A": "1"}))
    with pytest.raises(ValueError, match="value"):
        encode(entries({"A": ""}))
    with pytest.raises(ValueError, match="value"):
        encode(entries({"A": "a\x00b"}))
    with pytest.raises(ValueError, match="value"):
        encode(entries({"A": "a\nb"}))


# --- S1506 round 1 (F-2/RT-3, F-6, F-7, RT-4) -------------------------------------------------------------------------

RED_TEAM_SERVERS = [
    "imap.example.org..",
    "imap.example.org...",
    "IMAP.Example.Org.",
    " imap.example.org. ",
    "imap.example.org .",
    ".",
    "..",
    "imap.example.org",
    "İmap.example.org",  # a capital I with a dot: lower-cased to two characters
]


@pytest.mark.parametrize("server", RED_TEAM_SERVERS)
def test_the_normal_form_is_a_fixed_point(server: str) -> None:
    """F-2/RT-3: a sign-in in normal form is its own normal form, so a stored key is always found again."""
    once = sign_in(server, 993, "someone")
    if once is not None:
        assert sign_in(once.server, once.port, once.user) == once


@given(st.text(max_size=40), st.integers(-5, 70000), st.text(max_size=12))
def test_the_normal_form_is_a_fixed_point_for_any_text(server: str, port: int, user: str) -> None:
    once = sign_in(server, port, user)
    if once is not None:
        assert sign_in(once.server, once.port, once.user) == once


def test_a_server_ending_in_two_dots_is_no_sign_in() -> None:
    """F-7: one trailing dot is DNS's root (dropped); a second one is an empty label, no host name (refused)."""
    assert sign_in("imap.example.org.", 993, "someone") == SignIn("imap.example.org", 993, "someone")
    assert sign_in("imap.example.org..", 993, "someone") is None


@pytest.mark.parametrize("line", [b"# a note\x07\n", b"#\x00\n", b"# \x1b[31m\n"])
def test_a_comment_with_a_control_character_is_damaged(line: bytes) -> None:
    """F-6: a comment line is held to the values' character rule too."""
    assert isinstance(parse(b'A="1"\n' + line), Damaged)


@pytest.mark.parametrize(
    "line",
    [b"imap " + b"[" * 60000 + b"\n", b'imap ["' + b"[" * 60000 + b"\n"],
    ids=["bare", "in-a-string"],  # short ids: pytest puts the id in an environment variable, 32767 chars on Windows
)
def test_a_deeply_nested_line_is_damaged_not_a_crash(line: bytes) -> None:
    """RT-4: JSON nested past the interpreter's recursion limit is damaged, never an exception."""
    assert isinstance(parse(line), Damaged)


def test_the_encoder_names_a_bound_it_passes() -> None:
    """F-3: past the entries' or the bytes' bound the encoder raises `TooLarge`, which the store answers as full."""
    with pytest.raises(TooLarge):
        encode(entries({f"A{n}": "1" for n in range(MAX_ENTRIES + 1)}))
    big = "\U0001f600" * MAX_SECRET  # 12 bytes each once escaped
    with pytest.raises(TooLarge):
        encode(entries({f"A{n}": big for n in range(8)}))
