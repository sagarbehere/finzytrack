# Editing or deleting a balance check: what may happen to pads?
- Asked: 2026-12-30 by S2006 (A-accounts AC4b)
- blocks: S2006's landing (built to option 2 meanwhile; option 1 only removes code)
- Rubric item: none strictly (MR5-2, MR5-5 and S2000's Pad picks cover it); asked because PROCESS.md §3.1 item 2 sends a policy to the owner at the brief when the mechanism's family needed two or more fix rounds: S2000's Pad rule needed five.
- ADRs checked: ADR-0009, ADR-0028, ADR-0067, ADR-0076; A-accounts MR5-2, MR5-5; S2000's owner answers of 2026-12-16 and 2026-12-17 ("Ask Beancount, then refuse/advise", "Warn from Beancount's own pad entries", "Refuse, same as a new pad", "No Pad on a parent", "Count only open ones").

## Context
A `pad` tells Beancount: "at the next balance check of this account, fill any difference from this other account". One pad fills at most one check per currency, the first one after it, and stays waiting until it meets one.

Example. Your ledger has
```
2026-10-31 pad     Assets:Bank:Checking  Equity:Adjustments
2026-11-01 balance Assets:Bank:Checking  4210.00 EUR      <- agrees already, so the pad fills nothing
2026-12-01 balance Assets:Bank:Checking  4100.00 EUR      <- the ledger has 4150.00: this check fails
```
If you delete the 2026-11-01 check, the old pad is no longer used up by it, so Beancount moves it on to the 2026-12-01 check and quietly adds -50.00 EUR from Equity:Adjustments. The failing check now "passes", and nothing in the change you made says so. The same can happen when a check moves to another day, or when its pad is kept but the check goes.

So editing and deleting a check can change what a pad fills elsewhere, just as adding one could (S2000's five rounds were all about that).

## Options (cheapest first)
1. **Cheapest. Edit and Delete only where no pad can reach.** A check of an account that has a pad (on it or on an account above it) dated on or before the check is not edited or deleted by Finzytrack: "This account uses pads, so Finzytrack cannot change its checks safely. Change it in your ledger file." Everything else (day, amount, delete) works. This cuts MR5-5's "the pad" part of Edit and MR5-2's "Also delete its pad" (amendments to A-accounts; CAP-ACCT-ASSERTIONS loses pad editing), and accounts that use pads (v0.3's dialog wrote them) cannot have a check corrected in Finzytrack.
2. **Cleanest. Recommended. Ask Beancount before and after, as Add does.** Finzytrack compares Beancount's own padding before the change (the mirror) with Beancount's padding of the planned ledger, for every pad that can reach the account. Any fill that is new or different, other than the check's own pad filling the check you edited, is shown before saving in plain words ("After this change, the pad of Assets:Bank:Checking dated 2026-10-31 from Equity:Adjustments adds -50.00 EUR to meet the EUR balance check at the end of 2026-11-30."): advice you accept to save anyway; a pad that would fill shares, funds or metals refuses, as it does for Add. "Its pad" means only the pad Beancount itself paired with the check, on the same account: never a guess from position or date. A pad Beancount reports as unused belongs to no check and is left alone.
3. *(Not offered: v0.3's way, pairing the nearest earlier pad by position. It guesses, and the guess is wrong when the nearest pad filled another currency or another check.)*

## Recommendation
Option 2: it keeps MR5-5 and MR5-2 whole and reuses your S2000 picks unchanged; the only new part is reading Beancount's padding before the change from the mirror, which already stores it. Review history of the mechanism: S2000, five fix rounds on the Pad rule (2 High in round 2, 1 High in round 3, 1 High in round 4, all wrong numbers, none on bytes), each fixed by asking Beancount instead of predicting; option 2 asks Beancount for edits and deletes from the start, so the shapes those rounds found (other currencies, earlier pads, takeovers that net to zero, parents) are covered by one comparison rather than by cases.

## Answer (owner, verbatim, with date)
Owner, 2026-12-30, relayed by the orchestrator: "Ask Beancount (Rec.)" (option 2). Rejected: "Not where Pads can reach" (option 1). Recorded in `design/journal/S2006-ac4b.md` Decisions; the build (S2006 at b126d161) already follows option 2.
