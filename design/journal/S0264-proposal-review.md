# S0264: `useProposal` and ProposalReview (S-U2 U2-8; BL-0469)

## Brief
Written at base 66a2601b (`lane/shared-fe` = `next`, S0263 landed) before any code, after reading PROCESS.md §3, the
vertical design (all of it, the Reviews included), shared-layer §2.4 and §6, A-transactions B.1.10, ADR-0038 (its
amendment of 2026-12-03), ADR-0067, ADR-0071, ADR-0072, ADR-0073, INV-12, INV-13, INV-22, INV-33, EP-17, the
capability rows CAP-TXN-SAVE and CAP-AI-PROPOSALS, S0263's journal, the frontend's `components/app/change/`,
`DialogShell`, `useToasts`, `app/queryClient.ts`, `api/client.ts`, `api/errors.ts`, and the backend's `changes.apply`
path (`app.workspaces.applies`, `app.platform.engine_jobs.scheduler`, `save.py`, the error registry's `data_safe`).

- **Goal:** the one window path for every write (`propose → decide(direct | review) → apply`), and the dialog that
  shows a save before it happens only when it needs a look.
  - **`decideSave(proposal, screen)`** (pure, `features/changes/decideSave.ts`; A-transactions B.1.10 fact 2, T8): a
    direct save only when the proposal breaks no reconciled balance, adds no new ledger error (`ack_required` false,
    `new_errors` empty) and every changed or removed entry is on screen: the caller's draft says whether a step reached
    beyond the loaded pages, and each changed or removed `key_digest` must be one the draft holds. A plan that does not
    list its entries (`entries: null`) cannot be checked, so it is reviewed. An added entry is always on screen.
  - **The outcome of an apply** (pure, `features/changes/applyOutcome.ts`): `applied` is Saved; `not_applied` is Not
    saved; `unknown`, `queued` and `pending` are Cannot tell (with the change's id). A refusal is Not saved only when
    its code is on an exact list of codes the server answers only when nothing was saved (the backend's own rule:
    `applies.settled_of`, the scheduler's ends), with `WRITES_PAUSED` only for `earlier_unfinished`; the stale codes
    (`PREVIEW_STALE`, `PLAN_EXPIRED`, `PLAN_UNKNOWN`, `LEDGER_EXTERNALLY_CHANGED`) are Not saved with "Preview again";
    every other code (`CHANGE_OUTCOME_UNKNOWN`, `INTERNAL`, `WRITES_PAUSED` of an unfinished save, every client code
    such as a lost connection, any code not listed) is Cannot tell. "Your ledger files are safe." only when the server
    says `data_safe`.
  - **The statechart** (pure, `features/changes/proposalMachine.ts`, EP-17): `idle → proposing → (applying |
    reviewing → applying) → idle (saved) | notSaved | stale | unknown`, stale and notSaved back to `proposing` by
    "Preview again"; each transition named with its effects (open, close, toast). See Decisions for its form.
  - **`useProposal(ws, source)`** (`features/changes/useProposal.ts`): runs the machine over `source.propose()` (the
    caller's propose operation, one plan) and `changes.apply {plan_id, preview_hash, acknowledged_error_keys}` (every
    new error's key when the user presses "Save with N warnings"; none on a direct save, which has none). Saved: the
    toast "Saved 3 transactions." (no Undo until U2-10). A propose that fails before any dialog goes to the app's
    error path (it saved nothing); a failed direct apply opens the dialog in its failed, stale or Cannot tell state.
  - **ProposalReview** (`features/changes/ProposalReview.vue`; Part A "ProposalReview", board 4): DialogShell over
    ChangeView, title "Review before saving", one line per reason it opened ("This save breaks a balance that matched
    your statement." / "This save adds a new ledger error." / "This save changes 412 transactions, and 400 of them are
    not on screen."); focus starts on the transaction table; ⌘S does nothing while it is open; ⌘↵ or the button saves;
    "Save ⌘↵" or "Save with N warnings ⌘↵" (N: the distinct keys of the new errors and broken balances; a broken
    balance is also a new error, so it is counted once); Cancel (Esc). Stale: "The ledger changed since this preview.
    Nothing was saved." with "Preview again" (primary). Saving…: the button disabled, Esc and Cancel do nothing.
    Failed: "Not saved." with the registry's reason and next step, "Your ledger files are safe." when `data_safe`; Save
    stays only for a retryable refusal, else it is disabled with the reason under the buttons (a blocking error,
    ADR-0067). Cannot tell: "Finzytrack cannot tell whether this change was saved." with "Open in Activity" (the
    change's page when its id is known, else the Activity list); Save is gone (a retry could save twice).
  - **ChangeView** gains the proposal's look (`outcome: 'proposed'`): "This save breaks a reconciled balance." over the
    facts, and "1 new ledger error. You can save anyway." with each error's text, account and date.
  - **The gallery's add form** (`/dev/gallery/proposal/w/<ws>/transactions`; B.5's "the gallery's add form"): a
    specimen page with Save (⌘S) and Review…, over an invented server whose `transactions.add` and `changes.apply`
    answers a test chooses (a broken balance, a new error, rows not on screen, each refusal, Cannot tell, stale), for
    the keyboard-only flows in Chromium and WebKit.
- **Vertical design:** `design/specs/verticals/S-U2-changes-activity.md` (picked 2026-12-06): B.7 row U2-8; Part A
  "ProposalReview" (D8; board 4), "Keyboard map" (the ProposalReview column), "Words used" (Status); B.2 item 5
  (`changes.apply` as built); B.3 row "Window apply through `useProposal` (U2-8)"; B.4 `features/changes/useProposal.ts`;
  B.5 row "`useProposal` and ProposalReview"; Reviews D8 and the overflow ("⌘S never confirms ProposalReview"). No new
  mock-up (ADR-0072 decision 4).
- **Implements:** ADR-0038 (amendment of 2026-12-03: direct save, two calls, no new server mode), ADR-0067 (accounting
  errors advise with one acknowledgement, integrity refusals block), ADR-0073 (one apply path; agents never see this
  dialog: Q4 (a)), ADR-0035 (DialogShell, toasts), ADR-0037 (writes as mutations; errors through the one path).
- **Capabilities:** CAP-TXN-SAVE (the shared half: the direct-save rule and the review; stays `planned`, its row's
  note says what exists, since ⌘S on the draft is lane A's), CAP-AI-PROPOSALS (the note: ProposalReview built; stays
  `partial` for Undo, U2-10).
- **Invariants touched:** INV-22 (Not saved only when the server proves it; every outcome not known is Cannot tell),
  INV-13 (one apply path naming the server's plan; no window path around it), INV-33 (the dialog's keys and focus),
  INV-12 (the rule, the outcome and the machine are pure modules; the component draws), INV-09 (ledger text drawn as
  text), INV-18 (axe in both themes).
- **Kind and weight:** product code (shipped). **Full: a new outcome text for a write** (B.3, T5; the review budget's
  first row): verifier + data-safety red team; mutants on every check that decides an outcome text (`applyOutcome`,
  `decideSave`, the machine's transitions). Risk class High / full lane.
- **The bytes it protects / the outcome it keeps truthful:** no bytes of its own (`changes.apply`'s write path is
  unchanged); it keeps true the outcome it tells: "Saved" only for `applied`, "Not saved" only for an answer that
  proves nothing was saved, "Cannot tell" for everything else, and no save without the user's press when the plan
  needs a look (a broken balance, a new error, rows not on screen).
- **The two mechanism questions (IMP-0065):** *Which real setup needs this, and can a policy forbid the rest?* Every
  window save (lane A's ⌘S, Register in Import, a dialog's Save) goes through it; nothing to forbid. The rare shapes
  (a repeat apply answering `queued`, a code the window does not know) are not guarded case by case: they fall to
  Cannot tell by one fail-closed default. *Has this mechanism or its family needed two or more fix rounds before?*
  New mechanism; its family (outcome texts of writes: the switch S0195, the mark S0257 with three fix rounds) has, so
  the outcome rule is one pure function over the codes with an exhaustive test, and the machine one table.
- **Acceptance tests (new; each must fail on 66a2601b):**
  - unit `tests/unit/features/changes/decideSave.test.ts` (must-not-pass: direct save with `ack_required`; with a
    broken balance; with a changed row not held; with a step beyond the loaded pages; with `entries: null`);
  - unit `tests/unit/features/changes/applyOutcome.test.ts` (every declared code of `changes.apply` and every client
    code, from the contract; must-not-pass: "Saved" for `unknown`, `queued` or `pending`; "Not saved" for
    `CHANGE_OUTCOME_UNKNOWN`, `INTERNAL`, `WRITES_PAUSED {unfinished_save}`, `CLIENT_NETWORK`, an unlisted code);
  - unit `tests/unit/features/changes/proposalMachine.test.ts` (the exhaustive state × event table; random walks over
    every answer: no apply without a press while reviewing, at most one apply in flight, Esc ignored while applying);
  - component `tests/unit/features/changes/proposalReview.test.ts` (each state and its words; focus on the table;
    ⌘S swallowed; ⌘↵ saves; Enter saves nothing; Esc while saving; the acknowledgement keys sent; a caller that leaves
    while saving still gets the outcome as a toast);
  - the proposal's look in ChangeView (its strip heading and facts, "1 new ledger error. You can save anyway.") is
    checked inside `proposalReview.test.ts` (no file of its own);
  - e2e `e2e/gallery/proposal.spec.ts`, Chromium and WebKit, keyboard only (INV-33): ⌘S saves at once with the toast;
    ⌘S on a save that breaks a balance opens the dialog with focus on the table, Enter and ⌘S save nothing, ⌘↵ saves
    and focus returns to the opener; Review… then Esc; stale then Preview again then ⌘↵; Cannot tell with "Open in
    Activity"; axe in both themes; 400 px with no sideways scroll.
- **Expected doc impact:** the vertical design's B.4 "As built (S0264)" note; `capabilities.toml` notes for
  CAP-TXN-SAVE and CAP-AI-PROPOSALS (regenerated `capabilities.md`); ARCHITECTURE §7 gains the window-save machine's row
  (with the EP-17 form below); backlog BL-0469 (this slice) and a row for the stated limits that are not policy;
  `frontend/CLAUDE.md` one line on `useProposal` as the one window write path; user docs at milestone end.
- **Neighbours (IMP-0100):**
  - *After an internal error:* the propose fails before any dialog → the app's error path (a toast or the error
    dialog; nothing saved, nothing claimed) (component test "a direct save's failed propose opens nothing");
    the apply answers a refusal → the dialog opens or stays, "Not saved." with the registry's reason
    (`applyOutcome` table, component test); the apply answers `INTERNAL`, `CHANGE_OUTCOME_UNKNOWN`, a lost connection
    or an answer that cannot be read → Cannot tell, never "Not saved" (table; e2e "Cannot tell"); Preview again fails
    → the dialog stays, Not saved with the reason, Preview again offered again (machine table, component test).
  - *Stale or racing:* ⌘S twice, or ⌘S while applying → one propose, one apply (machine walk, component test); ⌘S
    while the dialog is open → nothing (component test, e2e both browsers); Enter on the table → nothing (component,
    e2e); Esc or Cancel while saving → nothing, the save runs to its end (component test); `PREVIEW_STALE` or
    `PLAN_EXPIRED` → stale, Preview again proposes anew and the dialog redraws, Save only after a press (machine,
    e2e); a direct save whose apply turns stale → the dialog opens stale (machine, component test); the caller leaves
    (unmount, a route change) while saving → the outcome still told, as a toast (component test "a caller that
    leaves"); a workspace switch while saving: the switch waits for the save (ADR-0063), the toast tells its outcome
    (the same test); Cancel while Preview again runs → the late proposal is dropped (machine table). The plan expires
    while the dialog sits open → the apply answers `PLAN_EXPIRED`, stale (table). Shares: the toasts (a saved toast
    replaces nothing; the switch and others are unchanged), return focus (Reka's dialog gives focus back to the
    opener), the unsaved guard (the dialog is never `dirty`: the draft is the caller's), the engine's queue (one apply
    waits for its job; nothing here cancels a save).
  - *Keyboard only:* ways in ⌘S (the caller's key), Review…'s button (Enter or Space), a direct save that needs the
    dialog; in the dialog: Tab order strip links, the pills' button, the tabs, the table, Cancel, Save (and Preview
    again or Open in Activity in their states); ← → on the tabs; ⌘↵ saves (only while reviewing, or after a retryable
    refusal); Esc cancels and gives focus back to the opener; focus starts on the table's active row (on the selected
    tab when the plan lists no entries) (e2e both browsers). What stays silent: no save from Enter, ⌘S or a stray
    click outside; no "Not saved" for an outcome not known; no toast for a stale or failed apply while the dialog
    shows it; no Undo named (U2-10).
- **Dependencies added:** none (see Decisions: no XState).
- **Open questions:** none for the owner (rubric checked: no ledger format, no finance meaning, no scope cut of a
  capability; the deferrals below are stated limits with a backlog row).

## Decisions
- *(Withdrawn in fix round 1: the machine is XState v5; Verifier section.)* **The machine is a pure transition table, not XState** (agent; deviation from EP-17's frontend clause and
  ARCHITECTURE §7's "XState v5", recorded there): `proposalMachine.ts` is `transition(state, event) → {state,
  effects}` over a tagged union, with an exhaustive (state × event) test and random walks, which is EP-17's backend
  form and gives the same guarantee (no booleans that contradict, every pair decided and tested). XState is not a
  dependency of the frontend yet (pinned "when first used"); adding three packages (xstate, @xstate/vue,
  @xstate/graph) and their notices for one eight-state machine is cost without a guarantee the table lacks. The
  switch screens (S0195) and the boot (S0175) made the same call. Lane A's edit buffer may still choose XState.
- **"Not saved" is an allow-list, "Cannot tell" the default** (agent; INV-22, IMP-0078): the window cannot ask the
  server what happened after a refusal (the error names no change id), so it classifies by code. The list is built
  from the backend's own rule, not from the codes' words: `applies.settled_of` (every `NotDone` but
  `CHANGE_OUTCOME_UNKNOWN` and an unfinished `WRITES_PAUSED` is `not_applied`), the confirm's checks (before the queue:
  nothing saved), and the scheduler's ends for a job that never ran or wrote nothing (`JOB_CANCELLED` before the commit
  point, `ENGINE_STOPPED`, `ENGINE_UNAVAILABLE`, `WORKSPACE_NOT_OPEN` from a switch's quiesce). `INTERNAL` is Cannot
  tell (a job that raised after its pending record is `unknown` in the trail). A new code added to the operation
  later is Cannot tell until it is listed, which is true, never false.
- **The stale codes** (agent): `PREVIEW_STALE` and `PLAN_EXPIRED` as the design says, plus `LEDGER_EXTERNALLY_CHANGED`
  ("Your ledger changed after this preview") and `PLAN_UNKNOWN` (the plan was let go): each saved nothing and each is
  cured by a fresh preview. The cause line for the two plan codes is "This preview is no longer available." (the
  cause is best effort, IMP-0078); the stale state adds "Nothing was saved." to the design's sentence, so the outcome
  is said, not implied.
- **The proposal's strip has the facts, not the plain sentence** (agent; BL-0470): the plain words (D3) need each
  broken balance's `sense`, which `changes.get` answers (S0263) but the `Proposal` does not, and the record's words say
  "the ledger now …", which is false before the save. Adding `sense` to the `Proposal` is a backend change to an
  agent-visible answer; it is BL-0470, for the plain sentence in the future tense. The facts ("statement 4,210.00 (the
  ledger matched it); after this change 4,150.00, off by −60.00 EUR") and the why-line are shown.
- **Large-file warnings** (agent): a proposal's `warnings` (today only the large-file tip) are drawn in the dialog; a
  direct save does not show them (they never block and never open the review, ADR-0038 amendment's two conditions).
- **"Open in Activity"** (agent): the change's link lives with ChangeView (`components/app/change/changeLink.ts`, moved
  from `features/activity/changeRoute.ts`, which re-exports it), so `features/changes` links to a change without a
  cross-feature edge (U2-10's Undo on the Activity page will need `activity → changes`, which a `changes → activity`
  edge would make a cycle).
- **Refreshing screens after a save** stays with the version tracker and the caller (lane A's draft): `useProposal`
  invalidates nothing (`frontend/CLAUDE.md`: a page never invalidates ledger data itself).
- **Proposal entries' `old`** (agent): the `Proposal`'s `EntryOld` has no `changed` list and no tags or links (the
  record's has, S0256), so `reviewWords.shownOfProposal` takes a field it holds as changed. No propose answers `old`
  yet (`transactions.add` only adds; BL-0401 brings changed and removed entries).
- **Focus after an answer** (agent; INV-33): the button that had focus is disabled (Saving…) or gone, so focus moves to
  the state's next step: Preview again (stale, or a refusal that may not pass), Save (a refusal that may pass), Open
  in Activity (Cannot tell); back to the table after Preview again. Stated limit: the `?` list does not open while the
  dialog is open (the shell is silent in a dialog, S0203); the dialog's keys are on its buttons.
- **Base failure** (PROCESS.md §3 step 3): the four unit files failed on 66a2601b before any product code (the modules
  did not exist: "4 failed, no tests"); the e2e spec's route does not exist on the base.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
(The verifier reads only the Brief, so this section does not steer its attacks; it is the implementer's own record.)
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - `decideSave` (direct or review): `decideSave.test.ts` "must-not-pass: every cause below saves at once" (a broken
    balance; a new error; `ack_required` alone; a new error with `ack_required` false; a broken balance with no error
    listed; a changed or removed row not held; a step beyond the loaded pages; `entries: null`); end to end in
    `proposalReview.test.ts` "a broken balance: … ⌘S and Enter save nothing" and "a plan that lists no entries is saved
    only after a look".
  - `applyOutcome` (Saved / Not saved / stale / Cannot tell): `applyOutcome.test.ts`: every code `changes.apply`
    declares against the brief's table, read from `contracts/operations.json` (a new declared code fails the test
    until it is classified); every undeclared server code and every client code is Cannot tell; `unknown`, `queued`,
    `pending` never Saved; `WRITES_PAUSED` without `earlier_unfinished` never Not saved; end to end in
    `proposalReview.test.ts` "%s: Cannot tell, with Open in Activity and no Save" (five answers).
  - the machine's guards (no apply without a press, one apply at a time, Esc ignored while saving, a late answer or
    proposal dropped, retry only when the refusal may pass, no save from stale or Cannot tell): the exhaustive table
    and the random walks in `proposalMachine.test.ts`; "Saving…: … Esc does nothing" in `proposalReview.test.ts`.
  - the acknowledgement sent (none on a direct save, every new error's key on a press): `proposalMachine.test.ts` "a
    direct save acknowledges nothing; a press in the review acknowledges every warning" and the request bodies in
    `proposalReview.test.ts`.
  - ⌘S swallowed while open: `proposalReview.test.ts` "⌘S is swallowed: the browser’s own Save is stopped too" and
    e2e "a broken balance: … Enter and ⌘S save nothing" (Chromium, WebKit).
  - focus at open and after an answer: `proposalReview.test.ts` (on the table at open; Preview again after a stale
    answer; Save after a refusal that may pass; the table after Preview again); e2e both browsers.
- Self-mutation (`scripts/mutants.py`, plans in the session scratchpad, each run a fresh copy of the tree with
  `node_modules` linked in; command: vitest over `tests/unit/features/changes`): 31 tried in the hand-off plan, 29
  killed (Saved for an unknown or `not_applied` status; `INTERNAL`, `CHANGE_OUTCOME_UNKNOWN`, any `WRITES_PAUSED`, a
  non-AppError or an unlisted code told Not saved; each cause of the review dropped in turn; a removed row taken as on
  screen; a direct save acknowledging warnings; a review plan saved directly; Cancel ending a save; a late answer or
  proposal taken; any refusal retried; a save from Cannot tell or stale; the caller-gone toast dropped; a press sending
  no keys; ⌘S not stopped or saving; "Not saved" for Cannot tell; "Your ledger files are safe." always; Save on a final
  refusal). Two survived: `r3-focus-default` (removing DialogShell's `initialFocus`: a state watcher also moved focus
  at open, two mechanisms for one case) → the watcher now acts only while the dialog stays open, and the rerun killed
  it; `u2-direct-sends-keys` (a direct save sending the plan's error keys) is **equivalent**: the rule allows a direct
  save only when the plan has no new error (`d1`/`d2` killed), so the keys are `[]` either way; the empty list stays as
  a second guard (a wrong rule is refused `ACK_REQUIRED`, never saved unseen). A second plan on the changed lines (the
  focus watcher, `busy`): 4 tried, 3 killed after two tests were added (focus after an answer, Cancel disabled while
  saving), `u2` equivalent as above.
- Population: `applyOutcome` covers every code `changes.apply` declares, read from `contracts/operations.json` (26 in:
  18 Not saved, 4 stale, 4 Cannot tell), every other server code in `errors.gen.ts` (Cannot tell) and the 5 client
  codes (Cannot tell); built by behaviour from the backend's apply path (`applies.apply`, `settled_of`, the
  scheduler's `Failed` ends, the dispatcher's steps), not from the codes' names.

## Verifier
- Round 1, head e5c75754: verifier PASS WITH FINDINGS (no High); data-safety red team PASS WITH FINDINGS (no High).
  Evidence in the session scratchpad (`s0264-v1/`, `s0264-rt1/`).
- The owner decided two questions (2026-12-08, in session):
  - Asked: "Saving (S0264): if a save's answer is lost (network, crash), the dialog says 'Cannot tell whether it was
    saved' and hides Save. But Close, then Save again makes a NEW proposal and can add the same transaction twice.
    Checked in code: re-sending the SAME plan is safe, since the server answers what that plan already did and never
    writes twice. Which way?" Answered: "Check again, same plan (Cleanest, Recommended)", offered as: "After 'Cannot
    tell', the next Save first re-sends the held plan: you see 'Saved' or 'Not saved' truthfully, with no duplicate;
    only then can a new save start. If the server still can't tell (e.g. app restarted), the review opens with 'Check
    Activity before saving again'. Recommended: uses the server's built-in idempotent repeat, so it's exact with little
    code."
  - Asked: "Code rule (S0264): ADR-0050/EP-17 say frontend workflows use the XState library. Three slices (S0175,
    S0195, now S0264) built small exhaustive transition tables instead (no new packages, every state x event pair
    tested, random-walk tests). Amend the rule?" Answered: "Tables is fine, if we think this is largely the work that
    needed to be done. But if we need to keep building tables and eventually end up recreating xstate ourselves,
    that'll be bad. So let's select based on whether we are almost done or we'll be stuck developing and maintaining
    our own version of xstate". The question was wrong in one fact: S0175 and S0195 deferred their machines (no table
    was built), so S0264's is the first client workflow machine. The orchestrator's selection under the owner's rule:
    many more machines come (U2-10's Undo toast, lane A's import and reconcile flows, grid editing, Settings,
    Investments), so XState as ADR-0050 decision 13 and EP-17 already say; no ADR change. The journal's earlier
    decision ("a pure transition table, not XState") is withdrawn by fix round 1.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT-1 / V2 | Medium | a | Cannot tell, Close, then Save proposed anew and could add the same transaction twice. The owner's decision 1: the plan is held and the next Save re-sends it first (`checking`), its answer read by `outcomeOfRecheck`; tests "the hold" (component, eight), the machine's hold block and model coverage, e2e "the answer is lost after the save" and "still Cannot tell" (both browsers). |
| V3 | Medium | e | The machine was a hand-written table against ADR-0050 decision 13 / EP-17. Ported to XState v5 (`setup`, named effect actions, the pure `step` over xstate's `transition`), with `@xstate/graph` model coverage and the generated reference `design/generated/statecharts/window-save.md`; the ARCHITECTURE §7 deviation is gone. |
| RT-2 / V7 | Medium | a | The apply and the gone toast's link used the workspace of the moment, not the plan's. The workspace is read when the propose starts and travels with the plan (`Shown.ws`); tests "the apply goes to the workspace the plan was proposed in", "a caller that left during a switch". |
| RT-3 | Medium | a | A 200 that is not an `Applied`, or a thrown `screen()`, left the flow stuck in Saving… or proposing. `outcomeOfAnswer` validates the data (Saved only for `applied` with a change id), the apply's handlers fall to Cannot tell, and the rule runs inside the propose call (its throw is the propose's failure); tests "an answer that is not an Applied", "a 200 whose data is …", "a screen that throws". |
| V1 | Low | b | The why-lines, ChangeView and the button counted a broken balance and its `BalanceError` differently. One count, `warningsOf`; ChangeView lists the errors that are not a broken balance's own; tests "one count of warnings on the whole dialog", "one count on the dialog". |
| V4 | Low | c | A late `PROPOSE_FAILED` was untested (mutant M25). The verifier's sequence is in `proposalMachine.test.ts` "late answers"; the table also has `PROPOSE_FAILED_LATE`. |
| V5 | Low | c | ⌘S reaching a page listener that ignores `defaultPrevented` was untested (mutant M19). Test "⌘S never reaches a page listener while the dialog is open" (a mutant killer: it passes on e5c75754). |
| V6 | Low | e | After a refusal that may pass, focus landed on Save, so a plain Enter saved again. Save is never a next step; focus goes to the table; tests "a refusal the server says may pass…" (unit) and e2e "a refusal that may pass" (both browsers). |
| RT-4 | Low | e | A held ⌘↵ (key repeat) re-sent a refused save. `e.repeat` saves nothing; test "a held ⌘↵ (key repeat) does not save again". |
| RT-5 | Low | d | `PLAN_UNKNOWN`'s line said "Nothing was saved." though the registry says an earlier confirm may have saved. It says "This preview is no longer available." with the registry's next step; test "PLAN_UNKNOWN: …". The gone toast for a stale answer now says the line and the next step, not "Not saved.". |
| RT-6 | Low | d | The caller could not tell which plan an outcome was about. `settled(outcome, proposal)`, and `SaveSource` says the caller snapshots its draft at `propose()`; test "every outcome names the plan it is about". |
| V8 | Low | d | CAP-TXN-SAVE named no code, tests or backlog row; CAP-AI-PROPOSALS' tests missed the review's. Both rows filled. |
| V-words | Low | d | `breakRest`'s short line says "no longer matches the statement" before a save. Folded into BL-0470's words. |

- Fix round 1, decisions (agent):
  - **What a re-sent held plan proves** (INV-22): an `Applied` answer (the server's repeat of a claimed plan, or the
    plan applied once now), and `PREVIEW_STALE` / `PLAN_EXPIRED`, which the server answers only after it found the
    plan never claimed (`applies.apply` after `_repeat`, `writes.plan_gone`'s `gone`). Every other refusal may come
    before the server looks at the plan (the dispatcher, `ctx.read()`, a workspace not open, a full queue), and
    `PLAN_UNKNOWN` is a restart: Cannot tell, the plan stays held. Stated limit: a re-send racing the first request's
    own first steps on the server (before its claim) is answered by the server's claim rule, which writes once; the
    window then tells that answer.
  - **What clears the hold:** a proven outcome of the held plan; a press of Save in the review that said "Check
    Activity before saving again." (the person looked and chose; else every later save would warn again); the
    caller's `discard()`. The hold lives as long as the flow (the caller's scope): a caller that is left and opened
    again has none (stated limit; lane A's draft outlives a page and may hold its flow longer).
  - **Saved after a check** is told with "This was your last save. Save again for any newer edits.": the check saves
    nothing new, and a new save needs a further press (the owner's "only then can a new save start").
  - **XState without `@xstate/vue`** (deviation from EP-17's "via `useMachine`" and ADR-0053's stack list): its
    `useActorRef` starts the actor at mount and stops it at unmount (read in its 5.0.2 source), which would drop a
    save in flight and its toast. `useProposal` creates the actor with xstate's `createActor` and stops it once the
    caller has left and no call is in flight. Recorded in ARCHITECTURE §3 and §7, ENGINEERING EP-17 and §10's pins.
  - **Undefined pairs** stay ignored (XState's rule, and the intent: Save while saving, Esc while saving); §7's
    `IllegalTransition` is the backend tables' rule. The exhaustive state × event test asserts each ignored pair
    returns the same snapshot with no effect.
  - **The machine module imports only `xstate` and types** (INV-12): `AppError`'s `instanceof` moved to the composable
    (`PROPOSE_FAILED` carries `AppError | null`), so Node can load the module for the reference generator.
- Dependencies added (fix round 1): `xstate` 5.33.4 (runtime; MIT; published 2026-11-07, 31 days old) and
  `@xstate/graph` 3.0.4 (dev; MIT; published 2025-05-31), exact pins; `@xstate/vue` not added (above).
  THIRD_PARTY_NOTICES regenerated by `scripts/check_licences.py --write-notices`.
- Fix round 1, base failure: the four unit files against a copy of e5c75754 (with the new invented server, which is
  test support): the machine file fails to load (no `step`), and 32 of the new or changed tests fail; three pass on the
  base and are named so: "a 200 whose data is a status it does not know" (the base already defaulted to Cannot tell),
  "a propose answer the rule cannot read" (the client's decoder refuses it first), "⌘S never reaches a page listener"
  (a mutant killer). The e2e flows use the invented server's new answers and were not run on the base.
- Fix round 1, self-mutation on the changed checks (`scripts/mutants.py`, plans in the session scratchpad; vitest over
  `tests/unit/features/changes`): 28 tried, 25 killed, 3 survived. `f10` (the direct guard without `shown === null`)
  is **equivalent**: a `save` mode is set only with no dialog, so the mode check alone decides; the check stays as a
  second guard. `f21` (the actor stopped while a call is in flight after the caller left): test added "left while the
  plan was proposed: the direct save still runs and its outcome is told". `f24` (Save given the next-step id after a
  refusal that may pass): two mechanisms decided one case; the explicit table clause was removed, so the next-step id
  alone decides. A second plan on those lines: 4 tried, 4 killed.
