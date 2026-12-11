# A transaction split over two lines, inside lines the rule cuts off: list it, or accept it as a stated limit?
- Asked: 2026-12-11 by the S0290 implementer
- blocks: S0290's landing (the hand-off is made with option 1 built, so the verifier can review it)
- Rubric item: 4 in spirit (it narrows what S0282 round 9's fix of a High, R8V-F1, catches: a loosening is the owner's, PROCESS.md §9)
- ADRs checked: ADR-0027 (one tabular reader; says nothing on skipped lines); A-import B.2 and IR12 (the owner's round-9 "Data-row shape (Recommended)" and today's "Count physical lines (Recommended)"). Neither settles a transaction whose two lines are both cut.

## Context (plain language, a concrete example first)
Your decision today: the skip counts cut physical lines off before the CSV reader sees the file. Built in S0290; it works as you described: a broken quote in the header can no longer swallow a transaction (the red team's header-quote fuzz went from 2,700 files listed or refused to 2,700 read correctly).

One case gets worse. A bank writes a transaction whose description holds a line break, so the row takes two lines of the file:

```
01/03/2026,"Shop
Branch 2",-10.00,990.00
```

If the rule's `skip_lines_start` is too large by exactly two, both lines are cut. Each cut line is read alone (`01/03/2026,"Shop` and `Branch 2",-10.00,990.00`), neither looks like a transaction row, and both are set aside as header lines with their text (shown in the file's details, not listed as "could not be read"). Before today, round 9 rejoined them into one row and listed it (S0282 R8V-F1 was found as a High and named this two-line case).

It needs two oddities at once: a skip count off by exactly that row's lines, and a line break inside that transaction. Such a row is listed as "could not be read" anyway when it is in the body (IR12 g). ~~A count off by one line (cutting only one of its two lines) stays loud: the second line is listed, or the file is refused.~~ **Correction (S0290 fix round 1, after the reviews of a9c5c5fa):** this was false for the header side. A header count one line too large that cuts only the first line leaves the second line to the body; read alone, it can realign into a line with the wrong date (red team RT11-F1: 05/03 instead of 01/03) or half its payee (verifier F1, RT11-F2), when the narration is left of, or holds, the cells that realign; its amount is right. Silent, from a single fault. The footer side is loud as said (the body ends inside the quote and the file is refused). The owner was asked again (answer 2 below). In the single-fault fuzz built for this case (every file has a two-line row at the edge, the count covering it), 487 of 569 such files set it aside.

## Options (cheapest first)
1. **Accept it as a stated limit** (IR12 r, as written in A-import now). **Cheapest**: built, tested, no more code. Cost: this one two-oddity case is set aside quietly; the user sees the two lines among the set-aside lines in the file's details.
2. **Rejoin within the cut lines only**: when a cut line ends inside an open quote, join it with the next cut lines until the quote closes, never past the cut region, and give the joined row the data-row shape check (spiked: the example above joins into one row of five cells with its date and would be listed; a title-cell quote joins with the next header line and stays a header line). **Cleanest for coverage** (round 9's catch is kept whole, and the body is still never reached by a header quote). Cost: about 25 lines and their tests in `csv_rows`, a fresh review round of that code, and a parser working inside the skipped lines again, which your question today ("the parser should just skip it") argued against.

## Recommendation
Option 1. It is the owner's "cut, never parse" taken at its word; the case needs two oddities in one row, the row is a "could not be read" row by policy even in the body, and the set-aside lines are visible in the file's details. Review history of the mechanism (the skipped-row checks of `importing.core.tabular`): S0282 rounds 3-9, Highs R3-02, R8V-F1, RT9-F1, R9V-F2; option 2 would add code to that family again.

## Answer (owner, verbatim, with date)
1. 2026-12-11, on this note as written: **"Stated limit (Recommended)"** (option 1). Given before the reviews showed the partial-cut claim above was false.
2. 2026-12-11, after the correction. Asked: "a skip count one too large that cuts only the FIRST line of a two-line transaction can import the rest with the wrong date or half its payee (the amount is right). This is silent and from a single fault. Your earlier 'stated limit' answer relied on my false claim that this case stays loud. How should it be handled?" The owner chose **"Boundary check (Recommended)"**:
   > If the cut header lines, read as CSV, end inside an open quote, the first body row is listed (the footer side already refuses). This uses one plain fact about the file, with no guessing. A row with both lines cut stays the stated limit you accepted. The only false alarm is a stray unclosed quote in the last header line: the first transaction is listed for you to confirm.

Recorded: A-import B.2 "The buckets" (the boundary check) and IR12 (r) (the full-cut limit, restated), `csv_rows`, `rows`, `tabular`; built in S0290 fix round 1 (journal `design/journal/S0290-skip-counts-physical-lines.md`). No ADR (inside ADR-0027 and the design).
