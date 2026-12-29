# May the mirror's JSON columns write small numbers as `0.00000001` instead of v0.2.2's `1E-8`?
- Asked: 2026-12-18 by the implementer of S1016 (broad review A-8, R-35)
- blocks: S1016's A-8 part only (A-7, A-9 and A-20 go on without it)
- Rubric item: 4 (an invariant's enforcement would be loosened: "loosening any gate", "any change to an invariant")
- ADRs checked: ADR-0023 (money as text; says nothing on numbers inside JSON), ADR-0038 (decimals on the wire as `format(d, "f")`; the API, not the mirror), ADR-0048 (v0.2.2 names kept through 0.4.x; the names, not the spelling inside a value), ADR-0026 (metadata keys). None decides how a number inside a mirror JSON column is spelled, and INV-21's enforcement holds it equal to v0.2.2's.

## Context (plain language, a concrete example first)
A ledger line `rate: 0.00000001` (metadata on a crypto transaction) lands in the mirror's `transaction_metadata_json`
as `{"rate": "1E-8"}`. That is the same number written in exponent form, which is how Python prints small decimals.
The mirror's number columns (`amount`, `balance`, ...) already write the plain form `0.00000001` (the spec decided
that and marked those columns "changed" against v0.2.2). The JSON columns still write v0.2.2's form.

What it costs today: the Transactions page's metadata search for `0.00000001` does not find that transaction, since
the text holds `1E-8`; and a future reader of `custom_directives.values_json` (budgets) gets `"1E-8"`. Beancount's own
`__tolerances__` key on every transaction with 8-decimal amounts holds such a value too: `{"BTC": "5E-9"}`.

The broad review judged the fix (write plain notation, `0.00000001`) an implementation choice. Trying it shows it is
not: INV-21's goldens hold every posting's metadata JSON **byte-equal to what v0.2.2's own code wrote**, and one golden
case (`source-account`, an 8-decimal BTC transaction) holds `"__tolerances__": {"BTC": "5E-9"}`. With the fix that test
fails (checked 2026-12-18 on f7ad4e3c: `engine/tests/mirror/test_inv21.py`, 1 failed). The goldens come from v0.2.2's
code and are never edited by hand, so the fix needs that comparison changed to "equal, with every number in plain
form", which loosens an invariant's test. A user's own v0.2.2 SQL that compares such a JSON value as text
(`json_extract(...) = '5E-9'`) would also change; that is the same trade the number columns already made.

## Options (cheapest first; PROCESS.md §5, IMP-0114)
1. **Keep v0.2.2's spelling in the JSON columns and state it** in the mirror spec ("a number inside JSON may be in
   exponent form, `1E-8`; compare it with `CAST(json_extract(...) AS REAL)`"). **Cheapest.** The metadata search keeps
   missing tiny numbers, and every future JSON reader (budgets) must parse both forms.
2. **Write plain notation everywhere and change INV-21's metadata comparison** to "v0.2.2's JSON with each number that
   the ledger holds as a decimal written in plain form" (the test knows from the load which values are decimals, so a
   string the user wrote as `"5E-9"` still has to match byte for byte). The JSON columns become `changed` in the
   surface spec, with the same reason as the number columns; the per-table checksums are regenerated; INV-21's
   "Enforced by" text says the comparison is up to number spelling. **Cleanest**: one number form in the whole mirror.
3. **Fix only the readers**: the metadata search also matches the exponent form of a number typed in the box, and the
   budget reader parses both. The mirror stays as v0.2.2. Every new reader must remember the rule.

## Recommendation
**Option 2.** One spelling for every number the mirror writes removes a trap for every reader (search, budgets, the AI
Assistant reading JSON with SQL), and the loosening is narrow: ids, hashes, keys and every non-number byte stay held to
v0.2.2. Review history of the mechanism: `rows.json_value` has had no fix rounds of its own (S0050, S0086, S0095 built
the goldens; no Highs). No policy can forbid the setup: any ledger with an 8-decimal crypto amount has it.

## Answer (owner, verbatim, with date)
Owner, 2026-12-19 (relayed by the orchestrator in S1024's dispatch): "Option 2". The option as the orchestrator put it:
"write plain numbers, and have the INV-21 check compare numbers by value rather than spelling". Built in S1024
(`design/journal/S1024-mirror-json-plain-numbers.md`) as option 2 is written above: `values.json_value` writes a
Decimal in plain notation, the JSON columns are `changed` in `surface.toml`, and `engine/tests/mirror/test_inv21.py`
respells in the golden only the values the load holds as a Decimal (a text the user wrote as `"5E-9"` is still
compared byte for byte); INV-21's "Enforced by" says so.
