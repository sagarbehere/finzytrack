# S0289: L3-11 and L4-03's integrity tests ported to the built parsers and reader

## Brief
- Goal: close L3-11 and L4-03, which S0282's landing left open because their planned P1 integrity tests still carried `fixme` (`backend/tests/integrity/test_parsers_and_nl.py`, two tests, L3-11; `test_import.py::test_split_debit_credit_columns_parse_every_row`, L4-03; written before the build against an assumed API through `planned()`). Port them to the API S0282 built (`app.domain.parse.parse_amount(text, decimal_mark)`, `parse_date(text, date_format(fmt))` returning `Unreadable`; `app.importing.core.tabular.read_rows(open_rows, rule)`), remove the fixmes, and apply the owner's two calls on the cases where the build and the planned test differ.
- Vertical design: `design/specs/verticals/A-import.md` F6 and B.2 "The buckets" (the zero-line rule added here).
- Implements: review:L3 L3-11, review:L4 L4-03; ADR-0027 ("one tabular reader on the kernel parsers").
- Capabilities: CAP-IMP-RULES-TABULAR, CAP-IMP-CSV (unchanged status).
- Invariants touched: INV-14 (every row in one bucket: the ported L4-03 test tallies), INV-06 (written scale kept: the ported L3-11 test).
- Kind: tests only (product code unchanged; one docstring line in `tabular.py`). Weight: Light, verifier one round.
- Risk class / lane: Low / light.
- Acceptance tests: the three ported tests, tagged `@regression-guard` (they pass on the base's product: the build exists; on the base they were strict xfails). The two changed expectations are the owner's (Decisions).
- Expected doc impact: A-import B.2 states the zero-amount rule (it did not: F6 names only the v0.3 fault of a `0.00` credit beside a debit); `tabular.py`'s docstring step 8 the same; backlog L3-11 and L4-03 `in-progress` at hand-off, `done` at landing. No ADR, no user or generated docs.
- Neighbours: no mechanism added or changed.
- Bytes it protects: none (tests only). Mechanism questions: none added or hardened.
- Dependencies: none.
- Open questions: none (both decided by the owner, below).

## Decisions
- **L3-11, `1.234,56-` under a `,` rule with no trailing minus declared** (owner, 2026-12-11: "Read it (Recommended)"; the option read: "A trailing minus has one meaning, so reading it guesses nothing. The integrity test's expected result changes to match, with your approval recorded."). The planned test expected a refusal; it now expects −1234.56. PROCESS.md §9 makes changing an integrity test's expected result the owner's call; this is that call. The planned test's two rows for `1.234,56-` (declared and undeclared) are now the same call, so one row stays.
- **L4-03, a debit/credit row with an empty debit and a credit of `0`** (owner, 2026-12-11: "Write the 0 line"; the option read: "Accept the 0.00 line as the bank wrote it (Beancount allows it); the test changes to match."). The planned test expected a rejection ("never a zero-amount line"); it now expects a zero line (`0`, the scale written) and only row 5 (two non-zero amounts) rejected.
- **The style object is gone** (agent): the planned `AmountStyle(negative=…)` declared a sign style per rule; the build reads every sign form without a key (S0282 "Sign forms accepted without a rule key", A-import F6), so each case is `(text, decimal_mark)`. The planned test lost its only refusal with the owner's first call; two refusals the build's docstring decides are added so the test still holds the refusing side: `12,50` under a `.` rule (`amount_separators`, never 1250) and `-1,234.00 Dr` (`amount_two_signs`).
- **Ported with the grid, not a CSV text** (agent): `read_rows(lambda: grid, rule)` is the planned `adapt_tabular(grid, rule)`'s nearest form; the rule is read with `read_rule` from v0.3's keys (`skip_lines_start: 1` for the planned `header_rows=1`, `column_count: 4`). The planned `provenance.locator` "row 5" is `Rejected.row == 5`.
- **The zero-amount rule written into A-import B.2** (agent, from the owner's call): with Debit and Credit columns, a non-zero amount beside a zero gives the non-zero amount; a row whose only amount is a zero, in either column, is a zero line at the scale written; a single `amount` column of `0.00` reads the same. Checked against the build in a scratch run (debit `0` and credit `-`; both `0.00`; `NIL` and `0.00`; single `0.00` and `-0.00`: each a 0 line).

## Golden changes
- `backend/tests/integrity/test_parsers_and_nl.py`, case `1.234,56-` with `,` and no declared trailing minus: refusal → −1234.56. Why: the owner's call above (the old expectation came from a style-per-rule design the build did not take). Verifier verdict: accepted (round 1, faithful to the plan but for the owner's call).
- `backend/tests/integrity/test_import.py`, row `05/03/2026,NEITHER, ,0`: rejected → a zero line. Why: the owner's call above. Verifier verdict: accepted (round 1).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none added or changed (tests only).
- Self-mutation: not applicable (no check changed).
- Population: the planned tests naming L3-11 or L4-03 under `backend/tests/integrity/` (grep of `fixme(id="L3-11"` and `fixme(id="L4-03"`): 3 in, 3 ported; the other fixmes in those files (L6-12, L4-01, L4-02, I5, L4-06) stay, their capabilities not built.
- Tests-fail-on-base: all three are `@regression-guard` (the base's product passes them; on the base they were fixme'd strict xfails). The two changed cases fail against their old expectations on the base's product (scratch run at 062a331a: `parse_amount("1.234,56-", ",")` is −1234.56, the NEITHER row is a `Line` of 0), which is the difference the owner decided.

## Verifier
- Round 1 (Light), head bb3f806191988dff12c8988b03448fec70a8a582: PASS WITH FINDINGS. Attacks: 8 (port faithful to the plan but for the owner's two cases; the added refusals sound; `@regression-guard` tags justified; invariant check green with L3-11 and L4-03 done).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | d (minor c) | A-import B.2 and `tabular.py` step 8 said a zero-only row "is a line of 0.00"; the build keeps the written scale (`0` gives `0`). Reworded to "a zero line, at the scale written"; `test_import.py::test_a_zero_only_row_is_a_zero_line_at_the_scale_written` compares with `str()`. |

F1 is tests and docs only, so no further round (PROCESS.md §3 review budget).

## Retro
- Port of planned integrity tests went in one round; the one slip was writing "0.00" for a zero whose scale the code keeps, so a docs claim about a number now gets a `str()` test beside it.
