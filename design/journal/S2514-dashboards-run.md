# S2514: `dashboards.run` in the window (B-core BC6a part 3)

## Brief
Part 3 of `S2512-dashboards-run.md`'s Brief. That Brief settles the split, the policy question, the family history, the caps, the neighbours, the hot files, the weight and the acceptance tests; its Decisions, its "For S2514" notes and S2513's are inputs. This one says only what is new or narrower.

- Policy question: S2512's items 1 to 3. The run writes nothing; a card's outcome is `ok` (its output has rows), `empty` (it ran to its end and gave none) or `error` (at least one located issue). `empty` is never used for something that did not run or was cut to nothing.
- **What may run.** Only the `sql` of a `Passed`: the one function that calls the QueryRunner takes a `Passed`, not a text. Every other answer of the gate is an error on the cards that read the step: a refusal and a mistake in the checker's own words (the check and the run then say one thing, a leading `;` included, BL-2510), one not judged as `SQL_REFUSED` with why (BL-2511).
- **Every place a rule could infer something, and what it acts on instead**: S2512's items 3 to 6, 10 and 14 are built here. New:

| # | What could be guessed | What it acts on instead |
|---|---|---|
| 24 | Whether a yes/no column of SQLite's `1` and `0` holds yes/no | Only a column typed `bool`: `1` and `0` become yes and no; anything else is `SHAPE`. An untyped column stays a number |
| 25 | That a whole number, or a number that looks right, is money | A `money` or `units` cell is decimal text in plain notation, or empty; a REAL, a whole number or another text is `SHAPE` until BC7 |
| 26 | The currency when a money cell is empty | None is asked for: there is no amount. With an amount, the named column of the same row must hold a text |
| 27 | Which column a figure (`kpi`) without a named field draws | The frame's one money column, else its one number column. Two are `SHAPE`; a column that says no type decides nothing |
| 28 | Whether a card with unlisted mistakes may run | It may not: when the checker lists fewer errors than it counted, the dashboard is refused as a whole |
| 29 | What `{{params.x:format}}` in a help text shows | The token stays for the window, which has the one formatter (ADR-0023) and the value |
| 30 | The currency of a REAL column nobody typed | It is a `number`, never money (B.1 "Untyped frames") |

- Goal: a person's dashboard with SQL steps gives its figures through one backend operation, or says exactly why a card cannot.
- Vertical design: `B-dashboards-core.md` B.1, B.3 (stage 5, issues), B.5, B.7, B.11, B.15 (BC6a), B.15a (F19); `B-dashboards-boards.md` B.8 items 14, 15, 19 (a), 21, 23.
- Implements: ADR-0016, ADR-0024, ADR-0029, ADR-0038, ADR-0052, ADR-0073.
- Capabilities: CAP-DASH-RUN and CAP-ENGINE-SQLITE go `planned` to `partial`; CAP-DASH-VALIDATION stays `partial`.
- Invariants touched: INV-06, INV-07, INV-08, INV-09, INV-10, INV-11, INV-23, INV-24, INV-31.
- Kind and weight: product code (shipped); Full, Security (S2512's Brief): verifier, security red team, mutants on the gate, the binding, the type checks and the caps.
- Write path: none. Dependencies added: none. Boards: none (no screen).
- **Caps**: S2512's table. Made exact here:
  - *memory for rows*: 64 MiB counts every frame a run keeps, a function's own rows too (10,200 steps may each keep 10,000);
  - *bytes of the answer* (new; a shared step may be drawn by 200 cards): 64 MiB of frames as JSON, counted per card; past it the rows are cut as above;
  - *option lists* (S2513's note): the answer holds each list once and a parameter names it by its place; `yearRange` gives at most 200 (B.1's options limit); all lists together 200,000 options, as sent (one recipe can name 6,000 different ranges: 870 MB of memory before this cap);
  - *a parameter's text*: 1,000 characters, for a recipe's default as for the caller's (a help text repeats it);
  - *a card's issues*: 20 listed, all counted.
- **The thread's stack** (the red team's note): a statement of 96 KB that passes needs 3.1 MB of stack, in the check and in the run alike. A Windows thread has its program's default, about 2 MB, so such a statement would end the sidecar there. Handled by one stated size for the process's threads, and a smaller one for the child's: what fits in the child fits in the run.
- Acceptance tests (new): `backend/tests/recipes/test_frames.py`, `test_run.py`, `test_run_operation.py`, `test_run_bounds.py`: S2512's Part 3 list, and S2512's note on yes/no columns.
- Expected doc impact: S2512's, for part 3; ARCHITECTURE.md §2.5 (the run places). User docs: none (BC22).
- Not here: `help.lines_negated` (BC12a), superseding and cancelling (BC6b), AI apps (BC6c, `agents=False`), SQL over steps (BC16), REAL money (BC7), `pivot` (BC8).
- Neighbours: S2512's.
- Open questions: none.

## Decisions
