# S1537: a workspace's parsing rules listed, read and tried (A-import I11)

## Brief
- **Policy question** (PROCESS.md §3.1):
  1. **The setup:** the owner's v0.3 rule files, copied by hand into `.finzytrack/rules/`. `import.parse_file` already reads files by them (S1509); nothing tells which rules there are, which cannot be read and why, or what a rule makes of a file before it is imported. All three operations read; no outcome is reported.
  2. **The family's history:** the RuleStore's read half (S1509, two fix rounds, neither on the store's reading); window-only fields (S1531, four rounds; only used here). Cancelling (S2517, S2520) is used as it is, with one question added to it.
  3. **What a rule could infer that nobody stated:**

     | # | The guess | The stated fact acted on |
     |---|---|---|
     | R1 | The file or the rule is the same as on the last page, from its path or name | The sha256 of the file's bytes, the sha256 of the rule's bytes, and the currency the amounts are read in. Another one refuses the page |
     | R2 | Which of two calls is the newer, from when their threads happen to start | The order the server took the calls in, noted on its one event loop before any thread starts |
     | R3 | The caller no longer wants the older of its two tries | **Kept: it is the design's** (T7, owner-modified). True of the rule editor; an AI app may send two tries at once and want both. The older one is told so in plain words, never answered as if the file were at fault. A question for the owner, below |
     | R4 | Which currency a rule without one means | Its account's one `open` currency, as `import.parse_file`; else none is stated, and the amounts' decimals are then not checked |
     | R5 | That a closed account makes the rule useless | Nothing: the rule is read, and the account's state is said beside it (T16) |
     | R6 | The number of columns a v0.3 rule means | Nothing: `COLUMNS_NOT_CONFIRMED` with the proposal, as `import.parse_file` (every v0.3 rule answers so until it has `column_count`) |
  4. **Supported setups** (IMP-0157): one window per workspace (EP-34), AI apps over `POST /mcp`, a local sidecar that answers or stops.
  5. **One mechanism** (IMP-0158): none new of its own. The reader's stop check, which exists, gets a third reason to stop (a newer call) beside the two the kernel offers (the workspace closed, the client left).
- **Goal:** `import.rules.list`, `import.rules.get` and `import.rules.try`, for the window and for AI apps.
- **Vertical design:** `design/specs/verticals/A-import.md` B.7 I11; B.2's three rows, "The buckets", "Rules"; B.4's two Neighbours; T7, T15, T16.
- **Settled here:**
  - **`try` takes a saved rule by name (`rule`) or a rule's text (`rule_text`)**, exactly one. The name is this slice's goal. The text is what Flow 6's editor tries while it is typed, and what lets an AI app add `column_count` to a v0.3 rule and try it, before any rule can be saved.
  - **A page is a whole reading.** Each page reads the file again (two passes, as an import) and answers the same buckets; nothing is kept between pages. Its cursor holds R1's facts and a place. A changed file or rule is `RULE_TRY_CHANGED`: start again from the first page. No restart cursor: reading on would join two readings.
  - **A try's line is not a Draft:** it has no id, no category and no decision, since there is no import to hold them. It is the file's row number, the date, the texts and the account posting.
  - **`raw_line`** stands on a rejected entry, for the window only: its first row's text, at most 1,024 characters. Not on header and footer rows (the row asks for it on rejected rows only).
  - **The rule's own text goes to an AI app**, marked untrusted: it is the user's setting, and a rule cannot be mended unread. A file that holds no rule (not YAML, not one mapping, too large) may be anything, so nothing of it is answered to anyone: the list says its file name and the reason.
  - **`kind: email`:** the `kind` input is left out, not answered empty: "no email rules" would be false of a workspace with files in `rules/email/`, which nobody reads yet. EM2 adds it with the rules.
  - **Seed rules:** `template: true` on `list` and `get` answers the eight rules v0.3 shipped for CSV and spreadsheets, through the same reader. Not a second mechanism: eight constant texts. Checked by eye: bank names, example accounts and layouts, no account number, name or amount.
- **One cap per input:** `rule_text` 64 KiB (the rule files' own); `rule` and `name` 1,024 characters; the path 4,096; a page 1,000 lines; a cursor 4,096 characters. The statement file has none (owner, T6-T8).
- **Implements:** ADR-0027, ADR-0017, ADR-0033, ADR-0073. **Capabilities:** CAP-IMP-RULES-TABULAR, CAP-IMP-SEED-RULES, L4-12.
- **Invariants touched:** INV-09, INV-10, INV-11, INV-14, INV-23.
- **Kind and weight:** product code; Light (B.7). One part is the kernel's: `Op.newest_only`.
- **Write path:** none; no bytes written. **Dependencies added:** none. **Boards:** none.
- **Acceptance tests:** `tests/importing/test_rule_operations.py`, `tests/ops/test_newest_only.py`.
- **Neighbours,** each with a test: a caller that left stops its own try at its next row; a superseded try stops at its next row and another caller's goes on; the workspace closed during a try; `import.parse_file`, which shares the stop check, the buckets and the file's opening; the same rule file read by both; two files with one name.
- **Expected doc impact:** A-import B.2 and B.7; shared-layer §2.1 (`newest_only`); ARCHITECTURE's state table if it lists it; `capabilities.toml`; the backlog; the roadmap; contracts.
- **Not here:** saving and deleting rules (BL-1134, I12, I13a), the best guess (I13c), email rules (EM2).
- **Open questions:** R3, for the owner; nothing waits for it.

## Decisions
All by the agent.

- **Which call is newer is noted by the kernel, on the event loop** (`Op.newest_only`, `NewestCalls`), not when the run starts. Two worker threads may start in either order, so a run that noted itself could let an older try end a newer one (EP-33). It is a small addition to shared-layer §2.1, for the orchestrator to see. `dashboards.run` has no such rule: it relies on the client closing its connection.
- **Two error codes, not `CURSOR_STALE`:** that code gives a place to read on from, which would join two readings. `RULE_TRY_CHANGED` says to start again. `RULE_TRY_REPLACED` is not retryable: two tries sent again in turn would keep ending each other.
- **The stop check is asked at every row, for an import too** (it was every 1,024 rows, and never in the survey, the first of the two passes). T7 asks for "a stop check at each row", and one rule serves both.
- **A text for a rule (`rule_text`) is an input the spec's row does not spell out.** Flow 6 needs it, and without it no v0.3 rule could be tried through an operation: each answers `COLUMNS_NOT_CONFIRMED`, and no operation can save one yet.
- **A list of rules has no cap of its own:** `import.parse_file` reads the same folder on every call.
- `RULE_INVALID`'s `rule` may be null: a text may give no name.

## Hand-off
Built: `app.importing.rule_operations`, `app.content.rule_templates`, `app.workspaces.newest_calls` with `Op.newest_only`; the stop check at every row (`statement_files.outcomes`); `RuleFile.text` and `sha256`; one opening of a statement file (`operations.opened_statement`) for both operations. Tests: R `tests/importing/test_rule_operations.py`, N `tests/ops/test_newest_only.py`.

- **On `01e36c91`** neither file can be imported: what they test is not there. `test_parse_tabular.py` lost two lines that set the old stop interval.
- **Checks and their must-not-pass tests:**

  | Check | Test |
  |---|---|
  | A row's text reaches the window only, and no import keeps it | R `test_an_ai_app_gets_no_rows_text`, `test_an_import_never_keeps_or_answers_a_rows_text`; the kernel's `test_the_marked_outputs_are_these` |
  | A file that holds no rule is listed with nothing of it | R `test_the_rules_are_listed_the_unusable_ones_last_with_their_reason` |
  | A page of another file, rule or currency is refused | R `test_a_page_of_a_changed_file_or_rule_is_refused` |
  | A newer try, a client that left, a closed workspace: ended at the next row, in either pass | R `test_a_newer_try_...`, `test_a_try_whose_client_left_...`, `test_a_try_of_a_workspace_that_closed_...`; counted in rows |
  | Another caller's try ends nothing | R `test_another_callers_try_ends_nothing` |
  | A closed or unknown account refuses nothing | R `test_a_rule_of_a_closed_or_unknown_account_is_read_and_says_so` |
  | Two files of one name: neither used | R `test_two_files_with_one_name_are_both_listed_and_neither_is_used` |
  | `rule_text` over 64 KiB, in characters and in bytes | R `test_exactly_one_rule_is_given_and_a_text_has_a_bound` |
  | Only a workspace's long read may declare `newest_only` | N `test_only_a_workspaces_long_read_declares_it` |
- **Mutants:** 13 tried, 12 killed. `text-of-an-unusable-file` survived and is equivalent: it adds `file.text`, which is never set for such a file, so only the file's name is added, which the list answers anyway.
- **Found by the tests:** a try of a rule that names no account never read the ledger, so its answer had no version (`INTERNAL`). Fixed: every try reads it first.
- **New regexes:** none.
- **Stated limits:** each page reads the whole file again; a run of rejected rows shows the text of its first row only (P8 lists them all); a stop is not asked in the hash pass, nor in the one pass before a spreadsheet's first row; a rule's comments go to an AI app that reads the rule.
- **Row filed:** BL-1588.
- **For the owner (R3), nothing waits for it:** an AI app that sends two tries at once gets the first one refused. (A) Keep it, as T7 says: the refusal tells it to wait for each answer. Costs nothing. (B) Only the window's newer try ends its older one; an AI app's run side by side. About an hour; then each call an app sends reads a whole file. **Recommended: A.**
