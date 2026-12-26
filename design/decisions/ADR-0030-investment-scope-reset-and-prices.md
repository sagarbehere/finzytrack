# ADR-0030: Investment scope reset; prices

This record decides what investment features v0.4 keeps and cuts, and how prices are fetched and stored.

- **Status:** Accepted
- **Date:** 2026-10-24
- **Deciders:** owner
- **Area:** investments, prices

## Context

About 7,300 lines of v0.3 investment code reached into portfolio-analytics and tax territory. Most of the investment lens's High findings lived there: windowed XIRR, per-class XIRR, opening lots counted at cost, app-side lot picking on an end-of-ledger table, and CAS full-history replay with a "replace" that deleted hand entries (review:16). The owner, as an average investor, wants holdings, net worth, a few understandable gains, and easy updates. Brokers already provide lot and tax reports.

## Decision

(owner, 2026-10-24)
- **Keep, rebuilt on the kernel:**
  1. holdings (units per account and security, from the ledger);
  2. value and net worth (units × price as of a date, one `PriceIndex`, automatic prices, currency conversion);
  3. "how much have I made" per holding, category (`exposure` / `asset-class`), account or instrument, as plain numbers: unrealized gain = value − cost; realized gain from Beancount's booking; income (dividends, interest); simple total return % = (unrealized + realized + income) ÷ cost;
  4. CDs and deposits: principal, interest earned per instrument, maturity; effective yield kept, labelled "effective yield (per year)" (ADR-0047);
  5. easy updates through holdings reconciliation and automatic prices (ADR-0032).
- **Cut:** XIRR, TWR, windowed and per-class returns (CAP-INV-XIRR, CAP-INV-TWR); app-side lot *computation* (frontend FIFO, the end-of-ledger lots table); tax modelling (holding-period labels, STT/TDS/stamp-duty cost roles, segregated portfolios, jurisdiction rules; CAP-INV-TAX-PROFILE later); CAS full-history replay and "replace" (CAP-INV-CAS-REPLACE); statement import and its undo (CAP-INV-CAS-UNDO). A first CAS import records opening positions at the registrar's cost as of a date.
- **Cost** is what the statement or broker reports, or what the user typed. Fees are recorded as the broker shows them; one charges-account field stays.
- **Vocabulary:** `asset-class` stays the instrument type; `exposure` (equity, debt, hybrid, gold, cash, real-estate) is added, separate from any tax class.
- **Prices:** sources (Yahoo, AMFI, I-bonds) behind one registry of pure request builders and parsers; history unadjusted, or units adjusted consistently; cadence and staleness rules (ADR-0025). Prices update in the background when a workspace opens and prices are old, with an off switch.
- **The price sidecar** (`<stem>.prices.beancount`) is a write-contract member file now (same path, same safety). "Include prices in the ledger" is an opt-in migration; the default is revisited with real numbers (including it costs about +26% load time and about 40 MB at 54k).
- Investment dashboards use the `ledger` step's value, cost, realized, unrealized and income measures (ADR-0029).

## Alternatives considered and rejected

- **Fixing XIRR/TWR and per-class returns** (boundary-flow returns). Rejected with the scope: the metrics are beyond the user's goal, and brokers provide them.
- **Keeping "replace" scoped to (account, commodity).** Rejected: matching replaces it.
- **Capitalizing charges by cost-policy rules** (the earlier accepted answer). Superseded by the reset: cost is what the statement says.

## Consequences

- A large deletion; most investment High findings disappear by construction.
- Booking methods are handled by Beancount, including specific-lot choice (ADR-0031).
- The user doc on investments shrinks and gains a booking-methods section.


## Amendment (2026-10-25): conversions whose cost does not divide exactly

Owner: "I accept your recommendations for the four questions in the design/inbox/" (2026-10-25, in session). Covers `design/inbox/answered/20261025-conversion-cost-rounding.md`.
- A conversion (merger, bonus, face-value change) keeps each lot's date and **total cost**. When the per-unit cost does not divide exactly (100 units at 10 INR becoming 300 units), the transaction gets a **rounding leg** to an account **the user picks** (never one Finzytrack invents, INV-15), so it balances exactly. The preview shows the leftover amount.
- No ledger-wide tolerance option is written for this.

## References

review:16 §1–§4; review:14 L5-11 and Q3; review:F §2 item 11; ADR-0025, ADR-0029, ADR-0031, ADR-0032, ADR-0047; CAP-INV-XIRR, CAP-INV-TWR, CAP-INV-CAS-REPLACE, CAP-PRICE-UPDATE.

## Amendment (2026-12-15): the Investments design (S0339)
Recorded from the Investments design (`design/specs/verticals/I-investments.md`, "Neighbour and record changes"; committed by S0339); the owner's answers verbatim in its Reviews and its "What the owner asked for".
1. **The Investments page and its reads convert no currency** (owner, 2026-12-13: "No conversion"); a dashboard converts only when its recipe asks (B-core's `convert`), at the Investments design's rate rule (ADR-0077). (Note, S1034: the exchange rates a dashboard converts with are now fetched by Update prices and written as price lines, ADR-0025's amendment of 2026-12-20; CAP-PRICE-FX is planned for v0.4 in that part only. The Investments page and its reads still convert nothing.)
2. **XIRR is back, all time only** (owner, 2026-12-13, IQ3: "XIRR, all-time only (Recommended)"): per holding, per account, per institution and overall per currency, with the design's method and "Cannot compute" rules; per holding and per account an atom, per institution and overall a composition whose flows a recipe may choose (owner, 2026-12-15: "Atom per holding only"). Windowed, per-class and TWR returns stay cut.
3. **Simple total return** = total gain ÷ the total cost of every lot ever bought.
4. **Prices on request only** (owner, 2026-12-13: "Yes, on request (Recommended)"); see ADR-0047's amendment.
5. **The CAS reader is back** inside Reconcile holdings and Bring in holdings, without "replace" or a separate undo (owner, 2026-12-13, IQ7: "Built-in CAS reader (Recommended)"; "Reading/importing a detailed CAS is how I plan to get all my Indian holdings into my Finzytrack ledger"). A fund new to the ledger starts with starting holdings at the CAS's opening units and cost; a CAS that covers the whole history may be brought in once with every transaction; a monthly CAS is read for its period only; an NSDL or CDSL demat CAS is read for positions only (owner, 2026-12-14: "Yes, go with (b)"); a CAS's printed prices are saved to the price file (owner, 2026-12-14: "Yes").
6. **I Bonds** are valued by Finzytrack's own computed price, one unit per $1 of face value, written as monthly price lines; interest income at redemption (owner, 2026-12-13, IQ2: "Computed value (Recommended)").
7. **Every investment atom** (a figure with one correct answer) is defined by the Investments design (B.2a) and computed by a domain function in `app/domain` (ADR-0077 and its amendment); everything the app states uses it; compositions (net worth, allocation, what counts as income, simple and total return) are defaults built from the atoms, and a user's recipe may compute its own. The figures are shown on the dashboards; the Investments page is for entry and checking, with four stated exceptions (owner, 2026-12-13: "they should appear only in the dashboards. The investments view is for entering in data, logging events etc."; net worth: "Dashboard only").
8. **Fees** are added to cost by default and subtracted from proceeds on sales, with an expense alternative as a local form default (owner, 2026-12-13: "Add to cost by default (Recommended)").
9. **Bonus units** (an Indian bonus issue) are a new lot at zero cost dated the allotment day, an exception to the 2026-10-25 amendment's "a conversion (merger, bonus, face-value change) keeps each lot's date and total cost", which stays for splits, reverse splits, mergers and face-value changes.
10. **Add history from a CAS…** (owner, 2026-12-14: "Yes, go with B and offer it ticked"; restated, "I am tending to accept all ten as recommended"): a fund brought in with a starting lot may later have its history added from a CAS that starts at 0 units (one that opens with units already held is refused), removing **only** that fund's postings in the transaction Finzytrack marked `starting-holdings`; like Bring in with history, it pairs bank lines already in the ledger through the transfer account and moves open dates earlier, each listed before saving; later transactions are compared and left; sales re-booked by the ledger are listed before saving; a sale that no longer books refuses it; one change, one Undo. This is not the cut "replace", which deleted entries the user wrote.
11. **Fund accounts sell oldest first**: Bring in and Reconcile holdings open every fund account with booking "FIFO"; Add history or With history on an existing STRICT fund account offers the switch to FIFO in the same change, its re-booked sales listed, else refuses.

**Annotation of the Alternatives** (append-only): "Keeping 'replace' scoped to (account, commodity). Rejected: matching replaces it." gains "(2026-12-15: Add history from a CAS…, item 10 above, is narrower than that rejected scope: it removes only postings Finzytrack itself marked `starting-holdings`, and lists every other line it changes before saving.)"
