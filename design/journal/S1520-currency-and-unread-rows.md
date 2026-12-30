# S1520: which currency an import takes when the account lists none, and unread rows in the Balance column's check

## Brief
Two rows left by S1518: BL-1564 (its red team's RT-2) and BL-1563 (beside its verifier's V1).

- **Policy question** (PROCESS.md §3.1).
  1. *Setups:* an account whose `open` lists no currencies is common (Beancount asks for none). A file with a row that cannot be read is common too. A currency code neither the ledger nor ISO 4217 knows is rare, and the owner's policy refuses it.
  2. *History:* the statement check had four fix rounds in S1500 (`S1500-import-parse-ofx-statement-check.md`), which is why this slice adds no reading of a day: it takes days out of the comparison. The anchor check had none of its own.
  3. *What a rule could infer, and the stated fact it acts on instead:*

  | # | The guess | The stated fact acted on instead |
  |---|---|---|
  | C1 | `eur`, `EUR` with a space or an invisible character is EUR | Nothing is trimmed, folded or normalised: a code is taken only when it is exactly one the ledger has or one of ISO 4217's |
  | C2 | A text that looks like a code is one | Its look is never read. Known, or refused |
  | C3 | A code in the staged import, or in the session of another file, is in the books | Only the ledger's mirror is asked |
  | C4 | A refused code meant the account's or the ledger's main currency | Nothing is put in its place; the call is refused and says what to do |
  | U1 | An unread row's amount is zero, so the next balance judges the lines beside it | Its amount is not known: a day it can touch is compared with nothing |
  | U2 | An unread row belongs to the day after it, or to the day before it | Its date is not known. The file states only its place, so it can be a line of either day beside it, and neither is compared |
  | U3 | The last balance read on a day beside an unread row is that day's end | The unread row may be the day's last. The balance before the next day is not known, so that day is not compared either; the check goes on from its end |
  | U4 | The opening is the first stated balance less the lines read before it | Not when an unread row can stand among them: no opening is given. One the file states on a row of its own is kept |

  No inference is kept.
- **Goal:** an import refuses at once a currency its save would refuse, and its Balance column's check never calls right signs reversed, or reversed ones right, because of a row nobody could read.
- **Owner's words:** asked on 2026-12-30: "Which currency codes should an import accept when the account doesn't list its currencies? ... A. Only codes already in your books or on the official ISO currency list (recommended): anything else is refused straight away. An unusual code, such as reward points, would have to be in your books first. B. Ask the accounting engine each time ... C. Leave it as it is: bad codes are only caught when you save." Answer: "A and A" (the first A is this question's). The standing rule: never infer what the data does not state.
- **Vertical design:** A-import B.2, "The statement check", the anchor check ("As built (S1500)", "As built (S1509)", "As built (S1518)").
- **Implements:** ADR-0025 (the money codes' list), ADR-0028, ADR-0033; EP-23 (the currency grammar stays the engine's).
- **Capabilities:** CAP-IMP-ANCHOR-CHECK, CAP-RECON-IMPORT-CHECK.
- **Invariants touched:** INV-06, INV-09, INV-14.
- **Kind and weight:** product code (shipped); Full: money and text from outside, and a finance verdict (which signs are told as right). Mutants.
- **Write path:** none: no ledger byte. A refused call stages nothing.
- **Dependencies added:** none. **Boards:** none (no screen).
- **Not here:** the save (I8), which must hold the same checks: noted in I8's row of A-import B.7.
- **Acceptance tests:** `backend/tests/importing/test_import_currency.py` (every path that reaches the anchor check) and `backend/tests/importing/test_statement.py` ("unread rows"). *Must not pass:* `eur` or `EUR` with anything around or in it; a code only the staged import has; a refusal quoting the code; a refused call leaving a file; the row's example told as `sign_reversed` with the right signs, or as agreeing with the reversed ones; the same with the unread row after the day, or one day further on.
- **Neighbours:** an `open` that lists currencies (unchanged); one that lists none with a historic code; a rule's own currency overridden by the call; a file listed newest first; two unread rows together; an unread row first, last, inside a day, beside a balance-only row, among days with empty balance cells; a million unread rows (memory).
- **Expected doc impact:** A-import B.2 and B.7; `capabilities.toml`; contracts and the generated client; the backlog.
- **Open questions:** none.
