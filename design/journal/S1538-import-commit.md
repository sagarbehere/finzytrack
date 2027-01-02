# S1538: the engine producer `import.commit` (A-import I7)

## Brief
- **Policy question** (PROCESS.md §3.1):
  1. *Which real setup needs the mechanism?* Every save of an import. One mechanism: an edit producer that only inserts. It makes no outcome of its own ("saved" stays the save's).
  2. *Two or more fix rounds before?* The matcher (S1510, seven rounds), each time because it inferred which line is which. So this producer compares stated ids only and matches nothing by content. The builder (S1011, S1021) is reused as it is.
  3. *What does a rule infer that the data does not state?* Each place, and what is done instead:
     - **A key on another account.** The same element on another account may be another line (an `h:` key names no account; a bank numbers each account by itself). Not refused.
     - **A legacy id (`ofx_id`, `external_id`) stands on the transaction, not on a posting.** It counts for an account only when the transaction's own `source_account` names that account and one of its postings is on it. Without that, nothing states whose id it is: not refused; I8's matcher shows it as a candidate.
     - **A bank reference (`upi`, `imps`, `neft`, `rrn`) two lines share.** A payment and its reversal carry one reference (ADR-0026, amendment of 2026-12-17, item 3; ADR-0027 of that day: "A reversal ... is therefore never a duplicate"). So a shared plain reference is not "already in the ledger" and is not refused. Only the element that is unique to its line counts: `ofx`, `email`, `emailh`, `h`.
     - **An `import-key` on the transaction itself** (ADR-0026: "never on the transaction"): names no account. Not refused.
     - **A key Beancount does not read** is not taken for "not there" by any guess: it is simply not seen. Stated limit (fix round 1): a key in an absent file (an `include` of a missing file, a pattern that matches nothing), in an entry or line Beancount cannot read, or on a second `import-key` (or `ofx_id`) line of one posting (or entry). The owner chose a warning before the save (I8's, BL-1595), not a refusal.
     - **An amount left empty** is never taken as "the rest" (BL-1570, owner 2026-12-31: "A"): refused.
  4. *Supported setups:* one GUI window per workspace (EP-34); a local sidecar that answers or stops; another program may edit the ledger files at any time.
  5. *One mechanism:* yes. Estimate 3 to 4 days by the plan's row; no split.
- **Goal:** the engine turns a request of finished drafts into one plan that inserts one transaction per draft in the routed file or files, and refuses a draft whose line the ledger already holds on that account.
- **Vertical design:** `design/specs/verticals/A-import.md` B.2 "The import key", B.3 first row, B.7 row I7; D7, A-J25, B-J16.
- **Implements:** ADR-0009, ADR-0026, ADR-0027, ADR-0054, ADR-0067; the intent-table row `import.commit`.
- **Capabilities:** CAP-IMP-COMMIT, CAP-IMP-BLANK (engine half; both stay `planned`).
- **Invariants touched:** INV-01, INV-02, INV-06, INV-14 (the double commit's engine half, BL-0014), INV-21, INV-22.
- **Kind and weight:** product code; **Full** (a new ledger write path). Verifier, data-safety red team, finance red team; mutants.
- **Write path, the bytes it protects:** every existing ledger byte (inserts only); each inserted transaction exactly as its draft: amounts as written, metadata only `import-key` on the anchor posting, `txn-date` and `memo` on the transaction.
- **Dependencies added:** none.
- **Boards:** none (engine only).

### The request
One pydantic model, `ImportCommitRequest` in `protocol/messages.py` (BL-1173: "born typed"), published in `contracts/engine-protocol.schema.json` and tied to `mutator: import.commit` there. The core may not import pydantic (§2.4 rule 3), so the protocol turns it into the core's plain `import_commit.Request`; a test holds the two to the same fields. There is no field for metadata, so none can be sent.

`{drafts: [{date, txn_date, flag: "*" | "!", payee, narration, memo, tags, links, anchor: {account, amount, currency, keys}, others: [{account, amount, currency}]}]}`. Only `others`' three fields, `txn_date`, `payee` and `memo` may be null.

**Protocol number: stays 7.** No message that a version 7 peer knows changes its meaning or its shape: `import.commit` was refused `unknown_mutator` before, the answer has no new field, and a refusal's `reason` is a free name. The contract tests ask only that both sides and the schema name one number. `txn.batch`, `account.edit` and `balance.edit` were added the same way. So 8 stays free for the next real change.

### Which refusals are whose
| Refusal | Engine, here (holds whatever the caller sends) | I8, `import.propose_commit` |
|---|---|---|
| The line's own element (`ofx`, `email`, `emailh`, `h`) already on the anchor account | `import_key_in_ledger` | re-matches first, flags the line for a decision, and numbers a kept one `~dup<n>` |
| Two drafts of one request with one such element on one account | `import_key_twice` | numbers the kept one |
| A `~dup<n>` (any kind) already taken on that account, in the ledger or the request | the same two reasons | chooses the free number over the whole ledger |
| A draft not complete (no other posting, or one without account, amount or currency) | `draft_incomplete` | `DRAFTS_INCOMPLETE {draft_ids}` |
| Malformed keys, `txn-date` equal to the date, an empty memo, text or amounts Beancount reads otherwise | `bad_request` | never sends them |
| A line that only looks like another (amount, date, payee, a shared reference, a legacy id with no `source_account`, a key on another account) | **not checked** | the matcher flags it; the user decides |
| A line whose key is in the ledger's text but not read by Beancount: an absent file, an entry or line with a syntax error, a second key line | **not seen, not refused** (stated limit; the owner, 2027-01-02) | the review reason `ledger_unreadable` and the warning before Save (BL-1595) |
| An undecided line, an unread row, a stale session | **not checked** | I8 |
| An account the ledger does not declare or that is closed; the anchor's kind and currency | **not refused**: Beancount's error is listed | the anchor check, `ACCOUNT_UNKNOWN` |
| `memo` left out though the payee was edited | **cannot tell** (it does not know the raw text) | sends it |
| The import session's outcome, the trail record, review reasons | no | I8 |

The sidecar has no code for the three new reasons yet: until I8 adds them, they answer `WRITE_REFUSED_CHECK_FAILED {plan}`, and nothing is written.

### Points settled
1. **"Already in the ledger"** is read from the written postings of every ledger file in the preview's snapshot, by exact account name.
2. **The state read and the state saved are one.** The producer reads the same snapshot the plan is made from; its fingerprint is in the plan, and the save's gate compares it with the disk. So an outside edit, or another save, that adds the key between the preview and the gate refuses the save, and the next preview refuses the draft. No second check is built. After the gate the save checks only the files it writes: a key another program adds in that moment to another file is not seen, and both stand in the ledger (stated limit, fix round 1).
3. **Where transactions go:** `route_insert` (Fava's `insert-entry` options, else the root's end), one plan over all files. All or nothing and recovery are the save's own. Transactions that go to one place are ordered by date, then text (rule 5), not in statement order: a stated limit.
4. **Accounting is listed, never refused** (ADR-0067).
5. **Size:** no count limit. Each ledger file is parsed once; the rest is per draft. Shown by counted calls, loop turns and parsed bytes.
6. **Undo:** `data.undo` takes the whole import back; its keys go with it, so it can be committed again.
7. **v0.3 oracle:** the harness's `import_append`, with the intent row's classes.

- **Promotion:** not promoted. `app.workspaces.writes.PROMOTED` is the gate; a real workspace refuses the apply until the owner's one-line yes (PROCESS.md §10.5).
- **Acceptance tests:** `engine/tests/ledger/test_import_commit.py`, `engine/tests/ledger/test_import_commit_crash.py`, `engine/tests/test_import_commit_ops.py`, the generator in `test_producers_property.py`, `backend/tests/changes/test_import_commit_real_engine.py`.
- **Expected doc impact:** intent table (toml, generated md), capability notes, A-import B.3 and B.7, roadmap §1's lane row, the engine protocol schema, BL-0014's and BL-1173's notes, INV-14's "Enforced by".
- **Neighbours:** every producer (the registry's property test); `data.undo` (undo, then commit again); `txn.batch` (still may not write `import-key`); the matcher's key forms (`app.domain.match`), whose frozen vectors the engine's reading of a legacy id must equal; the save and recovery with several files.
- **Open questions:** none that block. One reading for the orchestrator: a shared plain bank reference is not refused (point 3 above), though the slice's text says "a draft whose import-key element is already in the ledger".

## Decisions
- **A shared plain bank reference is not refused** (agent, from ADR-0026's amendment of 2026-12-17, item 3, and ADR-0027's of that day; told to the orchestrator). Refusing it would block a reversal, which carries its payment's reference. No slice writes a reference yet, so nothing changes for a user today.
- **The protocol number stays 7** (agent): see "The request". BL-1173's rest may still take 8.
- **The core's value is written beside the wire's model** (agent): the engine's layer rule keeps pydantic out of the cores. `protocol.preview.import_request` carries each field over, and a test compares the two shapes.
- **Keys are read from the snapshot's parses, not from the mirror** (agent): the plan is made from those bytes, they are parsed anyway for the `insert-entry` options, and the mirror would add a second state to compare.
- **`txn_date` equal to `date`, and an empty `memo`, are refused, not dropped** (agent): ADR-0026 writes them only when they say something; dropping what the caller sent in silence would hide its mistake.
- **`FIX-L3-15` added to the intent row's `oracle`** (agent): v0.3 writes the `txn-date` date as text. The class and its meaning exist; the run below shows it.
- **v0.3 was run from the tag** (agent): this machine has no legacy worktree, so the tag `legacy-final` was unpacked into the session scratchpad with its own locked requirements (`FT_LEGACY_ROOT`), on generated copies only.
- Privacy scan, 1 false positive: the SHA-256 vector of `F 1`, written as its whole element instead.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- **Base:** the producer and the wire's model do not exist on 01e36c91, so every new test fails there at import.
- **Checks, each with its must-not-pass test** (`test_import_commit.py` unless named):

| Check | Test |
|---|---|
| key on the account already, in any file, any posting, any place in the set | `test_a_line_the_ledger_holds_on_its_account_is_refused`, `test_a_key_on_any_posting_of_an_entry_counts`, `test_a_key_the_ledger_holds_among_others_is_refused` |
| a v0.3 OFX id, only on its stated account | `test_a_line_v03_imported_is_refused_on_the_account_its_entry_states`; `test_a_v03_id_whose_line_is_not_stated_is_planned`, `test_a_v03_id_stated_for_an_account_the_entry_is_no_longer_on_is_planned` |
| a taken `~dup<n>` | `test_a_number_already_taken_is_refused`, `test_a_taken_number_on_a_reference_is_refused` |
| two drafts, one key, one account | `test_two_drafts_of_one_request_with_one_key_are_refused` |
| not refused: another account, a shared reference, a plain key beside its numbered one | `test_the_same_key_on_another_account_is_planned`, `test_a_bank_reference_two_lines_share_is_planned`, `test_a_plain_key_is_not_its_numbered_one` |
| a file that cannot be read | `test_a_ledger_file_that_cannot_be_read_refuses` |
| an unfinished draft | `test_a_draft_that_is_not_complete_is_refused` |
| the keys' shape | `test_keys_of_another_shape_are_refused` |
| values Beancount reads otherwise | `test_a_value_beancount_would_read_otherwise_is_refused` |
| the wire's shape, engine and schema alike | `test_import_commit_ops.py::test_a_request_of_another_shape_is_refused_by_the_engine_and_the_schema` |
| the state read is the state saved | `test_import_commit_crash.py::test_an_edit_outside_that_adds_the_key_between_preview_and_apply_refuses_the_save`, `test_two_plans_of_one_import_are_saved_once` |
| whole or nothing, never twice | `test_import_commit_crash.py::test_an_import_stopped_at_any_step_is_whole_or_not_there_and_never_twice` |
| not promoted | `backend/tests/changes/test_import_commit_real_engine.py::test_on_a_real_ledger_an_import_is_refused_until_it_is_promoted` |

- **Self-mutation:** 54 loosening mutants on the producer, the registry and the wire's reading. First run: 51 killed, 3 survived (an unreadable file skipped by `held`, only an entry's first posting read, a request of another mutator's shape). Each got a test; the three were run again and are killed.
- **Every stop of a save:** two files; each step of the save ended by a crash and by an I/O error, and each state a power loss may leave after it: 655 states when written (12 with the import there, 643 without), every one whole or nothing after recovery, and the import then accepted exactly when it was not there.
- **Population, the D1 write corpus:** its 17 `load` cases by name; 16 take an import, with Beancount's own loader agreeing on every new error; `asc-plain` is refused `encrypted_file`, as for every producer that adds.
- **v0.3 oracle** (generated demo ledger; harness `import_append`): the harness's own 10 cases: 10 EXPECTED_DIVERGENCE. 20 cases whose entries are this producer's own text (`!`, `~dup2`, a reference, `txn-date`, `memo`, a tag, one or two drafts): 14 UNEXPLAINED, from two known v0.3 faults: `txn-date` written as text (FIX-L3-15, now in the row) and tags dropped (L4-06, which the harness has no class for: BL-1594, due before promotion). The same 20 without their tags: 20 EXPECTED_DIVERGENCE (I10, M28, FIX-L3-15), 0 UNEXPLAINED, the booked results equal.
- **New regexes:** `_ELEMENT` and `_REF`, each one pass with no nested repeat.
- **Stated limits:** transactions for one place stand by date, then text, not in the statement's order; a key Beancount does not read is not seen (fix round 1); a v0.3 id without its `source_account` is not seen by the engine; the sidecar answers the three new refusals with `WRITE_REFUSED_CHECK_FAILED {plan}` until I8.
- **The full runs found five pins of the registry's contents** (the engine's `test_account_edit.py`, `test_txn_add.py`, `test_txn_batch.py`, `test_fills_asked.py`; the backend's `test_writes_end_to_end.py`), each naming every shipped producer; `import.commit` added to each. A test-only change, so the rest of the suites was not run again (IMP-0159).
- **`concept_counters.py`, 1 false positive:** the key's element pattern has colons and read as an account name; added to its reviewed sites.

## Verifier
- Round 1, head 2e7d689c: the verifier PASS WITH FINDINGS (3 Low), the finance red team PASS WITH FINDINGS (5 Low), the data-safety red team FAIL (1 High, 1 Medium, 2 Low). The orchestrator confirmed the two choices: a shared plain bank reference is not refused, the protocol number stays 7.
- All three reviewers printed this whole journal by mistake, the Hand-off section included, so none of the three reads was blind to it.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| DS-F1 | High | a | A line already in the ledger is saved again while its file is absent (a missing `include`, a pattern that matches nothing). The owner chose a warning, not a refusal: stated as a limit, pinned by `test_stated_limit_a_key_in_an_absent_file_is_not_seen`; the warning is BL-1595 (I8) |
| DS-F2 | Medium | a | The same for a key in text Beancount cannot read. The same answer; `test_stated_limit_a_key_in_text_beancount_does_not_read_is_not_seen`, BL-1595 |
| DS-F3 | Low | a | A key added from outside between the save's gate and its last swap, in a file the save does not write, is not seen. Stated in true words; `test_stated_limit_a_key_added_after_the_gate_to_a_file_the_save_does_not_write_is_not_seen` |
| DS-F4 | Low | a | One file included under two names: the preview shows one transaction, Beancount loads two. Older, in the routing every add shares: BL-1596 |
| V-1 | Low | a | A second `import-key` line of one posting is not read. Stated; `test_stated_limit_a_second_key_line_is_not_seen` |
| V-2 | Low | d | INV-14's "never committed twice" was too wide. Now: never while its key stands on the same account and Beancount reads it; `test_stated_limit_a_key_whose_posting_was_moved_is_not_seen` |
| V-3 | Low | c | Mutants on the v0.3 ids survived. The non-ASCII and the empty id, an entry with both keys, a sub-account and keys apart by a tab now have tests |
| Finance F1 | Low | b | An imported line can change how an older entry's lots are booked. The repro and "decide before `import.commit` is promoted" are in BL-0276 |
| Finance F2, F3 | Low | b | A `pad` can hide the anchor's change, and a split off within tolerance has no error: both in I8's row |
| Finance F4 | Low | a | A v0.3 id whose `source_account` is empty or names no posting of its entry: the engine plans the line, the matcher flags it. Checked on both, and said in A-import B.3 and I8's row: only I8's re-match covers it |
| Finance F5 | Low | d | The intent row's `ack` and the producer's docstring named too few of Beancount's errors. Corrected: see the decisions below |

## Decisions, fix round 1
- **A part of the ledger Beancount cannot read does not stop an import** (owner, 2027-01-02). Asked whether an import should stop until that part is repaired (B, recommended) or warn and let him save anyway (A), he answered, verbatim: "A. Would reconciliation engine later point out that potentially duplicate transactions are causing the differences in the balance ?" So no new refusal here. His question about Reconcile is the orchestrator's to answer; nothing here answers it.
- **What the mirror can tell by type** (agent, checked on Beancount 3.2.3): `ParserSyntaxError` and `LexerError` always mean unread text, with file and line. A missing include is a `LoadError` with no file or line, as a failed plugin is; only the generation's stamp states it. A second key line is a `ParserError`, as a wrong option is. All in BL-1595.
- **The texts corrected for finance F5** (agent): the intent row's `ack` named only the anchor account's checks and only three kinds of error; the probes show checks of any account, a currency an account does not allow, an unused `pad` and an older entry's lots. "A draft that does not balance" is listed only beyond Beancount's tolerance. The producer's docstring said the same, and did not name the refusal inside a `pushtag` or `pushmeta` region.

## Hand-off, fix round 1
- **Product code:** none changed; `import_commit.py` changed in its docstring and one function's.
- **Mutants again:** the six that survived the verifier's run, each now killed: the legacy id hashed as Latin-1, `ofx_id` ignored beside an `external_id`, an empty id counted, `source_account` matched as a prefix, the keys split at single spaces, a request of another mutator's shape let through.
- **Runs:** the whole engine suite once at the fix round's commit; no other package changed.

- **No second data-safety round** (the orchestrator): the red team's verdict on round 1 stays as it was, FAIL on DS-F1. The owner's decision closed DS-F1 and DS-F2, the fix changed no product code (the orchestrator read `2e7d689c..e37e97be`), and a tests-and-docs fix owes no new round (PROCESS.md §3.5 item 2).

## Golden changes
- `test_writes_end_to_end.py`: the list of shipped producers, and the exact text of the registry's two lines in `preview.py`, whose type is now `AnyProducer`; the scan itself is unchanged. `import.commit` joins `test_writes.py`'s mutators that stay refused on a real workspace.
- The three "shipped producers" pins and `test_fills_asked.py`'s walk of the registry: the registry holds one producer more. `test_fills_asked.py` then also checks that `import.commit` asks for no pad fills.

## Retro
- Build ~110 min, fix ~20 min, 1 verifier rounds, findings 1H/1M/10L. Cheaper gate: listing in the brief every way an entry leaves Beancount's reading (an absent file, a syntax error, a second key line) would have put DS-F1 and DS-F2 to the owner before the code; a `grep` for the registry's name in the tests before the full run would have found its five pins. Process checks: privacy scan 0 catch / 1 false positive, concept_counters 0 catch / 1 false positive, test_intent_table 1 catch / 0 false positive.
- For the owner: if part of your ledger cannot be read, an import can save a line that is already in it; you will be told before Save once the import's Save is built.
