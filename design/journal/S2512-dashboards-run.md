# S2512: `dashboards.run` in the window (B-core BC6a, with BC18 and BC6d)

## Brief

**The split first.** B.15 calls BC6a, BC18 and BC6d one Light batch. This brief does not keep that: running a recipe's SQL on the ledger's mirror is a Security surface (Kind and weight, below), and Full never merges with Light (PROCESS.md §3.7). So there are four parts, each a slice of at most two agent days. S2512 is part 1; the orchestrator gives parts 2 to 4 their IDs, and each one's journal points here.

| Part | What | Weight | Days | Needs |
|---|---|---|---|---|
| **1. The SQL gate** (S2512) | The SQL check prepares each statement in full and says which parameters it binds; only SQL that passed it may run (BL-2510, BL-2511's gate; the false pass found below) | Full, Security | 1 | base |
| **2. Plan and parameters** | The step graph, parameter values, generators, `optionsFrom` sources, `inherits`, the root accounts of each kind, the non-summing functions, `param_deps` in `dashboards.get` (BL-2515, BL-2506). No recipe SQL runs | Light | 1.5-2 | 1 |
| **3. The run** | `dashboards.run`, window only: SQL steps, frames, stage 5 and `check_only`, the caps, the run's issues, `help`, `kinds` | Full, Security | 1.5-2 | 1, 2 |
| **4. Themes, read side** (BC18) | The theme format check, the shipped theme pack, `dashboard_themes.list` | Light | 1 | base |

**Order: 1, then 2 and 4 as one Light batch (one verifier round), then 3.** Part 1 goes first because it mends a check that is already built and parts 2 and 3 read its answer. The Light batch is verified before the next Full slice starts in the checkout (IMP-0120).

- Policy question (PROCESS.md §3.1):
  1. **Per mechanism: which real setup needs it, and can a policy forbid the rest?**
     - *The SQL gate* (part 1). Every dashboard with an `sql` step: v0.3's 0.3.0 widget gallery holds 17 queries. Policy: **the run executes only a statement the gate prepared in full and passed.** Any other answer (refused, a mistake, too costly, not reached, reads another step) is a located error on its widget, and the main process never prepares it. One rule covers BL-2510 (`EXPLAIN …`, a byte-order mark) and BL-2511 (a costly prepare).
     - *SQL that reads another step*: **refused until BC16.** The `steps` tables are BC16's (B.15; T15, Security), so there is no real setup before it. BC16 takes over the other half of BL-2511: the same gate, on a database that holds the step tables.
     - *Step kinds and functions other slices own*: refused with one interim issue code, `NOT_BUILT_YET`, that names the step: `ledger` (BC12a), `bql` (BC17), the summing functions `groupBy`, `appendTotal`, `runningSum`, `pivot` (BC8), the budget joins and `budget_for_range` (BC14, BC15a, BC15b), the source `budgetTotals` (BC14). Never an empty frame, which would read as "no spending". Each owner removes its name from one list; a test holds the list equal to the catalog minus what runs.
     - *A pool of worker threads for one run* (B.7, "default 4"): **not built; one step at a time.** SQLite's 256 MiB heap is shared by the whole process, one large query needs 64 to 128 MiB of it (`query.QueryLimits`), and four at once would starve the app's own reads. A deviation from B.7, to record there; a later slice may add the pool with a measurement.
     - *A second run while one runs*: superseding is BC6b's. Until then at most two runs at once in a workspace; a third is refused `RUN_BUSY` before anything starts.
     - *AI apps*: **`agents=False`** until BC6c, which owns the shared slot, the answer caps, the untrusted marks and its own red team (B.15 BC6c, [RR-F13]). Must-not-pass: `tools/list` offers `dashboards_run`.
  2. **Per outcome.** The run writes nothing, so it never says "saved" or "unchanged". Its outcomes: `ok` (the output frame has rows), `empty` (the step ran to its end and gave none), `error` (with at least one located issue). `empty` is never used for something that did not run.
  3. **Family history** (two or more fix rounds):
     - **S2500** (the checker): three fix rounds and two owner options notes, all on hostile recipes: work and answers that grew faster than the recipe. It ended with B.1's count limits. *Here:* every cap is in the first commit of its part, refused before work starts, and each has a test filled to the cap.
     - **S2503** (texts and options): two fix rounds (a regex that backtracked, error-dense options). *Here:* no new regex over recipe text.
     - **S2504** (preparing SQL): two fix rounds. SQLite does not bound the cost of preparing a statement, so the check moved to a child process; round 2 repaired that child's protocol. *Here:* the child, its budget and its protocol stay. One thing changes, what it asks SQLite to do (item 4), and one field is added to its answer.
     - **S0052** (the QueryRunner): two rounds, on memory. *Here:* its authorizer and limits are used unchanged.
     - A second fix round on the gate, or on the run's caps, needs the owner's options note. Its simplify option is already known: run each recipe's SQL inside the child process, so one kill ends its time and memory together. Not chosen now, since it moves up to 10,000 rows a query between processes. **Chosen by the owner on 2026-12-30** and built in S2514's fix round 2 (`S2514-dashboards-run.md`).
  4. **A defect found while writing this brief** (S2504's code, run at the base 48500157). The check stops each statement with SQLite's progress handler "before its first instruction". SQLite 3.53.1 also calls that handler inside its query planner, so a statement with a `WHERE` can be stopped **before it is fully prepared**, and the check calls it passed:
     - `SELECT account FROM postings WHERE year=1 UNION ALL SELECT count(*) FROM dbstat`: `check_value` gives no issue; the QueryRunner refuses it ("Not allowed: reading dbstat"). The second half alone is `SQL_REFUSED`, as it should be.
     - A 13-level chain of CTEs (526 bytes) behind such a `WHERE`: passed, while a full prepare fails with "too many FROM clause terms". Without the `WHERE` it is reported.
     - The chains that use up the child's memory were still caught in every shape tried, and **the run's own confinement refused what the check missed**, so nothing unsafe runs today. But the check says "no mistakes" about SQL that cannot run, and it cannot be the run's gate as it stands.
     - The repair to build: the child prepares `EXPLAIN <the statement>` with no progress handler. SQLite then prepares it whole and never executes it. Probed: both cases are caught, the second-statement, `EXPLAIN` and `reads_step` answers still differ from a pass, and the parameters' names come back. `starts_a_select` stays, so the prefix cannot make another kind of statement pass. Row to file when part 1 is built: BL-2519.
  - **Every place a rule could infer something, and the stated fact it acts on** (IMP-0148; the owner: "Whenever we try to do something clever or make a guess about the data, edge cases come back to bite us"):

| # | What could be guessed | What it acts on instead | Part |
|---|---|---|---|
| 1 | Which parameters a SQL text reads (scanning the text for `:name` finds the ones in strings and comments) | The names SQLite asks for when the child binds the prepared statement | 1 |
| 2 | Which widgets depend on which parameter | Item 1's names; the `{{params.…}}` tokens stage 3 already reads; the parameters `period` names; the same through `inputs` and shared steps. A widget with a statement the gate did not pass has **no known list**: `param_deps` says `null`, and the window runs it again on every change | 2 |
| 3 | The type of a column the recipe does not type | `columns` when it names the column. Else only what SQLite says of the cells: all whole or real numbers, `number`; all text, `text`; mixed, or no value at all, `type: null` ("not stated"). Never money, a date, a percentage, an account or a yes/no from a column's name or a text's look | 3 |
| 4 | That a typed column's cells fit the type | Each cell is checked; one that does not fit is a located error (`SHAPE`), never converted. A type for a column the query does not return, and two columns of one name (the runner returns both), are errors too | 3 |
| 5 | Exact money from a SQL number | Not in this work: BC7 (Full, money) owns REAL to `Decimal`. A `money:<currency column>` cell that is decimal text goes out as written; a REAL one is a located error until BC7, so B.1's `SUM(CAST(… AS REAL))` example runs only then | 3 |
| 6 | The currency of an amount | The named currency column of the same row; missing or empty is an error. Never the default currency | 3 |
| 7 | The default currency | The ledger's first `operating_currency` (ADR-0052). The workspace override has no file or reader yet (BL-2513), so none is read. **When the ledger states none: the owner's question 1** | 2 |
| 8 | The default year or month | Only the generator the recipe names, from `civil_date` of one clock reading per run, returned as `today`. A parameter with no value and no default is `PARAM_UNSET`; the first option is never picked | 2 |
| 9 | What a URL's text means (`"2026"` or `2026`) | The declared `type`. For a `select`: the option of equal value and type, else the one option whose written form is that text, else `rejected: true` with the default. (`2026 = '2026'` is false in SQLite when no column gives a type, so a wrong type shows as an empty chart) | 2 |
| 10 | A fractional number bound into SQL | The runner takes no float. Bound as text, `SUM(…) > '1.5'` is false for a sum of 5 (probed), with no error. So a fractional value for a parameter that SQL binds is refused with a located issue; BC7 decides its form. Whole numbers bind as integers, yes/no as 1 or 0 | 2, 3 |
| 11 | That a value outside a cut options list is wrong | Membership is asked of the source, never of the list as sent | 2 |
| 12 | The years, currencies and accounts to offer | B-boards B.8 item 15's rules, as queries on the mirror: transactions only; `account_kind`, never a root's English name | 2 |
| 13 | A kind's root account | `account_kind` and the parents table the engine wrote: the names under no other name, by `listing`'s existing reader (no split at `:` in `app/recipes`). A kind with no account has an empty list, never "Income" | 2 |
| 14 | That a cut result is good enough to compute on | A frame cut by a cap may be shown, with `ROWS_CAPPED`. A step that reads a cut frame is an error: "the first row" or a filter of half the rows is a wrong answer | 3 |
| 15 | How to sort or compare unlike cells | By the column's type; money and numbers as decimals. A `text` column sorts as text even when it looks like numbers; an argument that does not fit the type is `BAD_ARG` | 2 |
| 16 | Which theme is active | Not answered: the setting has no reader before BC10. The list says which theme is the fallback (Quiet Slate, B.9) and has no `active` field until then | 4 |

  - **One cap per input and per run** (IMP-0146). Each is a setting with this default, refused before the step it bounds, and stated in B.7:

| What | Cap | Past it |
|---|---|---|
| The recipe | 512 KiB and B.1's count limits (unchanged) | `RECIPE_TOO_LARGE`, `TOO_MANY` |
| `widgets`, `params`, `widget_params` | 200 widgets; 100 values for the dashboard and for each widget; a text value 1,000 characters; a whole number 64 bits | `VALIDATION_FAILED` |
| SQL statements in one run, a shared step counted once | 200 (the largest shipped 0.3 dashboard has 17) | `RECIPE_INVALID` with `TOO_MANY`; nothing runs |
| Preparing | 2 s and 16 MiB a statement, 10 s a check (S2504, unchanged) | that widget's error |
| One query | 30 s, or what is left of the run if less | `RUN_TIMEOUT` on the widget |
| The whole run | 60 s, options and preparing included | `RUN_DEADLINE`. B.15 puts it in BC6c; it is a new input's cap, so it moves here, and BC6c keeps F6's agent test |
| Rows | 10,000 a frame | `ROWS_CAPPED`; an error where another step reads the frame |
| Memory for rows | 64 MiB for all frames of a run together, each query given what is left | as rows |
| Options | 10,000 a list, marked when cut | the list is cut; values are still judged (item 11) |
| Runs at once | 2 a workspace, held by its container | `RUN_BUSY` |
| A theme file; the folder | 64 KiB; 256 files | listed as unreadable; refused whole |

     Stated limit: SQLite's heap is the process's, so one heavy query can still make another read answer "try again" for a moment, as `query.sql` can today.
- Goal: a person's dashboard with SQL steps gives its figures through one backend operation, `dashboards.run`, or says exactly why a card cannot.
- Vertical design: `B-dashboards-core.md` B.1, B.3 (stage 5, issues), B.5, B.7, B.9, B.11, B.15 (BC6a, BC18, BC6d), B.15a (F19); `B-dashboards-boards.md` B.8 items 14, 15, 19 (a), 21, 23.
  - Moved, for the orchestrator to confirm in B.15: **`help.lines_negated` to BC12a.** It reverses the sign of money shown to the user, and its first card reads a `ledger` step; a sign rule belongs in that Full money slice. Part 3 returns `help.template` and leaves the slot.
  - B.7's memo is BC9's; the partial run's superseding is BC6b's. Part 3 takes `widgets` and `document`.
- Implements: ADR-0016, ADR-0024, ADR-0029 (and amendments), ADR-0038, ADR-0052, ADR-0073; ADR-0019's pristine rule for themes.
- Capabilities: CAP-DASH-RUN, CAP-DASH-PARAMS, CAP-GEN-VALUE, CAP-GEN-OPTIONS, CAP-GEN-DATES, CAP-GEN-OPTIONS-FROM, CAP-ENGINE-SQLITE and CAP-DASH-THEMES go `planned` to `partial`; CAP-DASH-VALIDATION stays `partial`.
- Invariants touched: INV-06 (no float money), INV-07 (today), INV-08, INV-09 (the confinement; ledger text is data), INV-10 and INV-31 (the run places go with the workspace), INV-11, INV-24.
- Kind and weight: product code (shipped).
  - **Parts 1 and 3: Full, Security surface.** §3.5 names "a reader of untrusted content (injection, escapes, paths, data leaving the machine)". A recipe can come from another person or an AI, and opening it runs its SQL on the real ledger. The window alone calling it does not change who wrote it. Verifier, security red team, mutants on the gate, the binding, the type checks and the caps; a fresh round after any product-code fix. BC6c's red team stays, for AI callers.
  - **Not a money part**, only because items 5 and 6 and the move of `lines_negated` keep every calculation on money out. If a builder needs to add, negate, round or convert an amount, that code stops and goes to BC7, BC8 or BC12a.
  - **Part 2: Light.** Our own fixed SQL and pure functions over local input. The verifier may raise it.
  - **Part 4: Light**, as S2505's folder reader was, while colours go through S2503's `colour_rule` and every text through S2503's scan, both unchanged. A new colour or CSS rule makes it Security.
- Write path: none. A run, a list or a check writes no file; a test compares the workspace's bytes before and after.
- Dependencies added: none.
- Boards: none (no screen). The page and the cards are B-boards' BB1a and later.
- The open question from S2509's verifier (may a text stand as shallow as depth 4 inside `options`, where `_in_options` decides `url(`?): **no.**
  - Read from the allow-list's own schema: of its 201 text places, the shallowest is two levels below `options` (`grid/left`, `color/0`), a place of 6 parts. It has no open map, so no key is free text either.
  - A place of 4 parts is `options` itself written as a text; one of 5 is a whole setting written as a text (`"grid": "url(x)"`). Tried for all 13 settings: each is already `BAD_VALUE`, and an unknown key is `UNKNOWN_KEY`.
  - So the surviving mutant (depth 6 for 4) accepts no recipe the code refuses; it only drops a second issue. Keep `>= 4`, which is B.6 as written. Part 1 adds a test that no allow-listed text is shallower than 6 parts, so a later key cannot change this unseen.
- Acceptance tests (new, failing on the base; the must-not-pass case after each):
  - **Part 1**, `tests/mirror/test_schema_only.py`, `test_prepare_apart.py`, `tests/recipes/test_stage6_sql.py`:
    - a denied table in a later `UNION` arm, in a subquery of the select list and in a CTE, each behind a `WHERE`, is `SQL_REFUSED`. *Must not pass:* today's child;
    - the runner's whole refusal corpus again, each statement placed behind a `WHERE` arm;
    - the 13-level chain behind a `WHERE` is a mistake, and S2504's costly shapes stay `too_costly`. *Must not pass:* a stop inside the planner read as a pass;
    - nothing executes: a function in the statement is never called, an endless recursive CTE returns at once;
    - names: `SELECT ':no', :yes /* :c */ … WHERE year = @y` gives `yes` and `y`. *Must not pass:* a scan of the text.
  - **Part 2**, `tests/recipes/test_plan.py`, `test_params.py`, `test_sources.py`, `test_functions.py`:
    - `param_deps` through a shared step, a token, a `period` and an SQL name; `null` for a widget whose SQL did not pass. *Must not pass:* a dependency left out;
    - B.8 item 15's lists on its fixture ledgers (first transaction 2023 with `open` lines of 2019; one dated next year; last entry last year). *Must not pass:* 2019 offered;
    - `defaultCurrency` with one and with two `operating_currency` options, and with none by the owner's answer. *Must not pass:* `USD` on a ledger that holds none;
    - `today` at 21:30 in Los Angeles on 31 March is 31 March; one clock reading per run;
    - no value and no default is `PARAM_UNSET`. *Must not pass:* the first option chosen;
    - `"2026"` for a whole-number option binds 2026; a value outside the options is `rejected: true`; a value past a cut list is accepted;
    - `inherits`: the dashboard's value; the card's own value over it; `"*"` leaves the card's default (joint read L11);
    - roots on a ledger with `name_income "Revenue"`: `Revenue`. *Must not pass:* `Income`;
    - BL-2506: a `from` that becomes `2026-1-01` is refused at its argument;
    - a `text` column of `10`, `9` sorts `10`, `9`; a money column sorts 9 before 10.
  - **Part 3**, `tests/recipes/test_run.py`, `test_run_operation.py`, `test_run_bounds.py`:
    - B.1's card with a text amount gives its frame; with `SUM(CAST(… AS REAL))` typed money, a located error. *Must not pass:* a float in a money cell;
    - BL-2510: `EXPLAIN SELECT 1` and `\ufeffSELECT 1` are refused by the run as by validate; `SELECT 1` runs;
    - BL-2511: the 30-deep scalar chain over `steps.s` is a located error within the caps, and another SQLite user of the process does not fail meanwhile. A spy shows the main process never prepares a statement the gate did not pass;
    - each kind in `NOT_BUILT_YET` is an error on its own widget. *Must not pass:* status `empty`;
    - F19: `check_only` returns issues and no frames; `dashboards.validate` still opens no mirror;
    - an untyped column of `2026-01-01` texts is `text`; an empty untyped column is `null`; two columns of one name, a blob, and a type naming no column are errors;
    - a cut frame shown carries `ROWS_CAPPED`; `firstRow` of a cut frame is an error. *Must not pass:* a figure from it;
    - every cap at its limit and one past it; 200 fast steps stop at the deadline; a third run is `RUN_BUSY`, and a place is free again after a failure;
    - one broken card leaves the others' frames; all figures are of one generation while another is published;
    - no MCP tool; an AI caller's call by name is unknown; no file changed.
  - **Part 4**, `tests/recipes/test_themes.py`: the three 0.3.0 themes read clean; an unknown key, a colour outside the grammar and markup in `readme` are located errors; a broken file shows its line and column and the fallback; a link or FIFO is never opened; a copy that differs only in spacing is the shipped theme, `#4A6FA5` for `#4a6fa5` is an edit; a contrast under 3:1 is a note.
- Expected doc impact: B-core B.3 (stage 6 as built, stage 5, the new codes), B.7 (caps, one step at a time, the deadline's move), B.9, B.11 (three rows as built), B.15 (this split; BC6c, BC12a and BC16 take the moved items), B.15a (F19); ARCHITECTURE.md §2.5 and §9.4; `platform/state_registry.py`; the capability rows; backlog BL-2506, BL-2510, BL-2511, BL-2515, L5-03 and the new row; roadmap's lane line; the generated files. User docs: none (BC22).
- Neighbours (PROCESS.md §3.2; each with a test in its part):
  - (1) Ways in: `{id}` (shipped, edited, a pristine file), `{document}` unsaved, `widgets`, `check_only`; over HTTP only. A second run while one runs; a run while a save publishes a new generation; a workspace switch during a run (`OpContext.stopped`, asked between steps). Keyboard only: no screen.
  - (2) Shared: the gate with `validate`, `list` and `get`, so part 1 can turn a stored dashboard from "ok" to "errors", which is right (the cache is in memory only); at most four SQL-check children for the process; SQLite's heap with every read; the server's worker threads; the QueryRunner with `query.sql`. The gate's answer and names are kept with the cached check, so changing a parameter of a stored dashboard starts no child (about 0.3 s each on the mini PC).
  - (3) Silent: no write, no engine job, no log line with SQL, a parameter's value or a figure (INV-23). A note never stops a card, and a broken card never stops another.
  - After an internal error the run's place is given back and nothing is kept.
- **Hot files** (orchestrator A is told before each part starts):

| File | Part 1 | Part 2 | Part 3 | Part 4 |
|---|---|---|---|---|
| `platform/errors/registry.py` | no | no | yes: `RECIPE_INVALID`, `WIDGET_UNKNOWN`, `PARAM_UNKNOWN`, `RUN_DEADLINE`, `RUN_BUSY` (`BUSY`'s words speak of an AI agent) | yes: `TOO_MANY_THEMES` |
| `contracts/` and the generated frontend files | no (`dashboards.validate`'s answer keeps its shape) | yes: `param_deps` | yes: the operation, the errors, the issue codes | yes: the operation |
| `ops/registry.py`, `ops/op.py` | no | no | no: `agents=False` exists; the `"sql"` group is BC6c's (BL-0631) | no |
| `api/container.py`, `AppPorts` | no | no | no: the run places and the clock hang off `WorkspaceContainer` (`app/workspaces/containers.py`), which already holds the clock in `Checks` | no |

  Also shared, though not on the hot list: `app/main.py`'s operation tuple (parts 3 and 4), `app/workspaces/containers.py` (part 3), and `design/backlog.md`, `capabilities.toml` and `roadmap.md` (rows only). If a builder finds that `AppPorts` must change, they stop and tell the orchestrator first.
- Open questions: **one for the owner. It holds back only `defaultCurrency` in part 2; part 1 can start.**
  1. **A ledger that does not say its default currency.** Some dashboards start on "the default currency". Finzytrack reads it from the ledger's `option "operating_currency"` (ADR-0052). Example: a ledger holds USD and EUR and has no such line. What should a one-currency card show first?
     - Why it is asked: the two board designs differ. `B-dashboards-boards.md:84` takes the most used currency and labels it `Most used (USD)`; `B-dashboards-part2.md:36` and `:41` take the first in the list's order (A to Z when the ledger states none, so EUR) and name it in the title. ADR-0052 covers neither, no answer of the owner is quoted for either, and keeping an inference is the owner's (PROCESS.md §3.1).
     - **A. Ask (Recommended; Cleanest).** With one currency in the list, use it. With several and none stated, the card says `Choose a value for "Currency" to see this chart.` until one is chosen. Nothing is guessed. Cost: one choice on such a ledger, kept in the tab's address; cards that show each currency side by side are not affected.
     - **B. Most used, labelled (Cheapest: B-boards' text as it stands).** The card shows figures at once and says which currency it took. The pick can change by itself as the ledger grows.
     - **C. First in the list's order, named in the title (Part 2's text).** Always the same, but the alphabet decides.

  Not the owner's, and settled here: the weights (raising one is an agent's, §3.5), the split, the caps, one step at a time. For the orchestrator to confirm, since they change B.15's rows: `lines_negated` to BC12a, the run's deadline from BC6c to part 3, BL-2511's step-reading half to BC16.

## Decisions
- **A ledger with several currencies and no main one** (owner, 2026-12-29). Asked: which currency a one-currency card shows first, "A. Ask you (recommended). If there's only one currency, use it. Otherwise the card asks you to choose. It's one extra click, but nothing is guessed." / "B. The one you use most, labelled "Most used (USD)"" / "C. The first in list order". Answer (verbatim): "ask me for currency". So `defaultCurrency` has no value there; `B-dashboards-boards.md:84` ("Most used") and `B-dashboards-part2.md:36`, `:41` (the first in order) are corrected by part 2.
- **The SQL gate stays and its gap is fixed first** (owner, 2026-12-29, verbatim): "keep the query check and fix the gap" (BL-2519; part 1).
- The brief's three moves of B.15 are confirmed (orchestrator): `help.lines_negated` to BC12a, the 60 s run deadline to part 3, the step-reading half of BL-2511 to BC16 with such SQL refused until then. Parts 2 and 4 are S2513, part 3 is S2514.

- The brief's facts were checked by running the base's code at 48500157 (`app.__file__` in this checkout, CPython 3.13.16, SQLite 3.53.1): the false pass through `check_value` and the refusal through `QueryRunner` on a file made from the build's DDL; the `EXPLAIN` prepare; the binding of `1.5` and `"2026"`; the 13 chart settings; the release dashboards' query counts. The probes are in the session scratchpad (`s2512/`). No suite was run (agent).
- `EXPLAIN` before the statement rather than a second, unstopped prepare (agent): Python's `sqlite3` cannot prepare without stepping, and the progress handler cannot tell the planner from the first instruction.

- **Part 1 as built** (agent): `SchemaOnly.prepare` gives SQLite `EXPLAIN <the statement>` and sets no progress handler; the stop, and the reading of its interrupt as a pass, are gone. A pass is `Passed(sql, params)` where it was `None`: `params` are the names SQLite asked for while the statement was bound, each once; `sql` is the main process's own copy of the text, never one the child sends. The child, its budget and its protocol are unchanged but for the names after `prepared`. No other mechanism was added.
- **Two texts are refused by their first word before they are prepared** (agent): the user's own `EXPLAIN …` and a text of comments alone. After our `EXPLAIN` SQLite calls both syntax errors, and their answer stays "it is not a SELECT" (BL-2510; the runner's corpus holds the second). The first word is `starts_a_select`'s own reading, now `_first_word`. A leading byte-order mark prepares (SQLite skips it) and is refused by `starts_a_select`, as before.
- **The gate is the type** (agent): the run (S2514) gives the QueryRunner only the `sql` of a `Passed` that `prepare_apart` answered. Nothing runs a recipe's SQL yet, so nothing calls it; part 3's spy test is what will show that the main process never prepares anything else. BL-2510 and BL-2511 stay open for the run.
- **The gap was wider than the brief says** (agent, at the merged base 990dd374). SQLite's planner stop also came before Python's check for a second statement, so `SELECT account FROM postings WHERE year = 1; <anything>` passed; and it gave correct SQL a mistake it does not have: two of v0.3.0's 53 shipped queries (in `investment-holdings` and `widget-gallery`) got "expected 0 columns for '' but got 13" and "… got 3". Both directions end with the same repair.
- **Costs of the whole prepare** (agent; one check each, the child's start of about 0.15 s included, load about 14): a 64-way join of `r_postings` 0.22 s, with 63 conditions 0.31 s; a `CASE` of 4,500 arms 0.40 s; `IN` of 12,000 values 0.22 s; 499 compounds each with a `WHERE` 0.19 s; 60 windows 0.29 s; 900 `EXISTS … OR` 0.28 s; 11,000 parameters in an `IN` 0.82 s. The 53 shipped queries give the same answers with a heap of 2, 4, 8 and 16 MiB (47 pass, 6 are mistakes against v0.4's schema).
- **S2509's question, tested** (agent): `test_options.py::test_no_text_the_allow_list_takes_stands_shallower_than_six_parts` walks the allow-list's models. `_in_options` keeps `>= 4`.

## Hand-off (PROCESS.md §3.4; ADR-0057)

### Part 1, the SQL gate
- Checks that accept or refuse, each with its must-not-pass test:
  - All of a statement is judged → `test_stage6_sql.py::test_bl_2519_a_denied_read_after_a_planned_part_is_refused`; `test_every_statement_is_judged_as_the_runner_judges_it` (11 places; the oracle is the real `QueryRunner` on a real mirror: silent exactly where it gives rows, `SQL_REFUSED` wherever it says not allowed); `test_v03s_shipped_queries_are_judged_as_the_runner_judges_them` (53).
  - Never run → `test_schema_only.py::test_sqlite_itself_reports_no_statement_started` (SQLite's own trace names no statement for the corpus and for what passes; its neighbour: the same trace names one that runs), `test_the_statement_never_runs` (the stubs never called, endless recursion returns at once), `test_a_statement_that_fails_when_it_runs_passes_here`.
  - The user's own `EXPLAIN`, `QUERY PLAN …`, a byte-order mark → `test_an_explain_of_its_own_and_a_byte_order_mark_are_not_a_select`; comments alone → `test_a_refusal_says_what_was_refused`.
  - Parameter names → `test_the_parameters_are_the_names_sqlite_asks_for` (strings, quoted names and comments hold none; a name in a later `UNION` arm and in a CTE nobody reads is found); over the wire → `test_prepare_apart.py::test_each_answer_of_ours_is_read_back`, `test_each_statement_gets_the_answer_the_schema_only_database_gives`; an answer not ours → `test_an_answer_that_is_not_one_of_ours_is_unchecked_never_a_pass` (8).
  - The child's limits → `test_a_costly_statement_behind_a_where_is_never_a_pass` (6 shapes), `test_a_chain_past_sqlites_join_limit_behind_a_where_is_a_mistake` (the brief's second case), S2504's own time, memory and starvation tests unchanged, and two new shapes in `test_bounds.py`.
- Tests first, at the merged base 990dd374: `test_stage6_sql.py` 11 failed, 30 passed. Counted there (the base's code by `PYTHONPATH` on an export of it, `app.__file__` in it): of the 550 statements the checker passed 117 the runner refuses (49 of them a second statement); now 0. Of the 53 shipped queries it passed 45, now 47, which are the ones the runner runs.
- Population: the runner's refusal corpus (39 statements), 5 mistakes and 6 good statements, each in 11 places (550); every `query` step of v0.3.0's twelve dashboards (53). Stated limits: SQLite does not look inside a CTE nobody reads, in the run as here; an error that depends on a value (`json('x')`) is the run's.
- Self-mutation: `scripts/mutants.py`, plan in the session scratchpad: 18 loosening mutants, 18 killed. On `schema_only.py`: the statement run instead of explained, the planner's stop back and read as a pass, a statement that is no SELECT passed, the user's own `EXPLAIN` or comments alone not refused first, a numbered name passed, the names lost (2), a refusal or a second statement called a mistake, half a word read as a word, a lack of memory passed. On `prepare_apart.py`: the names lost on each side (2), another statement's text kept, an unknown answer or a timeout passed. On `selfcheck.py`: a blind self-check.

## Verifier
- Part 1, round 1, head ba38e632: PASS WITH FINDINGS (0 High, 0 Medium, 3 Low); 16 min. Attacks: 7 (12,000 generated statements against the real QueryRunner both ways, parameters bound and left out, our `EXPLAIN` undone, denied reads in each clause, cost, protocol, 14 mutants: 13 killed, 1 hung and counted as killed).
- Security red team, run 1, head ba38e632: PASS WITH FINDINGS (0 High, 0 Medium, 3 Low); 14 min. Attacks: 7 (837 forbidden reads, about 125 texts, a token fuzz, execution during the check, the child's limits, stack depth, parameters).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | d | A leading `;` is refused as SQLite's syntax error, not as "not a SELECT". It fails safe; B.3 states it, and S2514 says one text for both when it applies the gate (BL-2510). |
| F2 | Low | d | B.3's list of refusals the runner does not make lacked `;` and the vertical tab. Added. |
| F3 | Low | d | `test_prepare_apart.py`'s docstring still held the belief BL-2519 disproved. Corrected. |
| RT-L1 | Low | e | `SELECT :a, ?1` passes: `?1` is `a` itself, so nothing is hidden. Stated in B.3. |
| RT-L2 | Low | d | `rtreecheck` prepares its own SQL only when it runs; the run's confinement stops it. The words "every action" corrected. |
| RT-L3 | Low | d | "Every name resolved" is not so for a part SQLite drops. Corrected. |

- **For S2514 (the run)**, from the red team: a passed statement may take about 2 s to prepare again in the main process, out of the progress handler's reach; four slow checks fill every place for 10 s, and others are then `not_checked`; the run's thread needs at least the child's stack (3.1 MB was the deepest found; a 2 MB stack crashes the process): check the packaged Windows stack first; `dsum` and `price_asof` pass and the runner lacks them until BC7.
- **For S2514**, from S2513's verifier (round 1, not built): SQLite gives a yes/no as `1` or `0`, and `where` compares a `bool` column with `true` or `false`, so a cell of `1` never equals `true` and the card is empty with no error. How does a yes/no column hold its cells? To settle there; proposed: the run turns the cells of a column typed `bool` into yes/no when it makes the frame (`1` and `0` only; anything else is `SHAPE`), with the must-not-pass test `where {field, equals: true}` over an SQL `1`.

## Retro
- Part 1: build about 45 min, fix about 10 min, 1 verifier round and 1 red team run, findings 0H/0M/6L. Cheaper gate: a check that copies a runner is tested against that runner on generated input in its first slice.
