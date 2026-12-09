# S0280: Undo in the window (S-U2 U2-10)

## Brief
Written at base e6911783 (`next` = `origin/next`, clean) before any code, after reading PROCESS.md §3, the vertical
design (Part A "Undo", "Keyboard map", "Words used", the Activity page and the detail page; B.2 item 7 with the "As
built" notes of S0261, S0267 and S0276; B.3 to B.5; Reviews and the owner's scope of 2026-12-07), the approved mock-up
(boards 1, 5, 6; board 5's "Undo all three" and Redo are dropped by the scope), the journals S0264 (all five rounds),
S0267 and S0276, INV-13, INV-16, INV-22, INV-33, the registry texts of `changes.propose_undo`'s refusals, and the
frontend's `features/changes/`, `features/activity/`, `useToasts`, `useConfirm`, `RowMenu`, the gallery harness and
`app/shell/AppShell.vue`.

- **Goal:** the person undoes a change Finzytrack saved, from the window, one change at a time (owner's scope,
  2026-12-07: "Undo once, no redo"). Example: Claude Desktop added three card purchases; the person opens Activity,
  focuses that row and presses ⌥Z; nothing touched those transactions since and the undo adds no warning, so it acts at
  once: the toast says "Undone. 3 transactions removed."; the row then reads "Undone" and its Undo is disabled with
  "Already undone.". Had the undo broken a balance that matched a statement, the Undo preview would open first, with
  "Undo with 1 warning ⌘↵".
  - **Ways in** (Part A "Undo"): the toast after a window save ("Saved 3 transactions." with Undo); ⌥Z and the ⋯ menu's
    Undo on the Activity list (focus in the table only, T8); Undo (⌥Z) in a change's page header; "Undo this and every
    later change by <agent>…" in the ⋯ menu of a row an agent made (D8): one by one, newest first, each its own undo,
    stopping at the first that needs a look or is refused.
  - **The rule for acting at once** (D5, Q2 (a)): the same everywhere. (a) "nothing touched those transactions since"
    is the server's: `changes.propose_undo` refuses `CHANGE_TOUCHED_LATER` otherwise; (b) "the undo adds no warning":
    `decideUndo(plan)` (pure, beside `decideSave`): at once only when the plan breaks no reconciled balance and adds no
    new ledger error (`warningsOf` is zero); else the Undo preview. Rows on screen do not matter to an undo (the person
    picked the change), and a plan that lists no transactions (`entries: null`) still acts at once (the rule has only
    (a) and (b); its toast says "Undone." with the change's own summary, S0276 policy 4).
  - **The Undo preview** (board 5 without "Undo all three"): ProposalReview in its undo words: title "Undo preview", the
    line "Undo “<summary>” (<who>, <when>)" from the plan's `undoing`, ChangeView of the undo's plan (Removed / Added),
    focus on the table, Cancel (Esc), "Undo ⌘↵" or "Undo with N warnings ⌘↵"; ⌘S does nothing; stale, saving
    ("Undoing…"), failed and Cannot tell as ProposalReview.
  - **Outcomes, said as they are** (S0276's table, B.2 item 7): `applied` → "Undone." with the plan's counts ("3
    transactions removed.", "1 transaction put back.", both for an edit; `entries: null` → the undone change's
    summary); a refusal `applyOutcome` classes Not saved → "Not undone." with the registry's reason (and "Your ledger
    files are safe." when `data_safe`); its stale class → "The ledger changed since this preview. Nothing was undone."
    with Preview again; Cannot tell → "Finzytrack cannot tell whether this change was undone." with Open in Activity.
    A refusal of the propose (nothing is written by a propose, so every one is "Not undone"): a toast "Not undone." with
    the registry's reason and next step; `CHANGE_TOUCHED_LATER {later}` names each later change newest first ("Undo it
    first: “Add 1 transaction …” (Claude Desktop, 2026-12-02 14:40).", at most three named, "and N more"), with "Open
    the later change" (the newest); `CHANGE_TOUCHED_LATER_UNDONE` says the registry's "Undo this change by hand.", never
    "Undo it first".
  - **When Undo is not offered** (shown disabled with the reason, never hidden): from the server's `undo_refused`:
    `not_applied` "Nothing to undo: this change was not saved."; `not_settled` "Undo is not available: Finzytrack cannot
    tell whether this change was saved."; `undone` "Already undone." (with a link to the undo on the detail page);
    `an_undo` "An undo cannot be undone. To get the change back, apply it again."; `newer` "Open it in the newer
    Finzytrack to undo it."; `cannot_tell` "Undo is not available: Finzytrack cannot tell whether this change was
    already undone." (one text true for both of its causes, a cut-off undo and a later record by a newer Finzytrack,
    until BL-0465 splits them; S0261's note: never the cut-off text for the second); while any undo runs in this window
    "Undo is running."; while the list is stale "Try again first: the list may be out of date.".
  - **Status words**: the list's Status column gains "Undone" and "Cannot tell whether undone"; the detail page's
    Status says "Undone" with "Open the undo" (`undone_by`), or "Cannot tell whether undone".
  - **In flight and the switch** (T9; S0276 Q1, "the window hides or disables Undo for C while any undo of C is in
    flight"): one undo at a time in the window (one flow in the shell's UndoHost); while it runs every Undo is disabled
    ("Undo is running.") and ⌥Z says so, so a second press never proposes a second undo. An agent's undo in flight is
    learnt only from the server (`CHANGE_NOT_SETTLED`, "Try again in a moment"; agents cannot apply until U2-11). Each
    request names the workspace it was made in; the host (one per open workspace, keyed by it) refuses another's ("This
    change is in another workspace."); a switch closes every toast (S0198), so a toast's Undo never outlives its
    workspace, and an undo in flight at a switch is told as a toast (useProposal's caller-gone path; the switch waits
    for the save, ADR-0063).
- **Vertical design:** `design/specs/verticals/S-U2-changes-activity.md`: B.7 row U2-10; Part A "Undo" (ways in, keys,
  the rule, the preview, while an undo runs, outcomes, when Undo is not offered), "Keyboard map" (⌥Z, the preview's
  column), "Words used" (Status); B.2 item 7 (S0261, S0267, S0276 as built); B.3 row "Undo in the window (U2-10)"; B.4
  `features/changes/useUndo.ts`; B.5 row "Undo". Mock-up boards 1, 5, 6 (owner, 2026-12-06: "Approve (Recommended)");
  no new mock-up (ADR-0072 decision 4).
- **Implements:** ADR-0073 (undo is a proposal through the one apply path; amendment of 2026-12-07: once, no redo),
  ADR-0038 amendment (direct save, two calls), ADR-0067 (accounting errors advise: one acknowledgement), ADR-0035
  (DialogShell, ConfirmDialog, toasts), IMP-0078 (the outcome exact, its cause the registry's words).
- **Capabilities:** CAP-DATA-UNDO (the UI half; stays `planned` until W2e promotes `data.undo`, BL-0454; note
  updated), CAP-AI-PROPOSALS (`partial` → note: Undo built), CAP-TXN-OPLOG unchanged (the draft's per-step undo is lane
  A's).
- **Invariants touched:** INV-13 (an undo is applied only by `changes.apply` naming the undo's plan; an undo is never
  offered for an undo), INV-22 ("Undone" only for `applied`; "Not undone" only when proven; Cannot tell otherwise),
  INV-16 (the D8 chain asks first, focus on Cancel; the preview for an undo with warnings), INV-33 (keys and focus
  return below), INV-12 (rules and words pure; components draw), INV-09 (summaries and names drawn as text).
- **Kind and weight:** product code (shipped). **Full: a new outcome text for a write** (B.3, T5): verifier +
  data-safety red team; mutants on every check that decides an outcome text or whether an undo is sent (`decideUndo`,
  the undo words' outcome mapping, the chain's stop rule, the refusal-to-reason map, the in-flight guard).
  Risk class High / full lane.
- **The bytes it protects / the outcome it keeps truthful:** no bytes of its own (`changes.propose_undo` and
  `changes.apply` are unchanged); it keeps true "Undone" (only an `applied` answer), "Not undone" (only a refusal that
  proves nothing was saved, or a refusal of the propose, which writes nothing), "Cannot tell" (everything else), and
  that nothing is undone without a press when the undo adds a warning, and that no undo is proposed for a change whose
  `undo_refused` says it cannot be undone or while another undo of this window runs.
- **The two mechanism questions (IMP-0065):** *Which real setup needs this, and can a policy forbid the rest?* Every
  user undoing an agent's or their own change (the safety net of INV-13); nothing to forbid. The rare shapes (an
  agent's undo in flight, a change trimmed meanwhile, two windows) are the server's refusals, told by their registry
  words. *Has this mechanism or its family needed two or more fix rounds before?* Yes: `useProposal`'s machine (S0264:
  five rounds), the undone rule (S0261: 2), the propose (S0267: 2). So **the machine (`proposalMachine.ts`) is not
  changed at all**; `useProposal` gains only an undo kind (its words, `decideUndo` in place of `decideSave`, and no
  hold after Cannot tell, see Decisions), and every server rule is used as it is (the window adds no rule of its own on
  what may be undone: it shows `undo_refused` and the propose's refusals).
- **What is built** (frontend only; no contract change):
  1. `features/changes/decideSave.ts`: `decideUndo(plan)`.
  2. `features/changes/reviewWords.ts`: the flow's words by kind (`flowWords('save' | 'undo')`; the save words
     unchanged), the undone toast, the propose's refusal toast (with the later changes named), the reasons Undo is not
     offered (`undoReason(undo_refused)`), the chain's words.
  3. `features/changes/useProposal.ts`: `SaveSource.kind: 'undo'` (with `decide` in place of `screen`), the saved
     toast's Undo for a window save (`requestUndo`), the undo's toasts, no hold for an undo; ProposalReview draws the
     kind's words and the undo's line.
  4. `features/changes/useUndo.ts` + `UndoHost.vue` + `undoRequests.ts`: the one undo flow per open workspace (the
     shell mounts the host, keyed by the workspace), its propose (`changes.propose_undo`), the in-flight guard, the D8
     chain (one `changes.list` read by that agent's name, `kind: agent`, every page to the picked change; skip what has
     nothing to undo: `undone`, `an_undo`, `not_applied`; confirm first; one by one, newest first; stop at the first
     that opens the preview, is refused or ends other than Undone; one summary toast).
  5. `features/activity/`: ⌥Z (a table key: focus in the table only), the ⋯ menu's Undo and "Undo this and every later
     change by <name>…", the Status column's Undone and Cannot tell whether undone (`rows.ts`), the detail page's Undo
     button (⌥Z), its reason line, and its Status words; the feature edge `activity → changes` (eslint.boundaries.js,
     a reviewed edge, planned in S0264's Decisions).
  6. `components/app/table/RowMenu.vue`: an optional `note` under an item (a disabled Undo's reason is seen, not only
     heard).
  7. The gallery: the Activity server answers `changes.propose_undo` and `changes.apply` of an undo (invented plans;
     the row then reads undone), and its rows carry `undone`, `undone_by`, `undo_refused`; the gallery shells mount the
     UndoHost, so the proposal page's saved toast has a working Undo.
- **Acceptance tests (new; each must fail on e6911783):**
  - unit `tests/unit/features/changes/undo.test.ts`: `decideUndo` (must-not-pass: a broken balance, a new error, or
    `ack_required` alone acting at once); `undoneToast` (counts by `change`; `entries: null` → the summary;
    must-not-pass "Undone" words for anything but a saved outcome); `undoReason` over every `Refused` value (the
    contract's enum read, so a new value fails); the refusal toast (TOUCHED_LATER names newest first, at most three,
    "and N more"; TOUCHED_LATER_UNDONE never says "Undo it first"); the chain's plan (`chainOf`: newest first, from the
    picked change up, only that agent's changes as proposer, skipping `undone`/`an_undo`/`not_applied`;
    must-not-pass: an older change, another agent's, a window change "saved by" the agent).
  - component `tests/unit/features/changes/undoHost.test.ts` over the gallery's servers: a direct undo (one propose,
    one apply naming the plan, no acknowledgement; "Undone. 3 transactions removed."); a plan with a warning opens the
    preview (focus on the table; Enter and ⌘S undo nothing; ⌘↵ undoes with the keys); a stale apply → "Nothing was
    undone." with Preview again; Cannot tell → its words and Open in Activity, and the next undo proposes anew (no
    hold, no re-send); a propose refusal → "Not undone." toast, no apply; a second request while one runs sends
    nothing ("Undo is running."); another workspace's request sends nothing; the chain: confirm (Cancel focused; Cancel
    sends nothing), then each undone newest first, stopped at a refusal with one summary toast.
  - component `tests/unit/features/changes/proposalReview.test.ts` (existing): unchanged save words still pass; the
    saved toast now offers Undo.
  - component tests in `tests/unit/features/activity/` (existing files extended): Status markers; ⌥Z on a refused row
    sends nothing and says its reason; ⌥Z in the filter field does nothing (T8); the menu's disabled Undo shows its
    note; the detail page's Undo button, its reason and Status words.
  - e2e `e2e/gallery/undo.spec.ts`, Chromium and WebKit, keyboard only (INV-33): Activity ⌥Z on a row → the toast,
    focus stays on the row, the row then reads Undone; ⌥Z on a change whose undo warns → the preview, focus on the
    table, ⌘↵, focus back on the row; the ⋯ menu's chain item → confirm (Cancel focused) → Tab, Enter → summary toast;
    the detail page's Undo (⌥Z); the proposal page's saved toast: ⌥T, Tab to Undo, Enter → Undone toast; axe in both
    themes.
- **Focus after each action (INV-33):** a direct undo from the list: focus stays on the row (the toast is announced);
  from the detail page: on the Undo button, which is then disabled with "Already undone." once the page reads again
  (aria-disabled, so focus is kept); from the toast: focus goes back where it was before ⌥T (the toast host's rule).
  The preview: opens on its table; Cancel, Esc or an undo gives focus back to the opener (Reka's dialog); after an
  answer that keeps it open, to the next step (as ProposalReview). The chain's confirm: opens on Cancel, gives focus
  back to the row.
- **Neighbours (IMP-0100):**
  - *After an internal error:* the propose fails (any code, a lost connection) → "Not undone." toast, nothing applied
    (undoHost test); the apply answers a refusal → the dialog's Not undone (`applyOutcome` table, test); `INTERNAL`,
    `CHANGE_OUTCOME_UNKNOWN`, a lost connection → Cannot tell, never "Not undone" (test); a chain's list read fails →
    "Not undone." with the read's reason, nothing proposed (test); a `changes.get` for a later change's name fails → it
    is named "a later change" (test).
  - *Stale or racing:* ⌥Z twice, or ⌥Z on another row while an undo runs → one propose (test); the list stale → Undo
    refused with "Try again first" (test); the row's `undo_refused` out of date (the undo landed, the list not read
    again yet) → the server refuses `CHANGE_ALREADY_UNDONE`, told "Not undone. Already undone." (test); an agent's undo
    in flight → `CHANGE_NOT_SETTLED`'s words (test); the plan goes stale in the preview → Preview again (test); a
    switch while an undo runs → the host leaves, the outcome is a toast (useProposal's path, existing test, plus one
    for the undo kind); a toast's Undo after a switch → refused, "This change is in another workspace." (test); the
    chain while the host leaves → it stops after the step in flight (test).
  - *Shares:* `useProposal` and ProposalReview (the save path's words, decision and hold unchanged: the existing
    S0264 tests run unchanged), the toasts (the saved toast gains an action, which makes it stay until dismissed: the
    toasts' rule, Q2 below), `useConfirm` (one question app-wide), the Activity page's keys and menu (⌥R, ⌥N
    unchanged), RowMenu (lane A's menus: the note is optional), the version tracker (the list reads again after the
    undo's new ledger version; the window invalidates nothing itself).
  - *Keyboard only:* ⌥Z on the list (table focus only), in the detail page (page focus, not in a field), the ⋯ menu
    (`.`, Shift+F10) and its items, the toast's Undo (⌥T, Tab), the preview's ⌘↵ / Esc, the confirm's Tab / Enter;
    ⌘Z does nothing on Activity (unchanged). e2e both browsers.
  - *What stays silent:* no undo proposed for a refused row, an outside row, a newer record, or while one runs; no
    "Undone" for anything but `applied`; no Redo anywhere; no toast per step inside the chain (one summary); no Undo on
    the Undone toast.
- **Expected doc impact:** S-U2 B.4 "As built (S0280)"; `capabilities.toml` notes of CAP-DATA-UNDO and CAP-AI-PROPOSALS
  (regenerated `capabilities.md`); ARCHITECTURE §7's window-save row (the undo kind); `frontend/CLAUDE.md` one line
  (Undo through `requestUndo`, the shell's UndoHost); the backlog row for this slice (BL-0488) and any stated limit;
  user docs at milestone end.
- **Dependencies added:** none.
- **Policy questions for the orchestrator (to relay; I proceed on the recommended option and adapt in a fix round if
  the owner picks otherwise):**
  - **Q1. Confirm before "Undo this and every later change by <agent>".** It may undo many changes in a row, and an
    undo cannot be undone. (a) No question: it starts at once (the design's text says nothing). **Cheapest.** (b) Ask
    first with the count: "Undo 4 changes by Claude Desktop?" "Finzytrack undoes them one at a time, newest first, and
    stops at the first one that needs a look or cannot be undone. An undo cannot be undone." Cancel focused, "Undo 4
    changes". **Cleanest, Recommended**: INV-16 (a destructive action has a preview or a confirm, safe focus), and
    board 6 already draws the item with "…"; one ConfirmDialog, no new mechanism.
  - **Q2. The saved toast with Undo stays until dismissed.** The toasts' rule (S0198, the owner's pick D4b: "toasts with
    an action stay") makes "Saved 3 transactions. Undo" sticky, so frequent saves keep up to five toasts on screen.
    (a) Keep the rule: it stays (oldest closes at five). **Cheapest, Recommended**: the owner's own toast rule, no
    change to the toast store; the Undo stays reachable by ⌥T. (b) This toast closes after the usual 5 s like other
    success toasts (paused while pointer or focus is on it); Undo stays on Activity. **Cleanest** for frequent saving,
    but it changes D4b for one toast.
- **Open questions:** none for the inbox (rubric checked: no ledger format, no finance meaning, no scope change; Q1-Q2
  are UI detail inside the approved design, relayed for the owner's taste).

## Decisions
- **The machine is not touched** (agent; S0264's five rounds): the undo kind changes only what `useProposal` gives
  the machine (the decision, the words) and one step after a closed Cannot tell (below).
- **No hold for an undo** (agent): after a save's Cannot tell, S0264 holds the plan and re-sends it before the next
  save, because the draft still holds the same edits and a fresh plan could save them twice. An undo has no draft: the
  next press is usually of another change, and a second undo of the same change is refused by the server's undone rule
  (`CHANGE_NOT_SETTLED` while its undo is pending or unknown, T9 while it is queued, `CHANGE_ALREADY_UNDONE` once
  applied). Re-sending the old plan on the next press would tell C's outcome when D was asked. So an undo flow lets
  the plan go when its Cannot tell is closed (`DISCARD`, the machine's own event).
- **The first propose is the undo flow's own call** (agent): `useUndo` calls `changes.propose_undo` itself and hands
  the plan to the flow (`source.propose()` answers it once, then proposes anew for Preview again), so a refusal before
  any dialog is told in the undo's words ("Not undone.", the later changes named), not as the app's generic error
  toast. A propose writes nothing, so every refusal there is "Not undone" truthfully.
- **One undo at a time in the window** (agent; T9): the host's one flow; while it runs every Undo is disabled with
  "Undo is running." (simpler than per change, and true: an undo is running).
- **The screens after a write ask the version** (agent; found by a failing test): an apply answers the version its run
  pinned at its start (`changes/operations.py`: `ctx.read()` before the save), so the version tracker learns nothing
  from it, and the Activity list kept showing a change undoable after its undo. `useProposal` now asks
  `workspace.version` (the focus check's own read) after an outcome that may have written (Saved, Cannot tell); the API
  layer hands its answer to the tracker, which reads the screens again by its rules. This also serves lane A's saves.
  Nothing is invalidated by hand (frontend/CLAUDE.md's rule kept).
- **ProposalReview listens for keys only while open** (agent; the shell's one-listener test, L8-29): the shell now mounts
  the Undo preview for good, so its capturing ⌘S/⌘↵ listener is added on open and removed on close.
- **The party words moved** to `components/app/party.ts` (agent): the preview's line names who made the change it
  undoes, and `features/changes` may not reach `features/activity`; `rows.ts` re-exports them unchanged.
- **The band leaves on undo** (agent; Part A "the band and the bell": "the band leaves when the change is marked
  reviewed or undone"): `flaggedAgentChanges` skips `undone: true`; a change whose undo cannot be told stays told.
- **"Not undone." as a title** (agent): the design writes "Not undone: <reason>"; the reason is the registry's sentence
  ("This file was changed outside Finzytrack since."), so it is drawn as the title "Not undone." and the reason under
  it, as "Not saved." is today; no registry sentence is re-cased.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
(The verifier reads only the Brief, so this section does not steer its attacks; it is the implementer's own record.)
- Base failure (PROCESS.md §3 step 3): the new and changed unit tests run over a copy of e6911783's `frontend/` (the new
  test files copied in): `undo.test.ts` fails to load (no `undoChain`), every test of `undoHost.test.ts` but the one
  that only checks a refusal fails (no propose, no `proposeUndo`), and the S0280 tests in `rows.test.ts` and
  `alerts.test.ts` fail ("Breaks balance" for an undone change; the undone change still told). The e2e spec's routes and
  servers have no undo on the base.
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - `decideUndo` (at once or the preview): `undo.test.ts` "a broken reconciled balance opens the preview", "a new ledger
    error … `ack_required` alone"; end to end `undoHost.test.ts` "opens with its line … Enter and ⌘S undo nothing".
  - the outcome words (Undone only for `applied`; Not undone only when proven; Cannot tell): `undoHost.test.ts` "must
    not pass: "Not undone" for an outcome not known", "an apply refused before its save", "a stale plan"; the counts in
    `undo.test.ts` "the words after an undo".
  - no hold for an undo: `undoHost.test.ts` "… then the next undo proposes anew (no hold)".
  - the disabled Undo (`undo_refused`, an outside row, a stale list, one undo at a time, another workspace):
    `undoHost.test.ts` "when Undo is not offered" (five refusals, outside row, stale, second ⌥Z, filter field, another
    workspace); `undo.test.ts` reads the contract's `Refused` enum.
  - the chain (`chainOf`, the question, the stop): `undo.test.ts` "the chain …"; `undoHost.test.ts` "asks first …
    Cancel undoes nothing", "must not pass: going on past a refusal", "stops at the first that needs a look".
  - the refusal toast (later changes newest first; `_UNDONE` never "Undo it first"): `undo.test.ts`, `undoHost.test.ts`
    "CHANGE_TOUCHED_LATER names the later changes newest first".
  - Status words and the band: `rows.test.ts` and `alerts.test.ts` S0280 cases.
- Self-mutation (`scripts/mutants.py`, plan `s0280-mutants.toml` in the session scratchpad; vitest over `undo.test.ts`,
  `undoHost.test.ts`, `rows.test.ts`): 20 tried, 18 killed, 2 survived: `m3` (a step counted undone for any outcome) → test "must not pass: going on past an undo that was not undone"; `m5` (the host's running guard off; the page's own guard hid it) → test "must not pass: a second request from a toast while an undo runs". Rerun of the two: both killed.
- Population: `undoReason` covers every value of the contract's `Refused` (6, read from `contracts/openapi.json`); the
  propose's refusals are told by their registry words, whatever the code (no list to keep).
- Not tested (stated): a chain cut by a workspace switch mid-way (the host's scope is disposed; the loop checks it after
  each step, by reading, not by a test); a switch while an undo's apply runs (useProposal's caller-gone path, tested for
  the save kind in S0264, not again for the undo kind).

## Verifier
- Round 1, head 7cb7a29d: PASS WITH FINDINGS (2 Medium, 4 Low, no High). Fix round 1 below.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | a | A workspace closed mid-chain left the undone steps untold (`quiet`, and `if (gone()) return` before the summary). Fixed: the chain counts the step in flight once it settles, then always tells its summary ("… Stopped: the workspace was closed."); `undoHost.test.ts` "F1: …" (two cases, the verifier's V-A among them). |
| F2 | Medium | c | Promised tests missing. Added in `undoHost.test.ts`: a close while an undo's apply runs, the chain while the host leaves (F1's two), the chain's list read failing, a later change's record unreadable, INTERNAL and a lost connection on the apply (Cannot tell), a stale row (`CHANGE_ALREADY_UNDONE`), a lost propose; `proposalReview.test.ts` "S0280: the saved toast offers Undo …". |
| F3 | Low | c | Mutants on the chain's looked-and-undone step survived. Tests added: "F3/F4: a step undone after a look …" and "F3: the last step undone after a look: the chain is whole". |
| F4 | Low | d | The summary read as if a step undone in the preview was not. Fixed: "Undid “S” after a look, then stopped." or "Stopped at “S”: it needed a look, and it was not undone." (`undo.test.ts`). |
| F5 | Low | d | The question counted changes the chain knew it could not undo. Fixed: `chainOf` ends the list before the first change that cannot be undone now (`blocked`), the question counts only the rest and names it ("It stops before “S”: <reason>"), the summary says "Stopped before …"; `undo.test.ts` "F5", `undoHost.test.ts` "F5". |
| F6 | Low | d | The change page's ⌥Z acted anywhere outside a field; the spec said the table or the header's buttons. The spec is amended for the change page: its three keys (⌥R, ⌥N, ⌥Z) act anywhere on the page but in a field, since that page has no filter field and a single rule is easier to learn; Activity keeps ⌥Z a table key (T8). |

- Round 2, head 1b1101f6: PASS WITH FINDINGS (1 Medium, 2 Low, 1 doc Low, 1 question). Fix round 2 below; EP-30 first: the
  second miss in the chain's close handling came from a second definition of "a call is running", so that definition
  is removed, not given another case.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Medium | a | A close while a chain step's Preview again proposed hung the chain (no summary): `useUndo` judged "in flight" itself, unlike `useProposal`. Fixed by one definition: `useProposal` exposes `calling` (its own `inFlight`) and `ended()` reads it; test "V1 (fix round 2) …". |
| V2 | Low | d | A chain blocked at its first change said an info "Not undone." naming a change the person did not pick, and "…”: Undo is not available: …" doubled the colon. Fixed: an error toast that says the chain stops before that later change (or "This change cannot be undone now." when it is the picked one), and ". " before the reason in the question and the summary; test "V2 (fix round 2) …". |
| V3 | Low | d | Two saves with the same words merged into "×2", whose Undo undid only the second. Fixed by the simpler rule: a toast with an action never repeats another (each gets a key of its own), since two actions cannot be told equal; putting a target in the key would need every caller to name one. Must-not-pass in `toasts.test.ts` "S0280 fix round 2 (V3) …". |
| D1 | Low | d | `visual-language.md` and CAP-NOTIFY-TOASTS still stated D4b with no exception. Both now cite the ADR-0035 amendment of 2026-12-09 (capabilities.md has no notes, so it is unchanged). |
| Q | — | e | A close while the chain reads its list still asked its question. Fixed (cheap): the chain returns before the question when the workspace was closed; test "fix round 2: the workspace closed while the chain reads its list …". |

Fix round 2's mutants (plan `s0280-fr2-mutants.toml`, on the changed lines: `ended()`'s condition, `calling`, the blocked toast's tone, the toast key of an action, the close check before the question): 5 tried, 5 killed.

**The owner's answers to the policy questions** (2026-12-09, in session, through the orchestrator), verbatim:
- Q1, asked: "Undo (S0280) Q1: "Undo this and every later change by <agent>" can undo many changes at once, and an undo cannot itself be undone. Ask first?" Options: "Confirm first (Recommended)" / "Start at once". Owner: "Confirm first (Recommended)". Already built.
- Q2, asked: "Undo (S0280) Q2: the 'Saved' toast now carries an Undo button. Your toast rule (D4b, S0198) keeps any toast with an action on screen until dismissed, so frequent saves can stack up to 5 toasts. Keep that?" Options: "Keep the rule (Recommended)" / "Close after 5 s" (this one toast closes like a plain success toast; Undo stays on Activity and ⌥Z; an exception to D4b). Owner: "Close after 5 s". Built in fix round 1: `showToast`'s `timed` (an info or success toast with an action that still closes after `TOAST_DURATION_MS`, paused by pointer, focus and a dialog like any timed toast); recorded in ADR-0035's amendment of 2026-12-09, `useToasts.ts`'s header and `frontend/CLAUDE.md`; `toasts.test.ts` "S0280: …" on fake timers, with its must-not-pass for an error or a warning.

Fix round 1's mutants (`scripts/mutants.py`, plan `s0280-fr1-mutants.toml` in the session scratchpad, on the lines the fix changed: the chain's close, count and stop, `chainOf`'s `blocked`, the question's count, the looked words, `timed` in the store and the saved toast): 9 tried, 9 killed. `useToasts`' first form (`timed` only for info or success) had a term no case could reach, since an error or a warning stays by its own term: it was dropped, not tested (an equivalent mutant).

- Data-safety red team, head 20b9bf4e: one High (a chain step that needed a look and then ended Cannot tell was summed
  up as "not undone"), with F2 and F3 below. Verifier round 3, head 20b9bf4e: PASS WITH FINDINGS (1 Medium, 2 Low).
  This is the third round on the chain mechanism, so it went to the owner through an options note (PROCESS.md §5;
  EP-30).

**The owner's decision** (2026-12-09, in session, through the orchestrator), verbatim. Asked: "S0280 bulk undo ('Undo
this and every later change by <agent>'): third fix round on the chain. Red team High: after a step that needed a look
ends 'Cannot tell', the summary falsely says 'not undone'. Which way?" Options offered: "B: Simplify chain (Recommended):
the chain undoes only changes needing no look and stops before the first that would add a warning (naming it; you undo
it yourself with its preview). Removes the path every chain bug came from; plus an app-wide in-flight guard." / "A:
Patch the words" / "C: Drop bulk undo". Owner: "B: Simplify chain (Recommended)".

**Fix round 3 (B; EP-30: remove, don't patch).** The chain no longer uses the flow or the preview dialog at all: for
each change it proposes the undo; if `decideUndo` says it needs a look it sends nothing for it and stops before it
(the summary names it, "Undo it on its own, with its preview.", with "Open it" to that change's page); otherwise it
applies the plan itself (`changes.apply`, no warning accepted) and reads the answer by `applyOutcome`. Deleted:
`StepEnd`'s looked/undone-after-a-look, the chain's `quiet`, `heard` and its watch on `reviewing`, and `chainToast`'s
looked and "stopped" words. Every summary word is now true by construction: a change is counted only for a saved undo;
"not undone" only for a refusal that proves it (the propose's, or an apply's `not-saved` or stale); an apply whose
outcome is not known stops the chain with "Cannot tell whether “X” was undone. Open Activity to check it." The step in
flight's own outcome is told before "the workspace was closed" (a Cannot tell is never hidden behind a close). After
the chain the window asks `workspace.version` once when an apply may have written, as `useProposal` does.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT High (F1) | High | a | Fixed by B: a step that needs a look is never applied or previewed by the chain, so "after a look" no longer exists. Must-not-pass: `undoHost.test.ts` "RT1 (fix round 3, B) …" (stopped before, the warning plan never applied, nothing said "not undone") and "RT1b …" (a lost connection queued for that step is never reached). |
| RT F2 | — | a | A direct step whose apply ended Cannot tell: fixed; the chain stops, says "Cannot tell whether …", and its title counts only proven undos. Tests "RT2 (fix round 3, red team F2) …" (the server undid two, the title says 1), "… an apply answered `unknown` …" (its link the undo's page), and "… the workspace closed while a step's apply runs and it ends Cannot tell …". |
| RT F3 | — | a | A workspace closed and opened again while an undo's apply ran gave a new host with `running=false`, so a second propose of the same change went out. Fixed: "an undo is running" moved out of the host to `undoRequests.ts`, per workspace (`raiseUndoRunning(ws)`), raised in `undo()`/`chain()`, lowered only when the flow is idle and no call is in flight (`ended()`, reading `useProposal.calling`), never at host dispose; `hostFor` and `undoRunning` read it. Test "RT3 (fix round 3, red team F3) …". |
| RT Lows | Low | — | Passed on at round 4; recorded as stated limits below (Round 4, RT-L1 and RT-L2). |
| X1 | Medium | e | Round 2's V3 (every toast with an action unmergeable) switched off D7a's ×N for every retryable error (Try again). Reverted to the narrow rule: `keyOf` is again tone, title, body and key, and only the saved toast's key names its change (`undo:<change id>`, `useProposal`). Tests: the verifier's repro in `errorToasts.test.ts` "S0280 fix round 3 (X1 …)" (three CLIENT_NETWORK with Try again: one toast ×3); V3's must-not-pass kept in `toasts.test.ts` (with the key, as the saved toast gives it) and added end to end in `proposalReview.test.ts` "… two saves with the same words merge …". |
| X2 | Low | c | The picked-change branch of the blocked toast survives B; the verifier's test added as "X2 (fix round 3) …". |
| X3 | Low | d | CAP-NOTIFY-TOASTS and `visual-language.md` now state the narrow rule (the saved toast is keyed by its change; every other repeat counts); `frontend/CLAUDE.md` says how a toast whose action is about one thing names it in `key`. ADR-0035 D7a ("a repeat while shown … ×N", same tone, title, body and key) and `present.ts`'s header ("the same code again is the same toast, counted") already agree: no change. |

Docs: S-U2 Part A "Undo" way in 4 (D8 as B) and B.4 "As built" (the chain, the guard, the saved toast's key);
CAP-DATA-UNDO's note; BL-0488's row; `frontend/CLAUDE.md`.

Fix round 3's mutants (plan `s0280-fr3-mutants.toml` in the session scratchpad, on the changed lines: the chain's
look check, each outcome's mapping (unknown, not-saved, stale), the close check after a step, the acknowledged keys,
`ended()`'s lowering, the guard in `hostFor`, the guard's count, the saved toast's key, the version ask): 12 tried, 10
killed, 2 survived. `b-acks-sent` (the chain sends the plan's error keys) is equivalent: the chain applies only a plan
`decideUndo` calls direct, which has no new error (`warningsOf` zero means `new_errors` is empty), so the list sent is
empty either way. `b-version-not-asked` → test added to "then undoes each, newest first …" (a `workspace.version` read
after the last apply); rerun (`s0280-fr3-mutants-rerun.toml`): killed.

Base failure (PROCESS.md §3 step 3): the new tests run over 20b9bf4e's `frontend/` (the changed test files copied in):
`undo.test.ts` "the question and the summary", `errorToasts.test.ts` X1, and in `undoHost.test.ts` RT3, RT1, RT1b,
RT2, "Open it", the `unknown` link, the close during a Cannot tell apply, the stale step, the first change needing a
look and the not-undone step fail (V2, F1 and X2 also failed there, but pass alone on the base: state left by the
failing tests). `proposalReview.test.ts`'s two-saves test passes on the base, whose broad V3 rule kept two saves apart;
it guards the narrow rule (mutant `x1-saved-key-dropped`: killed).

- Round 4 (fresh verifier), head b36c7801: PASS WITH FINDINGS (4 Low, no High or Medium). Under the review budget
  this round changes tests and docs only; no product code changed (`useUndo.ts` gains a comment).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V4-01 | Low | c | The guard's per-workspace scope was untested (mutants M1, `isRunning` ignoring the workspace, and M4, `undoRunning` true for any workspace, survived). The verifier's V4-A added to `undoHost.test.ts` as "V4-01 (verifier round 4): must not pass: an undo running in one workspace blocks Undo in another …". |
| V4-03 | Low | c | M8 (the chain checks only `breaks_reconciled`, not `decideUndo`) survived: the sidecar's `warn` plan breaks a balance and adds an error at once. Test "V4-03 (verifier round 4, M8): …" edits the second plan in the test (`planEdits`, in the test file; the gallery server is unchanged) to warn by a new error alone, then by `ack_required` alone; the chain applies only the first plan and stops before the second. M2 (no version asked after an unknown step) survived: the verifier's V4-F added as an assertion to "fix round 3, red team F2: an apply answered `unknown` …". |
| V4-04 | Low | d | `frontend/CLAUDE.md` said `changes.apply` is called only through `useProposal`, while the chain applies itself. It now states the one exception: the chain's own direct apply (`useUndo`'s `chainStep`), only for a plan `decideUndo` calls direct, never with acknowledgements, its answer read by `applyOutcome`; ARCHITECTURE §7's window-save row says the same. |
| V4-02 | Low | d | The chain's stale stop tells `PLAN_UNKNOWN` and `PLAN_EXPIRED` as "the ledger changed meanwhile". The outcome (not undone) is true; the cause is `PREVIEW_STALE`'s only. The fix is a product text change, outside this round: **BL-0489** (WS-UI, tagged S-U2 U2-11), to reuse ProposalReview's per-code words (`staleLine`, S0264 RT-5). |
| RT-L1 | Low | stated limit | A click on the saved toast's Undo during its leave animation does nothing and says nothing. Safe: no undo is sent; hover and focus pause the toast's timer. Stated in `useUndo.ts`'s header ("Stated limits"). |
| RT-L2 | Low | stated limit | After an undo, the Activity row and the change's page may still offer Undo until their next read. A press then is refused by the server, told "Not undone. Already undone." (true), and nothing is written (tested: "F2: a stale row …"). Stated in `useUndo.ts`'s header. |

Round 4's mutants (the verifier's runner, `mut.py` in the session scratchpad, pointed at `undoHost.test.ts`): M1, M2, M4
and M8 all killed. Base failure: V4-01 and V4-03 pass on b36c7801 by design (they guard code that is already right);
each is shown to bite by its mutant instead.

## Retro
- Build about 50 min by the commits (base 18:06, hand-off 18:52), fix about 3.5 h over three fix rounds plus a
  test-and-docs round, 4 verifier rounds plus a data-safety red team, findings 1H/4M/15L (round 1 2M/4L, round 2 1M/3L
  and a question, red team 1H/2L and two unsized, round 3 1M/2L, round 4 4L). Cheaper gate: removing the path (EP-30)
  at a third round settled it; the data-safety red team should have run in round 1, an orchestrator slip. Process
  checks: base-failure check 1 catch (the version ask after a write, found by a failing test); hand-off self-mutation
  2 catch (m3, m5); fix-round mutants 1 catch (b-version-not-asked); EP-30 / PROCESS.md §5 options note 1 catch (the
  chain simplified, the owner's "B"); check_retired_terms 2 catch / 0 false positive; check_invariants 1 catch
  (BL-0488's milestone `M2`, not Phase S's `S`) / 1 false positive (a variable named `todo` read as a switched-off
  test); IMP-0065 at the brief 1 catch (the machine left untouched; no finding against it).
- For the owner: Undo works from the window: the toast, ⌥Z on Activity and on a change's page, and "undo this and every
  later change by an agent", which stops before any undo that would add a warning.
