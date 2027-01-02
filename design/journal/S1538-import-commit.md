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
     - **An entry Beancount does not read** (a syntax error in it): its key is not read. Stated limit.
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
| An undecided line, an unread row, a stale session | **not checked** | I8 |
| An account the ledger does not declare or that is closed; the anchor's kind and currency | **not refused**: Beancount's error is listed | the anchor check, `ACCOUNT_UNKNOWN` |
| `memo` left out though the payee was edited | **cannot tell** (it does not know the raw text) | sends it |
| The import session's outcome, the trail record, review reasons | no | I8 |

The sidecar has no code for the three new reasons yet: until I8 adds them, they answer `WRITE_REFUSED_CHECK_FAILED {plan}`, and nothing is written.

### Points settled
1. **"Already in the ledger"** is read from the written postings of every ledger file in the preview's snapshot, by exact account name.
2. **The state read and the state saved are one.** The producer reads the same snapshot the plan is made from; its fingerprint is in the plan, and the save's gate compares it with the disk. So an outside edit, or another save, that adds the key between preview and apply refuses the save, and the next preview refuses the draft. No second check is built.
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
