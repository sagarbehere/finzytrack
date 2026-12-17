# ADR-0014: Mutator promotion, clearance by kind of edit, and the old app as oracle

This record decides when a feature that writes to the books is cleared for real use.

- **Status:** Accepted. Amended on 2026-11-16 (S0123, S0124): how a class explains a difference in the booked result; on 2026-11-26 (S0160): I2 covers every file a glob match reaches; class CUSTOM-ACCT; on 2026-11-28 (S0164): a new Beancount error is explained only by undoing its tagged cause. Amended on 2026-12-03 (ADR-0072, S0215): the clearance counts, the clearance page and the dogfood window are replaced by the owner's one-line approval when the mutator's full-rigour slice lands, then the owner's own use.
- **Date:** 2026-10-24
- **Deciders:** owner
- **Area:** write path, process

## Context

Each mutator (an edit producer, ADR-0009) is new code that writes the owner's books. The old app can act as a comparison, but it is wrong by design in known ways, and about a third of the mutators have no old-app counterpart (new features, entries without the old `id` key). A waiting period per mutator would make calendar time the bottleneck and would mean about 50 sign-offs.

## Decision

(owner, 2026-10-24)
- **Promotion is per mutator, inside the new app.** Until promoted, a mutator runs **only on explicit test copies** (CAP-WS-TEST-COPY). The guard checks that every file the plan writes is inside the test-copy folder and not in the file set of any non-copy workspace; otherwise `UNPROMOTED_MUTATOR_ON_REAL_LEDGER`.
- **The old app is a differential oracle:** the harness launches v0.3.0 from the legacy worktree as a separate process, on its own ports and data dir, on a *copy* of the ledger. Both apps apply the same intent; results are compared with the contract's step-2 semantic diff.
- **Expected divergence classes**, each with a classifier: I2 (glob entries copied into the root), I3 (plugin entries persisted), I10 (elided amounts and `{}` baked in, comments lost), M28 (metadata contract, ADR-0026), and FIX-<finding-id> for deliberate behaviour fixes. An intent the old app cannot address is *non-comparable*, not a divergence. Any untagged divergence blocks promotion until explained and fixed, or added as a class by ADR.
- **Clearance by kind of edit** (one waiting period and one volume per kind; volume from agent-generated test edits on copies plus real use on copies):

| Kind of edit | Writes | Time |
|---|---|---|
| Add | 50 | 1 week |
| Change/delete one entry | 100 | 2 weeks |
| Many entries or several files | 30 | 2 weeks, including crash tests |
| No old-app comparison | twice the above | twice the above |

- A mutator with no old-app comparison is cleared on Beancount's own checks (balances before and after), hand-checked expected results, and twice the volume and time.
- Each mutator also passes the D1 corpus (every nasty case) and the property tests.
- **The owner signs one clearance page per milestone**, recorded in the journal with the owner's in-session confirmation quoted (ADR-0045).
- **Dogfood rules:** the ledger directory is git-tracked and every write's diff is reviewed; D2 reconciliation runs synchronously; never both apps writing one ledger. The final dogfood window is 4 weeks and includes one month-end reconciliation and one broker sync (ADR-0043).

## Alternatives considered and rejected

- **One waiting period and sign-off per mutator.** Rejected: calendar time becomes the bottleneck.
- **Not building features that have no comparison.** Rejected: it would cut needed capabilities.
- **"Any divergence outside comments blocks promotion."** Rejected: the old app is wrong by design in listed ways.
- **Byte-identical comparison with the old app.** Rejected: the old bytes carry I2, I3 and I10.

## Consequences

- The intent table records, per mutator, the v0.3 oracle expectation and the old endpoint (or n/a).
- Release requires every mutator promoted (ADR-0043).

## References

review:D1 §12.4–12.6; review:21 §3 steps 5–6; review:27 §0.4; review:F §2 item 4; ADR-0009, ADR-0026, ADR-0043, ADR-0045; INV-01, INV-24.

## Implementation note (2026-11-14): the guard as built before the test copy exists (agent, S0117)

Not a change of the decision; how its guard reads "an explicit test copy" until CAP-WS-TEST-COPY (M3) gives a workspace its mark. The owner's ownership rule for the confirm (2026-11-14, the S0117 brief, owner: "Yes") put the guard in that slice, refusing by default.
- **Where:** `app.workspaces.writes.promotion_refusal`, at every confirm, before the acknowledgements (the user is never asked to Save anyway a change that would be refused). `UNPROMOTED_MUTATOR_ON_REAL_LEDGER` is `Forbidden` (403, ARCHITECTURE §6.1).
- **Promotion** is the frozen set `writes.PROMOTED`, code changed with the owner's clearance page (ADR-0045), never a setting or a request field. It is empty (until 2026-12-09: see that note).
- **The mark** is the sidecar's own value (`WriteTarget.copy`), never read from a request. No workspace has one yet: the manifest's format 1 has no such field, and one written by hand is an unknown field, ignored (EP-14), so a hand edit cannot turn a real ledger into a test copy. So every confirm is refused today, as the rule asks.
- **"Inside the test-copy folder"** is judged on resolved paths: each file the plan writes, resolved through links as the save writes it (ADR-0008 step 5: a linked file is written at its real path), must lie in the copy's folder, resolved. A path that cannot be resolved refuses (INV-22).
- **Checked by the engine when it writes** (S0117 round 1, red team RT-F1, High: a link swapped into the copy after the confirm, to the original's identical bytes, passed the fingerprint gate and the save wrote the real ledger). Owner, 2026-11-14: "Go with (2), fix it now", where (2) was: the save request names the folder the writes must stay inside, and the engine checks each file's real location when it opens it to write, after the gate. Built: the confirm sends the copy's folder, resolved, as the save's `confine`; the engine's writer resolves every file it writes or creates after the gate, before its first effect, and refuses one outside the folder, or a folder that is no longer its own resolved path (`CHANGE_NOT_SAVED {outside_folder}`, nothing written); its path guard and identity checks hold that resolution until each write. A promoted mutator's save is not confined (a real ledger may include files outside its root's folder).
- **The folder identified once, when the copy is made** (S0117 round 2, verifier V-R2-1 and red team RT2-F1, High: round 1 still resolved the copy's folder in the sidecar, so a link put in place of the folder, to the real ledger's folder, became the confined folder, and the real ledger was written; and it resolved it twice). Owner, 2026-11-14: "3" (`design/inbox/answered/20261114-test-copy-folder-identity.md`): "The copy's folder identified once, when the copy is made, and checked by the engine when it writes." Built: the mark holds the folder's real path and its identity (drive UUID, file system, creation time: the journal's folder identity, S0089); the sidecar sends it as recorded and never resolves the folder; the engine's writer opens the folder at that path through its handles (a link in it or above it refuses by the path guard), compares its mark with the recorded identity, and refuses a file outside it. The copy job fills the mark (BL-0267). Limit: the recorded spelling must be the folder's own (a firmlink or a case-folded spelling is refused).
- **A test copy's save follows no link** (S0117 round 3, red team RT3-F1, High, and verifier V-R3-1: round 2's check read the folder's identity through its handle but took the folder's key and the files from lookups by path, so a program flipping the folder between the copy and a link to the real folder got the real ledger written). Owner, 2026-11-14: "2" (`design/inbox/answered/20261114-test-copy-no-links.md`): a test copy's save follows no links at all. Built: below the copy's folder, opened once and checked by its recorded identity, the engine reaches every file it writes by walking down from that handle one name at a time (`DirHandle.open_child`), never following a link and never looking anything up by path again; a link anywhere refuses (`link_in_copy`). A promoted mutator's save on a real ledger is unchanged. Limit: a folder's creation time can be set by a program, so the identity guards against accidents; with no link followed that leads nowhere else, and the copy job must never record a folder that holds or sits above a real ledger (BL-0267).

## Correction (2026-11-14): the notes above as built after S0117 round 4 (agent)

This record's notes are kept as written; this correction says which of their lines no longer describe the code (S0117 round 4, verifier V4-4 and V4-6; owner, 2026-11-14: "2", `design/inbox/answered/20261114-confined-save-missing-catch.md`).
- The first note's "'Inside the test-copy folder' is judged on resolved paths" and its stated limit ("a link made in the copy after that ... is met only when it changes the plan's fingerprint"), and the round 1 bullet's "the engine's writer resolves every file it writes or creates after the gate": since round 3 the engine resolves no file of a test copy's save by path; it walks from the copy's folder and follows no link. The sidecar's early guard still resolves the plan's files (not the folder) to give its plain refusal before the queue.
- The round 2 bullet's "refuses a file outside it" holds, by the walk.
- The round 3 bullet's "a link anywhere refuses (`link_in_copy`)": as built, a link (or a file where a folder should be) on the way to a file the save writes or creates refuses; links elsewhere in the copy are not looked at.
- The undo and recovery of a test copy's save open its folders by path, each path-guarded and identity-checked (engine-jobs §6.1 "A confined save", its limit).
- **Left for M3** (BL-0267): the mark itself, set by the test copy's job; and "not in the file set of any non-copy workspace", which needs the registry.
- Journal: `design/journal/S0117-contract-confirm.md`.

## Amendment (2026-11-16): a class explains a booked difference only by undoing its own cause (S0123, S0124)

Owner, 2026-11-16, in session, accepting the orchestrator's recommendation (option "b. Undo the bug, then compare"): "I accept your recommendations for both questions."

- **Context:** since S0123 the oracle compares Beancount's booked result (the lots each sale takes, the gains, every account's end holdings per currency and lot) of the old app's write with the intended change booked by Beancount. A known fault of the old app can change money on entries it did not target: the I2 duplicates of glob-included entries, held twice, change what a later `pad` fills (the nasty corpus: Equity:Opening -1016.20 → -1032.40 USD).
- **Decided:** a class explains a difference in the booked result only when removing that class's own cause from the old app's result (for I2, the duplicated entries; for each class, the change its eraser names) and booking again with Beancount gives exactly the intended booked result. Any difference left after that is UNEXPLAINED and blocks promotion, as before. No class hides a booked difference by being present.
- **Unchanged:** the classes, their causes, the oracle's role (a second opinion on what an edit means, not on the old app's bytes or formatting; S0122), and that an untagged divergence blocks promotion.
- Built in S0124 (`scripts/oracle/classify.py`).


## Amendment (2026-11-26): I2 covers every file a glob match reaches; class CUSTOM-ACCT (S0160)

Owner, 2026-11-26, on BL-0274 (offered: "Should a copy of an entry reached through a glob-matched file count as class I2 (legacy's glob duplicate) and be undone like the others?"): "Count it as I2 (Recommended)". The option: "Same cause as I2 (legacy copies glob-reached entries into the root and leaves them in place), so an ADR-0014 amendment extends I2 to every file a glob match reaches, direct or nested."

- **Context:** the old app finds a ledger's files by walking its `include` lines as literal paths (`discover_includes_per_file`); `include "years/*.beancount"` names no file, so neither the files the glob matches nor any file they include are known to it. It writes every entry of a file it does not know into the root and never rewrites that file. The oracle counted only direct glob matches, so in the `includes` corpus the lunch in `years/2023-extra.bean` (included by the glob-matched `years/2023.beancount`) was UNEXPLAINED when copied, and NOT_APPLIED when a rename left it in place.
- **Decided:** I2's files are the files the ledger reaches only through a glob match: the matches themselves and every file below one through plain includes, at any depth. A file that plain includes reach from the root is not one, even when a glob also matches it: the old app knows and rewrites it. Each I2 shape is undone as before (the 2026-11-16 amendment).
- **Unchanged:** the undo rule, and that a new Beancount error is never expected (the errors a rename leaves in a file the old app never rewrites stay with BL-0047).
- **Also in S0160, within existing classes by their own cause** (agent; a widening within a class's own cause, not a new class): the old app writes the entries of its full load, so **I3** also covers a plugin's change to an entry (a tag a local plugin adds), accepted only when the written entry is exactly the entry as the load gives it, and undone by the entry as written in the source; **I10** also accepts a lot written with what booking filled in (`{1.00 USD}` written `{1.00 USD, 2020-04-15}`) on any intended entry (a rename's replacement, or a created entry whose `{}` booking filled in), only when it is exactly the lot the intended ledger books. A document's path is compared relative to its file's folder, a harness fix: Beancount makes it absolute, so the copy's folder showed as a change. **Limits (S0160 verifier V1, V4; tool review, IMP-0079):** a `document` entry copied from a glob-reached file in a subfolder into the root with the same text keeps its key, so it is taken as I2 although it names another file (`y/a.txt` against `./a.txt`), and a copy correctly rewritten as `"y/a.txt"` shows as UNEXPLAINED (no repo corpus has a document in a glob-reached subfolder; keying documents by the ledger set's base would fix it); a file reached both by a plain include from the root and through a glob-reached file is not pinned by a test (the code takes it as not I2, as this amendment says).
- **A new class, CUSTOM-ACCT** (proposed by the agent in S0160; ratified by the owner, 2026-11-27, in session, asked "ADR-0014 says new oracle classes are yours to add. Keep it?": "Keep CUSTOM-ACCT (Recommended)"): on some runs the old app writes an account value of a `custom` entry as a quoted string of the same account (`custom "budget" Expenses:Rent` becomes `"Expenses:Rent"`). Beancount 3.2.0's printer writes the value bare only when its type `is` `account.TYPE`, a string compared by identity, so any copy of it that is not the same object prints quoted; which path in the old app makes that copy was not found. Only that direction and the same text are accepted; the undo puts the account back. No money depends on it.
- Built in S0160 (`scripts/oracle/semantic_diff.py`, `LedgerSet.glob_files`, `canonical_key`; `scripts/oracle/classify.py`, `erase_i3`, `erase_i10`, `erase_custom_acct`, the netting of a no-op edit in `compare`).

## Note (2026-11-27): I10 matches a booked posting by account (S0161, M1b finance red team F1)

A narrowing of I10, decided by the agent (a tool fix, no new class). I10 took the booked posting at the same index as the entry's, but Beancount's booking regroups an entry's postings by currency, so a bake that gave each of two reductions the other's lot (NONE booking, no error) was accepted as I10, and a correct bake of a regrouped sale was a false alarm. `classify.erase_i10` now takes the booked posting at the same account's same place (`_booked_by_account`) and accepts a lot only when that posting's booked units are the written ones. **Limit:** booking regroups inside one account too, so a correct bake of two reductions in one account with different currencies, written in the other order, is UNEXPLAINED (a false alarm, never a false acceptance). Tests: `scripts/oracle/tests/test_booked.py`, `test_a_bake_that_swaps_two_lots_between_postings_is_not_i10` and `…_within_one_account_is_not_i10`.

## Amendment (2026-11-28): a new Beancount error is explained only by undoing its tagged cause (S0164, BL-0047)

Owner, 2026-11-28, in session, on G1 item 2 (the six oracle cases on the repo corpora still UNEXPLAINED): "Build BL-0047 now (Recommended)". The option: pull BL-0047 to G1 as a tooling slice; by this record's rule an error is explained only when undoing the tagged causes and booking again leaves exactly the reference's errors; the five rename cases then class as I2 mechanically; `documents` ren-004 stays explained by hand.

- **Context:** a rename on a ledger with a glob include: the old app writes the renamed copies of the glob-reached entries into the root and never rewrites the glob-reached file, so that file still names the old account, which is no longer opened. Beancount reports "Invalid reference to unknown account" for each such entry. The parsed and booked comparisons already class and undo these copies (I2); only the new errors were UNEXPLAINED, by the rule "a new Beancount error is never expected" (nasty `ren-coffee`, `ren-rent`; write corpus `includes` ren-000, ren-001, ren-003).
- **Decided:** this replaces the oracle's rule "a new Beancount error after the write is never expected" (`classify.py`, restated in the 2026-11-26 amendment's "Unchanged" line). An error the old app's result has and the source did not is explained only when (1) the case's tagged causes are undone on the old app's result, as the 2026-11-16 amendment undoes them, and the result is booked again with Beancount's own steps, (2) the errors then are exactly the errors of the intended ledger booked by Beancount, and (3) the undo itself removed every new error. Condition (3) keeps out an error the intended change makes itself: the reference has it too, and no class's undo removes it. Such an error is tagged with the smallest set of the case's classes whose undo alone meets the same test (for the rename cases, I2), as an entry is tagged with the smallest set of erasers. Any other new error is UNEXPLAINED and blocks promotion, as before.
- **Unchanged:** the classes and their undo; an error is never explained by a class being present.
- **Limits (tool review, IMP-0079):** the conditions compare Beancount's error keys (type, entry, message without file and line), so two errors that differ only by their place count as one shape; the oracle's own booking (`semantic_diff.book`) stands in for Beancount's loader, held to it by `test_booked.FidelityTest`. A case with new errors and several classes books once more for each smaller set of classes it tries (at most 2^k − 2 for k classes).
- Built in S0164 (`scripts/oracle/classify.py`, `errors_after_undo`, `rebook`; tests `scripts/oracle/tests/test_booked.py`, `ErrorUndoTest`).

## Amendment of 2026-12-03: promotion on the owner's one line when the full-rigour slice lands; own use clears writes (ADR-0072, S0215)
Owner, 2026-12-03, in session (ADR-0072 decision 3): "your own daily use on your ledger, kept under git (so every write is a reviewable diff and reversible), replaces those counts and the window; the write-safety core and its tests stay unchanged." Answer: "Own use + git (Recommended)". Git is the owner's own practice, never a product rule (ADR-0072 amendment "git is never required"). On who approves a promotion (S0215 verifier F4), the owner, 2026-12-03, in session: "One line from you (Recommended)", whose option read: "When a write kind's full-rigour slice lands, I ask you in one line ("promote txn.add and data.undo?") and quote your yes in the journal. About one message per write kind; it's your real ledger. The rubric stays as is."
- **Replaced:** the clearance table (the write counts and waiting periods per kind of edit, and twice both for a mutator with no old-app comparison), the owner's clearance page per milestone, and the 4-week final dogfood window with its month-end reconciliation and broker sync (Dogfood rules).
- **Instead:** when a mutator's full-rigour slice lands (PROCESS.md §3 review budget, Full rows; `design/specs/shared-layer.md` §10 C), the orchestrator asks the owner in one line whether to promote it, and the owner's yes, quoted in that slice's journal, is the promotion (the escalation rubric's "clearance sign-off per kind of edit", unchanged). The owner's own daily use on their ledger then clears it. The promotion of `txn.add` and `data.undo`, and the change to `writes.PROMOTED` that records it, are made in S-W2, which asks the owner's one line for both together (shared-layer.md §8).
- **The implementation note of 2026-11-14** reads "code changed with the owner's one-line approval, quoted in the slice journal" where it says "code changed with the owner's clearance page (ADR-0045)".
- **Unchanged:** promotion per mutator inside the app; an unpromoted mutator runs only on explicit test copies, refused elsewhere with `UNPROMOTED_MUTATOR_ON_REAL_LEDGER`, and the guard and test-copy notes above; the old app as a differential oracle with its classes and the amendments above; the D1 corpus and the property tests for each mutator; the write-safety contract and recovery (INV-01, INV-22, INV-32) with their tests; never both apps writing one ledger.
- The kind column of the intent table stays as a description of each mutator; it no longer sets a count.

## Implementation note (2026-12-09): the first promotion (agent, S0281)
Not a change of the decision; the amendment of 2026-12-03 applied. The owner, asked in session after S0280 landed ("W2e: the Undo button has landed (S0280; CI running). Promote `txn.add` and `data.undo` so they may write your real ledger? Your own daily use then clears them (no write counts, no waiting period); this completes INV-13's last planned item."), answered "Promote (Recommended)".
- `app.workspaces.writes.PROMOTED` is `{txn.add, data.undo}`; their plans pass the guard on a workspace with no test-copy mark and save there unconfined. Promotion lifts only that refusal: on a test copy every plan, promoted or not, is held to the copy's folder and its save confined (S0281 round 1, verifier V1, red team RT-F2: the 2026-11-14 note's "A promoted mutator's save is not confined" would have let a link to a real ledger swapped into a copy be written through). Every other mutator is refused on a real ledger as before.
- The old-app oracle does not apply to either (both intent rows: `oracle = none`); each passes the D1 corpus and the property tests.
- BL-0001's S0161 condition, "or that trust is stated on the clearance page", is met by stating it in the S0281 journal (D2), the clearance page being now the owner's one line: no preview plan creates a file (each planned file's `pre` is a required SHA-256 in the engine's plan, the protocol and the sidecar's decoder), so the engine's unconfined create is unreachable from the product. The engine's refusal of an unconfined create outside the root's folder is due with the first mutator whose plan creates a file (BL-0001).
- Journal: `design/journal/S0281-promote-txn-add-undo.md`.

## Implementation note (2026-12-17): `balance.add`, the first promotion of a mutator with an old-app counterpart (agent, S2001)
Not a change of the decision; the amendment of 2026-12-03 applied. The owner, asked in session whether to clear S2000's writer `balance.add` for the real ledger now rather than wait for the Accounts screen's add-a-check dialog (UI2b), with `balance.edit` and `balance.delete` not built and cleared later, answered "Clear balance.add now (Recommended)".
- `app.workspaces.writes.PROMOTED` is `{txn.add, data.undo, balance.add}`; the 2026-12-09 note's rules hold unchanged (a test copy confines every save; every other mutator is refused on a real ledger).
- The oracle, unchanged by the amendment, applies: `balance.add` has a v0.3 counterpart (`POST /api/accounts/{name}/balance-directives`). The harness gained its model, adapter and case generator (`scripts/oracle/harness.py --mutator balance_add`: checks v0.3 can save, so ones Beancount accepts, half of them padded); the run on the generated demo and the repo corpora is in the S2001 journal, with no UNEXPLAINED or NOT_APPLIED case. A check that does not agree is not comparable: v0.3 refuses a write that brings a new Beancount error, and v0.4 lists it as advice to acknowledge (ADR-0067). T-local (the same run on copies of the owner's ledgers) is the owner's to run.
- Journal: `design/journal/S2001-promote-balance-add.md`.
