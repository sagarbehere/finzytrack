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
