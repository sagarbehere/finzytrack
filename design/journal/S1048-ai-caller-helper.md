# S1048: one place that reads a caller's kind (`is_ai_caller`, `is_ai_app`)

## Brief
- Policy question (PROCESS.md §3.1): none. The slice adds no mechanism and no outcome: it moves the existing reads of a caller's kind behind named predicates, with the same truth table, and adds a structure check. Its family has no fix rounds (S1035, S1006 landed in one round each on the caller checks).
- Goal: BL-1138 (dependency review T11, ADR-0072's amendment of 2026-12-27): "is this caller an AI" is answered in one place, `app.platform.callers`, and an architecture test refuses a new comparison of a caller's kind with a kind literal outside it, so L-assistant's AS1a widens the AI rules where they are named, not at scattered `kind == "agent"` sites.
- **Pushback on the row's wording, decided here (escalation rubric: naming and structure are the agent's):** the row asks for one helper, `is_ai_caller`, "for 'is this caller an AI app'", used by every check that compares `kind == "agent"`, so that it later widens to the assistant. The code says otherwise. Every one of the 6 backend and 5 frontend `"agent"` comparisons is a rule of **outside AI apps over MCP** that the built-in assistant is deliberately outside of, by the docstrings that state it:
  - `callers.caller_of`: only an `agent` carries a key;
  - `PlanStore.drop_agent_plans`: "The assistant's plans stay: its switch is its own (ADR-0021)";
  - `applies.may_apply`: an AI app without a key never applies (the assistant has no key);
  - `WorkspaceApplies._reserve`: the per-key changes-per-hour limit ("None: the window and the built-in assistant");
  - `Dispatcher.check_caller`: the "Allow AI apps" switch and the key list ("None for the window and the assistant");
  - `dispatcher._allowed`: the key's level ("The window and the assistant have no key");
  - frontend: the "as claimed" note (`detail.ts`, `ChangeDetailPage.vue`; the assistant's name is Finzytrack's own), the Undo chain by key (`undoChain.ts`, `ActivityPage.vue`), the gallery's keyed party (`activityServer.ts`).
  A single `is_ai_caller` used there and widened to the assistant later would make every assistant call `AGENT_NO_KEY` and drop its plans when AI apps are switched off. "Is this caller an AI" already exists, spelled `kind != "window"` at about 30 backend sites (the plan quotas, `ai=` on proposals, sessions, the trail's review band, `when_agrees`), and it includes the assistant today. So the slice names **two** predicates in `app.platform.callers`:
  - `is_ai_caller(c)`: `c.kind != "window"`, an AI app or the built-in assistant (every `kind == / != "window"` site);
  - `is_ai_app(c)`: `c.kind == "agent"`, an outside AI app over MCP: keys, the "Allow AI apps" switch, the per-key limit and level (every `kind == / != "agent"` site).
  The frontend gets `isAiApp` beside `partyView` in `components/app/party.ts`. L-assistant §B.3 item 2's "AS1a … makes each test 'an AI caller' (`kind != "window"`)" is amended to say this: AS1a reviews each `is_ai_app` site, and by default keeps it an outside-app rule.
- Rules that infer something the data does not state (asked by the orchestrator):
  - `is_ai_caller` reads "not the window" as "an AI": a kind added later is an AI by default (the restricted side, fail closed). Stated in its docstring.
  - The frontend's `partyView` draws any kind other than `window` and `assistant` as an agent (unchanged; the same fail-closed reading).
  - The kind itself is stated by the transport, never claimed: `app.api.callers` marks a call `agent` only once its signature holds, else `window`; the assistant's kind is set by its own engine (not built). The name (`client`) stays a shown claim (`test_caller_identity.py`, unchanged).
  - The scope marker `scope[CALLER_KEY] == "agent"` (`api/callers.py`, `api/mcp_route.py`) is a transport marker, not a `Caller`'s kind; it stays a string compare, outside the new rule (stated limit).
- Vertical design: none (Platform row).
- Implements: BL-1138; ADR-0072 amendment of 2026-12-27 (T11); shared-layer §2.1 (the caller); L-assistant §B.3 items 2-3.
- Capabilities: none changed (an internal structure change; no behaviour).
- Invariants touched: none directly. INV-22 (fail closed on unknown) is where `is_ai_caller`'s default for a new kind is argued.
- Kind and weight: product code, a behaviour-preserving refactor plus an architecture test: Light, one verifier round. Its predicates sit under security checks (the AI-apps switch, keys, levels), so the self-mutation runs on them.
- Write path: none.
- Dependencies added: none.
- Boards: none (no screen changes).
- Acceptance tests (new, must fail on 284a8b18):
  - `backend/tests/architecture/test_caller_kind_reads.py`: the source scan of `app` finds no comparison of a `.kind` or `kind` with a caller-kind literal outside `app.platform.callers`, with its must-not-pass shapes (`==`, `!=`, `in` a tuple, reversed operands, `match … case "agent"`) and pass shapes (a plan class, a scope marker, an op's kind);
  - `backend/tests/platform/test_callers.py` (added cases): the truth table of `is_ai_caller` and `is_ai_app` over the three kinds;
  - `frontend/tests/unit/oneWay.test.ts` (added cases): the lint config refuses `=== 'agent'`, `!== 'agent'`, `'agent' === x` and `case 'agent':` in a page and a template, and lets `isAiApp`'s own file through; `party.test.ts` (or its neighbour) for `isAiApp`.
- Expected doc impact: L-assistant §B.3 item 2; shared-layer §2.1's caller line names the two predicates; `callers.py`'s module docstring; backlog BL-1138 `in-progress`. No user docs, no ADR (the row's intent holds; only its one-helper wording changes, recorded here).
- Neighbours: (1) every way in: each read of a caller's kind in `backend/src/app` (the scan's inventory, counted in the hand-off) and in `frontend/src`; (2) shared: `test_one_caller.py` (kind sets), `test_caller_identity.py` (identity), the dispatcher's and applies' existing tests, which hold the behaviour unchanged; `when_agrees` changes from a kind to a caller, its tests follow; (3) silent: no wire, record or error changes (the contract and generated files unchanged: `check_generated.py`).
- Open questions: none.

## Decisions
- Two predicates, not one (agent; the reasons above): `is_ai_caller` (not the window) and `is_ai_app` (an outside AI app); the row's single helper would have joined the assistant to the key and switch rules on its widening.
- The backend rule matches a comparison whose other side is a `kind` name or a `.kind` attribute, not any use of the literal, so a plan class (`plan_class == "window"`) and the transport's scope marker are not caller kinds (agent). **Superseded in fix round 1 (verifier F1):** any comparison or `case` pattern with a kind's text, whatever the other side, with the plan class and the scope marker as the two named exceptions by module and source.
- The frontend rule refuses an equality comparison or `case` with the literal `'agent'` (the only uses of it in `src` are caller kinds); `'window'` and `'assistant'` comparisons stay in the frontend, where they choose words (`partyView`) and the Who filter's values (`activityFilters.ts`), not rules (agent; the row's scope is the `'agent'` checks). Fix round 1 (F2): also `Object.is`, `startsWith`/`endsWith`, an array holding the text and a constant named for it, in every folder of `src` (src/api and src/platform repeat their lists).
- `when_agrees` takes the caller rather than its kind, so it asks `is_ai_caller` (agent).

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - backend scan `test_caller_kind_reads.py` → `test_the_rule_refuses_a_kind_compared_with_a_literal` (11 shapes: `==`, `!=`, reversed, a parameter `kind`, `in` a tuple, `not in` a set, inside a boolean, a chained comparison, `match … case "agent"`, a `case` of alternatives); pass shapes (`plan_class == "window"`, the scope marker, `op.kind == "stage"`, `a.kind == b.kind`, a `match` on another kind) in `test_the_rule_lets_through_other_texts_and_kinds`; the home in `test_the_home_may_read_the_kind`. On 284a8b18 the whole-tree test failed with 37 findings.
  - frontend lint `oneCallerKind` (eslint.config.js) → `oneWay.test.ts` "must not pass: a caller’s kind compared with 'agent' outside party.ts" (6 script shapes in a page, a component and the gallery, a template); party.ts and the predicate pass. With 284a8b18's eslint.config.js the 8 refusing cases failed (run in this checkout).
  - `is_ai_caller` / `is_ai_app` → `test_callers.py::test_an_ai_caller_is_anything_but_the_window_and_an_ai_app_is_an_agent`, `test_every_kind_has_its_reading` (on 284a8b18: ImportError); `isAiApp` → `tests/unit/components/party.test.ts`.
  - `when_agrees` now takes the caller → `test_propose_check.py::test_s2003_*` (on 284a8b18 `test_s2003_the_windows_failing_check_is_never_refused` failed: the old function read a `Caller` as an AI's kind).
- Self-mutation (`scripts/mutants.py`, plan in the scratchpad; the security checks behind the predicates; the real-engine tests deselected, the copy has no engine venv): 8 loosening mutants (the assistant not an AI; a keyless agent not an app; an operation offered to the assistant though window-only; the assistant applying any plan; the assistant's failing check let through; the assistant reading another caller's session; the switch skipping a keyless agent; the assistant's plans in the window's quota): 7 killed, 1 survived (`assistant-sees-sessions`: no test read a session as the assistant) → `test_session_store.py::test_the_assistant_reads_only_its_own_session_and_the_window_reads_the_assistants`, then killed (rerun below).
- Population: every comparison of a caller's kind in `backend/src/app` outside `app.platform.callers`, found by the scan itself on 284a8b18: 37 in 36 lines across 14 modules; in: 5 with `"agent"` (→ `is_ai_app`) and 32 with `"window"` (→ `is_ai_caller`), 0 with `"assistant"`; out: `plans.py`'s `plan_class == "window"` (a quota class), `mcp_route.py`'s scope marker (a transport string), and `callers.caller_of`'s key rule (the home). `frontend/src`, outside tests: 6 comparisons with `'agent'` in 5 files (`detail.ts` 2, `ChangeDetailPage.vue`, `ActivityPage.vue`, `undoChain.ts`, the gallery's `activityServer.ts`) → `isAiApp`; the `'window'` and `'assistant'` comparisons stay (`party.ts`'s words, `activityFilters.ts`'s Who values, the gallery's 2 reads of an AI applier). The row's "11 comparisons" are the 5 backend and 6 frontend `agent` ones; its "about 30 uses of the literal" include assignments, types and the generated API, which are not comparisons.
- New regexes: none on an input. The lint selectors' anchored alternations (`/^[!=]==?$/`, `/^(startsWith|endsWith)$/`) run on our own source at lint time.
- Population oracle: the scan found the inventory, and a separate grep of `kind ==`/`!=`/`in` with the three texts gave the same set plus the two non-caller comparisons. Fix round 1's broader rule, run on c343d6f6 (the verifier's `broad.py`), finds exactly those two.

## Hand-off, fix round 1
- F1 → `test_caller_kind_reads.py`, the broader rule: 20 must-not-pass shapes; the two exceptions pass only in their own module (`test_each_exception_passes_only_in_its_own_module`).
- F2 → `oneWay.test.ts`: 5 more shapes and 5 folders; 8 of these failed on c343d6f6's lint config.
- F3 → the verifier's six swaps rerun with the new tests (`swaps.sh` in the scratchpad, each copy's `app.__file__` in the copy): 6 killed. M15 is equivalent while the assistant's caller has no name (L-assistant B.3 item 1); its test names one, to pin the rule.
- Round 1, head c343d6f6 (rebased onto c8873c46 as b2d07b81; its fixes are a3d6918c): PASS WITH FINDINGS (0 High, 3 Medium, 1 Low). Attacks: the 43 sites' truth tables (behaviour preserved), bypass probes of both rules, 20 predicate-swap mutants (6 survived).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | c | The AST rule missed a kind under another name, `d["kind"]`, `caller_json(c)["kind"]`, `str(c.kind)`, `"agent" in (c.kind,)` and class or mapping patterns. Fixed: the verifier's broader rule with two named exceptions; `test_caller_kind_reads.py` gains 9 must-not-pass shapes and `test_each_exception_passes_only_in_its_own_module`. |
| F2 | Medium | c | `oneCallerKind` was missing from the src/api and src/platform blocks (later config replaces options). Fixed there, plus `Object.is`, `startsWith`, an array and a named constant; `oneWay.test.ts` cases for each and per folder (8 failed on c343d6f6's config). A lookup keyed by kind is a stated limit. |
| F3 | Medium | c | 6 predicate-swap mutants survived (M7, M13, M15, M16, M18, M19): no test called those sites as the assistant. Fixed: one assistant test per site (`test_query_ops`, `test_add_operation`, `test_session_operations`, `test_staged`, `test_session_store`, `test_applies`); the swaps rerun: 6 killed. |
| F4 | Low | d | `is_ai_app`'s docstring and shared-layer §2.1 now say it is true for `agent` only, so a new kind's key, switch, level and rate rules are decided by its slice. |

## Golden changes
- none

## Retro
- Build 95 min, fix 50 min, 1 verifier round, findings 0H/3M/1L. Cheaper gate: a predicate-swap mutant per call site, run before the hand-off, would have found F3 in the build. Process checks: self-mutation 1 catch / 0 false positive (the assistant's session read); verifier mutants 6 catches / 0 false positives; architecture scan 37 catches / 0 false positives (the refactor's inventory); lint rule 6 catches / 0 false positives.
- Owner's batch: BL-1138's single `is_ai_caller` would have joined the built-in assistant to the AI-app key and switch rules; it landed as two predicates, `is_ai_caller` and `is_ai_app`.
