# ADR-0027: Import pipeline on the backend, anchored on postings; tiered categorization

This record decides how statements, alerts and files become ledger entries, and how open slots are categorized.

- **Status:** Accepted
- **Date:** 2026-10-24
- **Deciders:** owner
- **Area:** import

## Context

The legacy import overwrote the cash leg of investment rows during autocategorize, never matched entries it had not created, committed the same file twice, dropped rows silently, lost tags and links, and had six converters each inventing ids (review:12 L4-01 … L4-15).

## Decision

(owner, 2026-10-24)
- **Principles:** the statement is the book of record for its account; every line is one **anchor posting** on a known Assets or Liabilities account, the other side an **open slot**; nothing is silently dropped, guessed or defaulted (every row lands in a bucket with counts shown, INV-14); re-import is idempotent by construction, enforced at commit; pure core, thin shell.
- **Pipeline on the backend** (`importing/`): read → adapt → normalize → resolve account → reconcile → match → suggest. One tabular reader on the kernel parsers. The frontend reviews and edits **Drafts** (one Draft contract, generated to TS; transfer pairs have two anchors (withdrawn by the amendment of 2026-12-09: one anchor per Draft, never merged); statement-sourced fields are read-only).
- **Matching is posting-level** on the anchor account, whatever created the ledger entry: a versioned idempotency key per anchor (no account name in it), a date window, extracted references (UPI/IMPS/NEFT), and one-to-one assignment. Outcomes: duplicate, transfer-counterpart, settle-pending. Matching runs at parse and again at commit; duplicates are skipped and reported, with an explicit override (`~dup<n>`).
- **Commit** re-matches against the current ledger version, builds entries with the domain builders (meta from the ADR-0026 contract only), and writes through the write contract (ADR-0008). Import sessions spill to `local/<key>/import-sessions/` and are deleted on commit, discard or after N days.
- **Categorization, in tiers, each suggestion showing its tier:** (1) the user's explicit rules; (2) **merchant memory**, derived from the ledger itself (no new store), keyed by a per-source merchant key such as the UPI VPA, and taught by one confirmation: a consistent merchant fills the slot, a mixed merchant offers ranked one-click choices and stays open, "always ask" is available; (3) fuzzy merchant match; (4) an ML model chosen by evaluation, with channel tokens as stopwords, direction and amount features, batch prediction and a model cached per ledger version; (5) optional AI suggestion when allowed; (6) otherwise the slot stays open. Only open slots are suggestion targets. A benchmark per tier and per source (including one-shot accuracy) is a T2 regression check.
- **Rules:** one tabular rule format for CSV and XLS, one atomic `RuleStore` write path (the AI uses it too), a reader that keeps existing user rule files working, typo checks warn first.
- **Email alerts:** status follows the transaction type: card alerts are authorizations (committed as `!` with an `auth` element, settled from the statement); Indian UPI/IMPS/NEFT alerts are final debits (`*`, linked by reference).
- **Foreign-currency card lines** stay in the card's currency; the original amount goes in `original`; if foreign units should show, the price goes on the expense leg, never on the card posting.
- **Bank identifiers live on the account's `open` directive** (`account_number`, `ofx-bank-id`). `ofx_mappings.yaml` is retired with a one-time, consented migration through the write contract. OFX account auto-create is removed; the source account is validated as open for the line's date range.
- Refunds go to the contra-expense by default (`Income:Refunds` is a Profile option).

## Alternatives considered and rejected

- **Parsing on the frontend with per-format converters** (legacy). Rejected: six converters, six id schemes.
- **Transaction-level fuzzy dedupe on `source_account`.** Rejected: blind to entries the importer did not create.
- **Reviving the content-hash tier.** Rejected (ADR-0026).
- **Strict "last account wins" merchant memory.** Rejected: big merchants are categorized by what was bought.

## Consequences

- Statement reconciliation is the same pipeline in reconcile mode (ADR-0028).
- Broker formats beyond CAS are deferred (ADR-0043).

## Amendment (2026-12-09, owner, in session): import never merges two statement lines (S0277)

Owner, on the Import design's review finding D7 (which date a transfer between two imported statements takes), verbatim: "For the cases where one account pays on one date, and it arrives into the other account on a later date, and more generally for transfers between accounts that are not all in the same date or in the same statement, my pattern is to use a holding account like Assets:Transfer, so that the dates for each account's transactions match its statements." Asked how Import should treat the two sides of a transfer, offered "Never merge (Recommended): each statement line is its own transaction on its own date; transfer accounts come from your categories (Assets:Transfer learned, never hardcoded); within one import a line that looks like the other half of a direct transfer is offered as a possible match, never registered twice. Amends ADR-0027.", the owner answered (verbatim): "Never merge (Recommended)".

- **Withdrawn:** "transfer pairs have two anchors" (the Pipeline bullet above). A Draft has exactly one anchor posting; import never merges two statement lines into one transaction.
- **Each statement line is its own transaction, on its own statement's date.** A transfer between two of your accounts is two lines in two statements, each registered on its own date against the account you choose as its category. With a holding account (for example `Assets:Transfer`), both sides are registered and the holding account returns to zero when both have arrived.
- **Transfer accounts come from categories**, through the tiers above ("last time this merchant went to …" and the classifier learn a holding account from your own ledger); no account name is built in (INV-15).
- **Within one import**, a line that is the other half of a direct transfer (its account is another line's category, with the opposite amount inside the window) or the same line in an overlapping file is offered as a match and left out by default, so it is never registered twice; the user can still import it. Against the ledger, the "transfer-counterpart" outcome above is unchanged: a line matching a non-anchor posting of an entry whose other leg carries another account's `import-key` is left out by default.
- **Not changed:** matching stays posting-level on the anchor account; the outcomes stay duplicate, transfer-counterpart and settle-pending.

## Amendment (2026-12-17): email alerts always posted; a reference alone is not an exact match
Recorded from the email import design (`design/specs/verticals/A-email-import.md`; its technical review T1; the joint read with A-import and A-accounts, H4). The owner's answers it carries, verbatim: Q2, "Always posted. But I'm assuming that the reader can independently toggle the flag of each transaction during the import?"; Q10, "Drop pending half (Recommended)"; Q12, "I'd go with read the reference now. But note that reading the reference is not always foolproof." The orchestrator's reading of Q12, told to the owner on 2026-12-15 with no objection: a shared reference is a strong hint; the date and the amount must still agree, otherwise a pair to check; never a silent merge.
- **Withdrawn:** the "Email alerts" bullet above (card alerts committed as `!` with an `auth` element and settled from the statement). **Email alerts are always posted** (`*`), whatever their type; no `auth` element is written; a hold the user wants shown as not final is flagged `!` by hand in the import's review (Q2). CAP-IMP-FX-PENDING's pending half is dropped (Q10); `settle-pending` stays an outcome for Reconcile.
- **Matching by a reference alone:** a match by a reference element alone (`upi`, `imps`, `neft`, `rrn`, with no shared `email` or `ofx` element) is exact only with the same signed amount and the date within the narrow window (`match_window_days`). Otherwise it is a possible duplicate in an import, and in Reconcile a pair to check: a different amount, or the same amount with the dates further apart than the narrow window (a different date). A reversal (the same reference, the opposite sign) is therefore never a duplicate. The rule is the matcher's one rule, for statement files, email alerts and Reconcile alike.
- **Not changed:** matching stays posting-level on the anchor account; exact matches by an `ofx`, `email` or `h` element, or a legacy key, keep the wide window; the outcomes stay duplicate, transfer-counterpart and settle-pending.
- References: A-email-import F-E11, B.7, B.11; A-import B.2 "Matching"; A-accounts B.3; ADR-0026 amendment of 2026-12-17.
- **Confirmed and recorded:** the owner confirmed this text, 2026-12-17: "Confirm all three (Recommended)" (with the ADR-0021, ADR-0026 and ADR-0027 amendments of the same day); appended by S1502 with the email import design.

## Amendment (2026-12-19): tier 1, your rules for categories, lives in Settings → Categories
Owner, 2026-12-19, in session, on the AI Assistant design's Q4 (where your rules for categories live), verbatim: "B, but if we are doing it anyway, I'm thinking might as well make it regex based, so power users have more power in specifying the rules, rather than simple payee->account." and then "C". On mock-up 2 (2026-12-19), the owner asked how "Always use this category for …" works and whether rules stop on the first match; the answers below were accepted with the mock-up ("Rest looks good.").
- **Tier 1, "the user's explicit rules"**, is a list in Settings → Categories, kept in `.finzytrack/categories.yaml` (the workspace's config, written through propose and apply with Undo, A-import I12).
- **Order:** the rules are tried top to bottom; the first that matches gives the category, and the suggestion says which ("· your rule 3"). Only a line no rule matches goes on to the next tiers. A new rule goes to the end of the list; the editor says when an earlier rule takes its matches first and offers to move it above.
- **Matching:** each rule matches the payee, the narration or either; by Contains (the default; any case, spaces trimmed) or by a regular expression, run on a linear-time engine (RE2), refusing by name what it lacks (back-references, look-around).
- **Use:** an existing account only (INV-15), never the uncategorised account named in Settings (it would undo what the rule is for); a rule naming an account that is not open is shown with its problem and skipped.
- **Checked before saving:** the editor shows the rule's matches among past transactions (the same engine and text as Suggest categories, on the backend), and where each is now.
- **A saved rule changes no past transaction**; it acts on the next Suggest categories. Recategorising past ones stays Transactions' bulk edit.
- **From a line:** "Always use this category for <payee>…" opens the editor prefilled (Payee contains the payee, Use the line's category), not saved.
- **Read by the categorizer** through a port that answers an empty list until the rules' store exists (L-assistant CR1), so the categorizer is built without waiting for it.
- References: `verticals/L-assistant.md` §A.3.1 Categories, CR1-CR3; A-import IC6, B.2 "Categorization", I9a; A-transactions Δ17.

## Amendment (2026-12-27, owner, in session): exact needs the same id, amount and date; one assignment over the import
Recorded by S1510 fix round 2 (the matcher's second fix round; the verifier's R2-1 to R2-7, the data-safety red team's
DR-1 to DR-10). The owner picked **"Stricter exact (Rec.)"**: "Recommended and Cleanest. One matching over all the
import's lines and the ledger together (no file order), so no line ever loses a flag. "Already in your ledger" needs the
same ID, the same amount AND the same date. Anything near (same amount within the window, ~dup keys, a changed ID scheme
with a payee that looks alike, i.e. v0.3's same-day rule) becomes a possible duplicate for you to review. Exact
candidates are never cut by the 16-candidate bound, and legacy source_account is checked against the entry's real legs.
Cost: a bank re-sending a line weeks later with a new date asks for one review click instead of being skipped. About
1.5 agent days, then a fresh verifier and both red teams. Recommended because it removes every silent outcome found,
not just these four." (Rejected: "Fix the four", "Ledger only for now".)
- **Exact** (an `ofx`, `email`, `h` element, a legacy key, or a reference alone) needs the same element without `~dup`,
  the same signed amount and the same date; the amendment of 2026-12-17's "the date within the narrow window" for a
  reference alone, and its "keep the wide window" for the other elements, now name where a shared id is a **possible
  duplicate** (another amount or another date within 30 days), never where it is exact.
- **Possible** also when two lines carry different ids of one kind on the same date with the same amount and payees
  alike (`payee_alike`), and a line left without a pair that had a candidate is a possible duplicate all the same.
- **One assignment** over the import's lines and the ledger together, its answer independent of the order the files were
  added (A-import B.2 "Matching" and its As built).
- **Every match is flagged, none decided** (same day, S1510 fix round 3). Asked (2026-12-27, question dialog): "Import matcher (S1510): your "Stricter exact" pick said "already in your ledger" needs the same ID, amount AND date. Earlier you had confirmed (2026-12-17, ADR-0027) that a match on a bank reference alone (UPI, IMPS, NEFT, RRN, with no shared OFX or email ID) is exact on the same amount within the narrow window (default 3 days). The agent applied your newer rule to bank references too: an email alert dated a day away from its statement line now asks you to review it, instead of being skipped automatically. Should that stand?" The owner's answer: **"Same date for all (Rec.)"**. Asked (same dialog): "Import matcher (S1510): a transfer between your own accounts, e.g. checking to savings, is today left out automatically as "the other half of a transfer" when the same amount appears within the narrow window (3 days) on the other account and that other leg carries an import key. Your "anything near becomes a possible duplicate" could be read to cover this. No reviewer found harm. Should it change?" The owner's answer (verbatim, as recorded): "I'm concerned by what you mean when you said "..inspect out automatically". I hope the import isn't trying to guess things and leave out transactions.. if yes, we need to first talk about that. My view is that import should raise for review its findings, not automatically discard anything". The orchestrator explained that exact matches ("Already in your ledger", "Already in this import") and transfer halves then started unticked (left out of the save by default, visible, re-tickable, reported in the toast), and offered: A "Flag everything, decide nothing (Recommended, Cleanest): every match is a flagged row with its evidence; nothing starts unticked; Save waits until each flagged row is decided; one button per group (e.g. "Leave out all 37 already in your ledger") keeps re-importing an overlapping statement to one click; never save a line twice still holds because Save can't pass an undecided match"; B "pre-decide only exact repeats"; C "keep the design". The owner answered: **"1. A"**. So a bank reference alone is exact only on the same date like every id; the transfer counterpart (T11) and the other half of a direct transfer stay outcomes the matcher finds, and, like every exact match, they are flagged for the user's decision, never left out by default; Save waits until each flagged line is decided (BL-1542), which is what keeps a line from being saved twice.
- **Copies first; every candidate of the amount** (same day, S1510 fix round 4). Asked (2026-12-27, question dialog): "Import matcher (S1510), fourth round: everything is now flagged and nothing is silent, but with two overlapping statements in one import the flags can chain. The 03-10 coffee's "already in this import" copy points at a line that is itself flagged "possible duplicate" of the 03-08 coffee. If you then press "Leave out all already in this import" and confirm the possible duplicates, real coffees are lost (in the red team's example, 1 of 4 survives). This happens whenever two overlapping statements in one import share an amount within 3 days. How should it be fixed?" The owner's answer: **"Group copies first (Rec.)"**, whose option text was: "First group the exact copies of one bank line across files into one transaction, kept once with its copies flagged against it. Then look for possible duplicates only between those groups and the ledger, so a possible flag never points at a line that is itself a copy. Removes the chain at its root." Asked (same dialog): "Your "Stricter exact" rule flags lines with DIFFERENT bank IDs only on the same day with payees at least 80% alike (v0.3's rule). So when a bank changes its ID scheme, a line dated a day off from its ledger twin, or with a reworded payee ("POS 4411 SWIGGY" vs "UPI/SWIGGY/BLR"), comes in as new with no flag, and could be saved twice. Should every same-amount candidate within the 3-day window be flagged, whatever the IDs and payee?" The owner's answer: **"Flag them all (Rec.)"**: "Any line with a same-amount candidate within the window gets a possible-duplicate flag, whatever its ID or payee. More review clicks on busy days with repeated amounts (each a one-click "keep"), never a silent double save." So the exact copies of one bank line in an import's files are one group matched once, and the same amount within the narrow window is a possible duplicate whatever the ids and payees.
- **Not changed:** the outcomes the matcher finds (duplicate, transfer counterpart, settle-pending).

## References

review:12 §1, §2, §3, §6; review:28 §4.1; review:19 §4 Q5; ADR-0008, ADR-0026, ADR-0028, ADR-0043; INV-14, INV-15; `design/specs/verticals/A-import.md` (D7).
