# G2's cross-cutting review: the broad review of 2026-12-18

The record of the first cross-cutting review since G1 (ADR-0044's G2 review; about 180 slices after G1's lens reviews, S0165). Five reviewers in parallel, each blind to the others: A engine, B backend, C frontend, D tests and tooling, E agreement (the code read against the ADRs and specs, `lane/import` and `lane/accounts` included). Reviewed commit 8676309d (`next`, S1014 landed). The orchestrator merged the five reports read-only and checked the cited ADRs, specs and rows at the same commit. The reports and the merge are in the owner's private archive (`review:broad-review-2026-12-18`, `merged.md`); this record keeps IDs, counts, themes, the plan and each finding's disposition. Recorded by S1017.

## Counts

| | High | Medium | Low | Total | (a) | (b) | (c) | (d) | (e) |
|---|---|---|---|---|---|---|---|---|---|
| A engine (15 ranked + 9 overflow) | 0 | 7 | 17 | 24 | 4 | 1 | 5 | 8 | 6 |
| B backend (13 + 9) | 0 | 6 | 16 | 22 | 1 | 0 | 3 | 15 | 3 |
| C frontend (14 + 8) | 1 | 8 | 13 | 22 | 1 | 0 | 2 | 16 | 3 |
| D tests and tooling (13 + 4) | 0 | 7 | 10 | 17 | 0 | 0 | 8 | 8 | 1 |
| E agreement (15 + 4) | 0 | 5 | 14 | 19 | 2 | 0 | 3 | 4 | 10 |
| Raw total | 1 | 33 | 70 | 104 | 8 | 1 | 21 | 51 | 23 |
| **After merging (R-1..R-80)** | **1** | **31** | **48** | **80** | **8** | **1** | **17** | **43** | **11** |

24 source findings were folded into others (18 merges). A merged finding takes its most severe source's class. The reports agree that the write contract, the operations kernel as the one way into the ledger, security, money arithmetic (no float, exact sums, no sign from an account's kind) and the ADR record are sound.

## Themes (the Medium class (d) findings and their kin)

| Theme | Fix slices (rows) | Size (agent days) | Lands before |
|---|---|---|---|
| Θ1 Engine kernel values and layering | K1 BL-1033, K2 BL-1034, K3 BL-1035, K4 inside BL-0493 | about 7 (6-9) | K1 before the next slice core and before the lanes merge; K2 before TS5; K3's golden test now |
| Θ2 Backend: one path in, one definition per concept | P1 BL-1036, P2 BL-1037, P3 BL-1038, P4 BL-1039, P5/P6 BL-1040 | about 6.5 (5.5-8) | P1 before lane/import's rules, Settings and dashboards; P2 before the next lane merge; P3 with lane/import's minor-unit check; P4 before Workspaces' create and copy |
| Θ3 The server decides, the window draws | W1 BL-1041, W2 BL-1042, W3 BL-1043, W4 BL-1044, W5 BL-1045 | about 5.5 (5-7) | W1 and W3 before TS18; W3 before TS19; W2 before TS34 and lane/accounts' reconcile UI |
| Θ4 Thin frontend views | F1 BL-1046, F2 BL-1047, F3 BL-1048 | about 4.5 (4-5.5) | F1 before TS15; F3 before TS11 |
| Θ5 Tests against the product | T1 BL-1049, T2 BL-1050 | about 5 (4-6) | T1 before TS7-TS10's backend tests; T2 before TS19 |

Totals of the triage: slices at once about 5.5 agent days (about 1.25 inside S1013); themes about 28.5 (24-34); the docs and records batch about 6.5 (5-8); process and tooling about 10 (8-12); about 50 (42-61) in all. Lows that are backlog only are not counted.

## The plan (the owner's pause option B)

Owner, 2026-12-18, in session, "Yes to all", answering "Do you pick A for TS6, B for the pause, and my recommendation on each of OQ-1 to OQ-6?". Option B: **each theme lands before the first slice that builds on it.**
1. **Now:** the slices at once (R-1 S1015, R-2 S2003, R-3/R-36/R-37 S1016, R-33/R-34 S1503; R-38 in the next backend slice, BL-1051; R-39 with Θ3, BL-1052), the docs and records batch (this slice, then BL-1055 and the process rewrite's P2-P9, BL-1022 to BL-1027), and the root-cause fixes: the Hypothesis patch (BL-1028) and T2 through Phase S's close (`PhaseS-exit.md`).
2. **On `next` after TS6 (S1013, landed):** Θ1 and Θ5 first (about 12 agent days); then the TS slices resume with Θ3 and Θ4 slotted before their dependants (the "Lands before" column).
3. **The lanes merge `next` once Θ1 lands.**
4. **Θ2 before Settings** (P1 earlier, before lane/import's rules).
5. Design work continues meanwhile; Lows go to the backlog.

## The owner's answers (2026-12-18, "Yes to all")

- **OQ-1 B:** every durable action is a registry operation, marked window-only or AI-allowed; AI-allowed ones propose and apply with their trail entry and Undo (BL-1036).
- **OQ-2 B:** setting damaged trail records aside is window-only (BL-1059).
- **OQ-3 A:** close Phase S now, with the full manual CI run, the deep write-path tiers included (`PhaseS-exit.md`; S1017).
- **OQ-4 B:** a retro-tally script; a reflection at each weekly lane merge and each milestone exit (BL-1025; ADR-0044 amended).
- **OQ-5 C:** a nightly mutation run on the engine's write path and the backend's finance domain now; Stryker and the floor with the release hardening (BL-1024; IMP-0137).
- **OQ-6 B:** all three privacy-gate loosenings (BL-1023).
- And, earlier the same day: "We should have these kind of reviews regularly in our process." (IMP-0136: at every fourth weekly lane merge and each milestone exit). These process changes are the owner's own exception to ADR-0072 decision 5's freeze, which the owner then ended (ADR-0072 amendment of 2026-12-18; IMP-0134).
- Settled without a question (merged.md §4, checked against the ADRs): amount colours (conventions §2, R2-D42; TS12), where "undo this and every later change" lives (a server read, R-66), two transaction builders (an adapter, R-19), decimals in the mirror's JSON (then found to touch INV-21's goldens, so asked after all: R-35), a refusal's write outcome (the backend, R-16), T2's deep profiles (a tightening, R-11).

## Every finding's disposition

| ID | Severity | Class | Finding | Disposition |
|---|---|---|---|---|
| R-1 | High | a | The band and the bell hide agent changes the server still flags | Fixed: S1015 (with C-15, C-16) |
| R-2 | Medium | a | An AI app can write a failing balance check (`lane/accounts`) | In flight: S2003 on `lane/accounts`, before it merges |
| R-3 | Medium | a | The documented way to sum amounts is float | Fixed: S1016 (A-7); the docs repo's pages BL-1019 |
| R-4 | Medium | c | A draft step's filters hand-copied; a missing field silently dropped | Window half fixed in S1015 (C-5); backend half BL-1054 |
| R-5 | Medium | c | INV-15 checked per operation, not by the write kernel | Shared step built in S1013 (E-1); the rest BL-1053 |
| R-6 | Medium | c | No import-layer contracts in the engine; backend `*.core` contracts deferred | BL-1033 (Θ1 K1) |
| R-7 | Medium | c | The window's write flows proven only against invented servers | BL-1050 (Θ5 T2) |
| R-8 | Medium | c | The model's Keep promises durability the code skips on an unreachable drive | BL-1031 |
| R-9 | Medium | c | Only the root file's backup is checked by the model and the replay | BL-1031 |
| R-10 | Medium | c | Derandomized Hypothesis runs change with the imported modules | BL-1028 |
| R-11 | Medium | c | The deep write-path profiles and T2 have not run since 2026-11-28 | BL-1024 (nightly), and the full manual run at Phase S's exit (`PhaseS-exit.md`) |
| R-12 | Medium | c | Weekly mutation testing and the release floor have no tool and no row | BL-1024 (OQ-5 C) |
| R-13 | Medium | c | "Fails on the base" by hand, with an import trap | BL-1029 |
| R-14 | Medium | d | Config and app-level durable actions have no kernel path | BL-1036 (Θ2 P1, OQ-1 B) |
| R-15 | Medium | d | Caller identity defined twice, its kind seven times | BL-1037 (Θ2 P2) |
| R-16 | Medium | d | The save-outcome classification lives only in the window | BL-1041 (Θ3 W1) |
| R-17 | Medium | d | The reconciled gap's sign and the check's day computed in the window | BL-1042 (Θ3 W2) |
| R-18 | Medium | d | Five ways to refresh after a write; `x-ft-writes` unused | BL-1043 (Θ3 W3) |
| R-19 | Medium | d | Two transaction builders with two request vocabularies | BL-0493 (Θ1 K4, inside its Full slice) |
| R-20 | Medium | d | Two decoders of the mirror's `postings` rows | BL-1034 (Θ1 K2) |
| R-21 | Medium | d | `key_digest` hashes a `repr` and is persisted | BL-1035 (Θ1 K3) |
| R-22 | Medium | d | Two ISO 4217 lists disagree; BL-0560's premise stale | BL-1038 (Θ2 P3) |
| R-23 | Medium | d | A second save path with no trail record still exported | BL-1039 (Θ2 P4) |
| R-24 | Medium | d | Thick views and duplicated page logic | BL-1046, BL-1047 (Θ4 F1, F2) |
| R-25 | Medium | d | Backend test worlds built about 30 ways | BL-1049 (Θ5 T1) |
| R-26 | Medium | d | The lanes about 50 commits apart from `next` each way | IMP-0135 (weekly lane merge, P2 BL-1022); the warning BL-1030 |
| R-27 | Medium | d | Roadmap §1 stale; Phase S has no exit | Fixed here (S1017): §1 rewritten, Phase S closed (OQ-3 A) |
| R-28 | Medium | d | The periodic reflection stopped after 2026-12-02 | BL-1025 (OQ-4 B) |
| R-29 | Medium | d | Agent-facing documents carry history and outgrew a context | BL-1026 (docs diet), BL-1027 (size guard); IMP-0138 |
| R-30 | Medium | e | ARCHITECTURE and kernel docstrings describe gone write routes | BL-1055 (with BL-1026's P7) |
| R-31 | Medium | e | "Agent" wording in the UI; one sentence now false | BL-1006, widened |
| R-32 | Medium | e | Amounts drawn green and red by sign; the docs disagree | The code in TS12 (A-transactions, R2-D42); the doc lines BL-1055 |
| R-33 | Low | a | OFX negation and sums round at 28 digits | In flight: S1503 on `lane/import` |
| R-34 | Low | a | CSV and spreadsheet amounts skip the minor-unit check | In flight: S1503 on `lane/import` |
| R-35 | Low | a | The mirror's JSON columns write Decimals in exponent form | Owner: "Option 2" (2026-12-19; `design/inbox/answered/20261218-mirror-json-decimal-spelling.md`), built in S1024 (INV-21's goldens) |
| R-36 | Low | a | `rows.EXACT` traps `Inexact` but not `Rounded` | Fixed: S1016 (A-9) |
| R-37 | Low | a | A file outside the generation counted as the plan's | Fixed: S1016 (A-20, confirmed there) |
| R-38 | Low | b | The product's command line never asserted free of `--test-ops` | BL-1051 (L-A: the next backend slice on `next`) |
| R-39 | Low | c | Two deciders of "undone" | BL-1052 (L-A, with Θ3) |
| R-40 | Low | c | `transactions.totals` carries no display precision | BL-1062 (lands with TS33) |
| R-41 | Low | c | The model's save gate refuses on journals the code ignores | BL-1031 |
| R-42 | Low | c | `RecoveryWritesOnlyRecordedPaths` narrower than INV-32 | BL-1031 |
| R-43 | Low | c | The gate code is not linted or type-checked | BL-1032 |
| R-44 | Low | c | GitHub run ids read as account numbers | BL-1023 (OQ-6 B) |
| R-45 | Low | c | `_uses_the_fake` decides by the test file's text | BL-1056 |
| R-46 | Low | d | Five exact decimal contexts | BL-1034 (Θ1 K2) |
| R-47 | Low | d | An entry's place read five ways | BL-1034 (Θ1 K2) |
| R-48 | Low | d | `.gpg`/`.asc` defined three times | BL-1034 (Θ1 K2) |
| R-49 | Low | d | An error serialized three ways | BL-1040 (Θ2 P5) |
| R-50 | Low | d | The UUID pattern copied five times; digit caps disagree | BL-1040 (Θ2 P6) |
| R-51 | Low | d | The protocol decoder is hand-written | BL-1057 |
| R-52 | Low | d | The session store swallows write failures | BL-1058 |
| R-53 | Low | d | `MAX_MARKS`/`MAX_KEYS` repeat the trail policy | BL-1058 |
| R-54 | Low | d | `_allowed` answers a hard-coded `may` | BL-1058 |
| R-55 | Low | d | `guide.get` declared in the edge package | BL-1058 |
| R-56 | Low | d | Test flags accepted by the production entry point | BL-1058 |
| R-57 | Low | d | Errors placed by code in a component | BL-1045 (Θ3 W5) |
| R-58 | Low | d | A third way to bind page keys | BL-1048 (Θ4 F3) |
| R-59 | Low | d | Roving focus written three times | BL-1048 |
| R-60 | Low | d | Body input limits hand-copied | BL-1040 (Θ2 P6) |
| R-61 | Low | d | Two ways to show a time | BL-1048 |
| R-62 | Low | d | `systemTimeZone()` read directly | BL-1048 |
| R-63 | Low | d | Settings in `app/settings/`, not `features/settings/` | BL-1048 (with S-K's Settings UI) |
| R-64 | Low | d | Two clipboard routes | BL-1048 |
| R-65 | Low | d | The change record's shape hand-written | BL-1048 |
| R-66 | Low | d | The undo chain's rule only in the window | BL-1044 (Θ3 W4) |
| R-67 | Low | d | AI apps may set damaged records aside | BL-1059 (OQ-2 B: window-only) |
| R-68 | Low | d | Exact balance figures in slice packages | BL-0638 (noted) |
| R-69 | Low | d | Every push re-scans the whole tree | BL-1023 (OQ-6 B) |
| R-70 | Low | d | Byte-for-byte hook pins | BL-1023 (OQ-6 B) |
| R-71 | Low | d | The Stop hook's meta-tests outside the heavy gate | BL-1060 |
| R-72 | Low | d | CI red often, from harness and portability problems | No row: ADR-0060's accepted cost; BL-1028 removes one class and the nightly (BL-1024) moves the cost off each landing |
| R-73 | Low | e | Capability rows understate what is built | BL-1055 |
| R-74 | Low | e | Backlog records contradict or freeze | BL-1055 |
| R-75 | Low | e | `MAPPING.md` omits newer write-path behaviour | BL-1055 |
| R-76 | Low | e | `test_tla_mapping.py` maps `CR_Register` to a row that no longer holds it | BL-1055 |
| R-77 | Low | e | Three balance figures, none mapped to its screen | BL-1055 |
| R-78 | Low | e | `mcp/jobs.py`'s name collides | BL-1055 |
| R-79 | Low | e | `domain/accounts.py`'s docstring | BL-1055 |
| R-80 | Low | e | The 7-day quarantine limit is unenforced | No row: nothing is quarantined on `next`; the orchestrator checks quarantines at each lane landing (IMP-0123's stated limit); BL-0521's date is checked by its lane |
