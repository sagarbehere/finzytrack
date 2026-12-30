# Vertical designs

One file per vertical, `<milestone>-<slug>.md` (e.g. `M4-accounts.md`; since the re-plan of 2026-12-03 orders work by lanes, the lane's letter takes the milestone's place, e.g. `A-transactions.md`), written before any of the vertical's code (PROCESS.md §3.8; IMP-0102; owner, 2026-12-02). It is the vertical's single design: each slice brief of the vertical points into it and stays short. It describes; it decides nothing an ADR decides, and it cites the ADRs it relies on. **Authors write against [`../conventions.md`](../conventions.md); reviewers check against it** (the words, colours, signs, operation names, keys and draft rules every page shares; a departure cites the owner's words).

## Review procedure

The rule is PROCESS.md §3.8 (ADR-0072 decision 4; IMP-0102, IMP-0106, IMP-0118, IMP-0121, IMP-0122, IMP-0124, IMP-0127); this is how it runs.

1. **Write.** An implementer writes the design as a docs-only step, from the template below: Part A (the user's side, with the mock-up) and Part B (how it is built). The reviews below are its review; there is no separate verifier round.
2. **Review, once, blind.** In parallel, blind to each other and to the author's reasoning: the design reviewer (`.claude/agents/design-reviewer.md`, UX and finance) reviews Part A, given to it as a scratch extract so it never sees Part B, and returns every proposal ranked by priority; the technical reviewer (`.claude/agents/tech-reviewer.md`) reviews Part B and returns every finding with evidence, most severe first. Neither is capped. One round of each per vertical; a second only on the owner's words.
3. **The owner decides.** The orchestrator relays both reports, cheapest first among equals. The owner's answers, the mock-up pick included, are quoted in the design's Reviews section (where ADR-0071's pick is recorded); the author amends the design.
4. **Joint review against neighbours** (IMP-0118): after the owner's picks on the vertical's own review and before its first slice, and again when an accepted design changes in a way that touches a neighbour, the same two reviewer types read the design against its neighbour designs (those sharing a component, an operation family or a hand-off), the design reviewer on the Part As, the technical reviewer on the Part Bs, blind to each other. The AI Assistant's joint read is against every design's operations and AI path. They report seams only (where designs disagree, overlap or leave a hand-off unowned), every finding ranked, no cap. The owner's picks are applied to both designs and quoted in each Reviews section; picks that hold across pages go into `../conventions.md`.
5. **Re-read before commit** (IMP-0124): a technical reviewer, in re-read mode, reads only what changed since the reviews (the answers applied, the joint review's picks, the mock-up passes); its findings are applied or brought to the owner like the first round's.
6. **Commit with the mock-up** (IMP-0122): the design is committed with its accepted mock-up in `assets/<vertical>/mockup.html` (the self-contained HTML only, no rendered board images, demo data only; a canvas artifact with one page per board keeps its file names, its `canvas.json` and a README listing the boards), never without it, and points to it. A mock-up file the staged-file guard's statement sniff refuses is named in `scripts/check_staged.py`'s `STATEMENT_SNIFF_EXEMPT` by exact path, after a by-eye check that its data is invented, recorded in the journal of the commit that adds it (IMP-0127).
7. **Then the slices**, built to the owner's picks with no further mock-up rounds (IMP-0106). Each slice brief of the vertical points into the design for what the design already says and still carries its own required fields (`../../journal/README.md`), each written out or pointing to a named section. A screen slice names the boards it implements, and the board check compares the built screen with them (PROCESS.md §3.8). The verifier, the red teams and the slice loop are unchanged.

## Designs

| File | Vertical | Design status |
|---|---|---|
| [`A-transactions.md`](A-transactions.md) (inventory [`A-transactions-v03-inventory.md`](A-transactions-v03-inventory.md); mock-up boards [`assets/A-transactions/`](assets/A-transactions/README.md)) | Transactions | reviewed twice, ready for slices (2026-12-10, S0284) |
| `A-import.md` (on `lane/import`) | Import | reviewed, ready for slices (2026-12-09, S0277) |
| `A-email-import.md` (on `lane/import`; inventory `A-email-import-v03-inventory.md`; mock-up v3 `assets/A-email-import/mockup.html`, its boards in `assets/A-email-import/README.md`) | Email import: the Import page's Email tab, the emails that could not be read, Fix rule, Read with AI, a rule's settings, All accounts in one Fetch (lane A, the Import family's next batch) | accepted (draft 5b; owner, 2026-12-17: "Confirm all three (Recommended)" on its ADR amendments); committed by S1502 (2026-12-17); mock-up v3 accepted (owner, 2026-12-17: "Done, accept it"); the text wins over the boards where they differ |
| [`A-accounts.md`](A-accounts.md) (inventory [`A-accounts-v03-inventory.md`](A-accounts-v03-inventory.md); mock-up [`assets/A-accounts/mockup.html`](assets/A-accounts/mockup.html)) | Accounts and Reconciliation | design accepted (owner, 2026-12-11); mock-up v2 accepted (owner, 2026-12-12) |
| [`B-dashboards-core.md`](B-dashboards-core.md) (the v0.3 facts it cites in its appendix) | Dashboards core: recipe format 3, the engine and the `ledger` step, the checker, catalogs, compatibility with 0.2 and 0.3, budgets' stated goals (Lane B's B-core; the screens are B-boards') | picked (owner's answers of 2026-12-14); committed by S0335; the joint read with B-boards held and applied (2026-12-17, S1007) |
| [`B-dashboards-boards.md`](B-dashboards-boards.md) (mock-up 3 [`assets/B-dashboards-boards/mockup.html`](assets/B-dashboards-boards/mockup.html), its boards and the differences from the text in [`assets/B-dashboards-boards/README.md`](assets/B-dashboards-boards/README.md); the v0.3 facts it cites in its appendix) | Dashboards boards: the dashboards page, Year Summary and Month Summary, the other seeds, the editor and Settings → Dashboards (Lane B's B-boards; Budgets' screens are their own design, BD0) | accepted, mock-up 3 accepted (owner, 2026-12-17); committed by S1007 |
| [`B-dashboards-part2.md`](B-dashboards-part2.md) (mock-up 5 [`assets/B-dashboards-part2/mockup.html`](assets/B-dashboards-part2/mockup.html), its boards and the differences from the text in [`assets/B-dashboards-part2/README.md`](assets/B-dashboards-part2/README.md)) | Dashboards part 2 and Budgets: the six other shipped dashboards (Financial Overview, Account Balances, Holdings & Performance, Interest, Dividends & Gains, Cash & Deposits, Widget Gallery) and the Budgets design (the Budgets page, the four budget dashboards, the budget writes; BD0); it replaces B-boards' Part A2 seed table and owns B-core's budget sections | picked (draft 6; the owner's answers of 2026-12-19 to 2026-12-25, the last "Apply, then commit (Rec.)" with no further re-read); committed by S1034 (2026-12-25); the text wins over the boards where they differ |
| [`I-investments.md`](I-investments.md) (mock-up v11 [`assets/I-investments/mockup.html`](assets/I-investments/mockup.html), its boards in [`assets/I-investments/README.md`](assets/I-investments/README.md)) | Investments: holdings by institution, Record…, prices, Reconcile holdings, Bring in holdings; it defines the investment atoms (B.2a, ADR-0077) | picked (draft 16; owner, 2026-12-15: "Apply, then commit (Recommended)"); committed by S0339 (2026-12-15); mock-up v11 accepted (owner, 2026-12-16: "It's fine. No more changes suggested"; S1003); the text wins over the boards where they differ |
| [`S-U2-changes-activity.md`](S-U2-changes-activity.md) | ChangeView, review, Undo and Activity (shared layer S9) | picked (2026-12-06) |
| [`S-K-ai-app-keys.md`](S-K-ai-app-keys.md) (mock-up [`assets/S-K-ai-app-keys/mockup.html`](assets/S-K-ai-app-keys/mockup.html)) | AI app keys, levels, the hourly limit and "Undo recent changes" (Phase S, BL-0518, BL-0526; a short design) | picked (owner, 2026-12-13) |
| [`L-assistant.md`](L-assistant.md) (inventory [`L-assistant-v03-inventory.md`](L-assistant-v03-inventory.md); mock-up 2 [`assets/L-assistant/mockup.html`](assets/L-assistant/mockup.html), its boards in §A.7) | Settings and the AI Assistant: one Settings page with its sections, Settings → Categories, the AI provider, the chat beside any page and as its page, Read with AI and Make a rule with AI on Import and Reconcile, "Looks right?" before every save (lanes L-Settings and L-Assistant) | accepted (draft 6; the owner's answers of 2026-12-18 and 2026-12-19, mock-up 2 accepted: "… Rest looks good."); committed by S1026 (2026-12-19); the text wins over the boards where they differ |
| [`L-workspaces.md`](L-workspaces.md) (inventory [`L-workspaces-v03-inventory.md`](L-workspaces-v03-inventory.md); mock-up 2 [`assets/L-workspaces/mockup.html`](assets/L-workspaces/mockup.html)) | Workspaces: first run, open or start a ledger, the demo, the workspace list, test copies, Settings → Workspace and its passwords, moving from 0.2/0.3 as a docs page (lane L-Workspaces) | accepted (draft 5; the owner's answers of 2026-12-17 to 2026-12-19, mock-up 2 accepted: "looks good"); committed by S1026 (2026-12-19); the text wins over the boards where they differ |

**Two designs outside the verticals keep their accepted mock-ups here too**, so the board check finds every board in `assets/` (S1036): [`../platform-shell.md`](../platform-shell.md) (Platform and shell; mock-up 2 in [`assets/platform-shell/`](assets/platform-shell/README.md); picked 2026-12-26) and [`../user-docs.md`](../user-docs.md) (the user-docs site structure; mock-up 2 in [`assets/user-docs/`](assets/user-docs/README.md); picked 2026-12-26, without the boards' "What's new" page).

## Template

```
# <Mn>: <vertical name>, design

- Status: draft | in review | picked (the owner's picks quoted below) | building | done
- Capabilities: CAP-… (every row the vertical builds, from the capability map)
- ADRs and invariants relied on: ADR-…, INV-…
- Conventions: written against `specs/conventions.md`; any departure named here, with the owner's words
- Neighbour designs: the verticals that share a component, an operation family or a hand-off with this one (for the joint review)

## Part A: what the user can do, and how
- Jobs: one line per thing the user can get done ("record a refund against the original purchase"), each with its capability row.
- Screens and flows: per screen, what it shows (every information element v0.3 shows, or the owner's words dropping it; roadmap §3.3), each flow step by step through the UI, its empty, loading and error states, and its keyboard map (INV-33).
- The mock-up (a vertical that adds or changes screens): the canvas link with the faithful and re-imagined options (roadmap §3.3, ADR-0071), identical content across options. Every explanation sits in a yellow margin note beside the screen, outside the drawn UI, never inside it; the drawn UI carries no internal IDs; the common path comes first (owner, 2026-12-12: "All subsequent mock ups should follow this practice"; A-accounts MR30, MR2-18).
- Finance meaning: every number the user sees, what it means in plain words with one worked example, and its oracle (Beancount, bean-query, v0.3 on copies, a hand-checked fixture).
- Out of scope: what the vertical does not do, with the row or ADR that says so.

## Part B: how it is built
- Data and routes: reads and writes, new routes and their error codes, what the mirror adds.
- Write paths: for each, the bytes it protects (PROCESS.md §3.2) and its review-budget row.
- Neighbours, per mechanism (PROCESS.md §3.2, IMP-0100): every way in; everything it shares (same text on other screens, the pool or loop each wait holds and whether a stop or switch waits for it, the scopes around it); what must stay silent.
- Dependencies added (exact versions; IMP-0087).
- The slice plan: the slices in order, each with its rows, kind and review row (IMP-0072 batching).
- Risks and open questions, cheapest option first, each with the ADRs it touches (IMP-0094).

## Reviews
- UX and finance review (`.claude/agents/design-reviewer.md`, Part A): date, head, the proposals in a table (ID, what changes for the user, cost, the reviewer's rank), and the owner's answer for each, quoted.
- Technical review (`.claude/agents/tech-reviewer.md`, Part B): date, head, the findings in a table (ID, severity, class, cites, disposition).
- Joint review with <neighbour> (step 4 above, IMP-0118): date, the seams found by both reviewers, the owner's picks quoted, and the entries added to `conventions.md`.
```
