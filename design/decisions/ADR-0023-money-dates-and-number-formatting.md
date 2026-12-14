# ADR-0023: Money, dates and number formatting

This record decides the types for money and dates, the rounding policy, and how numbers are formatted.

- **Status:** Accepted. Amended 2026-12-01 (one fixed decimal mark and group separator; the setting cut; S0200). Amended 2026-12-14 (a file's binary double converted exactly where it is read; S0332).
- **Date:** 2026-10-24
- **Deciders:** owner
- **Area:** domain kernel

## Context

The review found the sale form rounding units to 2 decimals, user numbers re-scaled (which loosened Beancount's tolerance tenfold), 26 local formatters with 5 locale policies, a frontend/backend rounding-mode mismatch, and 12 UTC "today" defaults (review:11 L3-01, L3-05, L3-08, L3-10).

## Decision

(owner, 2026-10-24)
- **Money types:** `Decimal` in Python (plus Beancount types), `TEXT` in SQLite, a JSON string on the wire, and a branded `Money` over `decimal.js` in TypeScript. Float appears only at display and in the documented REAL result of `dsum` (INV-06, ADR-0016).
- **Rounding:** a number the user or a file wrote **keeps its written scale**. Only derived numbers are quantized: cash HALF_EVEN to the currency's precision; per-unit prices at 10 decimals. HALF_EVEN on both sides. Never pad commodity units; pad only weight-currency legs of priced or cost postings to that currency's minor units.
- **Display precision per commodity** comes from the Ledger Profile (`dcontext`). One `format.ts` wraps `Intl.NumberFormat` once.
- **Number formatting follows the currency, not the user's locale:** lakh/crore grouping and compact units for INR, NPR, PKR, BDT and LKR; thousands/millions for all others. Non-currency commodities follow their price currency, falling back to the reporting currency. **The decimal mark and group separator are one app-wide setting** (default `.` and `,`), never varying per row. A per-currency override exists in settings. Implementation: format with the currency's grouping, then substitute the app-wide separators.
- **Dates are civil dates** in the user's time zone. The frontend uses `Temporal.PlainDate` via `temporal-polyfill` (dropped once WebKit ships Temporal); native `Date` is used for no calendar logic. The backend uses `datetime.date`, `zoneinfo` and `python-dateutil` in one `domain/dates.py`. "Today" is always `today(tz, clock)`; there is never a UTC "today" (INV-07). Email header dates are converted to the user's time zone.
- Dates display as ISO in tables; there is no date-format setting in v0.4.0 (ADR-0047).

## Alternatives considered and rejected

- **Money libraries** (Dinero.js, currency.js, py-moneyed). Rejected: they assume ISO currencies with fixed minor units, which conflicts with Beancount commodities, high-precision prices and written-scale tolerance.
- **Grouping by the user's locale** (CLDR practice, the review's first answer). Rejected by the owner: INR amounts read in lakhs and crores wherever the user is.
- **Per-row decimal marks.** Rejected: `€1.234,56` next to `₹1,234.56` is confusing.
- **A new backend date library.** Rejected: the stdlib plus dateutil is enough.

## Consequences

- One concept counter per formatter and per "today" helper (EP-23).
- Tests run with `TZ` west of UTC and one job east of UTC.

## Amendment (2026-12-01): one fixed decimal mark and group separator; the number-format setting cut

Owner, 2026-12-01, in session, on `design/inbox/answered/20261201-number-grouping-adr-0023.md` (S0200, the forms canvas's F5c): "ADR-0023, no setting (Recommended)", on the option: "Five lakh/crore currencies (INR, NPR, PKR, BDT, LKR), thousands for the rest; always '.' and ','; share counts and fund units grouped like their price currency. Cuts the M10 number-format setting (CAP-SET-NUMBER-FORMAT, recorded as cut). An ADR-0023 amendment."
- **Replaces** "The decimal mark and group separator are one app-wide setting (default `.` and `,`), never varying per row. A per-currency override exists in settings." and "Implementation: format with the currency's grouping, then substitute the app-wide separators." with: **the decimal mark is always `.` and the group separator always `,`**, everywhere in the app, for every currency; there is no number-format setting and no per-currency override. CAP-SET-NUMBER-FORMAT is cut.
- **Unchanged:** grouping follows the currency, never the user's locale: lakh/crore grouping (and compact units) for INR, NPR, PKR, BDT and LKR, thousands/millions for all others; a non-currency commodity (a share count, fund units) follows its price currency, and the reporting currency when its price currency is not known; the written scale is kept; one `format.ts`.
- **Added (the owner's F5c, 2026-12-01):** in a money field, no grouping before its currency is chosen. In a money field the text stays as typed while the user edits it and is grouped once the user leaves it; a pasted grouped number is accepted (ADR-0035 amendment of 2026-12-01, BL-0360).

## Note (2026-12-03, S0219): the first frontend formatter leaves one case for later

Agent, recording a gap found by the technical review of the shared table's design (`design/specs/verticals/A-transactions.md` Part B, B.1.8; finding T10); the decision text is unchanged. The frontend's `format.ts` wraps `Intl.NumberFormat` once (`en-IN` for lakh grouping, `en-US` for thousands, both over `BigInt` of the integer part, so no float is involved). It groups a non-currency commodity by its price currency only when the caller passes that currency, and it does not apply the reporting-currency fallback: no read gives the commodity → price-currency map or the reporting currency yet. Until one does, a fund unit priced in INR is grouped by thousands. BL-0382 tracks it.

## Amendment (2026-12-14): a number a file stores as a binary double

Owner, 2026-12-14, in session, answering the orchestrator's options on S0332's verifier finding V-2 (the old binary XLS reader makes a `Decimal` from the double a number cell stores, which the money check refused): (a) the line's `# exact:` mark, Cheapest; (b) a narrow named exception in INV-06, Cleanest and Recommended. The owner: "b".
- **Added to INV-06:** a number that a file format stores as a binary double is converted exactly where the file is read, to the digits the application shows, and is never computed with as a float. The old binary XLS (BIFF8) stores every number cell as an IEEE double; `Decimal(double)` is exact, and the reader rounds it once to Excel's 15 significant digits, half to even, which is what Excel shows and what an XLSX of the same sheet holds as text. For example, 0.1 + 0.2 is stored as 0.3000000000000000444…; it is read as 0.3, never as 0.30000000000000004.
- **Where:** in one function only, `app.importing.core.sheet_rows.double_value`. `scripts/check_money_dates.py` allows there, by the function's name and file and with no mark, only a `Decimal(...)` or `.create_decimal(...)` whose one argument is the function's first parameter, bare and never rebound in it (the double as the file stored it; float arithmetic in the argument, a computed local or a rebound parameter is refused, so the double is never computed with as a float; S0332 verifier V2-1); the same conversion in any other function or file, in an `async def`, a method or a nested function of that name, or in a function, class or lambda inside it, is refused (`scripts/tests/test_check_money_dates.py`, `FilesDouble`). Every other money rule holds inside it.
- **Rejected:** the `# exact:` mark on the line. That mark says the value is an int or a Decimal; using it for a float would misstate it, and any line could then claim it.

## References

review:11 §1–§3 (Q1, Q4, Q9, library decisions); review:F §2 item 11; ADR-0016, ADR-0024, ADR-0047; INV-06, INV-07; CAP-UI-MONEY-FORMAT, CAP-SET-NUMBER-FORMAT.
