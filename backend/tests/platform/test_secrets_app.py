"""`app.env`, the AI provider's key and request headers (S1508; `app.platform.secrets` "`app.env`",
`app.platform.adapters.secrets_file.AppSecrets`; ADR-0021 and its amendment of 2026-12-19; L-assistant §B.6, §B.7,
T14).

Spec: the key and each request header are saved with the origin they may be sent to; one byte form; anything that
is not exactly an `app.env` entry (a workspace's entry included) is damaged, and a damaged file is never rewritten
and gives nothing. A workspace's file never holds an AI entry, and no workspace scope reads or writes `app.env`.
Every value is invented (INV-23).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.domain.text import Secret
from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.secrets_file import APP_FILE, SECRETS_FOLDER, SecretStore
from app.platform.origin import Origin
from app.platform.secrets import (
    HEADER,
    AppEntries,
    Damaged,
    Entries,
    Listing,
    Newer,
    NotSaved,
    Unavailable,
    encode_app,
    parse,
    parse_app,
)

pytestmark = [pytest.mark.cap("CAP-SET-AI"), pytest.mark.inv("INV-23"), pytest.mark.inv("INV-22")]

A = Origin("https", "api.example.net", 443)
B = Origin("https", "other.example.net", 443)
LOCAL = Origin("http", "127.0.0.1", 1234)
KEY = "sk-invented-key-0001"  # privacy-scan: allow secret (an invented key)
CF = "cf-invented-secret"  # privacy-scan: allow secret (an invented header value)


def entries() -> AppEntries:
    return AppEntries(
        {A: Secret(KEY), LOCAL: Secret("local-key")},
        {(A, "cf-access-client-id"): Secret("id-1"), (A, "cf-access-client-secret"): Secret(CF)},
    )


def test_the_file_round_trips_in_one_byte_form() -> None:
    data = encode_app(entries())
    assert data.startswith(HEADER)
    assert data.decode("ascii").splitlines()[1:] == [
        'ai-key ["http","127.0.0.1",1234]="local-key"',
        f'ai-key ["https","api.example.net",443]="{KEY}"',
        'ai-header ["https","api.example.net",443,"cf-access-client-id"]="id-1"',
        f'ai-header ["https","api.example.net",443,"cf-access-client-secret"]="{CF}"',
    ]
    back = parse_app(data)
    assert back == entries()
    assert isinstance(back, AppEntries)
    assert encode_app(back) == data
    assert parse_app(b"") == AppEntries({}, {})


@pytest.mark.parametrize(
    "line",
    [
        'imap ["imap.example.org",993,"someone"]="pw"',  # a workspace's entry
        'NAME="value"',
        'ai-key ["http","api.example.net",80]="k"',  # plain http to another computer
        'ai-key ["https","API.example.net",443]="k"',  # not the normal form
        'ai-key ["https","api.example.net",443,"x"]="k"',
        'ai-key ["https","api.example.net"]="k"',
        'ai-key ["https", "api.example.net", 443]="k"',  # not compact
        'ai-key ["https","api.example.net",443]="has\\nbreak"',
        'ai-key ["https","api.example.net",443]="tab\\tinside"',
        'ai-key ["https","api.example.net",443]=" lead"',
        'ai-key ["https","api.example.net",443]=""',
        'ai-header ["https","api.example.net",443,"Host"]="h"',  # a name the guard sets
        'ai-header ["https","api.example.net",443,"host"]="h"',
        'ai-header ["https","api.example.net",443,"x-api-key"]="h"',
        'ai-header ["https","api.example.net",443,"proxy-x"]="h"',
        'ai-header ["https","api.example.net",443,"CF-Id"]="h"',  # not lower case
        'ai-header ["https","api.example.net",443,"a b"]="h"',
        'ai-header ["https","api.example.net",443]="h"',
        'ai-key ["https","api.example.net",443]="k"x',
    ],
)
def test_anything_else_is_damaged(line: str) -> None:
    assert parse_app(HEADER + line.encode() + b"\n") == Damaged()


def test_an_entry_twice_is_damaged() -> None:
    key = b'ai-key ["https","api.example.net",443]="k"\n'
    header = b'ai-header ["https","api.example.net",443,"cf-id"]="v"\n'
    assert parse_app(HEADER + key + key) == Damaged()
    assert parse_app(HEADER + header + header) == Damaged()


def test_a_newer_file_is_newer() -> None:
    assert parse_app(b"# finzytrack-secrets format 2\nanything\n") == Newer()


def test_a_workspace_file_never_holds_an_ai_entry() -> None:
    assert parse(HEADER + b'ai-key ["https","api.example.net",443]="k"\n') == Damaged()
    assert isinstance(parse(HEADER + b'NAME="v"\n'), Entries)


def test_the_changes_keep_each_entry_with_its_origin() -> None:
    e = entries()
    assert e.credentials(A).key == Secret(KEY)
    assert e.credentials(B).key is None
    assert e.credentials(B).headers == ()
    assert [n for n, _ in e.credentials(A).headers] == ["cf-access-client-id", "cf-access-client-secret"]
    assert e.with_header(A, "CF-Access-Client-Id", Secret("id-2")).credentials(A).headers[0] == (
        "cf-access-client-id",
        Secret("id-2"),
    )
    assert e.without_key(A).credentials(A).key is None
    assert e.without_key(A).credentials(LOCAL).key == Secret("local-key")
    assert e.without_header(A, "CF-ACCESS-CLIENT-ID").header_names(A) == ("cf-access-client-secret",)


def test_remove_keeps_only_the_new_origins_entries() -> None:
    kept = entries().only(B)
    assert kept.origins() == frozenset()
    kept = entries().only(A)
    assert kept.origins() == {A}
    assert kept.credentials(A) == entries().credentials(A)


def test_keep_moves_every_entry_to_the_new_origin() -> None:
    moved = AppEntries({A: Secret(KEY)}, {(A, "cf-id"): Secret("v")}).moved_to(B)
    assert moved.origins() == {B}
    assert moved.credentials(B).key == Secret(KEY)
    assert moved.credentials(B).headers == (("cf-id", Secret("v")),)
    assert moved.credentials(A).key is None


def store(tmp_path: Path) -> tuple[SecretStore, Path]:
    folder = tmp_path / "app"
    folder.mkdir(mode=0o700)
    return SecretStore(AppFolder.of(folder)), folder / SECRETS_FOLDER / APP_FILE


def test_the_store_reads_and_writes_app_env_only(tmp_path: Path) -> None:
    s, path = store(tmp_path)
    assert s.app().entries() == AppEntries({}, {})
    before = s.app().change(lambda e: e.with_key(A, Secret(KEY)))
    assert before == AppEntries({}, {})
    assert path.read_bytes() == encode_app(AppEntries({A: Secret(KEY)}, {}))
    got = s.app().entries()
    assert isinstance(got, AppEntries)
    assert got.credentials(A).key == Secret(KEY)
    workspace = "0123456789abcdef"
    assert s.scope(workspace).listing() == Listing((), ())  # a workspace's scope sees none of app.env
    assert not (path.parent / f"{workspace}.env").exists()
    with pytest.raises(ValueError, match="workspace key"):
        s.scope("app")


def test_a_damaged_app_env_is_never_rewritten_and_gives_nothing(tmp_path: Path) -> None:
    s, path = store(tmp_path)
    path.parent.mkdir(mode=0o700)
    path.write_bytes(HEADER + b'imap ["imap.example.org",993,"someone"]="pw"\n')
    path.chmod(0o600)
    assert s.app().entries() == Unavailable("damaged")
    assert s.app().change(lambda e: e.with_key(A, Secret(KEY))) == NotSaved("damaged")
    assert path.read_bytes() == HEADER + b'imap ["imap.example.org",993,"someone"]="pw"\n'


def test_values_never_show_in_the_entries_repr() -> None:
    assert KEY not in repr(entries())
    assert CF not in repr(entries().credentials(A))
