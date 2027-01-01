# S1535: a refusal's issues are judged as its details are (BL-1583)

## Brief
`S1531-window-only-fields.md` binds here (the owner's rule "A", 2027-01-01; shared-layer §2.1). Only what is this slice's own is below.

- **Policy question** (PROCESS.md §3.1):
  1. **The setup:** any refusal with `issues` that an AI app gets: a call that does not fit its input, an import edit that does not fit a line. No policy can forbid it: the AI needs the place to correct its call. What can be forbidden is an issue that is not one, and the owner's rule does that.
  2. **The family's history:** S1531, four rounds on the walk and on what may be declared. Neither is touched: the walk that exists is asked one more question.
  3. **What the rule infers that the data does not state:** nothing. `DomainError` declares `issues: tuple[Issue, ...]` and `Issue` two texts; a value is that or it is refused. Not inferred, so a limit: whether a text in `path` or `message` is ours.
  4. **Supported setups:** as §2.1: one window on the workspace, AI apps over `POST /mcp`, the assistant in process. An `Issue` subclass or a list of issues exists in no setup today; only our own later code can make one.
  5. **One mechanism:** none new.
- **Goal:** every refusal `Dispatcher.call` gives an AI, with details or without, has issues that are exactly `Issue`, in the kernel's own copy; else `INTERNAL` and the log's `op.not_as_declared`.
- **Where issues come from today** (every construction in `backend/src/app`, found by syntax tree: 17 in 10 files; no subclass of `Issue`, no other record put among them, each `issues=` a tuple; each `path` and `message` a plain text):

  | Source | Path | Message | Whose text |
  |---|---|---|---|
  | `ops.dispatcher._validated`, `_addressed`; `mcp.server._workspace` | The pointer of the field; for an argument nobody asked for, its name | Pydantic's or our validator's. Pydantic's for a wrong `kind` quotes it | Ours, and the caller's own (the name, the `kind`) |
  | `importing.judging` (4 kinds of fault), `importing.operations` (5 raises) | `/edits/{i}/…`, `/scope…`, `/statement/…` with our field names | Ours, with a count, a line's id, or a date order or sign of our closed words | Ours |
  | `transactions.fold`, `transactions.draft_operations` | `/steps/{i}/…`, `/remove/{i}` | Fixed texts | Ours |
  | `accounts.checks`, `accounts.check_edits` | Fixed, or `/amounts/{i}/number` | Fixed; two name the account asked for, one the account whose pad fills the check | Ours, and **an account's name from the ledger** |
  | `platform.engine_jobs.preview` | Empty | One fixed text | Ours |
  | `api.errors` (2) | The pointer in the request | Pydantic's, or ours | The window's only: no AI call passes there |

  Not issues of a refusal: `RECIPE_INVALID`'s `issues` are its **details** (`RecipeProblem`, its own class of `app.platform.errors.registry`), and `RecipeIssue` stands in outputs. S1531 judges both already, and the MCP encoder wraps their texts.
- **What the window gets:** the refusal as raised, byte for byte; it does not pass here.
- **What an AI gets** when an issue is not as declared: `INTERNAL`, whole; the log names the operation, `<CODE>.issues.each…` and the two types, never the value.
- **The texts inside** (a stated limit; the kernel cannot judge a text): **no text of a statement file stands in an issue today.** Where one could, for an AI app: a message of `importing.judging` (it holds the whole line, payee and amount too), one of `importing.operations` (`stage_rows`' cells, a source's stated facts), a validator of an input that quotes the value, a path built from a key that is not a field's name. P8 writes beside the first two. Held by "What P8 must keep to", point 5, and by P8's own tests.
- **Implements:** BL-1583; shared-layer §2.1. ADR-0033, ADR-0073. **Capabilities:** none of its own (kernel).
- **Invariants touched:** INV-09, INV-22, INV-23.
- **Kind and weight:** product code; Full (what reaches an AI app). Verifier, security red team, mutants.
- **Write path:** none. **Dependencies added:** none. **Boards:** none.
- **Acceptance tests:** `tests/ops/test_window_only.py`, `tests/architecture/test_window_only_fields.py`. *Must not pass:* a subclass of `Issue` with a marked field, a dictionary, a model or a list in the place of issues, with and without details; an issue changed after it was judged; a window's refusal changed.
- **Neighbours:** a joined run's one refusal given to the window and an AI (never changed); the MCP encoder's `issues`; `changes.apply`'s `outcome`; the strict dispatcher of the tests.
- **Expected doc impact:** shared-layer §2.1; `app.ops.window_only` and `app.ops.dispatcher`; S1515's point 11; the backlog; the roadmap.
- **Open questions:** none.

## Decisions
All by the agent.

- **Every refusal that leaves `Dispatcher.call` for an AI goes through `_refusal`,** also one with neither details nor issues: one rule with no shortcut to get wrong. It costs one short step on a worker thread, where the MCP server writes the refusal anyway.
- **The issues are judged as `tuple[Issue, ...]`,** what `DomainError` declares. A list is refused too, an empty one as well: it could grow after it was judged.
- **The walk is not touched,** and the registry asks nothing new: `Issue` is one class of ours, held by a test.
- **Inferences added:** none.

## Hand-off
Built: `app.ops.dispatcher._refusal` with `_details` and `_issues`. Tests: W `tests/ops/test_window_only.py`, F `tests/architecture/test_window_only_fields.py`.

- **Seen failing on `d175a60b`:** 22 cases of W. F's new test passes there: it holds what was right.
- **Checks and their must-not-pass tests:**

  | Check | Test |
  |---|---|
  | Each issue is exactly `Issue`, in a tuple, with texts inside; with details and without; the log names the place and the types | W `test_a_refusal_whose_issues_are_not_exactly_issues_is_internal` (10 shapes, each twice) |
  | An AI gets the kernel's copy, and the refusal raised is never changed | W `test_a_refusals_issues_reach_an_ai_as_a_copy_that_says_the_same` |
  | End to end: `INTERNAL` over MCP; over HTTP the window gets the refusal as raised | W `test_over_mcp_a_marked_issue_is_internal_and_over_http_the_window_gets_it_as_raised` |
  | `Issue` is a path and a message and nothing else | F `test_an_issue_is_a_place_and_a_message_and_nothing_else` |
- **The red team's repro:** `raw_line` goes out on `d175a60b`, and `INTERNAL` here.
- **Mutants:** 14 on the changed lines: 14 killed.
- **Population:** the 17 constructions of `Issue` in the brief's table, found by syntax tree, and every `issues=` beside them: all tuples of `Issue`. 9,710 tests of ops, mcp, api, architecture, importing and recipes pass with a strict dispatcher where they use one, so no real refusal is blocked there.
- **Cost:** 0.1 ms for one issue, 1.9 ms for 1,000, 207 ms for 100,000 (one call's wrong fields; the 1 MiB request cap bounds them), on a worker thread.
- **Stated limits:** the texts in a `path` and a `message` are not judged (the brief). Two such texts that are not ours go out unmarked today, neither of a statement file: BL-1584.
- **Not judged, a stated limit:** the refusals the MCP server makes itself before it dispatches (access off, no key, an unknown tool, a `workspace` that is no text, busy): no details, fixed texts of ours. To judge them there, an issue not as declared would need its own `INTERNAL` answer and log line: more code than the one fixed text is worth (agent).
- **New regexes:** none. **Dependencies:** none. **Contracts:** no change.

- **Merged:** `lane/import` at `320b0e53` (S1533). One conflict, two backlog rows filed at one place: all kept, BL-1583 as it is here.

## Verifier
- Round 1, head `5ade909d`: PASS WITH FINDINGS (0 High, 0 Medium, 1 Low). No confirming round (IMP-0157).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V-1 | Low | d | "Every refusal an AI gets" was not true of those the MCP server makes before it dispatches. A stated limit, in shared-layer §2.1, `app.ops.window_only` and BL-1583. |

## Security red team
- Run 1, head `5ade909d`: PASS WITH FINDINGS (0 High, 0 Medium, 2 Low). It also found that pydantic's message quotes a whole nested value: added to BL-1584.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT-1 | Low | d | P8's acceptance list named only `raw_line`. It asks for a canary in every cell and title, over every answer and refusal of P8's operations. |
| RT-2 | Low | d | Point 11 named a cell's text, not what is made from one. It names both. |

## Retro
- Build 80 min, fix 10 min, 1 verifier rounds, findings 0H/0M/3L. Cheaper gate: S1531's brief listed the ways out of a refusal and left its issues out of the table. Process checks: ruff 1 catch / 0 false positive.
