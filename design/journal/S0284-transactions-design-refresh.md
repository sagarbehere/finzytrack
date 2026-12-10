# S0284: Transactions design refresh, both second reviews applied (lane A)

## Brief
- Goal: apply the second UX and finance review (R2-D1-R2-D42) and the second technical review (R2-T1-R2-T30, R2-TQ1-R2-TQ3) of the Transactions vertical's design, with the owner's answers of 2026-12-10, so the design is "reviewed twice; the owner's answers applied; ready for slices".
- Vertical design: `design/specs/verticals/A-transactions.md` (Part A whole; Part B's B.2 whole; Reviews, new section "Second reviews, 2026-12-10"). Its refreshed scratch copy (Δ1-Δ17, Q1-Q5 and B.2, written on `lane/import` at 4895d932) replaces the repo copy; the repo copy on `next` was diffed first: it differed from `lane/import`'s only by the older D17 lines (⌥N in Import), which the scratch copy already carries, so nothing on `next` is lost.
- Implements: PROCESS.md §3 "Vertical design review" (IMP-0102); ADR-0072 decision 4 (no mock-up redraw), ADR-0073, ADR-0014 (promotion gate), ADR-0038 amendment, ADR-0067, ADR-0026, ADR-0009.
- Capabilities: no status changes; notes on CAP-TXN-QUICKFIND (R2-D9), CAP-TXN-KEYBOARD (R2-D1, R2-D27) and CAP-DOC-TXN (R2-T3, R2-T4, R2-T17).
- Invariants touched: none changed; the design relies on INV-01, INV-06, INV-13, INV-15, INV-16, INV-21, INV-25, INV-30, INV-32, INV-33.
- Kind: docs only (no product code); the vertical design review replaces a verifier round.
- Risk class / lane: Low / light.
- Acceptance tests: none (docs); the gates from the committed head.
- Expected doc impact: the design file; backlog rows BL-0493-BL-0497 and notes on BL-0401, BL-0471, BL-0473; three capability notes; shared-layer §6 and §9 notes (R2-D42); roadmap §1's pointer.
- Neighbours: none (no mechanism added).
- Open questions: none for the inbox (the owner answered in session).

## Decisions
- **Citation prefix** (agent): the second round's items are cited as R2-D1-R2-D42 and R2-T1-R2-T30, and the slices as TS1-TS38, since the first round's D1-D19 and T1-T10 and the first B.2 plan's T1-T15 are cited throughout the file; B.2.9 maps the old slice names to the new.
- **Re-derived from the code on `next` at a679179f** (the reviewer reports are not on disk): `content_hash` covers only `date|payee|narration|amount|account` (mirror README) and `key_digest` the whole parsed entry (R2-T1); the mirror's `postings` hold booked values only, `@@` divided, no source index, no "left out" flag beyond `__automatic__` metadata (R2-T2; `surface.md`); `EXPORT_VERSION` is the DDL's hash (`schema.py`), so a column change rebuilds every mirror once; the fixed numbers are `trail.MAX_RECORD_BYTES` 32 MiB, `callers.MAX_BODY_BYTES` and the bridge's `MAX_LINE` 1 MiB, `txn_add.MAX_POSTINGS` 100 and `MAX_TEXT` 1,000, `AGENT_MAX_ENTRIES` 100 and `AGENT_MAX_ENTRY_BYTES` 1 MiB, `engine_protocol.MAX_LINE_BYTES` 256 MiB, `txn_add.MAX_DIGITS` 64 and shared-layer §4.3's 50 MB (R2-T13); the shell's CSP has `object-src 'none'` and the backend needs the shell token on every request (R2-T16); `PROMOTED` and `promotion_refusal` in `app.workspaces.writes` (R2-TQ1); the intent rows `txn.bulk-edit` (`replace_token`) and `doc.txn-attach` ("spliced into the entry's own text") that R2-T15 amends; Beancount resolves a `document` directive's relative path against its file's folder (`parser/grammar.py`) and the documents option against the main file's (`ops/documents.py`), and `account.walk` yields only account-named folders, so year folders are skipped (R2-T17.2, R2-T26); v0.3's naming (`document_store.build_document_name`, read from outside the legacy worktree): `YYYY/YYYY-MM-DD-<slug>-<hash8>.<ext>`, slug from payee else narration, an identical file reused, a root outside the ledger's folder without the option (R2-T30).
- **R2-D42 scope** (agent; flagged): neutral amounts on the Transactions and Import grids and their footers; MoneyText gains a neutral tone; the review's net-effect pills and other screens keep their colours until their own designs say otherwise (the owner was asked about the transactions table). "Red for a negative balance" is read as an Assets account's negative balance, since a card's or loan's balance is normally negative (agent; flagged).
- **R2-T12** (agent): of the reviewer's two routes, the per-unit display is computed in the window (BigInt fixed point, half-even to the total's written scale, "≈", never written) with a Full oracle test against `Decimal`, rather than a server read per keystroke.
- **R2-T13** (agent): the 1 MiB API guard stays (owner); the 32 MiB record cap and the 50 MB file cap go; agents stage drafts in parts too; `txn.add`'s two caps stay on the promoted producer until BL-0493 (R2-T20 says leave it unchanged; the page never meets them), which conflicts in part with Q3's "Remove all four" and is flagged; the agent page sizes stay as page sizes, with the cut diff and the unanswered large entry, and the 256 MiB protocol line, as stated limits under BL-0497; 64 digits per amount is the exact context's precision.
- **R2-D24 (e)** (agent): v0.3's `accounts.default_unknown_account` (default `Expenses:Unknown`) is read as the setting's first value only when that account is declared in the ledger; nothing is written by the read (INV-15, INV-30).
- **R2-D18** (agent): a new transaction takes the filtered account's currency when its `open` allows exactly one, else the first `operating_currency`, else none (never invented).
- **The copy-file family has fix-round history** (S0080 three rounds, S0081 two, S0117 five): B.2.11 says so, and the design pass TS27 (R2-T3's own design pass) brings any policy question to the owner before TS28 (PROCESS.md §3 step 2).
- **Backlog numbers** BL-0493-BL-0497, the next free on `next` after BL-0492 as the orchestrator asked (lane/import holds BL-0500-BL-0502 of lane A's range).
- **Slice plan** (R2-T18): 38 slices TS1-TS38, each at most 2 days with one risky mechanism; the sum from the rows is 51.5-69.5 agent days (the first plan: 44-59).
- **Commit form**: as S0277 did for Import's design (a docs step that lands no verified slice): one commit with the `Gate: mid-slice` trailer (PROCESS.md §3 step 7).

## Hand-off
- Checks that accept, tag or refuse: none (docs only).
- Self-mutation: not applicable.
- Population: R2-T13's list of fixed numbers was built by behaviour, by searching the backend and engine for byte, count and length constants on the paths the page uses (`grep` for `MAX_`, `MiB`, `1024 * 1024`, `max_length` in `backend/src/app` and `engine/src/ledger_engine/ledger/core/txn_add.py`) and shared-layer for stated caps: 9 numbers in, 9 dispositions out (B.2.8). The mock-up's out-of-date boards: 10 boards read against Part A's marks, 9 with changes listed, board 10 unchanged.

## Verifier
- None: the vertical design's two persona reviews are its review (PROCESS.md §3, "Vertical design review").

## Retro
- Build about 3 h, fix 0, 0 verifier rounds, findings 0H/0M/0L. Cheaper gate: none; the reviewers' reports were not on disk, so each finding's detail was re-derived from the code, which a saved report would have spared.
- For the owner: the Transactions design is ready for slices (TS1-TS38, 51.5-69.5 agent days); two agent readings to confirm: neutral amounts only on the two grids, and `txn.add`'s two caps kept until BL-0493.
