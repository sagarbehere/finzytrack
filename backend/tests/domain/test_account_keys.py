"""The account keys' registry is coherent (S0327; A-accounts AC1d; ADR-0026; `app.domain.account_keys`).

Each rule is checked over every record (the population: `KEYS`, 22 records: v0.3's six and Investments' sixteen, S3001)
and beside it a planted record that breaks it, so the rule is seen to refuse (EP-29). The rules: every spelling names
one key only, the kebab-case one first (Edit writes under the spelling found, and AC3 sends `spellings` for the engine's
rename refusal, S0326); a condition names an earlier list key written in the same place for the same accounts and only
values on its list (a form can show it only after that key); values belong to list keys only, and each list's values and
labels are distinct; allowed account kinds belong to account keys only; `many` only on a text or a commodity key.

Then which accounts an `open` key belongs to (`recognised`'s `applies`; S3001, I-investments [JR-M5], [RR-T14],
[R15-T4]): the security keys only where the account holds or allows a security, its sub-accounts' postings included;
the cash keys only where it holds only money; never both and never neither; `cash-position` on any Assets account (a
broker's cash account holding the sweep fund, a one-account broker; I-investments §3 [D7], [T17]); a commodity's or a
transaction's key is never one of an account's recognised keys.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence

import pytest

from app.domain.account_keys import KEYS, AccountKey, KnownValue, Requires, applies_to, recognised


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
        if k.many and k.kind not in ("text", "commodity"):
            yield f"{k.key}: several values only on a text or a commodity key"
        if (k.kind == "account") != bool(k.account_kinds):
            yield f"{k.key}: account kinds only and always on an account key"
        if k.requires is not None:
            need = next((e for e in keys[:i] if e.key == k.requires.key), None)
            if need is None or need.kind != "list" or need.applies != k.applies:
                yield f"{k.key}: needs an earlier list key of its scope"
            elif not k.requires.values or not set(k.requires.values) <= {v.value for v in need.values}:
                yield f"{k.key}: needs only values on that list"


def test_the_registry_is_coherent() -> None:
    assert len(KEYS) == 22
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


OPERATING = ("USD",)
FOLIO_ETC = [("folio", "99887766"), ("demat-account", "1204"), ("institution", "Harbor"), ("account-type", "cd")]


def applies(kind: str, commodities: list[str], marks: dict[str, bool] | None = None) -> dict[str, bool]:
    return {r.key: r.applies for r in recognised(kind, FOLIO_ETC, commodities, marks or {}, OPERATING)}


def test_the_security_keys_belong_to_an_account_that_holds_or_allows_a_security() -> None:
    # [JR-M5]'s must-not-pass: `folio` offered for a cash-only account, or not for one that holds a security
    assert applies("Assets", ["VOO"]) == {
        "folio": True,
        "demat-account": True,
        "institution": True,
        "account-type": False,
    }
    assert applies("Assets", ["USD"]) == {
        "folio": False,
        "demat-account": False,
        "institution": True,
        "account-type": True,
    }
    # [RR-T14]: a parent whose sub-account holds a security (the caller passes the subtree's codes) holds one too
    assert applies("Assets", ["USD", "VOO"])["folio"] is True
    # an unrowed ISO code is money, an unrowed fund code a security ([R15-T4]); a row's mark wins over the look
    assert applies("Assets", ["BEF"])["folio"] is False
    assert applies("Assets", ["ZEN-FUND"])["folio"] is True
    assert applies("Assets", ["ZEN-FUND"], {"ZEN-FUND": True})["folio"] is False
    # an Income account takes none of them; a Liabilities account takes `institution` only
    assert applies("Income", ["VOO"]) == dict.fromkeys(("folio", "demat-account", "institution", "account-type"), False)
    assert applies("Liabilities", ["USD"])["institution"] is True


@pytest.mark.parametrize("codes", [["USD"], ["VOO"], ["USD", "VOO"], ["EUR"], ["XAU"], [], ["ZEN-FUND"]])
def test_cash_only_and_holds_security_are_never_both_or_neither_for_an_assets_account(codes: list[str]) -> None:
    # [R15-T4]'s must-not-pass, on the two keys that stand for the two scopes
    got = {r.key: r.applies for r in recognised("Assets", [("folio", "1"), ("account-type", "cash")], codes, {}, ())}
    assert got["folio"] != got["account-type"]


def test_cash_position_belongs_to_a_cash_account_and_a_one_account_broker() -> None:
    # I-investments §3 [D7], [T17]: `cash-position: SPAXX` on the cash account's `open`; on a one-account broker, on
    # that account. Must-not-pass (S3001 verifier F1): the key "not used" where the spec writes it
    meta = [("cash-position", "SPAXX"), ("institution", "Juniper")]
    marks = {"USD": True, "SPAXX": False}
    for codes in (["USD"], ["USD", "SPAXX"], ["USD", "VOO", "SPAXX"]):  # cash; cash holding the sweep fund; one account
        assert {r.key: r.applies for r in recognised("Assets", meta, codes, marks, ("USD",))} == {
            "cash-position": True,
            "institution": True,
        }
    for kind in ("Liabilities", "Income", "Expenses", "Equity"):
        assert {r.key: r.applies for r in recognised(kind, meta, ["USD"], marks, ("USD",))}["cash-position"] is False


def test_a_commodity_or_transaction_key_is_never_an_accounts_key() -> None:
    meta = [("asset-class", "etf"), ("starting-holdings", "2026-11-30"), ("deposit", "Assets:FD"), ("isin", "X")]
    assert recognised("Assets", meta, ["USD"], {}, OPERATING) == []
    # `dividend-of` is both: on an Income account's `open` it is recognised (its transaction record is not read)
    (got,) = recognised("Income", [("dividend-of", "VOO"), ("income-type", "dividend")], [], {}, OPERATING)[:1]
    assert (got.key, got.applies) == ("dividend-of", True)


def test_where_each_key_is_written() -> None:
    where = {(k.key, applies_to(k.applies).directive) for k in KEYS}
    assert {k for k, d in where if d == "commodity"} == {
        "name",
        "asset-class",
        "exposure",
        "fetch-symbol",
        "isin",
        "issue-date",
        "denomination",
    }
    assert {k for k, d in where if d == "transaction"} == {"dividend-of", "deposit", "starting-holdings"}
    assert ("dividend-of", "open") in where
