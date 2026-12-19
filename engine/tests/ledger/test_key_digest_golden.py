"""The golden of `key_digest` (S1019, BL-1035; broad review R-21, A-6).

`key_digest` is the SHA-256 of an entry's key, and the key is Python's `repr` of Beancount's parsed entry
(`entry_keys.entry_key`): the text of Beancount's named tuples, `Amount`'s own text, `Decimal`'s and `date`'s `repr`,
and the name of Beancount's `MISSING` class. The digests are stored where no rebuild reaches them: the trail's
records, the staged drafts and Activity's "every change that names it" (backend). A Beancount or Python upgrade that
changes any of those texts changes every digest, and the stored records then silently stop matching their entries.

So this test pins the digests of fixed entries: every kind the mirror keys (`rows.KEYED`) and the parts of a
transaction whose text a dependency could change (each metadata value type, a key with no value, a tag as a value,
tags and links, a posting's flag and metadata, a cost with a date and a label, an empty and a total cost, a per-unit
and a total price, a price without a cost, a left-out number, a payee written `""`, a zero with a sign). It must
never be "updated" to make an upgrade pass: the rule in `engine/CLAUDE.md` is that before any Beancount or Python
bump it still passes, or a versioned canonical serialization (BL-1035's later part) lands first, with the owner's
answer on how older trail records are read. A metadata value written as a tag (`label: #food`) and as text
(`label: "food"`) have one key, like an account written bare or quoted (`entry_keys`' docstring).

Two things the key cannot tell apart, recorded here as found (S1019): `Amount`'s text drops the sign of a zero, so
`-0.00 USD` and `0.00 USD` have one key (`ZERO_SIGN`); and a `document`'s key holds its file's resolved path, so its
digest differs by OS and is pinned on POSIX only.
"""

from __future__ import annotations

import sys

import pytest
from beancount.parser import parser

from ledger_engine.ledger.core import entry_keys
from ledger_engine.mirror.core import rows

LEDGER = """\
2024-01-01 open Assets:Broker:Cash USD,EUR "FIFO"
  opened-by: "me"
2024-01-01 open Assets:Broker:ACME ACME "STRICT"
2024-01-01 open Expenses:Food
2024-01-01 open Equity:Opening
2024-01-02 * "Shop" "lunch" #food #a ^link-1
  memo: "text"
  count: 42
  rate: 0.00000001
  when: 2024-03-01
  done: TRUE
  acct: Assets:Broker:Cash
  cur: USD
  price: 10.50 USD
  Expenses:Food   10.50 USD
    item: "soup"
  ! Assets:Broker:Cash
2024-01-03 txn "" "empty payee"
  Expenses:Food   -0.00 USD
  Assets:Broker:Cash
2024-01-04 ! "no payee"
  Assets:Broker:ACME   10 ACME {12.345 USD, 2024-01-04, "lot-1"} @ 13 USD
  Assets:Broker:Cash  -123.45 USD
2024-01-05 * "Broker" "sell"
  Assets:Broker:ACME  -5 ACME {} @@ 70.00 USD
  Assets:Broker:Cash   70.00 USD
2024-01-06 * "Broker" "buy at total cost"
  Assets:Broker:ACME   2 ACME {{30 USD}}
  Assets:Broker:Cash  -30 USD
2024-01-07 pad Assets:Broker:Cash Equity:Opening
2024-01-08 balance Assets:Broker:Cash  100.00 ~ 0.01 USD
2024-01-09 note Assets:Broker:Cash "called the broker"
  ref: "n-1"
2024-01-11 * "Shop" "price only"
  empty:
  label: #food
  Assets:Broker:Cash  -10.00 EUR @ 1.10 USD
  Expenses:Food
2024-12-31 close Expenses:Food
"""

GOLDEN: tuple[dict[str, str], ...] = (
    {"kind": "Open", "sha256": "927a5b4afbea0912878a79efd4d87148a75068a5ed5614dff702fcd7b9d34e04"},
    {"kind": "Open", "sha256": "6b4acc922bb8f7bab39a3788b11e38290069f7f44344775661ff4576afd9531c"},
    {"kind": "Open", "sha256": "a0389d38ace41f04ff0a5928caad1da623cd000ba1b48a2d8a2413d667fee98a"},
    {"kind": "Open", "sha256": "0700ef7fcbd82a133102a487f2815467e87b40ece6767811a7ba124477f59f56"},
    {"kind": "Transaction", "sha256": "9a969c703e87f1ae276c42266092ed3b771faa56906b9f5036c1d13265ff79c8"},
    {"kind": "Transaction", "sha256": "1273e63d8779a549e5558575030498623545100ee61a3ff391e062d016c00c5c"},
    {"kind": "Transaction", "sha256": "e17a85218292e84c8fda02fcb09e763d05fd554a41be0dbd2d5b842c938a9c65"},
    {"kind": "Transaction", "sha256": "a925cad598f9cd03622a63336c9d5b861f636c7cf5360a60e56ce0c2e6057c1f"},
    {"kind": "Transaction", "sha256": "a42080a27172df87c1cf79c4a46fdc75b5934e77af483b75a914d2a777e37c5f"},
    {"kind": "Pad", "sha256": "8f0cd926de20ca6f87941d216bcbd8320fd610b5e03f1d972e8e098582f50462"},
    {"kind": "Balance", "sha256": "61862f4bf5cd790c1c840f4e6e3b414be38c2327b2f1864819b0f410d511e484"},
    {"kind": "Note", "sha256": "dcda4da6bf0814a0e63a45a156809afcf0e454b13b23236129016253f629c77f"},
    {"kind": "Transaction", "sha256": "6235c4574ca70ae1ebcbd51760d8ab0ae09c609bb167b9dde5f58d12432cc6c8"},
    {"kind": "Close", "sha256": "5e2192ef28553aa6d0c21b7740338ea0930196cb0f0a3a03600140ccbf555052"},
)

DOCUMENT = '2024-01-10 document Assets:Broker:Cash "/golden/statement.pdf"\n  page: 2\n'
DOCUMENT_PIN = {"kind": "Document", "sha256": "4814de506e1a39646490669a2d4453038aab46871f8ed8b8bc19696303c79c95"}

ZERO_SIGN = '2024-01-03 txn "" "empty payee"\n  Expenses:Food   {zero} USD\n  Assets:Broker:Cash\n'


def digests(text: str) -> list[tuple[str, str, str]]:
    entries, errors, _ = parser.parse_string(text, "/golden/main.beancount")
    assert not errors
    out: list[tuple[str, str, str]] = []
    for e in entries:
        k = entry_keys.entry_key(e)
        out.append((type(e).__name__, entry_keys.digest(k), k))
    return out


def test_the_digests_of_fixed_entries_are_the_ones_stored_records_hold() -> None:
    """@regression-guard (S1019, BL-1035): today's digests; a change here breaks every stored trail record and draft.
    On a failure, read the key text printed for the entry: the part whose text changed is the upgrade's."""
    got = digests(LEDGER)
    changed = [
        (kind, key)
        for (kind, digest, key), want in zip(got, GOLDEN, strict=True)
        if {"kind": kind, "sha256": digest} != want
    ]
    assert not changed, "\n".join(f"{kind}: {key}" for kind, key in changed)


def test_the_golden_covers_every_kind_the_mirror_keys() -> None:
    """@regression-guard (S1019): a kind the mirror keys (and the trail can name) without a pinned digest fails here."""
    pinned = {pin["kind"] for pin in (*GOLDEN, DOCUMENT_PIN)}
    assert {k.__name__ for k in rows.KEYED} <= pinned


@pytest.mark.skipif(sys.platform == "win32", reason="a document's key holds its resolved path, which differs by OS")
def test_a_documents_digest_is_pinned_on_posix() -> None:
    """@regression-guard (S1019)."""
    ((kind, digest, key),) = digests(DOCUMENT)
    assert {"kind": kind, "sha256": digest} == DOCUMENT_PIN, key


def test_a_zeros_sign_is_not_in_the_key() -> None:
    """@regression-guard (S1019): recorded as found. If an upgrade starts telling them apart, this fails and the
    golden above changes with it: the same upgrade rule applies."""
    ((_, plus, _),) = digests(ZERO_SIGN.format(zero="0.00"))
    ((_, minus, _),) = digests(ZERO_SIGN.format(zero="-0.00"))
    assert plus == minus
