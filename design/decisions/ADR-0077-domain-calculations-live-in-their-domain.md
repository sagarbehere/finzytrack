# ADR-0077: Domain calculations live in their domain; dashboards, screens and AI tools only compose and present

This record decides where a finance calculation lives and who defines it. Every price lookup, valuation, cost basis, gain, income figure, return or currency conversion is defined by the design of the domain it belongs to, and its code lives in a domain module. Dashboards, recipes, screens and AI tools call those functions and present what they return; they compute no finance of their own.

- **Status:** Accepted (owner, 2026-12-15, in session)
- **Date:** 2026-12-15
- **Deciders:** owner; written up by the orchestrator
- **Area:** architecture, dashboards, investments

## Context

The joint read of the Investments design against its neighbours (2026-12-15, technical seam T1) found two owners for the same money figures: the committed Dashboards core design (B-core, S0335) builds the price lookup (`PriceIndex`, BC11) and the `value`, `cost` and `unrealized_gain` measures (BC13), and specifies their rules and oracles; the Investments design builds its own. Two definitions can show two different totals for one day (L5-01).

The orchestrator recommended keeping B-core's, "as committed". The owner chose to move them to Investments, then explained, 2026-12-15, in session: "I chose the option that moves the code to Investments, because it seemed to me that you were optimizing for less work (continuation of work already done), rather than asking, 'Which part of this code base should hold code for this?' ... I thought that computing cost and gain is inherently an investments domain problem, not a dashboarding/visualization domain problem. So having these functions in Dashboarding code felt a bit odd to me. ... In general, my take is that domain specific functions should stay in their domain. Dashboards are for visualization and presentation, not for finance domain calculations (and this needs to continue being true for future decisions. Any decisions already made or code that is already written that is contrary to this needs to be re-evaluated)."

The orchestrator agreed and refined how to apply it so the Dashboards lane does not wait for the Investments lane; the owner, in session: "Go ahead on those three" (record the principle, audit what exists, apply it to the Investments joint read's Q5).

## Decision

1. **A domain's design defines its calculations.** Price lookup, valuation (value, cost basis, unrealized and realized gain), income, returns (XIRR), allocation and currency conversion are defined by the Investments design (currencies beyond "Declare a new currency…" are Investments', roadmap Phase L). Balances and flows stay Accounts' (as B-core already calls them). Budgets' arithmetic (budget against actual) is the Budgets domain's, specified with Budgets. Each definition carries its rules, its stated limits and its oracle in that design.
2. **The code lives in domain modules**, importable by every slice under the layering rules (`app/domain/<area>`, or the domain's own core package where the import contract allows it), never in a dashboards, recipes, screen or AI-tool package.
3. **Presentation layers compute no finance.** The dashboards recipe engine and its catalog (`app/measures/`) register, name, document and call domain functions, and shape their results for a widget; a measure module holds no money arithmetic of its own. Screens (frontend components) and AI tools (MCP) show what operations return; neither derives a money figure.
4. **Who defines is not who builds first.** The first lane that needs a domain function builds it to the owning design's specification and that design's review rules (Full, money), as the shared live-preview component is built (I-investments LP1). So the Dashboards lane is not held up by the Investments lane.
5. **Ownership questions are answered by placement first.** When an option is about where code lives or who owns it, the brief and any options note answer "which domain should hold this?" before cost; "already committed" is never the reason by itself.

## Alternatives considered and rejected

- **Keep B-core's definitions, as committed** (the orchestrator's first recommendation): rejected by the owner; it leaves finance definitions owned by a presentation design.
- **Move the functions into the Investments slice (`app/investments`)**: rejected: slices may not import each other, so dashboards and Accounts' net worth could not call them; and the Dashboards lane would wait for the Investments lane's first slice.

## Consequences

- **B-core is amended** (applied with the Investments design's commit, R0): BC11 and BC13 build to the Investments design's definitions of the price lookup and of `value`, `cost` and `unrealized_gain`; B-core's catalog entries stay B-core's; `convert`'s rate rule is Investments'. B-core's B.4 sentence "Investments registers realized_gain, income and its deposit measures" becomes: the domain functions are Investments', each registered in the catalog.
- **An audit** of the committed designs and the code finds every finance calculation outside a domain module (BL-0637); each finding comes to the owner with options or is moved where the answer is clear.
- **Reviews check it:** ENGINEERING.md EP-32; the technical reviewer and the verifier cite it.

## Amendment (2026-12-15): canonical atoms for what the app states; recipes stay free

The domain audit (BL-0637, finding A-4) asked how strict to be with recipes that compute net worth themselves or value holdings in SQL. The owner, 2026-12-15, in session: "Let's rethink a bit here. One of the reasons the Dashboard system is so powerful is its flexibility. Some users may wish to calculate their Net Worth in certain ways, other users may want to do it in other ways. Our design should enable that. So keeping Dashboards to pure visualization may be a bit of an over-reach. The whole notion of "Write a recipe, include arbitrary computations (via SQL) and massaging of the data you want" is very powerful and worth preserving. We shouldn't reduce that power. I think having the dashboards rely on a single set of canonical domain functions is still valuable, but that should be done only where there's one clearly correct way of doing it. The dashboards should have the capability to over-ride or do things differently." On the orchestrator's split below: "Yes".

Decision 3 is replaced by:

3. **What the app itself states comes from canonical domain functions; user recipes may compute freely.**
   - **Canonical atoms** are the figures with one correct answer: an account's balance and flow on a day, a holding's value at a price date, a lot's cost basis, realized and unrealized gain under the account's booking method, a currency conversion at a date's rate, a budget's actual and share used against its stated goal, the reconciliation gap ("needs"). They are defined by their domain's design and live in domain modules (decisions 1 and 2).
   - **Everything the app states** uses them: the pages (Investments, Accounts, Transactions, Budgets), the shipped seed dashboards, operations and so the AI's answers, and the measures catalog. The app never shows two figures for one fact.
   - **Compositions are matters of choice** (net worth, savings rate, allocation buckets, what counts as income): seeds offer one sensible default built from the atoms, and a user edits it or writes their own.
   - **User-authored recipes keep their full power**: any SQL (the `price_asof` helper stays), any transformation, their own formulas. The canonical functions are offered to them as building blocks, never as a constraint. The checker refuses nothing a user writes on these grounds; only shipped seeds are held to the atoms.

Consequence for A-4: no `net_worth` domain function (net worth is a composition); no checker rule against arithmetic in user SQL; the seeds' net worth and holdings widgets use the canonical `value` and `balance`.

## Note (2026-12-15, S0339): applied with the Investments design
The Consequences' "B-core is amended (applied with the Investments design's commit, R0)" is applied by S0339 to `design/specs/verticals/B-dashboards-core.md` (its status line, edits 1-16; edit 17, BC13 after BC11 and BC12a only, is lane B's call; made by the B-boards commit, S1007, 2026-12-17: BC13 now depends on BC11 and BC12a only, B-dashboards-core.md B.15). The Investments design (`I-investments.md` B.2a) defines the investment atoms with their rules, stated limits and oracles, names the slice that builds each (BL-0651-BL-0659) and lists the compositions; the audit BL-0637 records the investment calculations as answered by it (its finding A-2).
