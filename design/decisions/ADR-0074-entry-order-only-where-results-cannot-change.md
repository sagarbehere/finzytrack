# ADR-0074: Entry order: an order-only difference is allowed only where Beancount's results cannot change

When a Finzytrack write puts entries back, or moves them, and cannot tell the exact file order they belong in, it may leave them in another order only where Beancount's results cannot change; elsewhere the write is refused.

- **Status:** Accepted (owner, 2026-12-08, in session; S0262 fix round 3)
- **Date:** 2026-12-08
- **Deciders:** owner; written up by the S0262 implementer
- **Area:** write path, data safety, ledger

## Context

The undo producer (`data.undo`, S0262, shared-layer §3.3) puts back the text a change removed. The data-safety red team found (S0262 round 2, RT2-1) that two put-backs can land on one place in an order the request cannot tell. Example: a file holds X, Y, Z; change 1 deletes X, change 2 deletes Y; undo 1 puts X back, then undo 2 puts Y back at the very place X now stands. Whether Y goes before or after X depends on where X stood when change 1 deleted it, which only records before change 2 tell: the file "X Y Z" and the file "Y X Z" give the engine byte-identical requests (`design/inbox/answered/20261208-undo-order-of-put-backs.md`). The same tie arises when a later change added an entry at the place where a deleted entry goes back: the request cannot tell an addition from an undo's put-back. Nothing is lost either way; only two neighbouring entries' order differs. It cannot happen in v0.4 as built (only `txn.add` writes, and an undo is never undone); it can once M4 adds mutators that edit or delete entries.

Does order matter to the numbers? Beancount sorts entries by date, then by kind (`data.SORT_ORDER`: `open` first, then `balance`, then most kinds, then `document`, then `close`), then by file position. So two entries of different dates or kinds keep their sorted order whatever their file order. Two entries of the same date and kind are sorted by file position, and some results depend on that order:

- **Same-day lots.** Under FIFO or LIFO booking, a sale takes the oldest (or newest) lot, and of two lots bought on one day, the one first in the file. Example: lots of 1 STK at 10 USD and at 20 USD bought on one day, sold for 25 USD: the gain is 15 USD or 5 USD depending on which comes first; a wrong order can even make a booking error.
- **Two prices of one pair on one day.** The price map keeps the later one.
- **Two events of one type on one day.** The later one wins.
- **Same-day transactions without cost lots** change no total, balance and balance assertion: only the order in which they are listed (and the running balance within that day).

## Decision

The owner's words, verbatim (2026-12-08, in session, relayed by the orchestrator):

1. Asked: "Undo order (S0262), correction: the fix you picked ('order put-backs by the original changes' order') cannot work. I offered it without checking, my mistake. Example: file X,Y,Z vs file Y,X,Z; in both, change 1 deletes X, change 2 deletes Y, then undo 1, undo 2. At undo 2 the engine gets byte-identical requests but must answer X,Y,Z for one and Y,X,Z for the other. Still unreachable in v0.4 (only 'add transaction' writes; undos are never undone); reachable once M4 adds edit/delete. Nothing is ever lost, only two neighbouring lines' order. Which way?" (options: Refuse when unsure (Recommended); Stated limit (Cheapest); Replay history (Cleanest)). Answered: "I'm inclined to keep it as a stated limit, provided the correctness of the ledger transactions and amounts is never compromised, only their placement in the ledger (location of lines). Is that correct? If so, we just document that in rare cases the order of directives in the ledger can be changed, but the ledger's financial integrity and correctness are unaffected. We should adopt this principle also for similar cases in future. Think through this and tell me if this is the right approach."
2. The orchestrator explained: mostly right, but Beancount sorts by date, then kind, then file position, so a swap of two entries with the same date and kind can change numbers: same-day lots with FIFO/LIFO (which lot a sale uses, the realised gain, even a booking error), two same-day prices for one pair (the later is kept), two same-day events of one type (the later wins); same-day transactions without cost lots change no total or balance assertion. Asked: "Proposed principle (an ADR, for this and future cases): 'Finzytrack may put entries back in a different file order only when Beancount's results cannot change: the moved entries differ in date or kind, or are same-day transactions without cost lots. Where order could change a number (same-day lots, same-day prices for one pair, same-day events of one type) the write is refused instead.' For S0262 now: a stated limit (unreachable in v0.4), and the 'refuse where it could matter' check goes in a backlog row due with M4's first edit/delete feature. Accept?" (options: Accept as proposed (Recommended); Plain stated limit (Cheapest); Build the check now (Cleanest): "Same principle, but S0262 also refuses the risky same-day cases today, plus one more review round, for a case unreachable in v0.4."). Answered: "Would this prevent same-day transactions that appear to be duplicates? If yes, we need to talk about it because sometimes I genuinely have samed-day transactions that seem identical in every way. If not, we should go for 3."
3. The orchestrator's answer (relayed): No. The rule covers only where an undo puts back entries it removed; adding transactions, identical same-day ones included, is untouched and nothing refuses or merges duplicates; and two identical entries put back swapped are the same bytes, so the check treats them as safe and never refuses. So option 3 ("Build the check now (Cleanest)") applies.

**The principle** (owner): where a write cannot tell the exact file order of entries it places, an order-only difference is allowed only where Beancount's results cannot change; otherwise the write is refused. It holds for the undo producer now and for every future write producer that places entries back or moves them.

**The allow-list** (agent, within the principle; refuse first): two texts whose order is unknown are safe when the texts are identical, or when every pair of an entry of one and an entry of the other is safe:

- the two entries are identical (the same parsed entry without its location: swapping them changes nothing), or
- they differ in date, or in Beancount's sort rank of their kind (`data.SORT_ORDER`, through `beancount_port.sort_order`), or
- both are transactions and no posting of either holds a cost or a price.

Everything else is refused, the shapes that are safe in fact but not on the list included (two same-day notes, a price beside a plain transaction). Two refinements of the proposal's words (agent):

- **"Differ in kind" means Beancount's sort rank, not the keyword.** A `price` and a transaction share a rank, so their order is the file's, and with the `implicit_prices` plugin a transaction with a price (`@`) makes a price of the same day: the "two prices of one pair on one day" case.
- **"Without cost lots" also means without a price (`@`)**, for the same plugin. The rule stays a judgement on Beancount's own entries; a third-party plugin that depends on file order is a stated limit.
- Two texts that share one entry (a posting line put back beside another of one transaction) are refused: their order is inside an entry, not between entries.

Entries are told by Beancount's parser only (INV-02), never by matching text. The refusal is `order_unknown` (`source_edit.Reason.ORDER_UNKNOWN`); the user's text is W2c's (BL-0452), best effort per IMP-0078: "Finzytrack cannot tell the order these entries stood in. Undo it by hand."

**Must-not:** the rule never refuses identical entries, and never touches adding entries: adding a transaction (an identical same-day one included) is unchanged, and nothing refuses or merges duplicates.

## Alternatives considered and rejected

- **A stated limit only** (the owner's first inclination). Rejected by the owner after the explanation: an order-only difference can change a realised gain, a price or an event.
- **Order put-backs by the original changes' order** (the owner's earlier pick, "Fix now (Cleanest)"). Rejected: it cannot work; byte-identical requests need opposite answers (the inbox note).
- **Replay the history** (exact in every order). Not chosen now: about two days and likely two review rounds for a case unreachable in v0.4; it remains open if refusals show up once M4's deleting mutators exist.
- **Refuse every tie.** Rejected: the common safe cases (entries of different dates, same-day expenses, identical entries) would be refused for nothing.

## Consequences

- The undo producer refuses `order_unknown` where two texts land on one place in an order the request cannot tell and the pair is not on the allow-list (S0262 fix round 3; `ledger_engine.ledger.core.undo._order_safe`). Elsewhere it puts the change's text first, as before.
- Tests: `engine/tests/ledger/test_undo.py` (each clause, each refused shape, the two ties of the inbox note, a later addition at the same place, and a model whose every undo is exact, an order-only difference with Beancount's results unchanged, checked by a full load, or refused).
- Future producers that place or move entries (M4's edits and deletes, a move between files) are held to this ADR: either exact, or an order-only difference that passes the allow-list, or refused.
- Stated limits: running balances within a day may list in another order; a plugin outside Beancount that depends on file order is not covered.

## References

INV-01, INV-02, INV-22; ADR-0008, ADR-0009, ADR-0073; shared-layer §3.3; intent-table row `data.undo`; BL-0451, BL-0452; S0262 journal (fix round 3); `design/inbox/answered/20261208-undo-order-of-put-backs.md`.
