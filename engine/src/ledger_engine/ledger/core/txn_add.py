"""The `txn.add` mutator's edit producer: one new transaction (intent-table row `txn.add`; ADR-0009: every mutator is
an edit producer; shared-layer §2.7; S0235). Since S1021 (BL-0493, broad review R-19) a request adapter over the
engine's one transaction builder, `txn_build`: its text, its read-back and its posting value are the builder's. Pure
over the snapshot: Beancount's parser only, nothing read or written.

**The request** (`PreviewParams.request`, JSON the sidecar's operation builds; every key present, no other key):
`{"date": "YYYY-MM-DD", "flag": "*" | "!", "payee": text | null, "narration": text, "tags": [name], "links": [name],
"postings": [{"account": name, "amount": decimal text | null, "commodity": code | null}]}`. Example, a 45.00 USD dinner
paid by card: `{"date": "2026-12-03", "flag": "*", "payee": "Corner Bistro", "narration": "Dinner", "tags": [],
"links": [], "postings": [{"account": "Expenses:Food", "amount": "45.00", "commodity": "USD"}, {"account":
"Liabilities:Card", "amount": null, "commodity": null}]}`, written as

    2026-12-03 * "Corner Bistro" "Dinner"
      Expenses:Food  45.00 USD
      Liabilities:Card

**What the adapter checks** (`builder_request`), each refused `bad_request` (`source_edit.Reason.BAD_REQUEST`, the
preview's step `plan`), nothing planned: exactly the keys above; the flag `*` or `!` (text: S1021 D5); two or more
postings, each exactly `{account, amount, commodity}` with an amount and its commodity, or neither. It then hands the
builder the same transaction with each posting's `amount` as the builder's `units` (A-3's Q1 (b): the wire keeps
`amount`), and **everything else is the builder's** (`txn_build`'s docstring): the date, the texts and names
(`text_rules`: the invisible-character and NFC rules), the plain-number amounts (at most 64 digits, never `-0`), at
most one posting without an amount, the text's layout, and **Beancount reading the text back as exactly the request**
(INV-02: the date, flag, payee (absent and empty told apart), narration, tags, links, no metadata, and each posting's
account, units as written and as booked (digits and scale; a negative amount of more than 28 digits, which Beancount
would book rounded, is refused: S0235 DS-F1) and commodity, with no cost, price or flag). There is no count of
postings and no length of payee or narration (the owner's Q3, 2026-12-10: "Remove all four (Recommended)").

Accounting is not checked (ADR-0067): a transaction that does not balance, or names an account not open on its date,
is planned, and the contract's load lists Beancount's error as a new error. Whether each account is one the ledger
knows (INV-15: never an invented account) is the operation's check against the mirror (BL-0400); this producer writes
only the names it is given and never an `open`.

**Where it goes:** where Fava's `insert-entry` options route it, else at the end of the root file, which the caller
names (`root`; `source_edit.route_insert` with it as the default file).
**Stated limits:** the text is parsed alone with Beancount's default root names (as the builder's read-back), so in a
ledger that renames its roots a request naming an account under a renamed root is refused (`bad_request`), and one
naming a default root the ledger renamed is refused by the contract's parse of the file (`parse_error`); accounts
under roots the ledger did not rename plan normally (refuse first, BL-0402). No metadata, cost or price (`txn.batch`'s
adds take them). One string's parse by Beancount's lexer takes time that grows with the square of its length; the
local API's 1 MiB request guard bounds one string, which then costs a few seconds per preview (S1021 D4). A
transaction whose every posting draws its own Beancount error (a commodity or date its accounts' `open` does not
allow) costs the preview and the mirror time and bytes in proportion to its postings: each entry is serialised and
stored once, however many errors name it (S1022).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final, cast

from ledger_engine.ledger.core import entry_keys, txn_build
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se

MUTATOR: Final = "txn.add"
KEYS: Final = frozenset({"date", "flag", "payee", "narration", "tags", "links", "postings"})
POSTING_KEYS: Final = frozenset({"account", "amount", "commodity"})
FLAGS: Final = frozenset({"*", "!"})


def _bad(detail: str) -> se.Refusal:
    return se.Refusal(se.Reason.BAD_REQUEST, None, detail)


def _posting(i: int, value: object) -> dict[str, object] | se.Refusal:
    if not isinstance(value, dict) or frozenset(cast("dict[str, object]", value)) != POSTING_KEYS:
        return _bad(f"posting {i} has exactly account, amount and commodity")
    o = cast("dict[str, object]", value)
    if (o["amount"] is None) != (o["commodity"] is None):
        return _bad(f"posting {i} has an amount with its commodity, or neither")
    return {"account": o["account"], "units": o["amount"], "commodity": o["commodity"]}


def builder_request(value: Mapping[str, object]) -> dict[str, object] | se.Refusal:
    """The builder's request for a `txn.add` request (the module's "What the adapter checks"): the same transaction,
    each posting's `amount` as its `units`."""
    if frozenset(value) != KEYS:
        return _bad("the request has exactly date, flag, payee, narration, tags, links and postings")
    flag = value["flag"]
    if not isinstance(flag, str) or flag not in FLAGS:
        return _bad("flag must be * or !")
    items = value["postings"]
    if not isinstance(items, list) or len(cast("list[object]", items)) < 2:
        return _bad("a transaction has 2 or more postings")
    legs: list[object] = []
    for i, item in enumerate(cast("list[object]", items)):
        leg = _posting(i, item)
        if isinstance(leg, se.Refusal):
            return leg
        legs.append(leg)
    keep = ("date", "flag", "payee", "narration", "tags", "links")
    return {**{k: value[k] for k in keep}, "postings": legs}


def request_of(value: Mapping[str, object]) -> txn_build.Txn | se.Refusal:
    """The request, checked for its shape: the adapter's rules, then the builder's (`txn_build.spec_of`); Beancount's
    reading is `produce`'s, through `txn_build.build`."""
    asked = builder_request(value)
    return asked if isinstance(asked, se.Refusal) else txn_build.spec_of(asked)


def produce(snapshot: se.Snapshot, request: Mapping[str, object], root: str) -> sd.Produced | se.Refusal:
    """The plan and the intended change of one new transaction (the module's docstring); `root` is the ledger's root
    file, the default file of the insert."""
    asked = builder_request(request)
    if isinstance(asked, se.Refusal):
        return asked
    built = txn_build.build(asked, root)
    if isinstance(built, se.Refusal):
        return built
    _, text = built
    insert = se.route_insert(snapshot, text, root)
    if isinstance(insert, se.Refusal):
        return insert
    key = entry_keys.key_of_text(text, insert.path)
    if key is None:  # never: the text parsed alone as one transaction just above
        return _bad("the text does not parse as one entry in its file")
    plan = se.EditPlan.of(snapshot, {insert.path}, (insert,))
    return sd.Produced(plan, sd.IntendedChange(inserts=(sd.Insertion(insert.path, key),)))
