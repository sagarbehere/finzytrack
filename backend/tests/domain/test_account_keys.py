"""The account keys' registry is coherent (S0327; A-accounts AC1d; ADR-0026; `app.domain.account_keys`).

Each rule is checked over every record (the population: `KEYS`, 6 records) and beside it a planted record that breaks
it, so the rule is seen to refuse (EP-29). The rules: every spelling names one key only, the kebab-case one first
(Edit writes under the spelling found, and AC3 sends `spellings` for the engine's rename refusal, S0326); a condition
names an earlier list key of the same scope and only values on its list (a form can show it only after that key);
values belong to list keys only, and each list's values and labels are distinct; allowed account kinds belong to
account keys only.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence

import pytest

from app.domain.account_keys import KEYS, AccountKey, KnownValue, Requires


def problems(keys: Sequence[AccountKey]) -> Iterator[str]:
    seen: dict[str, str] = {}
    for i, k in enumerate(keys):
        if not k.spellings or k.spellings[0] != k.key or k.key != k.key.lower() or "_" in k.key:
            yield f"{k.key}: the kebab-case spelling first"
        for s in k.spellings:
            if seen.setdefault(s, k.key) != k.key or k.spellings.count(s) > 1:
                yield f"{s}: one key per spelling"
        if (k.kind == "list") != bool(k.values):
            yield f"{k.key}: values only and always on a list"
        if len({v.value for v in k.values}) != len(k.values) or len({v.label for v in k.values}) != len(k.values):
            yield f"{k.key}: distinct values and labels"
        if (k.kind == "account") != bool(k.account_kinds):
            yield f"{k.key}: account kinds only and always on an account key"
        if k.requires is not None:
            need = next((e for e in keys[:i] if e.key == k.requires.key), None)
            if need is None or need.kind != "list" or need.scope != k.scope:
                yield f"{k.key}: needs an earlier list key of its scope"
            elif not k.requires.values or not set(k.requires.values) <= {v.value for v in need.values}:
                yield f"{k.key}: needs only values on that list"


def test_the_registry_is_coherent() -> None:
    assert len(KEYS) == 6
    assert list(problems(KEYS)) == []


ACCOUNT_TYPE = KEYS[0]
RATE = KEYS[1]


@pytest.mark.parametrize(
    "planted",
    [
        AccountKey("interest_rate", ("interest_rate",), "cash", "x", "x", "text"),  # snake_case key
        AccountKey("x-y", ("x_y", "x-y"), "cash", "x", "x", "text"),  # kebab-case second
        AccountKey("x-y", ("x-y", "account-type"), "cash", "x", "x", "text"),  # another key's spelling
        AccountKey("x-y", ("x-y", "x-y"), "cash", "x", "x", "text"),  # one spelling twice
        AccountKey("x-y", ("x-y",), "cash", "x", "x", "list"),  # a list with no values
        AccountKey("x-y", ("x-y",), "cash", "x", "x", "text", (KnownValue("a", "A"),)),  # values on a text
        AccountKey("x-y", ("x-y",), "cash", "x", "x", "list", (KnownValue("a", "A"), KnownValue("a", "B"))),
        AccountKey("x-y", ("x-y",), "cash", "x", "x", "list", (KnownValue("a", "A"), KnownValue("b", "A"))),
        AccountKey("x-y", ("x-y",), "cash", "x", "x", "account"),  # an account key with no kinds
        AccountKey("x-y", ("x-y",), "cash", "x", "x", "text", account_kinds=("Income",)),  # kinds on a text
        AccountKey("x-y", ("x-y",), "cash", "x", "x", "text", requires=Requires("nowhere", ("a",))),
        AccountKey("x-y", ("x-y",), "cash", "x", "x", "text", requires=Requires("interest-rate", ("a",))),  # not a list
        AccountKey("x-y", ("x-y",), "income", "x", "x", "text", requires=Requires("account-type", ("cd",))),  # scope
        AccountKey("x-y", ("x-y",), "cash", "x", "x", "text", requires=Requires("account-type", ("deposit",))),
        AccountKey("x-y", ("x-y",), "cash", "x", "x", "text", requires=Requires("account-type", ())),
    ],
)
def test_a_planted_record_that_breaks_a_rule_is_found(planted: AccountKey) -> None:
    assert list(problems([ACCOUNT_TYPE, RATE, planted])) != []


def test_a_condition_on_a_later_key_is_found() -> None:
    assert list(problems([RATE, ACCOUNT_TYPE])) != []
    assert list(problems([ACCOUNT_TYPE, RATE])) == []  # the near miss: the same records in order
