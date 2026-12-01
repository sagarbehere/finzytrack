# How should money be grouped: ADR-0023 as written, or the follow-up answers of 2026-12-01?
- Asked: 2026-12-01 by the implementer of S0200-forms (M2 batch 3)
- blocks: BL-0360's grouping text and L3-08's start (both M4); nothing in S0200 (answered 2026-12-01; recorded in S0200's fix round 1)
- Rubric item: 4 (changing an ADR) and 5 (cutting a release-blocking capability, CAP-SET-NUMBER-FORMAT)
- ADRs checked: ADR-0023 (it decides this question already, and the follow-up answers differ from it on three points), ADR-0035, ADR-0047 (no number default there)

## Context (plain language, a concrete example first)
Grouping is how the digits of a big number are split for reading. One million two hundred thirty-four thousand five hundred sixty-seven and a half is written:
- in the Indian system (lakhs and crores): `12,34,567.50`
- in the international system (thousands and millions): `1,234,567.50`

On the batch 3 canvas (F5c) you asked that "the grouping must follow the currency (or, no grouping in currency isn't selected/known). For example, INR must be grouped in lakhs and crores, USD in million etc. This should generally be true throughout the app." Then three follow-up questions were answered with the recommended option: lakh/crore for **INR only**; the decimal mark is **always "."**; and (in the summary) **no grouping when the commodity is not a currency**.

That follow-up was asked without ADR-0023 in view. ADR-0023 (your decision of 2026-10-24) already says, in its words: "Number formatting follows the currency, not the user's locale: lakh/crore grouping and compact units for INR, NPR, PKR, BDT and LKR; thousands/millions for all others. Non-currency commodities follow their price currency, falling back to the reporting currency. The decimal mark and group separator are one app-wide setting (default `.` and `,`), never varying per row. A per-currency override exists in settings." The setting is a release-blocking capability, CAP-SET-NUMBER-FORMAT (M10).

Your first words and ADR-0023 agree (grouping follows the currency; INR in lakhs and crores; USD in millions). They differ in three points:
1. **Which currencies use lakhs and crores.** ADR-0023: the five South Asian currencies (Indian, Nepalese, Pakistani, Bangladeshi and Sri Lankan rupees and taka), since all five are written that way at home. Follow-up: INR only, so a Nepalese rupee amount reads `1,234,567.50 NPR`.
2. **The decimal mark and separator.** ADR-0023: one app-wide setting, default `.` and `,` (a user in Germany could choose `1.234.567,50`). Follow-up: always `.`, which removes the setting (CAP-SET-NUMBER-FORMAT and its per-currency override) from v0.4.
3. **Non-currency commodities** (a share count such as `1234.5 ACME`, units of a fund). ADR-0023: grouped like their price currency (`1,234.5 ACME` when ACME is priced in USD). Follow-up: not grouped (`1234.5 ACME`).

## Options (cheapest first; PROCESS.md §5)
1. **Keep ADR-0023 as written.** No change to any record; BL-0360 and L3-08 follow it. Cost: the setting stays in M10 (a settings field, the formatter substitutes the separators).
2. **ADR-0023 with points 2 and 3 cut, point 1 kept:** five lakh/crore currencies; always `.` and `,` (CAP-SET-NUMBER-FORMAT cut from v0.4, its row kept as cut); a non-currency commodity follows its price currency as ADR-0023 says. Cheaper than 1 by the setting; an ADR-0023 amendment.
3. **The follow-up answers as given:** INR only; always `.` and `,`; no grouping for a non-currency commodity. An ADR-0023 amendment; CAP-SET-NUMBER-FORMAT cut.

## Recommendation
**Option 2.** Point 1: the four other rupee-and-taka currencies are written in lakhs and crores in their own countries, and listing five codes costs nothing over listing one. Point 2: always `.` matches your answer, keeps every amount the same on every screen, and removes a settings page and its tests; a user who writes `1.234,50` at home still reads `1,234.50` here, which the docs say. Point 3: a share count of `1234.5` and of `1,234.5` are both clear, but a large unit count (a fund with `152340.123` units) reads better grouped, and following the price currency needs no new rule. No mechanism has a review history yet (L3-08 is not built).

## Answer (owner, verbatim, with date)
Owner, 2026-12-01, in session: **"ADR-0023, no setting (Recommended)"**, on the option as put: "Five lakh/crore currencies (INR, NPR, PKR, BDT, LKR), thousands for the rest; always '.' and ','; share counts and fund units grouped like their price currency. Cuts the M10 number-format setting (CAP-SET-NUMBER-FORMAT, recorded as cut). An ADR-0023 amendment." (This note's option 2.) It supersedes the follow-up answers "INR only (Recommended)" and "Always '.' (Recommended)" of the same day as to the currency list; the decimal mark stays always `.`, and a non-currency commodity is grouped by its price currency, falling back to the reporting currency. Recorded: ADR-0023 amendment of 2026-12-01; CAP-SET-NUMBER-FORMAT `cut`; BL-0360; visual-language §9; `design/journal/S0200-forms.md`.
