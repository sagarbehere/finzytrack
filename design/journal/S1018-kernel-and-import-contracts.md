# S1018: The engine's kernel package and import contracts in both packages; the product never passes `--test-ops`

## Brief
- **Goal:** two backlog rows.
  - **BL-1033 (Θ1 K1; broad review R-6, sources A-5, B-3).** ARCHITECTURE §2.4 says import-linter holds rules 1-3
    "from the first commit, with no transitional exemptions", but:
    - **engine:** nothing checks the engine's package graph, and `ledger` and `mirror` import each other
      (`mirror.store`, `mirror.publish` and `mirror.build` import `ledger.core.{effect,targets,ledger_set,paths}` and
      `ledger.overlay`; `mirror.core.rows` imports `ledger.grammar`; the ledger's jobs and `ledger.core` import
      `mirror`). The domain values (number text, place, content hash, account kinds, `EXACT`) live in the cache
      package (`mirror/core/rows.py`).
    - **backend:** no contract for `*.core` purity (deferred "until the first slice core exists", which S0307 added),
      none for the per-slice layers, and `importing/core/session.py` imports `app.platform.sessions` (pathlib and the
      session-file adapter) to declare its `Family`.
    Fix: a `ledger_engine.kernel` package holding the values both sides share, depending only on the Beancount port
    (and the file-system port's pure values); the engine layered `protocol > ledger > mirror > kernel > fs | tla`
    with the port at the bottom; import-linter contracts for the engine (layers, the port at the bottom, kernel and
    `*.core` purity, default-deny) run by the hooks and CI like the backend's; the backend's `*.core` purity and
    per-slice layers contracts; `Family` declared outside `core/`; an architecture test that every `*.core` is under
    the purity contract or a named exception. ARCHITECTURE §2.4 made true.
  - **BL-1051 (R-38, A-23; security).** A test that the product's `EngineCommand` never carries `--test-ops` (the
    `test.gate` op writes to any path and is registered only with that flag).
  - Out of scope (unless a move forces them): BL-1034 (one decoder of the `postings` rows, one home per value),
    BL-1035 (`key_digest`). The two row decoders move into the kernel **unchanged** (BL-1034 joins them there).
- **Vertical design:** none.
- **Implements:** ARCHITECTURE §2.0, §2.4 rules 1-3; EP-01 (functional core), EP-11 (kernel vs slices), EP-23 (one
  home per concept); ADR-0054 (the engine split); INV-02 (Beancount only through the port; unchanged).
- **Capabilities:** none (structure); the capability check runs unchanged.
- **Invariants touched:** INV-12 (layering; now checked in the engine too), INV-02 (the gateway rule; its tooling is
  untouched: the port stays at `ledger/beancount_port.py`).
- **Kind:** product code (shipped), a structural refactor with no behaviour change, plus the gates' contracts
  (tooling) and a security regression test. Weight: **Light** ("other product code": no new write path, outcome,
  finance meaning, input or surface; the write path's modules only change their imports) and Light tooling for the
  contracts; verifier, one round.
- **Risk class / lane:** Medium / full lane (code moves on the write path's read side: the preview's effect and
  target resolution decoders, the publish's fingerprint; behaviour must not change).
- **The bytes it protects:** none new; the moves must leave every write and its outcome byte-identical, proven by the
  engine and backend suites (the write-path sweeps, conformance replays, the INV-21 goldens, the mirror checksums and
  the oracle tests).
- **Which real setup needs this, and can a policy forbid the rest?** Not a runtime mechanism: it serves every later
  slice (lane cores, TS5, BL-1034) by making the documented layering checked. No policy alternative.
- **Has this mechanism or its family needed two or more fix rounds before?** No (the backend contracts landed in
  S0027/S0103/S0228 in one round each).
- **Acceptance tests (written first, fail on b9a10d74 unless tagged):**
  - `engine/tests/architecture/test_contracts.py`: the engine's contracts hold on the tree (fails on base: the cycle,
    and the file does not exist); a planted violation breaks each contract (layers each way, the port importing an
    engine module, a core or the kernel importing a shell, an adapter or each forbidden I/O module); a must-pass of
    the allowed directions; every top-level part of `ledger_engine` is layered or exempt; every `*.core` package and
    the kernel are sources of the purity contract.
  - `backend/tests/architecture/test_contracts.py`: new plants for `*.core` purity (each rule-3 entry) and the
    per-slice layers; `test_every_core_is_pure_or_a_named_exception` (fails on base: no such contract).
  - `backend/tests/test_main.py` (BL-1051): the product's commands (venv and packaged, the self-check's) carry no
    `--test-ops` in `argv` or the spawned argv, and an AST scan of `backend/src` finds no product call that passes
    `test_ops` (or names the flag outside `EngineCommand`), with its must-not-pass plants. `@regression-guard`: the
    product is right today; the test pins it.
  - Behaviour unchanged: the whole engine and backend suites, the oracle tests (INV-21 goldens, write corpus) and
    `check_generated.py` (mirror DDL, checksums, protocol schema).
- **Dependencies added:** `import-linter==2.15` in the engine's `dev` group (BSD-2-Clause; dev only, not bundled; the
  same version the backend has pinned since S0027, so older than 14 days); its dependencies as the lock resolves them
  under `exclude-newer` (listed at hand-off).
- **Expected doc impact:** ARCHITECTURE §2.0/§2.4 (the engine's layers and contracts, rule 2 as checked, rule 3's
  engine sentence, the exception list); `engine/CLAUDE.md` (the kernel, the homes moved, the contract gate);
  `design/ENGINEERING.md` homes if named there; `scripts/concept_counters.py` homes; backlog rows; the pre-push hook
  and CI run the engine's `lint-imports`.
- **Neighbours:** not a runtime mechanism (no user act, wait, pool or text). What it shares: the pre-push hook's
  package checks list (`check_push.py`'s `_PACKAGE_CHECKS`, which a green record needs) and CI's engine job; both get
  the new step; `test_push_gate`'s pins follow.
- **Open questions:** none for the owner. Pushback on the review's shape, decided below.

## Decisions
- **`ledger > mirror`, not `ledger | mirror` (agent).** The review's guard reads "`protocol > ledger|mirror > kernel`".
  The ledger's jobs (save, preview, rebuild, open) publish and read mirror generations: they are the mirror's callers,
  so independence would need the jobs moved into a package of their own above both, a large move with nothing it
  checks that `ledger > mirror` does not. The cycle is broken in the direction the code already has: the mirror
  imports nothing of `ledger_engine.ledger` except the port.
- **The port stays at `ledger/beancount_port.py` (agent).** Its path is the INV-02 gateway's (`check_engine_boundary`,
  `test_load_rule`, which follows the port through the `ledger` package); moving it is a separate change to a guard of
  ledger data. The layers contract therefore names it as the bottom layer with one explicit ignore line
  (`ledger_engine.** -> ledger_engine.ledger.beancount_port`), and a contract of its own forbids the port any engine
  import, so the ignore cannot hide a cycle. Backlog row filed for the move (see Hand-off).
- **What moves into `ledger_engine.kernel` (agent):** `grammar` (from `ledger/`; the account and currency grammar is a
  kernel concept and `kinds` needs it), `values` (from `mirror/core/rows.py`: `EXACT`, `ROUNDING`, `number`, `iso`,
  `json_value`, `meta_json`, `meta_text`, `Place`, `place`, `location`, `hash_input`, `content_hash`, `KINDS`,
  `kinds`, `SOURCE_PREFIXES`, and the kind lists `SOURCE_ROOTS`, `CATEGORY_KINDS`, `HOLDING_KINDS`, which EP-23's
  counter reads as the account-kinds concept and so must sit in its home), `ledger_set` and `paths` (from `ledger/core/`; the mirror's publish stamps the
  fingerprint and compares path keys), and the two `postings`-row decoders with their shapes, unchanged
  (`booked`: `effect.Leg`, `Booked`, `Sums`, `add_to`, `sums_of_rows`, `booked_of_rows` and the store's
  `BOOKED_COLUMNS`; `found`: `targets.COLUMNS`, `Ref`, `ShownPosting`, `Shown`, `Found`, `Lookup`, `found_of_rows`).
  No re-exports: every importer names the new home. The mirror's row builders, `ParseKeys` and the schema stay in
  `mirror/core`; `ledger.core` may import `mirror.core` (both pure, and `ledger > mirror`).
- **`mirror.build.build` takes a structural `Loadable`** (the four fields it reads) instead of `ledger.overlay.Loaded`.
- **One home, not two (agent; the orchestrator's stop-hook note):** the concept homes moved with their code
  (`scripts/concept_counters.py`: `account-grammar`, `currency-grammar`, `account-roots`, `balance-check` to
  `ledger_engine.kernel.grammar`; `account-kinds`, `number-format` to `ledger_engine.kernel.values`). With the number
  home in the kernel, `ledger/precision.py`'s two hand-written `format(x, "f")` (reviewed sites whose reason was "the
  ledger package does not import the mirror's builders") now call `values.number`: same text, two reviewed sites gone.
- **import-linter's overlap rule (found while testing the contracts first):** a forbidden contract skips a forbidden
  package that holds the source, so `ledger_engine.ledger` as a forbidden module never stopped `ledger.core` (or the
  port) importing a sibling shell (a plant of `ledger.core -> ledger.policy` passed). The engine's contracts name the
  packages' modules by wildcard (`ledger_engine.ledger.*`, `ledger_engine.mirror.*`): a new module is held at once, the
  overlap skips only the source's own package. Plants of a module with no I/O beside the core pin it.
- **Backend `app.boot.core` is a named exception (agent):** it is "Pure" by its docstring but imports the platform's
  outcome types from modules that do I/O (the engine jobs, the registry; checked: 11 chains) and `pathlib.PurePath`.
  Splitting those types is not small; `boot-core-direct` holds its own imports (indirect allowed, `PurePath` ignored)
  and BL-1064 is filed. The slice cores (`app.importing.core`) are under the full contract; a test fails on any
  `*.core` under neither.
- **`Family` declared in `app.importing.session_family`** (the slice's shell): `core/session.py` keeps the chart, the
  fold and the names, and imports no store.
- **Rule 2 as checked:** no slice has `usecases` or `schemas` modules; `slice-layers` makes `usecases` and `core`
  optional layers under `operations`. ARCHITECTURE's "`schemas` importable only by operations and use cases" described
  a module no slice has; it now says the models are declared in `operations.py`.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- **Checks that accept, tag or refuse, each with its must-not-pass test:**
  - `engine/.importlinter` `engine-layers` → `engine/tests/architecture/test_contracts.py::test_a_planted_violation_breaks_its_contract` (mirror → ledger shell or core, mirror.core → a ledger job, kernel → mirror.core or ledger.core, ledger → protocol, protocol → `__main__`, fs → kernel, fs → tla); must pass: `test_the_allowed_directions_pass`.
  - `cores-pure` round 1 (V-2): every module of `fs` but `fs.port` and `fs.pathmodel` (themselves sources) → plants of a new `fs` module with no I/O import, `fs.port` importing `this_os`, `fs.pathmodel` importing `os`.
  - `port-at-the-bottom` → the same test (the port importing the kernel, a module of `ledger/`, `fs.port`).
  - `cores-pure` → the same test (a core or the kernel importing a shell, an adapter, `protocol`, a sibling module with no I/O: `ledger.policy`, `mirror.build`) and `test_each_forbidden_module_is_refused_in_each_core` (16 modules x 3 sources).
  - Engine inventories → `test_a_new_top_level_package_in_no_layer_is_reported`, `test_a_new_core_package_outside_the_purity_contract_is_reported`.
  - `backend/.importlinter` `slice-layers`, `cores-pure`, `boot-core-direct` → `backend/tests/architecture/test_contracts.py::test_planted_violation_breaks_its_contract` (new rows), `test_each_forbidden_entry_is_enforced` (rule 3's list for the import core; for the boot core's own imports), `test_a_new_slice_core_outside_the_contract_is_reported`; must pass: `test_allowed_direction_passes` (a core using the domain and the platform's pure tables; operations importing their core).
  - BL-1051 scanner (`tests/test_main.py::flag_requests`) → `test_BL1051_a_request_for_the_test_ops_is_seen` (seven shapes since round 1: by position to `_bootstrapped`, and `**` to a constructor); must pass: `test_BL1051_the_default_command_is_not_flagged`. Stated limit: a flag assembled at run time from pieces is not seen; the behavioural test (`..._commands_never_carry_test_ops`) covers the commands the product builds.
- **Self-mutation** (`scripts/mutants.py`, plans in the session scratchpad; each command imports the copy's own `app` / `ledger_engine`, asserted in the command: the module's file lies under the copy's `src`): backend 7 tried, 7 killed (`_bootstrapped`
  always adding the flag; `main` asking for it in the venv and the packaged command; the scanner missing the keyword;
  `cores-pure` without `app.importing.core` or without `app.platform.adapters`; `slice-layers` without `core`). A
  first backend run showed the three contract mutants surviving: its command filtered the contract tests out with the
  `-k` meant for `test_main.py` (the plan's fault, not the tests'); rerun with two commands, all killed. Engine 6 tried,
  6 killed (`cores-pure` without `ledger.*`, or naming the packages instead of their modules, or without `uuid`; the
  port's contract naming `ledger` as a package; `ledger | mirror` as one line; the kernel not a source).
- **Dependencies added (engine dev group only, never bundled; V-3):** `import-linter` 2.15 (BSD-2-Clause, published
  2026-09-04), and as the lock resolved them under `exclude-newer = "14 days"`: `grimp` 3.20 (BSD-2-Clause,
  2026-11-13), `rich` 15.0.0 (MIT, 2026-04-12), `markdown-it-py` 4.3.0 (MIT, 2026-11-10), `mdurl` 0.1.2 (MIT,
  2022-08-14); `click` and `pygments` were already locked. The backend's lock has `grimp` 3.17 (resolved earlier);
  each environment's lock is its own and both pass their contract tests, so they are left as resolved.
- **Population:**
  - Engine top-level parts, by disk: 7 (`__main__`, `fs`, `kernel`, `ledger`, `mirror`, `protocol`, `tla`; `__init__` excluded), every one in a layer.
  - Engine `core` packages and the kernel, by disk: 3 (`kernel`, `ledger.core`, `mirror.core`), all sources of `cores-pure`.
  - Backend `*.core` modules or packages, by disk: 2 (`app.importing.core`, `app.boot.core`): 1 under `cores-pure`, 1 named exception (BL-1064).
  - Backend slices: 6 on rule 1's line = the 6 containers of `slice-layers`.
  - BL-1051: every `.py` under `backend/src` (189 files) scanned; 1 allowed site (`EngineCommand._bootstrapped`'s literal).
  - Moved names: every importer found by pyright (strict, 0 errors) and the tokens of each module; the string paths by `git grep` (tests' path lists, concept homes, capability rows, current docs; journals left as history).

## Verifier
- Round 1, head 4bc16b9c: PASS WITH FINDINGS (all Low). Settled in the landing commit; no round 2 (Light).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V-1 | Low | c | The BL-1051 scanner missed `_bootstrapped(python, site, True, ...)` and `**{"test_ops": True}`. It now flags any `_bootstrapped` call outside its home and any `**` to a command constructor; three plants added (`test_BL1051_a_request_for_the_test_ops_is_seen`). |
| V-2 | Low | c | `cores-pure` forbade five named `fs` adapters, so a new one passed. It forbids `ledger_engine.fs.*` and allows only `fs.port`, `fs.pathmodel`, now sources themselves; plants of a new adapter and of the two importing I/O. |
| V-3 | Low | d | The transitive dev dependencies, licences and dates are listed in the Hand-off; the grimp version difference is noted there. |
| V-4 | Low | d | Stale homes in docstrings and specs (`rows.number`, `rows.EXACT`, `rows.place`, `rows.json_value`, `effect.Booked`, the decoders, `targets.Shown`, the session family, the write-port sentence) now name the kernel; the protocol schema is unchanged (regenerated, no diff). |
| V-5 | Low | d | The journal named the helper `test_ops_uses`; now `flag_requests`. |
| Q (attack 5) | — | c | An import contract cannot catch a clock or file read through an allowed stdlib module (`datetime.now()`, `glob.glob`, `io.open`) in a core: BL-1065 (an AST check), stated in ARCHITECTURE §2.4 rule 3. |

## Retro
- Build about 200 min, fix about 25 min, 1 verifier round, findings 0H/0M/5L. Cheaper gate: an import-linter forbidden contract should be checked with a plant per kind of target it claims (a sibling module, a new module) before it is trusted; two of the five findings were such gaps (the overlap rule, the named adapters). Process checks: the pytest collection of a `test_`-named helper (caught by the full suite at the hand-off head, 1 catch).
