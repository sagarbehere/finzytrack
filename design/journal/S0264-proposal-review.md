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

- Round 2, head d6f47d70: verifier PASS WITH FINDINGS (no High). Evidence in the session scratchpad (`s0264-v2/`: the
  attack tests A to G, the mutants N8, N15, N21).
- The owner decided three questions (2026-12-08, in session; the second fix round on this mechanism, decided by the
  owner per PROCESS.md §3's Full row):
  1. Asked: "Saving, 'check again' (S0264): after 'Cannot tell', the next Save re-sends the same plan. If the server
     answers 'still saving' (the first save is still running), the window today treats that as 'cannot tell' and lets a
     new save start, which could write the transaction twice. Which way?" Answered: "Wait and check again (Cleanest,
     Recommended)", offered as: "While the server says 'still saving', keep showing 'Checking the last save…' and
     re-send the same plan every second (safe: it never writes twice) until it says Saved or Not saved; Close keeps the
     hold. Recommended: it is what your 'truthfully, no duplicate' means; small change on the same mechanism."
  2. Asked: "Saving, 'check again' (S0264): with a held plan, pressing 'Review…' (not Save) also re-sends it, so a plan
     that never reached the server gets saved by a Review press. That plan is the one you already pressed Save on, but
     you asked to look this time. Which way?" Answered: "Review… disabled while held (Cheapest, Cleanest)", offered as:
     "While a save's outcome is unknown, only Save is offered (it checks again); Review… waits until the outcome is
     known. Simplest rule; one fewer path."
  3. Asked: "XState wiring (S0264): ADR-0053's stack and EP-17 name '@xstate/vue'. Its published source stops a machine
     when the screen closes, which would lose a save in flight and its 'Saved' message (verified). The slice uses
     XState's core 'createActor' instead. Amend ADR-0053/EP-17 to say so?" Answered: "Amend to core createActor
     (Cheapest, Cleanest, Recommended)", offered as: "ADR-0053's stack line and EP-17 say: machines run on xstate's
     createActor, owned by a composable, outliving the screen when a write is in flight; @xstate/vue is not used.
     Recommended: verified necessary, one fewer package."

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | a | A check answered `queued` or `pending` was Cannot tell, so a press could save the same draft beside the running save (two writes; attack B, C). Decision 1: `recheckOfAnswer` reads them as "still running"; the machine's `STILL_SAVING` goes to `stillSaving` ("Checking the last save…" with "Your last save is still running."), the effect `wait` sends `WAITED` after `RECHECK_EVERY_MS` (1 s) and the same plan is re-sent, until Saved, Not saved, stale or a true Cannot tell. Close keeps the hold. Tests: `applyOutcome.test.ts` "a held plan re-sent, answered while its first save still runs"; the machine's table rows and "still saving: the check waits…"; component "the check is answered %s" (pending, queued), "…proven not saved", "…the server cannot tell", "Close while it still runs keeps the hold"; e2e "fix round 2: the first save still runs" (both browsers). |
| F2 | Medium | a | Review… with a held plan re-sent (so saved) it (attack E). Decision 2: `REVIEW` is guarded `not(held)`; the flow says `held`, and the gallery disables Review…. The model-based edge invariant now reads: an apply only after `CONFIRM`, a direct `PROPOSED`, `SAVE` with a hold, or `WAITED` (the same held plan re-sent while it still runs). Tests: the machine's "Review… does nothing while a plan is held", the graph rule "Review… never sends while a plan is held"; component "Review… does nothing while a plan is held"; e2e (Review… disabled, both browsers). |
| F3 | Medium | e | A caller that left during a check that still could not tell was asked to propose, and no outcome was told (attack A). `LEFT` (sent on scope dispose) marks the machine; a check in flight is told as a toast (Saved, Not saved, stale, or Cannot tell), and still Cannot tell or still running ends in Cannot tell, never a propose; a check waiting to re-send ends at once. Tests: the machine's "a caller that left…", the graph and walk rule "a caller that left is never asked to propose by an answer"; component "left during the check, which still cannot tell", "left while the first save still runs". |
| F4 | Low | c | The check not counted in flight (mutant N8) was untested. Test G brought in: "left during the check, which proves Saved" (a mutant killer: it passes on d6f47d70). |
| F5 | Low | c | The workspace read when the plan arrives (mutant N15) was untested. Test F brought in: "the workspace moves while the propose runs" (a mutant killer: it passes on d6f47d70). |
| F6 | Low | d | EP-17 and ADR-0053 named `@xstate/vue`. Decision 3: ADR-0053's stack line and its amendment of 2026-12-08, EP-17's frontend clause (the owner's words), IMP-0115; ARCHITECTURE §3, §7 and §10 follow. |
| F7 | Low | d | The vertical design's "As built (S0264)" said both "a pure table, not XState" and "an XState v5 machine". It says XState v5 once; Part A records the texts after Cannot tell; "Finzytrack cannot tell whether your last save was saved." is "Finzytrack cannot tell whether your last save went through.". |
| F8 | Low | b | Mutant N21 (an apply handler's throw told Not saved) is equivalent: `outcomeOfAnswer`, `outcomeOfError` and `outcomeOfRecheck` are total over `unknown` (each starts with a type test and never throws), so the `catch` in `answered` is never reached; it stays as a second guard. |
| V-axe | Low | c | axe on "Checking the last save…" and on the review that warns: e2e "axe, light/dark: 'Checking the last save…' while it runs, then the review that warns" (both browsers). |

- Fix round 2, decisions (agent):
  - **Two states, one view.** `checking` (a re-send in flight) and `stillSaving` (waiting to re-send) are two machine
    states, so a late `WAITED` and a `LEFT` mean one thing each; the dialog draws both as `checking` with `running`, so
    its focus does not jump each second.
  - **The wait is an effect, not an XState delayed transition** (`after`): the machine stays a pure function of its
    events (`step` over xstate's `transition`), its tests need no clock, and the timer lives with the composable's other
    effects; `WAITED` carries the attempt, so a wait of an earlier check is dropped.
  - **Close is enabled throughout the check** (the owner's "Close keeps the hold"): a re-send's answer dropped by Close
    loses nothing, since the hold stays and the next Save asks the server again. "Saving…" keeps Esc and Cancel off.
  - **No time limit** (no fixed time budgets): the person can Close, and a caller that leaves stops the re-sending.
    Stated limit: the backend's documented bug path with no known trigger (a job that fails after its work started but
    before it took its plan stays `queued` for the session; `applies.py` "Stated limits") would keep the check running
    until Close, and the hold until `discard()` or a restart. Not a backlog row: no known path, and the person can
    always Close.
  - **A first apply answered `queued` or `pending` stays Cannot tell**: the window's own apply waits for its job, so
    such an answer is not this save still running; only a re-sent held plan waits.
- Fix round 2, base failure: on d6f47d70 the machine file fails to load (the new state), and 11 new or changed tests
  fail in the other three files (`recheckOfAnswer` missing, `held` missing, the still-running and left flows, Close
  during the check); tests F and G pass on the base and are named mutant killers. The new e2e flows look for texts and
  a disabled Review… that do not exist on d6f47d70 ("Your last save is still running."); they were not run on the base.
- Fix round 2, self-mutation on the changed checks (`scripts/mutants.py`, plan `s0264-fr2-mutants.toml` in the session
  scratchpad; vitest over `tests/unit/features/changes`): 18 tried, 17 killed (still running read as Cannot tell, or
  only `pending`; a re-send's answer read as a first answer; Review… re-sending a held plan; a departed caller asked to
  propose, or kept waiting, or its `LEFT` never sent or ignored while waiting; Close while waiting dropping the hold; a
  wait of another attempt taken; a wait that never ends; `held` never said; the check busy (Close off); the change id
  dropped; a re-send without the acknowledgement; the running line dropped; Cancel ignored in the check). One survived,
  `r17-stop-keeps-timer` (stopping the actor without clearing the wait), **equivalent**: a stopped actor drops the late
  `WAITED` (`send` checks the actor is active); the clear stays as hygiene. The gallery's disabled Review… is held by
  the e2e flow (both browsers).

- Round 3, head 196bd9c7: verifier PASS WITH FINDINGS (no High). Evidence in the session scratchpad (`s0264-v3/`: the
  attack tests V3-A to V3-F and F1, the mutants M1 to M21).
- The owner decided one question (2026-12-08, in session). Asked: "Saving, 'wait and check again' (S0264): while the
  window re-sends the held plan every second because the server said 'still saving', a single lost answer (a network
  blip) currently ends the wait as 'cannot tell' and opens the warning review, where a press could save a second copy.
  Which way?" Answered: "Keep waiting (Cheapest, Cleanest, Recommended)", offered as: "Only a real server answer ends
  the wait: a lost or refused poll just tries again next second. If the server truly can't tell (e.g. restarted: it
  answers 'plan unknown'), the warning review opens as you decided. Close still keeps the hold. Recommended: matches
  your 'until Saved or Not saved', a few lines." (The other option was the policy "No save after 'cannot tell'".)
- The orchestrator's answer to the verifier's question: Close during `checking` (a re-send in flight), not only during
  the wait, keeps the hold; the next Save tells the outcome. (As built since fix round 2; the machine's table rows
  `checking × CANCEL` and the graph rule "Close during a check keeps the hold".)

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | a | One lost answer during the wait ended it as Cannot tell, and the review that warns could save a second copy. The owner's "Keep waiting": a re-send whose answer says nothing about the plan (`recheckOfError`, `recheckOfAnswer` → `lost`; the composable sends `CHECK_LOST`) waits and asks again once the server has said the first save still runs (`Held.running`); only Saved, Not saved, stale or the server's own Cannot tell ends the wait. Tests: `applyOutcome.test.ts` (every declared code, client codes, unreadable 200s); the machine's rows `checkingRunning`, `checkingRunningLeft`, and five tests in "the hold"; component "a lost poll mid-wait…" (the verifier's F1, brought in), "%s mid-wait: the wait goes on" (four), "%s mid-wait (the server cannot tell)" (three), "Close during the wait, then Save…", "left during the wait while a re-send is lost"; e2e "fix round 3: only the server's answer ends the wait" (both browsers). |
| F2 | Low | c | The re-send rate was untested (mutant M7, no wait). Test "the same plan is re-sent at most about once a second" (none within 600 ms of "still running", one to three in 2.5 s; a mutant killer, it passes on 196bd9c7). |
| F3 | Low | d | `SaveSource`'s comment said "the next save() or review() re-sends that plan", and Part A said Review… opens "at any time". Both say Review… is disabled while a plan is held (owner's "Review… disabled while held"). |
| V-walk | Low | c | The random walk's "at most one call in flight" reset its counter when a Close left a busy state, so it checked "one awaited call", not "one in flight". Retitled truthfully ("one awaited call at a time", the graph rule too), with the comment: Close during a check leaves that re-send running unattended (its answer dropped by its attempt), so a Save after it may put a second re-send of the same plan in flight; harmless, since the server answers a repeat of a claimed plan from its claim (`applies._repeat`) and never saves twice. |
| M8 | Low | b | No `clearTimeout` in `stop` (the verifier's M8) is the round-2 `r17` equivalent: a stopped actor drops the late `WAITED` (`send` checks the actor is active). |

- Fix round 3, decisions (agent):
  - **Which server refusals are "the server truly can't tell"** (evidence: backend `app.platform.errors.registry` and
    `app.workspaces.applies.apply`): during the wait the plan is claimed, so a re-send that reaches `applies.apply`
    is answered from its claim (`_repeat` → `_answer`: an `Applied` with the change's status). A refusal therefore
    comes either before the run (the dispatcher's gate: `WORKSPACE_UNKNOWN`, `WORKSPACE_NOT_OPEN`; `ctx.read()`:
    `MIRROR_UNAVAILABLE`; `INTERNAL` for a wiring bug or an undeclared code), or, when the first job never started and
    its claim was let go (`_never_started`), from this re-send's own new attempt (refused at submit or before its
    engine gate). The refusals the registry marks `retryable: true` among the codes `changes.apply` declares are
    exactly five: `ENGINE_QUEUE_FULL`, `ENGINE_STOPPED`, `ENGINE_UNAVAILABLE`, `MIRROR_UNAVAILABLE`,
    `WORKSPACE_NOT_READY`; each saves nothing of this request and may pass on its own, so the wait asks again. Every
    other refusal will not pass without the person or is the server's own "cannot tell" (`PLAN_UNKNOWN`: a restart;
    `WORKSPACE_NOT_OPEN`: another workspace is open; `INTERNAL`; `CHANGE_OUTCOME_UNKNOWN`; any undeclared code), so it
    ends the wait in the review that warns, as the owner decided. `BUSY` is not declared by `changes.apply` (the
    dispatcher answers an undeclared code `INTERNAL`), so it is not in the list. The list is explicit, not the
    error's `retryable` flag, so the classification is tested against the contract like the rest of
    `applyOutcome.ts` (an undeclared code marked retryable stays Cannot tell).
  - **"No answer about the plan"** (`lost`): anything that is not a server code (`isServerCode`, now exported by
    `api/errors.ts`: the five client codes, a thrown value that is not an AppError) and a 200 the window cannot read
    (not an object, a status it does not know, `applied` with no change id). `unknown`, `not_applied` and `applied`
    are server answers and end the wait as before.
  - **"Still running" lives on the hold** (`Held.running`, replacing round 2's `ProposalContext.running`): the server
    said the first save still runs, and nothing since has said otherwise. It survives Close, so the next Save's check
    after a Close waits on a lost answer too, and the dialog says "Your last save is still running." at once (the
    server's last word). The server's own Cannot tell (`stillUnsure`) lets it go. One field, one meaning.
  - *(Withdrawn in fix round 4: the orchestrator applied the owner's rule to the first check; see round 4.)* **A first
    check's lost answer stays Cannot tell** (owner's decision 1, fix round 1: "If the server still can't
    tell, the review opens"): before the server has said the first save runs, the window has no word that a save is
    running, and the review that warns is what the owner chose. Stated, and flagged to the orchestrator: the owner's
    "only a real server answer ends the wait" could be read to cover a first check too (a blip on it opens the review
    that warns); not changed here, as the decision was asked and answered about the wait.
  - **`RECHECK_EVERY_MS` is no longer exported** (knip: unused outside the module).
- Fix round 3, base failure: on 196bd9c7 (with the invented server's `fault`, which is test support) 37 of the new or
  changed tests fail (`recheckOfError` missing; the machine's `CHECK_LOST` rows and the hold's new tests; the component
  flows of a lost, busy or unreadable answer mid-wait, and Close then Save). Passing on the base, and named so: the
  rate test (a mutant killer, M7), the three "the server cannot tell mid-wait" flows and "left during the wait while a
  re-send is lost" (behaviour kept from round 2, now pinned). The e2e flow needs `fault`, absent on the base; not run
  there.
- Fix round 3, self-mutation on the changed checks (`scripts/mutants.py`, plan `s0264-fr3-mutants.toml` in the session
  scratchpad; vitest over `tests/unit/features/changes`): 20 tried, 20 killed (a lost answer ending the wait, or
  waiting at a first check; a departed caller's lost answer waiting; the lost guard without its attempt; "still
  running" not kept across Close, not let go by the server's Cannot tell, or never marked; the five refusals that may
  pass dropped, every refusal taken as lost, the `retryable` flag in place of the list, `PLAN_UNKNOWN` taken as
  passing; a client code, an unreadable 200 or a null answer taken as Cannot tell; the server's `unknown` taken as lost;
  the composable reading a lost answer as Cannot tell, on either path; no wait between re-sends (the verifier's M7);
  the view's running line dropped; the lost wait with no timer).

- Round 4, head 9fb095db: verifier PASS WITH FINDINGS (no High). Evidence in the session scratchpad (`s0264-v4/`: the
  attack tests V4-F1, V4-F1b, V4-F2 in `v4repro.test.ts`; the mutants R1 to R16, two survivors).
- The decision for V4-F1 (the orchestrator, 2026-12-08, applying the owner's round-3 answer "Keep waiting (Cheapest,
  Cleanest, Recommended)", offered as "Only a real server answer ends the wait: a lost or refused poll just tries again
  next second. If the server truly can't tell (e.g. restarted: it answers 'plan unknown'), the warning review opens as
  you decided. Close still keeps the hold."). The orchestrator told the owner: "Your rule from round 3 decides this:
  'Only a real server answer ends the wait'. A lost answer isn't the server saying it can't tell. So I'm applying your
  rule to the first check as well, without a new question."

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V4-F1 | Medium | a | A first check whose answer was lost (or met a refusal that may pass) opened the review that warns, whose press could write a second copy of a save that went through (V4-F1b). The orchestrator's decision: only a server answer ends a check, the first included. The machine's `checking × CHECK_LOST` without `running` row is gone; every lost answer waits and asks again (`waiting`, formerly `stillSaving`), and the `running` guard is removed. Tests: the machine's table (`checking × CHECK_LOST → waiting`) and "a first check whose answer is lost waits and asks again…"; component "a first check whose answer is lost asks again a second later…" and "a lost first check, then the press it offers: no second write" (the verifier's V4-F1 and V4-F1b, brought in), "the check is lost again: it asks again a second later…" (was "…the review warns"); e2e "fix round 4: … a lost and a refused first check: it asks again, Saved, one write" (both browsers). |
| V4-F2 | Low | d | "Your last save is still running." stayed while every re-send met a refusal that may pass, after the save had ended, and the refusal's own reason and next step were never shown. The hold keeps what the check last heard (`Held.heard`: `running`, or `lost` with the refusal's or failure's `AppError`, replacing `Held.running`); the dialog says "Your last save is still running." only while the server's last word was that, and otherwise "Still checking your last save." with the reason and next step (`checkLines`). Keep waiting is unchanged. Tests: the machine's "what the check last heard…"; component "the first save ends, then every re-send meets a refusal that may pass: its words, never 'still running'" (the verifier's V4-F2, brought in and extended across Close), the round-3 "%s mid-wait" flows now expect "Still checking your last save."; `applyOutcome.test.ts` (a lost answer keeps its error). |
| V4-F3 | Low | d | `applyOutcome.ts`'s rationale said `WORKSPACE_NOT_READY` came from an open still getting ready, before the save. Rewritten: it is the save's own gate after the job took the plan (`engine_jobs.save.answer_of`, a mirror not yet current; the access gate no longer answers it since S0205), and `ENGINE_STOPPED` can be the job's `NotDone`; both end the change `not_applied` with its claim kept, so the next re-send answers `not_applied` from `_repeat`. |
| V4-F4 | Low | c | No component test for a first check answered lost or unreadable (mutant R11 survived: an unreadable 200 taken as "still running"). Component "a first check answered with %s asks again a second later, saying why it waits" (an unreadable 200, `ENGINE_QUEUE_FULL`): an unreadable 200 says "Still checking your last save." and never "Your last save is still running.", which kills R11 (run again as `u15` below). |
| V4-note | Low | c | `PASSING` was not tied to the registry. `applyOutcome.test.ts` "the refusals that may pass are exactly the codes changes.apply declares that the registry marks retryable" reads every `retryable` flag from the registry's source (`backend/src/app/platform/errors/registry.py`; every `ErrorSpec(` must be read, and every server code found) and `changes.apply`'s codes from `contracts/operations.json`. It passes on 9fb095db (a guard against drift, not a regression test). |
| R16 | Low | b | No `clearTimeout` in `stop` is the round-2 `r17` and round-3 M8 equivalent: a stopped actor drops the late `WAITED`. |

- Fix round 4, decisions (agent):
  - **What the dialog says while a check waits** (V4-F2; wording only, Keep waiting unchanged): one field, the last
    word the check heard. "Your last save is still running." only while that is the server's still-running answer.
    After a lost answer or a refusal that may pass, "Still checking your last save." with the `AppError`'s message and
    next step (a refusal's registry words, or the client's own for a lost connection: "Finzytrack could not get an
    answer from its server."); a thrown value that is not an `AppError` and a 200 that cannot be read have no words
    of their own, so only the first line. A lost connection replaces "still running" too: the server's last word may
    still be that, but the window's last attempt to ask failed, and saying so is the truer line (the rule's "only
    while" is kept). What was heard survives Close, so the next check shows it at once (as `running` did in round 3).
    Stated limit: the registry's next step for `WORKSPACE_NOT_READY` ("… If you were saving a change, preview it
    again.") and for a lost connection ("… then try again.") are written for a single request; here the window asks
    again itself. Shown as the orchestrator asked (the registry's words); not a backlog row.
  - **`stillSaving` renamed `waiting`**: since a lost first check waits too, "still saving" was no longer true of the
    state. The guard `stillSaving` keeps its name (it reads the `STILL_SAVING` event).
  - **The registry tie reads the backend's source** (the verifier's note): the contract types `retryable` as a plain
    boolean, so the flags exist only in `app.platform.errors.registry`. A cleaner source would be the contract carrying
    each code's flag (a backend export change), out of this round's scope; the test fails loudly if the source's form
    changes.
- Fix round 4, base failure: on 9fb095db the machine file fails to load (the `waiting` state), and 20 tests fail in the
  other three files (a lost answer's error kept; the first check's lost, unreadable and refused answers; the round-3
  mid-wait flows' new words; V4-F1, V4-F1b, V4-F2). Passing on the base, and named so: the registry tie (a guard) and
  "Close during the wait, then Save: a lost answer still waits" (its assertion loosened to the title line). The e2e
  flow was not run on the base.
- Fix round 4, self-mutation on the changed checks (`scripts/mutants.py`, plan `s0264-fr4-mutants.toml` in the session
  scratchpad; vitest over `tests/unit/features/changes`): 19 tried, 19 killed (a first check's lost answer opening the
  review; a lost answer not recorded, recorded as "still running", or without its words; the server's Cannot tell
  keeping what was heard; "still running" never recorded, reset at the next check, or set when the plan is held; the
  view dropping what was heard; a client failure's or a refusal's words dropped; `WORKSPACE_NOT_OPEN` added to or
  `ENGINE_STOPPED` taken from the refusals that may pass; the composable dropping the words, or reading a lost answer
  or an unreadable 200 as "still running" (the verifier's R11); the dialog's lost line saying "still running", dropping
  the next step, or dropping the running line).
- Round 5, head ee562682: verifier PASS WITH FINDINGS (no High, no class (a) or (b)); no further fix round. Evidence in
  the session scratchpad (`s0264-v5/`: the repro `v5repro.test.ts`, mutants, the gallery config). The verifier could
  not run the gallery e2e under the load rule; the implementer ran it before landing (below).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V5-F1 | Medium | d | While a held plan was checked, a lost answer's next step was shown: `CLIENT_DECODE` and `CLIENT_UNEXPECTED` said "Quit Finzytrack and open it again…", `CLIENT_WRONG_WORKSPACE` "Reload the page…"; either drops the hold (it lives only in the window's memory) and allows a second write after the restart. Fixed in this round (IMP-0078: a class (d) cause text is fixed in its round): the reason stays, and "Finzytrack keeps checking." (`KEEPS_CHECKING`) stands in for every next step. Rule: no next step is kept during a check, client or server, since none fits it: the client ones restart or reload, and the server ones of the refusals that may pass ("Please try again in a moment.", "Try again. If it keeps happening, open the workspace again.", `WORKSPACE_NOT_READY`'s "preview it again") ask for what the check already does by itself, or for a new preview, which the hold does not allow (Review… is disabled while held). This withdraws round 4's stated limit on those registry next steps. Tests: the verifier's repro brought in, "a first check answered with an unreadable 502: its reason, then "Finzytrack keeps checking.", never "Quit"", and "a refusal that may pass mid-check: … never its "try again"" (both fail on ee562682); the round-4 tests that pinned the next step now pin the fixed line; the e2e mid-wait flow asserts it too. |
| V5-F2 | Low | d | The last failure's words repeat until the new check answers. Dropped: within the owner's wording rule (the last word heard); a design choice pinned by the round-4 test. |
| V5-F3 | Low | e | `CLIENT_WRONG_WORKSPACE` re-sent until Close. Dropped: rare (the server answering another workspace than asked), Close and `discard()` end it, no write risk. |

- Round 5 dispositions, base failure: on ee562682 4 tests fail in `proposalReview.test.ts` (the two new ones, and the
  two round-4 tests whose next-step line changed), each on "Finzytrack keeps checking." with the old next step in the
  dialog ("Quit Finzytrack and open it again. If it happens again, report a problem.", "Please try again in a
  moment.").
- Round 5 dispositions, self-mutation on the changed line (`scripts/mutants.py`, plan `s0264-fr5-mutants.toml` in the
  session scratchpad; vitest over `proposalReview.test.ts`): 2 tried, 2 killed (the check saying the lost answer's next
  step again; the fixed line dropped).
- Before landing (implementer, at 959e162c's tree): the gallery e2e (`proposal`, `changeDetail`, `activity` specs in
  gallery-chromium and gallery-webkit), started at load 5.36 and 85% free memory: 90 passed. The unit files of
  `tests/unit/features/changes`: 599 passed; prettier, eslint and vue-tsc clean.
- Lands: BL-0469 done (closed by S0264); BL-0470 (the broken balance's own words before a save) stays open.
  CAP-TXN-SAVE stays `planned` (its screen half, lane A's draft and ⌘S, is M5) with the shared half in its note;
  CAP-AI-PROPOSALS stays `partial` (undo and the assistant's half are later slices).

## Retro

- Rounds: verifier 5 (each PASS WITH FINDINGS, no High), red team 1 (data safety, round 1); fix rounds 4, then round
  5's dispositions (a class (d) text fixed in its round, IMP-0078). Findings H/M/L by round: round 1 (verifier and red
  team) 0/4/9; round 2 0/3/6; round 3 0/1/4; round 4 0/1/5; round 5 0/1/2; total 0/10/26. Minutes: not recorded per
  round; wall clock between commits: hand-off 13:59, fix round 1 16:38, 2 18:21, 3 20:03, 4 21:18, round 5 22:49 (each
  span includes the verifier's round and the owner's answers).
- Cheaper gate: the Medium findings of rounds 2 to 5 were all one shape, a path out of the held plan (a check answered
  still running, Review… while held, one lost answer during the wait, a lost first check, a next step that restarts
  the window). One table at the hand-off, every answer class (applied, not applied, queued or pending, a refusal that
  may pass, a lost or unreadable answer, each client code) against each check (first, later, after Close) with the
  state it leads to and every text it shows, would have named them before round 2.
- Process checks: pre-commit `check_generated` 1 catch / 0 false positive (round 5: a TOML quote that broke the
  capabilities generator); pre-push mid-slice 0 catch / 0 false positive in round 5; earlier rounds' counts were not
  recorded.
