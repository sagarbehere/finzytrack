# S0278: the band's race tests hold the reads, not a 300 ms clock (BL-0483)

## Brief
- Goal: fix the fault behind `frontend/tests/unit/app/activityAlerts.test.ts` "Q1b (verifier round 4): … a mark answered during the band's first read …", seen twice: first in S0269's implementer run (41 files, load 5.9, "the band showed before the first assertion"), second in S0276's implementer's full vitest run on next at 98f6af90 (2026-12-09, `expected [Array(1)] to deeply equal []`; it passed 10 of 10 alone). By IMP-0095 the second sighting is a fault, fixed here.
- Diagnosis (evidence in Decisions): **the test, not the band.** Q1b and its sibling Q1 delay every band read (`kind: agent`) by a fixed 300 ms of wall time and assume the shell's mount and settle end inside it, so the first read is "still running" when the test presses ⌥R. Under a loaded full run the mount and settle took longer; the first read answered before the mark; the band rightly showed the two changes; the test's precondition `expect(bandText()).toEqual([])` failed. Both sightings fail at that precondition (the only `toEqual([])` in Q1b before the mark), never at the outcome.
- Product (the S0257 family's question, a false "not reviewed" in the band): **holds.** After every mark answer `useMarkReviewed.readAgain` cancels every running `changes.list` read of the workspace (the band's included), then reads the band again; a read that saw the trail before the mark is never kept. Held reads now replay the exact race in a fixed order (the stale read answers after the mark, then the re-read) and the band ends right: empty when the marked change was the only one (Q1), one line for the change left (Q1b).
- Implements: S0257's band (S-U2 Part A "The band and the bell"; B.5 row "Band and bell"); the tests of S0257 fix round 3 (R3-Q1) and verifier round 4 (R4-F3). Capabilities: CAP-ACT-REVIEWED, CAP-NOTIFY-SERVER, CAP-NOTIFY-PANEL (unchanged).
- Invariants touched: none (product code unchanged).
- Kind: test-only change to the frontend unit suite (product code unchanged). Weight: Light ("UI parts", test-only): verifier, one round. Not the S0257 Full family: the band tells no false review state (above).
- Risk class / lane: Low / light.
- Acceptance tests: `activityAlerts.test.ts` Q1b and Q1, rewritten on `holdBandReads` (each band read answers the trail as it was when asked, and arrives only when the test lets it go) and `markFirst`. Each now checks its precondition as a state (one band read held, the band empty), that the mark's answer read again (two held), that the stale read answering first leaves the band empty, and the outcome after every read has answered and nothing is fetching. Tagged `@regression-guard`: the product is unchanged, so they pass on the base's product; the evidence that the old form was wrong is the replay in Decisions.
- Expected doc impact: BL-0483 (new, closed by this slice); BL-0484 (new, open: the latent siblings in `activityPage.test.ts`). No user or generated docs.
- Neighbours (test helper only, no product mechanism): (1) ways in: the band's first read held at mount, ⌥R on the Activity page's first row, the re-read after the mark's answer; (2) shares: `createActivityServer` (unchanged), the file's `settle`, `shell`, `bandText` (unchanged); `holdBandReads` holds only `kind: agent` list reads, so the Activity page's own list and the record read (`changes.get`) answer at once, as before; (3) silent: the other eight tests of the file use no delay and are unchanged.
- Bytes it protects: none (test-only).
- Mechanism questions: no mechanism added or hardened.
- Dependencies: none.
- Open questions: none.

## Decisions
- **The fault is the test** (agent). Evidence: (1) both sightings fail at Q1b's precondition, the band empty before the mark; nothing after it failed. (2) Alone, at load 4.4, `shell()` takes 43-98 ms of the 300 ms window (timed in a scratch copy). (3) A scratch copy of the base's tests with a 350 ms stall after `shell()` (a loaded run's lateness, played on purpose) fails both Q1b and Q1 at the precondition with the sightings' exact message, `expected [ Array(1) ] to deeply equal []`, the band showing "2 agent changes broke reconciled balances." (Q1b) and the c0 line (Q1). Q1 had the same exposure and was rewritten with it; its old outcome check (`toEqual([])` after a fixed 400 ms) could also pass before any read had answered.
- **No product change** (agent): `readAgain` already cancels before it reads again (S0257 fix round 3). Hand mutants of `useMarkReviewed.readAgain` against the new tests: the band never read again, no cancel before the re-read (the joined read of R3-F1), no re-read at all: 3 of 3 killed (both tests each).
- **Hold, never a clock** (agent): the test decides when each read answers; no sleep and no raised timeout. With a 1 s stall (busy and timer) before each step of the new tests, both pass.
- **The siblings in `activityPage.test.ts` get a row, not this slice** (agent): 14 tests there (lines 570-1006 at the base: the second ⌥R while the first mark runs, the other filter's first page, V1, P, P2, F, R1, R1b, R1c, R2, A3, A4, A7, F2; found by behaviour: every test whose body has a server `delay`/`markDelay` or a slow fetch and a fixed wait; out: the Clear filters test at line 224, whose wait is for the URL, not a read) time S0257's races the same way. None has been seen failing; rewriting them is a larger test batch than this one fault, so BL-0484 holds it (due S).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
(The verifier reads only the Brief, so this section does not steer its attacks; it is the implementer's own record.)
- Checks that accept, tag or refuse: none in product code. The changed tests guard `useMarkReviewed.readAgain`'s cancel-then-read-again for the band (S0257 R3-Q1, R4-F3).
- Self-mutation (by hand, `scratchpad/s0278/mut.sh` in the session scratchpad; `scripts/mutants.py` copies the tree without `node_modules`): 3 tried, 3 killed, 0 survived (`band-never-reread`, `no-cancel-first`, `no-reread-at-all`), load 3.8.
- Population: none claimed (the sibling inventory for BL-0484 is above: 15 tests with a fixed wait in one file, 14 in, 1 out).

## Verifier
Round 1 (head `1377b1c79aa087fca43d289a0e63869f4bcf1cdf`): **PASS WITH FINDINGS**; product confirmed (the band's cancel-then-read-again holds); Low only. Light: dispositions, then the landing with no further round.

| ID | Sev / class | Finding | Disposition |
|---|---|---|---|
| V1 | Low (c) | Three of BL-0484's tests fail under a stall replay exactly as Q1b did: `activityPage.test.ts` "a press while the rows on screen are another filter's" (line 673), "V1, another filter's cached list shown again while it reads" (737), "A3" (963) | Recorded in BL-0484: ranked first as exposed to flaking, with the verifier's stall-replay repro; the row stays open (S) |
| V2 | Low (d) | BL-0484's wording did not say which tests can flake and which would pass vacuously | BL-0484 now names the three that can flake, the seven whose end states also hold when the clock loses the race (P, P2, R1, R1b, R1c, R2, the second ⌥R while the first mark runs: a lost check, not a flake), and the four not yet ranked (F, A4, A7, F2) |

Verifier's note, recorded: Q1's empty outcome is vacuous without its `held()).toBe(2)` count; mutant M2 (the re-read's predicate narrowed) is killed in Q1 only by that count, so the count stays.

## Retro
- S0278 (Light, test-only): build about 64 min (S0275's landing to the hand-off), fix 0 min (dispositions only, records), 1 verifier round, findings H0/M0/L2 (both on BL-0484's wording and ranking); the cheaper gate: the brief's sibling inventory could have replayed the same stall on the 14 siblings at once and ranked them, instead of listing them unranked. Checks: privacy 0 catch / 0 false positive, invariants 0/0, deferrals 0/0, push gate 0/0.
- For the owner's batch: BL-0483's flaky band test is fixed (the test now holds the reads instead of racing a 300 ms clock); three sibling tests in the Activity page suite are shown to flake the same way under load and are first in BL-0484 (open, Phase S).
