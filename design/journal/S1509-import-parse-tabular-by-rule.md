# S1509: Import I4b, part 2: a CSV, XLS or XLSX statement read by its rule into an import

## Brief
- Goal: `import.parse_file` reads a CSV, XLS or XLSX statement by its full path with a parsing rule from the workspace's `.finzytrack/rules/`: the rule named by the caller, or the one rule whose `match` fits the file (IC1, Flow 1 step 2); none fits `RULE_NONE_FITS`, several `RULE_SEVERAL_FIT {rules}`; a rule with no `column_count` answers its proposal to confirm (Flow 1 step 2b); the account from the call or the rule, the currency from the call, the rule or the account; every row in a bucket, the Balance column's statement check, the lines as drafts (roadmap A1, "hand a statement to the agent and see it parsed", for CSV and spreadsheets). BL-1500.
- Vertical design: `design/specs/verticals/A-import.md` B.7 row I4b (part 2); B.2 (`import.parse_file`, "Rules", "Spreadsheets", "The old binary XLS", "The statement check", "As built (S1500)"); Part A Flow 1 steps 2 and 2b, IC1, T15, T16; B.4 "Parse" neighbours; B.6 (`ruamel.yaml`). Shared-layer §4.3 (the read-by-path port), §2.1 (window-only fields, BL-0498 part 3).
- Implements: ADR-0027 (the pipeline; one tabular rule format; the RuleStore, its read half here), ADR-0017 (rules in `.finzytrack/rules/`), ADR-0040 (path input), ADR-0028 (the import's statement check, Balance column).
- Capabilities: CAP-IMP-CSV and CAP-IMP-XLS (the import half: into a session), CAP-IMP-RULES-TABULAR (the files read, the `match` key), CAP-IMP-ANCHOR-CHECK (tabular sources), CAP-RECON-IMPORT-CHECK (the Balance column wired), L4-04 (the statement half), L4-12 (the RuleStore's read half).
- Invariants touched: INV-14 (every row in a bucket), INV-06 (exact decimals), INV-09 (file and rule text untrusted), INV-23 (a source names the file, never its path; nothing private in the repo), INV-22 (unchanged: the store's), INV-15 (the rule's account is used as named, never created).
- **Kind and weight: product code (shipped). Full: a security surface** (PROCESS.md §3 review budget, "A security surface: a new input"): two new untrusted inputs reach the sidecar through this op: the statement files of three new types (a user-chosen spreadsheet or CSV, the parsers built in S0282, S0296, S0332 now reachable from an operation, an agent's included) and the rule files of the workspace folder (YAML, which may come from a shared or synced folder). Reviews: verifier + the security red team; mutants on the checks that guard product security and finance results. The Balance column's check (built Full in S1500, finance red team) is wired here, a new input of an existing finance meaning: the verifier checks the wiring; whether the finance red team joins is the orchestrator's call (my view: not needed, since no finance rule changes, the reader's Balance cell and the check were both reviewed, and the wiring is one call held by a test). A-import's slice table names I4b "Light + security (path input); the statement check Full". Risk class / lane: High / specialist (security), lane/import.
- Bytes it protects: none written to the ledger or to the rules (this slice only reads `.finzytrack/rules/`). The session store's bytes are the store's (S0307, unchanged). The outcomes it keeps truthful: the lines are read by the rule the caller named or the only one that fits (never a guess between two); a refused file stages nothing; no file text reaches an AI caller (T15: `first_line`, the title row's cells).
- **Mechanism questions.** (1) "Which real setup needs this, and can a policy forbid the rest?": every user whose bank gives CSV or Excel files (the common case). The policy forbids the rest: rule files that are links, or in sub-folders (email rules live in `rules/email/`, A-email-import), are not read; a `match.header` needs the rule's header lines (`skip_lines_start` at least 1); two rule files with one name make both unusable by name, never one picked; a `.csv` file whose bytes are a workbook, and an `.xls`/`.xlsx` whose bytes are neither a zip nor an OLE2 file, are refused from their first bytes. (2) "Has this mechanism or its family needed two or more fix rounds before?": the readers yes (S0282: 9 rounds, S0290, S0296: 4, S0320/S0321: 3, S0332: 6, S1500: 4); this slice does not change their rules except one listed shape (a text field over 1,024 characters, as OFX's RS-3, the owner's policy already) and wires them. The new mechanisms (the rule files' read, `match`, the choice, the window-only fields) have no history. No policy question for the owner.
- Acceptance tests (new; each must fail on 1042d906, checked in a `git archive` tree with `PYTHONPATH=<tree>/backend/src`, `app.__file__` in the tree, IMP-0128):
  - `backend/tests/importing/test_rule_store.py`: the rules of `.finzytrack/rules/` (`*.yaml`, `*.yml`, in file-name order); a sub-folder, a link, another extension not read; a file that is not YAML, holds two documents, a duplicate key, a tag (`!!python/object`), a deeply nested value, or is no mapping is listed unreadable with a reason that quotes nothing of it; an invalid rule listed with its key; two files with one name both unusable; a missing folder is no rules.
  - `backend/tests/importing/test_rule_model.py` (added cases): `match.file_name` and `match.header` (a text or a list), refused shapes (`RuleInvalid` naming the key), `match.header` without header lines refused.
  - `backend/tests/importing/test_rule_choice.py`: the pure choice: by name; by `file_name` glob (any case); by header text in one of the rule's header lines (CSV line, sheet row); both stated must both hold; none, one, several.
  - `backend/tests/importing/test_parse_tabular.py`: `import.parse_file` over HTTP and MCP on CSV, XLSX and XLS: the source's facts (`kind` `csv`/`xlsx`/`xls`, `rule`, `anchor_from` `rule`/`given`, currency, buckets, statement `balance_column` with its numbers; `none` without a Balance column), drafts; the rule named; auto-match; `RULE_NONE_FITS` (`first_line` to the window only), `RULE_SEVERAL_FIT {rules}`, `RULE_UNKNOWN`, `RULE_INVALID`, `COLUMNS_NOT_CONFIRMED` (titles to the window only); currency from the call, the rule, the account's one currency, else `CURRENCY_NEEDED`; `ANCHOR_NEEDED` with no account; a refused file stages nothing; a stop mid-read applies nothing; a repeat answers the first answer.
  - `backend/tests/importing/test_parse_tabular_hostile.py` (the pattern of `test_ofx_hostile.py`): a zip bomb, a workbook claiming a huge range, a formula cell with no result, a cell over the limit, a CSV in the wrong encoding, NUL bytes, a CSV holding a workbook's bytes, an `.xlsx` holding text, a long field listed (`field_long`), a hostile rule file (alias bomb, deep nesting, python tag) — each refused or listed, nothing staged when refused, no file text in an AI's answer.
  - `backend/tests/importing/test_tabular.py` (added): a payee, narration or memo over 1,024 characters lists its row (`field_long`), 1,024 reads.
- Expected doc impact: A-import B.2 ("As built (S1509)": the rules' read, `match`, the choice, the new codes, `currency?`), B.7 (I4b row: part 2 built), B.6 (`ruamel.yaml` added); shared-layer §2.1/§4.3 only if the as-built differs; capability rows above; `ARCHITECTURE.md` §10 (ruamel.yaml now used by the sidecar); THIRD_PARTY_NOTICES (generated); the generated OpenAPI contract and frontend types. No user docs (per vertical, PROCESS.md §8 item 6).
- **Dependencies added:** `ruamel.yaml` **0.19.1** (exact pin; uploaded 2026-01-02, so far more than 14 days old; `uv`'s `exclude-newer = "14 days"` resolved it; licence MIT, read from its wheel's `licenses/LICENSE` and its classifier; a pure-Python wheel, `py3-none-any`, no `ruamel.yaml.clib` dependency in 0.19.1's lock entry; no system access). ARCHITECTURE §10 already pins this version.
- Neighbours (B.4 "Parse"; by behaviour):
  - After an internal error: a reader fault (an exception that is not the reader's refusal) leaves the session as before (the store's create or stage is the call's commit point; the file and rules are read before it) → `test_a_reader_fault_stages_nothing_tabular`. A rule file that cannot be read never fails the call unless it is the rule named (`RULE_INVALID`) → `test_rule_store.py`.
  - Stale or racing: (1) ways in: the window's call (its session), an agent's (its own, J-D1), a second file into a session (`session_id`), a repeat of the request id (answered from the store before the rules or the file are read), the same id with another body (`REQUEST_ID_REUSED`), a stop (workspace switch or quit) while rows are read (a stop check every 1,024 rows: nothing applied, `MIRROR_UNAVAILABLE {busy}`) or while the drafts are written (the store's), a rule file changed during the call (the rules are read once per call, at its start: the call uses that one reading), the statement changed during the read (the port's `changed`). (2) shared: the session store and the creation turn (unchanged); the worker thread the call already holds (the rules' read adds no wait); the workspace's folder (read only); the mirror read pinned once per call (the anchor check, `ledger_ends`). (3) silent: nothing written to the ledger or the rules; no path in any answer; no file text in an AI caller's answer or in a refusal's reason (a YAML error's text quotes the file: never passed on).
  - Keyboard only: no screen in this slice (the Import page is I10).
- Boards: none (no screen is built).
- Open questions: none for the owner. Agent decisions below (the `match` key's shape, `currency?`, the new codes, the window-only fields before BL-0498 part 3).

## Decisions
- **The `match` key** (agent; B.2 names it "file-name glob or header text, IC1", no shape): `match: {file_name: <glob or list>, header: <text or list>}`, at least one. `file_name` is a shell glob (`*`, `?`, `[...]`) on the file's own name, compared in any case (a bank's `.CSV`). `header` is a text found, trimmed and in any case, with runs of spaces as one, inside one of the rule's header lines (the first `skip_lines_start` lines as the window shows them: a CSV line as the file has it, a sheet's row cell by cell as `raw_line` writes it), so `match.header` needs `skip_lines_start` of at least 1 (`RuleInvalid` otherwise: it could never fit). A list fits when any of its items does; when both keys are stated, both must fit. A rule with no `match` fits no file by itself; it is chosen by name.
- **The choice** (Flow 1 step 2): the rule the caller names (`rule`), else the usable rules (valid, their name held by one file) whose `match` fits: one is used, none is `RULE_NONE_FITS`, several `RULE_SEVERAL_FIT {rules}` (their names, sorted). Never a guess between two. A named rule that no file holds (or two files hold) is `RULE_UNKNOWN {rule}`; one that is not valid `RULE_INVALID {rule, key, why}`.
- **The account and the currency**: the account given, else the rule's `default_account` (`anchor_from: rule`), else `ANCHOR_NEEDED`. The currency: the one given (`currency?`, added to the input: IC1's card has a currency choice and `sources.reread` already takes one), else the rule's `default_currency`, else the account's one `open` currency, else `CURRENCY_NEEDED`. A given currency replaces the rule's default, as v0.3's Currency choice did. The rule is then read with `for_statement(rule, currency)` (S1503: one currency for the sheet's money floor and the minor-unit check).
- **`COLUMNS_NOT_CONFIRMED {rule, proposal, title_row, titles}`** is a refusal, nothing staged: the window asks Flow 1 step 2b's question, saves the count into the rule (I10, I13) and reads again; an import never holds a source read by a rule that read no line.
- **Window-only fields before BL-0498 part 3**: `RULE_NONE_FITS`'s `first_line` and `COLUMNS_NOT_CONFIRMED`'s `titles` quote the file, so they are filled for the window only and null for an AI caller (the op checks the caller's kind); the kernel's `x-ft-window-only` annotation (on `next`) takes this over when it reaches this branch.
- **`reason?`** is kept with the source in the session (machine-local), never answered, for the save's trail (I8).
- **A run of blank rows is one bucket entry** (agent; found while writing the hostile tests, before any review): a sheet's stated range (`A1:C1048576`, a few bytes) or a file of empty lines makes blank rows for nothing (the reader counts them as v0.3 did, S0296 V2), and the facts listed each as `{row, why}`. Measured on a 4.7 KB XLSX: a 30 MB answer, 121 MB of session files and 1.2 GB of memory. Now `not_transactions: [{row, why, through}]`, a run of consecutive blank rows one entry `through` its last row (null on every other entry): 1.3 KB, 5 KB, 0.25 GB (the outcomes held once). Other whys stay one entry a row: each needs content in the file (a header or footer line is the rule's own count; a `no_amount` row needs a character). A wire change to B.2's buckets, recorded in "As built (S1509)".
- **The field bound** (BL-1500's RS-3 item): the tabular reader lists a row whose payee, narration or memo is over 1,024 characters (`field_long`, step 8c of `tabular`), never cut, as OFX's `ofx_field_long`. There is no `reference` column in the tabular format yet, so the row's "reference" part has nothing to bound.
- **The workspace folder reaches the container** (agent): the container knew the ledger's root, not the folder whose `.finzytrack/` holds the rules (the root may sit in a sub-folder). The open now carries the canonical folder (`WorkspaceLoaded.folder` from the open's `FolderIdentity.canonical`, `OpenedLedger.folder`, `WorkspaceContainer.folder()`), each defaulting to None so tests of the record alone are unchanged.
- **The rules are read once per call, before the choice, and never cached** (agent; memory-frugal hosting): a few small files; the folder is the truth.
- **A NUL or control character in a cell** stays text (the CSV reader's existing behaviour, S0282); what a save writes of it is I7's: filed **BL-1525**.
- **The changed test in `test_parse_file.py`** (`_csv` → `_text`, a `.txt` file for the `extension` refusal): CSV is now read, so the fixture of an unread type changed; it passes on the base too (the refusal is unchanged), the one changed test that does.

- **The currency's spelling is the engine's to judge** (EP-23, caught by the concept counter at the hand-off's gates): `currency?` is text of 1 to 24 characters, as `transactions.add`'s; a regex of Beancount's commodity grammar in the op would be its second home (`ledger_engine.kernel.grammar`). A currency the account's `open` does not list is refused here (`ANCHOR_WRONG_CURRENCY`); a misspelt one on an account whose `open` lists none is refused by the engine at the save (I7), the stated limit.
- **A rule's account gets the same anchor checks as a given one** (T16 read for the operation): a rule whose `default_account` is closed, missing or not Assets or Liabilities stays readable as a rule, and the call answers the account's own refusal (`ACCOUNT_UNKNOWN`, `ANCHOR_WRONG_KIND`, `ANCHOR_NOT_OPEN`, naming the account), so the window can say "the rule's account Assets:Old is closed" with "Choose…" (I10); an import never holds a source on an account Beancount would refuse.
- **`rule` and `currency` are read for CSV, XLS and XLSX only**; an OFX or QFX file takes its currency from CURDEF and needs no rule, so both are ignored there (stated in their descriptions).
- **Hand-off gates' first pass** (at 0edd2ceb) found three structure-check refusals, fixed before the report: the currency regex (above); `statement_files._PROBE`, a module-level rule (the globals registry; now made per call); `store._bytes`'s `os.open` flags built with `getattr` (the write scan reads flags written in place; now `file_read`'s own form, with its blocking reset after the regular-file check).

## Hand-off

**Tests fail on the base** (1042d906; a `git archive` tree with the new and changed test files copied in, run with `PYTHONPATH=<tree>/backend/src:<tree>/backend`, `app.__file__` = `<tree>/backend/src/app/__init__.py`, IMP-0128): `test_rule_store.py`, `test_rule_choice.py`, `test_parse_tabular.py` error at collection (the modules do not exist); `test_parse_tabular_hostile.py` 7 failed, 22 errors (every test); `test_rule_model.py -k match` 12 failed; `test_tabular.py -k 1024` 3 failed. The meta-test counts changed (`test_encoder.py` 64, `test_error_registry.py` classes, `test_error_model.py`'s reviewed catch-all) fail on the base by their numbers. Exempt: `test_parse_file.py`'s `_text` fixture (above).

**Checks this slice adds or changes that accept, tag or refuse, each with its must-not-pass test:**
1. The rule files read (`store.read_rules`): only regular files directly in `.finzytrack/rules/`, `*.yaml`/`*.yml` → `test_a_link_is_not_read_even_to_a_rule_file`, `test_a_sub_folder_and_other_files_are_not_read`, `test_a_fifo_is_not_read`, `test_a_fifo_put_in_place_after_the_listing_is_not_read`.
2. A rule file that is no rule is unusable, its reason quoting nothing (`store._load`) → `test_a_file_that_is_no_rule_is_unusable_quoting_nothing_of_it` (9 shapes), `test_a_not_yaml_reason_names_the_line_only`, `test_nested_aliases_are_not_expanded`.
3. Two files with one name both unusable → `test_two_files_with_one_name_are_both_unusable`, `test_an_invalid_or_duplicate_rule_named_is_invalid_with_its_key`.
4. `match` read (`model._match`): refused shapes → `test_a_match_the_format_does_not_allow_is_refused_with_its_key`, `test_match_header_needs_the_rules_header_lines`.
5. `fits` (file name in any case, header inside one line, both when both) → `test_a_file_name_pattern_fits_the_files_own_name_in_any_case` (the `False` rows), `test_a_header_text_fits_inside_one_header_line_in_any_case_and_spacing` (never across two lines), `test_both_keys_must_fit_when_both_are_given`, `test_a_rule_without_match_never_fits_by_itself`, `test_a_rule_that_cannot_read_its_header_lines_does_not_fit`.
6. `choose`: never a guess between two → `test_several_fit_names_them_sorted_and_picks_none`, `test_several_rules_fit_and_none_is_picked`; an invalid file never fits → `test_an_unusable_or_invalid_file_never_fits`.
7. Window-only file text (`RULE_NONE_FITS.first_line`, `COLUMNS_NOT_CONFIRMED.titles`) → `test_no_rule_fits_and_the_window_alone_gets_the_first_line`, `test_no_rule_fits_tells_an_agent_nothing_of_the_file`, `test_a_rule_without_a_column_count_answers_its_proposal`.
8. The currency's precedence and `CURRENCY_NEEDED` → `test_the_currency_given_replaces_the_rules`, `test_the_accounts_one_currency_is_used_when_the_rule_states_none`, `test_no_currency_to_tell_is_currency_needed` (none listed; two listed).
9. The anchor checks on a tabular source → `test_a_currency_the_account_does_not_take_is_refused`, `test_no_account_given_or_in_the_rule_is_anchor_needed`.
10. The head check by type (before the hash pass) → `test_the_head_check_refuses_a_file_not_of_its_type_from_its_first_bytes`, `test_a_text_file_under_a_spreadsheet_name_is_refused_from_its_head`, `test_a_workbook_under_a_csv_name_is_refused_from_its_head`.
11. The field bound (`field_long`) → `test_a_text_field_longer_than_1024_characters_lists_its_row_never_cut`, `test_a_field_longer_than_1024_characters_lists_its_row_never_cut`.
12. The blank-run entry → `test_a_huge_stated_range_costs_one_entry_not_a_million`, `test_a_file_of_empty_lines_costs_one_entry`, and `test_a_csv_file_is_read_by_the_rule_that_fits_its_name` (header rows stay one entry each).
13. The Balance column wired (finance) → `test_a_csv_file_is_read_by_the_rule_that_fits_its_name` (opening, closing, as of, not checked), `test_a_misread_balance_breaks_at_its_row`, `test_a_flipped_rules_balance_column_is_checked_in_the_files_sign`, `test_a_file_without_a_balance_column_has_no_statement_check`.
14. A refused file and a stop stage nothing → `test_a_file_its_rule_cannot_read_stages_nothing`, `test_a_reader_fault_stages_nothing_tabular`, `test_a_stop_while_the_rows_are_read_applies_nothing`, and each hostile refusal (`refused()` asserts `rig.files() == {}`).

**Inventory** (a check that claims a whole population): the hostile shapes are those of the brief's list (sizes, formulas, zip bombs, huge sheets, encodings) plus the DTD, the quote never closed, the damaged OLE2 file and the hostile rule files: 22 hostile tests at the operation, over the readers' own hostile suites, which stay where they are. The error codes: 6 new, each with a test marked `error_code` (`test_error_registry.py`'s classes list 6 more).

**Loosening mutants** (`scripts/mutants.py`, plan in the session scratchpad, through the heavy gate; each run in a fresh copy of the tree with `PYTHONPATH=<copy>/backend/src:<copy>/backend` and `app.__file__` asserted inside the copy before the tests; the tests: `test_rule_store`, `test_rule_choice`, `test_rule_model`, `test_parse_tabular`, `test_parse_tabular_hostile`, `test_tabular`): **22 tried, 22 killed, 0 survived.** The store (links followed; a non-regular handle read; duplicates loosened to three; the loader's message passed on; non-text keys taken), the choice (several fit → the first; the file name ignored; header texts across joined lines; an invalid rule named as unknown), the model (`match.header` without header lines), the operation (`first_line` and `titles` to an AI caller; the rule's currency before the given one; any of several `open` currencies; the tabular anchor check dropped; the flip dropped from the Balance column check; the Balance column check dropped), the files (each head check opened; the first line uncut), the reader (the field bound loosened by one) and the facts (runs of any kind collapsed). One mutant added a test before it was run: `store-reads-non-regular` (a FIFO swapped in after the listing: `test_a_fifo_put_in_place_after_the_listing_is_not_read`), since the listing's own look hid it; likewise `ops-flip-dropped` (`test_a_flipped_rules_balance_column_is_checked_in_the_files_sign`) and the head checks' order before the hash (`test_the_head_check_refuses_a_file_not_of_its_type_from_its_first_bytes`).
After the first gate pass's fixes (the changed lines only, IMP-0096): **4 tried, 4 killed** (the rule file's open following a final link, with its new test `test_a_link_put_in_place_after_the_listing_is_not_read`; a non-regular handle read; the first line uncut; a spreadsheet's first line dropped).

**Gates** (at the reported head; see the hand-off report).

## Verifier and red team, round 1 (at e4a2615a)

Verifier: PASS WITH FINDINGS; F9 is class (a), so a fix round under the Full rules. Security red team: no High, 3 Medium, 4 Low.

| ID | Class / severity | Finding | Handling (fix round 1) |
|---|---|---|---|
| RT-1 | (e) Medium | `encoding: undefined` (UnicodeError), `"\0"` (ValueError), `"\ud800"` (UnicodeEncodeError) escaped `read_rule`: one 60-byte rule file made every tabular import INTERNAL | fixed: `except (LookupError, ValueError)`; tests in the model, store and hostile files; a hypothesis property over every key (`read_rule` answers a rule or a refusal); the red team's `fuzz_rule.py` clean over every key and all 121 codecs; every codec also read at the reader (`outcomes`, `Headers`) with no escape |
| RT-2 | (e) Medium | memory: 2 MB of `x` lines took 1.28 GB, a 48 MB answer, 192 MB of session files; unpaged lists; only blank runs collapsed; a 32 MB line with an emoji about 204 MB | fixed for files of one repeated shape (runs of any kind are one entry, both lists; rows taken as read, no list of outcomes; drafts made as the store writes them; CSV lines bounded at 131,072 characters); **the alternating-kinds case stays open pending the owner (BL-1528, options there)**; measured numbers below |
| RT-3 | (e) Medium | the choice had no stop check; each `match.header` rule reopened the workbook (100 rules × 280 KB XLSX: 25.8 s; 5,000 header texts × 5 MB CSV: 26 s) | fixed: header lines read once per CSV encoding or sheet and shared (`Headers`), at most 64 lines × 1,024 characters; `match` keys at most 16 texts × 256 characters; the stop check before each rule |
| RT-4 / F4 | (e) Medium | no rule-file size bound (1 MB: 4.3 s, 5 MB: 75.8 s, every call); the stated limit's premise wrong | fixed: 64 KiB, read through the open handle no further than the bound and one chunk; `too_large`; the stated limit removed |
| RT-5 | Low | a planted rule that fits every file decides the account and sign silently | BL-1526 |
| RT-6 | Low (policy) | an AI caller can parse any CSV or spreadsheet a rule fits | BL-1527, for the owner |
| RT-7 | Low | bidi overrides and formula/DDE cells | BL-1525 widened |
| F1 | (c) | no test killed the blank-run adjacency mutant | `test_v2_blank_runs_mid_body_keep_inv14_on_the_wire` |
| F2 | (c) money | the given and the account's currency feeding the minor-unit check untested (JPY) | `test_v7_the_currency_read_is_the_one_the_minor_unit_check_reads` (both) |
| F3 | (c) | the boot's canonical folder to the container untested | `test_S1509_the_opened_container_is_told_the_workspaces_canonical_folder` |
| F5 | (c) | the reader's stop check untested; WORKSPACE_NOT_OPEN accepted as a pass | `test_a_stop_while_the_rows_are_read_answers_busy` (`MIRROR_UNAVAILABLE {busy}` only) |
| F6 | (d) | the `Buckets` docstring and B.2's bucket paragraph stated the old shape | both corrected to the as-built rule |
| F7 | (d) | CAP-IMP-ANCHOR-CHECK and CAP-RECON-IMPORT-CHECK notes stale, tests missing | updated, `test_parse_tabular.py` added |
| F8 | (d) | `operations.py`'s module docstring lacked the tabular path | written |
| F9 | (a) Low | two files of one name that both fit answered RULE_NONE_FITS ("make one") | fixed: duplicates kept (`RuleFile.duplicate`), a fitting duplicated name is `RULE_INVALID {rule, key: name}` with "Remove one of them"; tests in choice and parse |

## Decisions, fix round 1

- **Runs of every kind, not only blank** (RT-2): an entry `{row, through, why}` (and `column`, `message` for a rejected run) covers consecutive rows of one kind; INV-14's count stays exact (`rows = lines + the rows each entry covers`). Lossless: every row is still named by its entry.
- **No cap on the listing in this round**: the owner's "I'd rather not keep any such limits" (B.2) makes a cap on listed rows the owner's call; BL-1528 carries the measured cost of the remaining case (alternating kinds) and the options.
- **The CSV line bound reuses the XLSX row's** (131,072 characters, an accepted reader rule): a body line past it refuses the file naming its line (before, such a line was refused only when one cell passed the CSV cell limit, and otherwise held whole); a cut line past it keeps its first 131,072 characters and has no cells, so the data-row shape check no longer reads it (stated in B.2: such a line's payee would be listed as `field_long` anyway).
- **Header lines are shared by encoding or sheet and read through a neutral rule** (RT-3): a sheet's header row is written with `,` whatever the rule's separator; the extent pass of a sheet stays (once per sheet named), since the table's first row and column come from it.
- **Duplicates are kept with their rules** (F9) so the choice can tell the truth; `RULE_INVALID` with key `name` rather than a new code (the existing refusal names the rule and what to do; an AI caller gets the name wrapped as untrusted text).
- **Drafts are made as the store writes them** (the first page kept for the answer), so a source of many lines never holds every draft dict (`lines_ok 100000`: 312 → 161 MB peak).

**Measured** (the red team's harness, one process per experiment, capped at 3.5 GB; before at e4a2615a + RT-1, after at this round):

| Experiment | Before: peak RSS / answer / session | After |
|---|---|---|
| 1,000,000 `x` lines (2 MB CSV) | 1,286 MB / 47.9 MB / 191.6 MB | 109 MB / 1 KB / 4 KB |
| 1,000,000 `x,1.00,P` rows (9 MB) | 1,663 MB / 110.9 MB / 443.6 MB | 117 MB / 1 KB / 4 KB |
| 100,000 `x,1.00,P` rows | 269 MB / 11.0 MB / 44.0 MB | 106 MB / 1 KB / 4 KB |
| 100,000 good lines | 312 MB / 40 KB / 39.6 MB | 161 MB / 40 KB / 39.6 MB (drafts) |
| XLSX of 100,000 `x` rows | 239 MB / 4.7 MB / 18.8 MB | 133 MB / 1 KB / 4 KB |
| XLSX of 1,000,000 `x` rows | 1,309 MB / 47.9 MB / 191.6 MB | 334 MB / 1 KB / 4 KB (34 s) |
| one 32 MB line, an emoji, as body | 341 MB, refused | 172 MB, refused naming its line |
| one 32 MB line as a header line | (held whole) | 172 MB, read, cut short |
| 1,000,000 alternating `x`/`1` rows | (as `x` lines or worse) | **1,778 MB / 77.9 MB / 311.6 MB; 2,215 MB and 174.8 MB through MCP (BL-1528)** |
| 100 `match.header` rules × 280 KB XLSX | 25.8 s (red team) | 0.7 s |
| 100 `match.header` rules × 5 MB CSV | | 0.23 s |
| 100 rules × a 4.7 KB XLSX stating A1:C1048576 | | 0.23 s |
| 16 header texts × 64 lines | (5,000 texts: 26 s) | 0.19 s |

**Mutants, fix round 1** (every changed check, plus the verifier's four; each in a copy of the tree with `app.__file__` asserted inside it): **19 tried, 18 killed, 1 survived** (`reading-balance-row-dropped`: no operation test read a stated opening balance row); the test `test_a_stated_opening_balance_row_reaches_the_statement_check` added, and that mutant rerun: **1 tried, 1 killed.** Killed: the encoding's ValueError; the `match` bound; the rule-file size bound; duplicates unmarked; F9's fitting duplicate; a named duplicate; the run adjacency (F1); the run's kind; the shared header lines' stop, own-lines slice and width; the reader's stop (F5); the CSV body line bound; a line held whole (`tracemalloc` test); the given currency (F2); `for_statement` dropped (F2); the choice's stop uncaught; the boot's folder (F3).

## Verifier round 2 (at 191577eb)

PASS WITH FINDINGS, no High; F-1 and F-2 are class (a) regressions from fix round 1, so fix round 2 under the Full rules. **The owner's decision on BL-1528** (2026-12-26, question dialog, verbatim): "Cap now, page later (Rec.)"; the option: "The answer lists at most 1,000 entries per bucket, with exact counts per reason; rows past the cap are counted but not listed until I4c's row file and paged list arrive (already designed), which then replace the cap without loss." The orchestrator's note on the question: the owner's "I'd rather not keep any such limits" was about ledger content caps (S1021, Q3), not this answer listing; that premise (fix round 1's reason for not capping) is corrected.

| ID | Class / severity | Finding | Handling (fix round 2) |
|---|---|---|---|
| F-1 | (a) Low | `Headers` pulled the row after the 64 header lines and read it strictly: a footer there the rule reads leniently (an unclosed quote, a line past the limit) made the rule "not fit" | fixed: `itertools.islice` stops at 64 rows; the verifier's test (n = 10, 62, 63, 100; both footers) |
| F-2 | (a) Low | a header line past 131,072 characters took its quote state from its first part only, so the owner's boundary check missed a quote opened after the cut | fixed: the quotes are followed over the whole line as it streams (`_QuoteScan`, for both start states, `_Long.quote_open`); a hypothesis property holds it equal to `_quote_open` wherever the line is cut; the verifier's shape tested |
| F-3 | (c) Low | no test killed "rejected runs merge on `why` alone" | `test_adjacent_rejected_rows_of_one_reason_at_two_columns_are_two_entries` |
| F-4 | (d) Low | stale RT-3 docs (B.2's stated limit, choice's docstring, `HeaderLines`, `row_text`); a sheet's header written with `,` | docs corrected; **decision: a sheet's header row is now written with the rule's own separator** (cheap: the shared read is keyed by sheet and separator), so "as the window shows them" is true and a `;` rule's `account;0042` fits (test); stated: typed cells in a header line take neutral formats |
| F-5 | (c) Low | the hypothesis property could not find RT-1 | an encoding strategy with the RT-1 shapes, surrogates and NULs; checked: with `except LookupError` alone the property fails |

## Decisions, fix round 2

- **The cap** (the owner's BL-1528): `reading.MAX_ENTRIES` = 1,000 entries per bucket (`Bucket`); a run still extends its last listed entry; every row counted by its reason (`buckets.counts.{not_transactions,rejected}`), the rows no listed entry covers in `buckets.unlisted`; INV-14 exact (`rows = lines + both buckets' counts`); the same for AI callers (one answer); the session keeps the facts the answer holds, so no more than it lists. BL-1528 is now the row for I4c to replace the cap with the paged list.
- **F-2 by following the quotes, not by treating a long header line as quote-open**: the latter would list the first transaction after every long title line (a false alarm the owner accepted only for a stray unclosed quote); the scan keeps the boundary check exact.

**Measured after the cap** (red team harness, capped at 3.5 GB):

| Experiment | Fix round 1 | Fix round 2 |
|---|---|---|
| 1,000,000 alternating `x`/`1` rows (2 MB), window | 1,778 MB / 77.9 MB / 311.6 MB | 196 MB / 152 KB / 608 KB |
| 200,000 alternating rows, window | | 125 MB / 152 KB / 608 KB |
| 1,000,000 alternating rows, MCP | 2,215 MB / 174.8 MB / 311.6 MB | 196 MB / 342 KB / 608 KB |
| 200,000 alternating rows, MCP | | 124 MB / 342 KB / 608 KB |
| 1,000,000 rows of four alternating shapes | | 197 MB / 152 KB / 610 KB |
| 1,000,000 `x` lines | 109 MB / 1 KB / 4 KB | 109 MB / 1.1 KB / 4.4 KB |
| 100,000 good lines | 161 MB / 40 KB / 39.6 MB | 164 MB / 40 KB / 39.6 MB (the drafts) |
| XLSX of 1,000,000 rows | 334 MB / 1 KB / 4 KB | 335 MB / 1.1 KB / 4.2 KB |

**Mutants, fix round 2** (this round's changed lines): 11 tried, 9 killed, 2 survived (`scan-pending-at-end`: the property always fed a line break; `scan-opens-anywhere`: a quote right after a cut mid-cell); the property now runs with no break and with CRLF, and two pinned examples; both rerun: **2 tried, 2 killed.** Killed: the header read pulling the next row (F-1); the separator ignored in the key and in the probe; a long header line's quote state from its head (F-2); the scan's escape; the scan not fed after the line turns long; the cap loosened; the unlisted rows uncounted; the counts dropped.

## Verifier round 3 (at 49f94fe7)

PASS WITH FINDINGS: the cap, the quote scanner and the separator hold. **The owner's decision, 2026-12-26** (question dialog): the orchestrator corrected its earlier false premise ("every other shape is now bounded": a CSV of balance-only rows whose balances never chain gives one `statement.breaks` entry a row, and `not_checked` grows one a line after the last stated balance) and asked whether to apply the same rule to these two lists. The owner (verbatim): **"Same cap (Rec.)"**.

| ID | Class / severity | Finding | Handling (fix round 3) |
|---|---|---|---|
| F-1 | (e) Medium | `statement.breaks` and `statement.not_checked` unbounded (1M balance-only rows: 2.76 GB window, 3.29 GB MCP, 93/221 MB answers, 374 MB session) | the owner's cap: at most 1,000 listed each, `statement.counts` (by kind) and `statement.unlisted`; the check runs over every row; measured below |
| P-1 | (e) Low | the quote scanner ran on every long line from both states (32 MB: 3-4.6 s; about 100 s a GB) | only a header line is scanned, from the state the header reached (`_Wanted`, set by `_rows` before each header line) |
| T-1 | (c) Low | the cap test's session bound could not fail (uncapped: 911 KB) | 20,000 rows: capped 608 KB, uncapped 6.1 MB (measured); bound 1 MB |
| D-1 | (d) Low | B.2's bucket paragraph lacked `counts`/`unlisted`; its equation false past the cap | corrected |
| D-2 | (d) Low | the RT-3 sentence said "per sheet" | "per sheet and separator" |

## Decisions, fix round 3

- **The statement cap is applied where the check is written out** (`reading.statement_json`), not inside the check (`core/statement.py`, Full finance code reviewed by the finance red team): the check still sees every row, so its verdicts (`sign_reversed`, the closing, each break's numbers) are unchanged; only the listing is capped, as the owner's option says. Its own objects stay in memory for the call (about 150 bytes a break).
- **`differs`** names a break where the stated balance and the lines disagree; a break at an unreadable balance cell counts under its own reason.
- **The scanner finds the next opening quote in one call** (P-1): in a cell, `find(separator + '"')` instead of stopping at each separator; a separator that ends a piece starts the next piece's cell. A header line of 32 MB of separators now scans in 0.22 s (3.27 s at round 2); one of `",` pairs (a quote at every cell) still costs 2.3 s, one Python step per quote: stated (a header line only, at most the rule's `skip_lines_start`).

**Measured, fix round 3** (the verifier's harness `s1509-v3/rt`, capped at 3.5 GB; peak memory / answer / session):

| Experiment | Round 2 (verifier's numbers) | Round 3 |
|---|---|---|
| 1M balance-only rows that never chain (16 MB), window | 2.76 GB / 93 MB / 374 MB | 978 MB / 92 KB / 366 KB (18.8 s) |
| same, MCP | 3.29 GB / 221 MB / 374 MB | 980 MB / 217 KB / 366 KB |
| 200k balance-only rows, window | | 282 MB / 92 KB / 366 KB |
| 1 stated balance, then 1M lines (16 MB), window | | 822 MB / 78 KB / 387 MB (the 1M drafts) |
| same, MCP | | 825 MB / 185 KB / 387 MB |
| a 32 MB header line of separators | 3.27 s | 0.22 s |
| a 32 MB header line of `",` | 4.21 s | 2.29 s |
| a 32 MB body line | 0.18-0.8 s, refused | 0.2 s, refused (never scanned) |

What stays: the check's own objects for the call (each balance row kept, each break, about 1 KB a row in all: 978 MB for 1M rows), as each line of a file of 1M lines costs its draft; no answer or session grows with them.

**Mutants, fix round 3** (the changed lines): **8 tried, 8 killed** (every long line scanned; the header's state not passed; the body not cleared; breaks and rows not checked uncapped; their unlisted counts zero; counts over the listed only), then the scanner's new branch: **2 tried, 2 killed** (a separator ending a piece taken as never or always starting a cell; pinned example `a,"b` cut after the separator).

## Verifier round 4 (at 91e40b96)

PASS WITH FINDINGS: two Lows, no High and no (a)/(b). The statement cap is differential-identical to 49f94fe7 on 300 cases; the quote scanner byte-identical on 200,000 files.

| ID | Class / severity | Finding | Handling |
|---|---|---|---|
| V4-1 | (c) Low | no test keyed `statement.counts.breaks` by an unreadable cell's reason; the mutant `Counter("differs" for b in s.breaks)` survived | the verifier's test, made exact (`test_a_break_at_an_unreadable_balance_cell_counts_under_its_reason`: 1,200 breaks under the cell's reason, 1 `differs`, 201 unlisted); the mutant rerun: killed; plus the agent path of the `not_checked` cap |
| V4-2 | (d) Low | B.2 "The statement check" omitted `not_checked`, `counts` and `unlisted` | corrected |

## Retro

- What worked: the red team's and verifier's harnesses (one process per experiment, a memory cap) turned each memory finding into before/after numbers, and the owner's choices (the cap) were asked with those numbers; differential checks against the previous head caught nothing new in round 4.
- Cheaper gate: a population check would have found the unbounded lists at the hand-off: every list the answer returns (buckets, breaks, not checked) should have had a size test against a file of a million rows of one hostile shape, instead of finding them one by one over three rounds. For the owner's batch: none.

## Landing
- Full weight (a security surface). Verifier rounds 1-4 and one security red team run; fix rounds 1-3 (product) and a tests-and-docs round after round 4 (b577c32d). Owner decisions on the way: "Cap now, page later (Rec.)" (BL-1528) and "Same cap (Rec.)" after the orchestrator corrected its false premise. Round 4 at 91e40b96: PASS WITH FINDINGS (two Lows, fixed in b577c32d with tests and docs only, so no fresh round). Lands on lane/import; BL-1500 done; BL-1525..BL-1528 open. (orchestrator)
