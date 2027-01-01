# S1535: a refusal's issues are judged as its details are (BL-1583)

## Brief
`S1531-window-only-fields.md` binds here (the owner's rule "A", 2027-01-01; shared-layer §2.1). Only what is this slice's own is below.

- **Policy question** (PROCESS.md §3.1):
  1. **The setup:** any refusal with `issues` that an AI app gets: a call that does not fit its input, an import edit that does not fit a line. No policy can forbid it: the AI needs the place to correct its call. What can be forbidden is an issue that is not one, and the owner's rule does that.
  2. **The family's history:** S1531, four rounds on the walk and on what may be declared. Neither is touched: the walk that exists is asked one more question.
  3. **What the rule infers that the data does not state:** nothing. `DomainError` declares `issues: tuple[Issue, ...]` and `Issue` two texts; a value is that or it is refused. Not inferred, so a limit: whether a text in `path` or `message` is ours.
  4. **Supported setups:** as §2.1: one window on the workspace, AI apps over `POST /mcp`, the assistant in process. An `Issue` subclass or a list of issues exists in no setup today; only our own later code can make one.
  5. **One mechanism:** none new.
- **Goal:** every refusal an AI gets, with details or without, has issues that are exactly `Issue`, in the kernel's own copy; else `INTERNAL` and the log's `op.not_as_declared`.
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
