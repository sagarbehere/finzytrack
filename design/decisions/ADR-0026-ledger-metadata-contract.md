# ADR-0026: The ledger metadata contract; one import identity key; optional cleanup

This record decides which metadata keys v0.4 writes into ledgers, how entries are identified without stored ids, and which legacy keys it keeps reading.

- **Status:** Accepted
- **Date:** 2026-10-24
- **Deciders:** owner
- **Area:** ledger format, import

## Context

Every transaction the legacy app creates carries three machinery lines (`id`, `content_hash`, `source_account`). `content_hash` never deduplicated anything, is never recomputed on edit, and changes on a rename. Other keys leak tool internals into the books. The import design, as first written, would have added up to eight more keys per imported entry. Established tools (beangulp, smart_importer, Fava) write no ids; beancount-import writes provenance on the matched posting.

## Decision

(owner, 2026-10-24)
- **App-written keys, the whole list.** Entry meta is built from this list only, never from client-supplied meta:
  - `import-key` on **every anchor posting** of an imported line (never on the transaction): a space-separated set of elements `v<N>:<kind>:<ref>[~dup<n>]`. Kinds: `ofx`, `upi`/`imps`/`neft`/`rrn`, `brk`, `email` (a hash of the Message-ID), `emailh` (an email without one: a hash of its content; note of 2026-12-28 below), `auth`, `cas`, `h` (content fallback, no account in the hash). Refs outside `[A-Za-z0-9._/-]` are hashed. Elements are appended (link, settle, confirmed duplicate), never recomputed or reordered;
  - `txn-date` (transaction, a date) when it differs from the posting date;
  - `original` (anchor posting, an Amount) for a foreign-currency line;
  - `statement-amount` (anchor posting, an Amount) when the user overrides a statement amount;
  - `memo` (transaction) when it differs from the narration, or when the committed payee differs from the statement's raw description.
- **Not written any more:** `id`, `content_hash`, `source_account`, `external_id`, `external_id_type`, `source_rule`, **`status`**, **`import-batch`**, `import-key-override`, the `stmt_*` keys, `advisor`, and the `custom "statement-import"` record.
- **Pending is derived:** pending ⇔ flag `!` ∧ every element of the anchor's `import-key` is of kind `auth`. Settling appends the statement element and sets `*`.
- **Format:** keys are **kebab-case**. The unreleased snake_case vocabulary is renamed now (`interest-rate`, `maturity-date`, `interest-account`, `dividend-of`, `fetch-symbol`, `issue-date`); released snake_case keys (`account_number`, `ifsc_code`, `swift_bic`) stay. Values are written typed (dates, Amounts) and read tolerantly. Key names never carry a version; computed values do (`v1:`). No brand prefix. The contract version lives in `design/`, not in the ledger.
- **Identity without stored ids:** `TransactionId` = legacy `id`/`transaction_id` if present, else `k:` + the first `import-key` element, else the content fallback hash + ordinal. Every mutating request carries `(TransactionId, entry_hash)` and is refused on mismatch; re-planning re-resolves through a fresh mirror; write responses return an old→new id map; undo journals store canonical entry text, not ids.
- **Read forever (INV-21):** every key a released version wrote that a v0.4 reader needs (the id scheme, `external_id`/`external_id_type`/`ofx_id` for exact matching, `source_account` for fallback ids and the mirror's source-account column, transaction-level `ofx_memo` as an alias of `memo`, every `import-key` version, the released vocabulary). Every other key passes through untouched.
- **Price symbol:** read both `fetch-symbol` and bean-price's `price:`; write only `fetch-symbol`.
- **Bank account key:** the released `account_number` on the `open` directive (plus `ofx-bank-id` for the OFX bank id).
- **Optional, consented cleanup migration** (Settings; never the default): rewrite legacy refs into posting-level `import-key` first, then remove machinery keys, rename the snake_case vocabulary, and optionally remove legacy ids (off by default). Line-level edits through the write contract, a preview with samples, a backup, idempotent, and a fail-closed proof that every exact-match key survives.

## Alternatives considered and rejected

- **Keep writing `id`.** Rejected: it is what lets a whole-entry replace overwrite a concurrent Fava edit, and the content address plus `entry_hash` is safer.
- **`import-key` plus `external_id` plus a kind key.** Rejected: the same fact twice.
- **`import-batch` for later undo.** Rejected: tool state in the ledger; undo comes from the D1 undo journal, and a late removal selects by `import-key` and date.
- **A stored `status` key.** Rejected: derivable, and a generic name invites collisions.
- **A brand prefix (`ft-…`).** Rejected: it would lock the books to one tool.

## Consequences

- Entries v0.4 creates are read-only to the legacy app (no legacy `id`).
- Which documented mirror columns (`transaction_content_hash`, `source_account`) the `r_*` views keep is decided in a later view-surface ADR.

## References

review:28 §3, §4, §5, §6; review:12 §2, §3 Q1–Q3; review:D1 §12.6 (M28 class); ADR-0014, ADR-0027, ADR-0028; INV-17, INV-21.

## Amendment (2026-12-11): several OFX ids on one account
Owner, on the Accounts design's joint review (`design/specs/verticals/A-accounts.md`, Reviews, JA-13), verbatim: "Several ids allowed (Recommended)" ("an account may hold several OFX ids; Import offers 'add as another id'").

- The bank account key `ofx-bank-id` on an `open` directive holds **a set of OFX account ids**, written as one string of ids separated by single spaces (as `import-key`'s elements are); an existing single value is a set of one.
- Readers treat an id as present when it is one of the elements. Writers append an id, remove one only on the user's request, and never reorder the others (`account.edit`: "an `ofx-bank-id` set appended to or reduced by exactly the listed ids").
- One id may stand on at most one account, so Import's detection stays unambiguous; an id another account holds is refused (`ACCOUNT_META_CONFLICT {why: taken_by}`).
- `account_number` stays single-valued.
- CAP-IMP-OFX-DETECT's "remember this bank account" adds an id to the set ("Add as another id") instead of refusing when the account already holds a different one.

## Amendment (2026-12-15): the Investments design's keys (S0339)
Recorded from the Investments design (`design/specs/verticals/I-investments.md`, "Neighbour and record changes"; committed by S0339), each item with the owner's answer it carries (verbatim in that design's Reviews):
1. **`dividend-of` may stand on a transaction** (a commodity code: the holding a dividend, reinvestment or interest came from; it takes precedence over the Income account's `dividend-of`). Owner, 2026-12-13, IQ5: "Tag on the transaction (Recommended)".
2. **`interest-rate` is written as a plain number**, percent a year (`interest-rate: 7.10`); text values already written ("4.50%") are read and kept until edited. Owner, 2026-12-13, IQ10 (taken as recommended: "Yes"). Restated as **a must-land item for every writer**: Accounts' AC3 maps its `percent` kind to a number (I-investments [JR2-J2], [JR2-T10]; BL-0647).
3. **Facts on `open`** (owner, 2026-12-13: "Facts in ledger, defaults local (Recommended)"): `folio` (the CAS folio whose funds this account holds; several separated by single spaces, as `ofx-bank-id`), `cash-position` (a commodity the broker's statement lists as cash, e.g. a money-market core fund), `paid-into` (the account a deposit's interest lands in), and `renewed-from` (the deposit term this one renews; owner, IQ9: "New account per term (Recommended)"). Fee treatment and DRIP display are form defaults on this computer, **not** ledger keys.
4. **`source` on prices Finzytrack writes**: `"yahoo"`, `"amfi"`, `"ibond"`, and `"statement"` for a price read from a CAS (owner, 2026-12-14: "Yes"); a price without it was typed. Precedence for one commodity, quote and day: typed > statement > fetched; a price in a ledger file is never touched.
5. `brk` is also written for a reference typed in Investments' Record…, **on the event's anchor posting** like every `import-key` element (never on the transaction).
6. **`institution` on `open`** (owner, 2026-12-13, picking grouping by an `institution` fact, and on the mock-up v3 review, D1: "As recommended", the stated fact only): the text name of where the account is held and who sends its statement (a broker, fund house or bank; one name per statement received). An account without one takes the nearest account above it that has one. Investments groups holdings by it and by nothing else (no fallback, never a name, never an assumed brokerage layout). A parent with no `open` may be given one, dated its earliest descendant, carrying only this key, with a comment line above it.
7. The lot label **"valued at statement"** (Beancount's own lot label, no key) marks a starting lot whose cost is the statement's value (owner, 2026-12-13, OQ-1: "For OQ-1, let's go with (B)").
8. **`deposit` on a transaction** (an account: the deposit an interest payment or a maturity came from; written bare, like `paid-into`). A deposit's interest is attributed by it alone; a line without it, or whose value does not name an account whose `open` carries `account-type` cd or bond, reads "not linked". Owner, 2026-12-14: "Yes, go with (b)", and "1,3, and 4 are fine as recommended."
9. **`starting-holdings` on a transaction** (a date: the units held at the end of that day): Bring in holdings' starting transaction, or a history's opening lot; read by the yearly-return rule, by Correct cost… and by Add history, which replaces such a lot. Owner, 2026-12-14: "Yes, go with (a)".
10. **`demat-account` on `open`** (text: a demat account's number, by which a demat CAS finds the account; shown masked). Owner, 2026-12-14: "Yes, accept all seven as written."
11. **The `import-key` references are defined and frozen**: `v1:brk:<ref>`, the reference as typed, trimmed, inner spaces collapsed to one, case kept; `v1:cas:<folio>:<isin or scheme code>:<date>:<kind>:<units>:<amount>`, the folio's digits, units and amount as printed with separators removed, `kind` one of `purchase`, `redemption`, `switch_in`, `switch_out`, `idcw_paid`, `idcw_reinvest`, `stamp`, `stt`, `tds`. Frozen by test vectors; a change is a `v2` (I-investments [JR2-T15]).
12. **When Add history's `remove_start` removes the anchor posting**, its `import-key` moves only onto another holding posting of the transaction, never an Equity or cash posting; with none left the transaction is deleted (I-investments [JR2-T14]).
13. `payee` is written on every Investments event (I-investments [JR2-J11]); with `beancount.plugins.onecommodity` loaded, an account Finzytrack opens to hold several commodities gets `onecommodity: FALSE` (the plugin's own exemption).

## Amendment (2026-12-17): the `email` element, `~dup` numbering, and which element comes first
Recorded from the email import design (`design/specs/verticals/A-email-import.md`, B.2, B.4 `keys.py`; its technical review T2, T6, T30; the joint read with A-import, H2, M4). The owner's answers it carries, verbatim: Q2, "Always posted. But I'm assuming that the reader can independently toggle the flag of each transaction during the import?"; Q10, "Drop pending half (Recommended)"; Q12, "I'd go with read the reference now. But note that reading the reference is not always foolproof." Items 1, 2 and 4 are technical (the review and the joint read); the owner confirms them with this text.
1. **The `email` element is frozen** (as item 11 of the amendment of 2026-12-15 froze `brk` and `cas`): `v1:email:` and the first 32 hex digits of SHA-256 over `mid:` and the Message-ID's bytes without its angle brackets and surrounding space; with no Message-ID, over `raw:`, the raw `From` and `Date:` header bytes and the SHA-256 of the raw body bytes (never the extracted text). Frozen by test vectors; a change is a `v2`, read beside `v1` forever (INV-21). A stored email key is never recomputed: reading a kept copy again keeps it.
2. **`~dup<n>` also numbers a second transaction from one source item** (an email holding several transactions), as it numbers a line kept beside an exact match. n is the lowest number of 2 or more that no element with that base holds in the ledger or in the import; elements are compared with their suffix (`email:X~dup2` is not `email:X`).
3. **The first element of an imported line is unique to the line**: `ofx:<FITID>`, `email:<…>` or `h:<hash>`. A bank payment reference read from the line (`upi`, `imps`, `neft`, `rrn`) is appended after it and is never first, so a debit and its reversal that carry one reference never share a `k:` id (Q12: a reference is not always foolproof). Investments' `brk` and `cas` keep their own rule. This holds for statement files as for email alerts.
4. **Not a format change:** every element's form stays as frozen (`v1`); item 3 decides only which elements a line gets and their order at the first write. Readers treat the elements as a set and take `TransactionId` from whatever element is first, so an entry already written keeps its id. Elements are still only appended (a link appends the line's elements in the line's order), never recomputed or reordered.
5. **No `auth` element is written for email alerts** (Q2, Q10): alerts are always posted. The derived pending rule above is unchanged.
- **Note (2026-12-27, S1512, EM1): the exact bytes of item 1**, frozen by `backend/tests/importing/email/test_email_element.py`'s vectors (computed with `shasum`, not by the code): the header block ends at its first empty line and the body is every byte after it; a line starting with a space or tab continues the field above; a name is the bytes before the first colon, matched without regard to ASCII case; the first field of a name counts. A value is unfolded (every CR and LF removed) and stripped of spaces and tabs at both ends; the Message-ID then loses one pair of enclosing angle brackets, and an empty result counts as no Message-ID. With one: SHA-256 over `mid:` + the value. Without: SHA-256 over `raw:` + From + LF + Date + LF + the lowercase hex SHA-256 of the body bytes (a missing header is empty). The element is `v1:email:` + the first 32 lowercase hex digits. Code: `app.importing.email.core.keys`.
- **Note (2026-12-28, S1512 fix round 4): the fallback of item 1 is its own kind, `emailh`.** An email without a Message-ID (or with an empty one) gets `v1:emailh:` + the first 32 lowercase hex digits of the same SHA-256 the note above defines (`raw:` + From + LF + Date + LF + the body's hex digest); an email with one keeps `v1:email:`. Why: the fallback is a key Finzytrack makes from the content, a guess at the email's identity, not an id the sender gave, and the owner's answer for the import matcher (S1510 fix round 6, "Bank IDs only") lets only bank-given kinds make two lines identical; under `email` the guess would count as one. The matcher's list (`app.domain.match.BANK_KINDS` on lane/import's S1510: `ofx`, `email`, `upi`, `imps`, `neft`, `rrn`) holds `email` and never `emailh`, so the two slices agree when they merge. Item 3's "first element unique to the line" counts `emailh` as it counts `email`. Changed before any release or pushed branch carried an `email` fallback, so no stored element is reread under another kind (INV-21); the vectors in `test_email_element.py` were updated (the same digests, the new prefix). **Approved by the owner** (2026-12-28, S1512 fix round 5, question dialog, S1512 Q8 in A-email-import's Reviews): "Approve 'emailh' (Rec.)": "Cheapest and Cleanest. Lines keyed this way are always decided by you one by one, like CSV lines. Nothing stored changes. Mails without a Message-ID are rare." (Rejected: "Keep one 'email' kind".)
- **Note (2026-12-28, S1512 Q9): the `email` element also tells the fetch that an email is already imported.** The owner's answer, verbatim: "Skip the same email (Rec.)" ("An email whose Message-ID is already in your ledger, or already in this import, is not read again. ... It acts on a stated fact, the same message, never on look-alike content. Emails without a Message-ID ('emailh') are always shown for you to decide."). An email whose element `v1:email:<…>` (exactly, without `~dup<n>`) is an `import-key` element of any posting, or is held by a line or row of the open import, is not read again; an `emailh` element never skips an email. Nothing written changes: the element's bytes and kinds stay as above (A-email-import B.7 "The same email is not read again"; BL-1549).
- References: A-email-import B.2, B.4, B.11 item 8; A-import B.2 "The import key"; ADR-0027 amendment of 2026-12-17.
- **Confirmed and recorded:** the owner confirmed this text, 2026-12-17: "Confirm all three (Recommended)" (with the ADR-0021, ADR-0026 and ADR-0027 amendments of the same day); appended by S1502 with the email import design.

## Note (2026-12-27): `~dup` at parse (S1510 fix round 2)
No change to this ADR's text; how item 2 of the amendment of 2026-12-17 is built. A FITID one statement file gives to
several lines is plain on its first line and `~dup<n>` on each later one, n the lowest of 2 or more that no element
"held in the ledger or in the import" holds: at parse, the anchor account's postings the matcher reads (30 days around
each line) and the import's lines; revalidation checks it again against the whole ledger (BL-1529). An element with a
`~dup<n>` never makes an exact match (owner, 2026-12-27: "Stricter exact (Rec.)", ADR-0027's amendment of that day),
so a number changes which element a kept line is written with, never which line is left out. Since S1510 fix round 5
("Show, don't pair (Rec.)") an element with `~dup<n>` is never a shared id at all, and a plain id the call sees with a
`~dup<n>` is one the bank repeats, so it is never `identical` evidence.

## Amendment (2026-12-30): `cash-position` marks investment cash (S3003, BL-3003)
The owner, asked whether a money account under an institution that also holds a brokerage is investment cash, answered option A: "Only if you mark it as cash for investments (recommended): everyday money never shows up among your holdings by mistake, but you'd have to mark real brokerage cash accounts once". No new key: `cash-position` (amendment of 2026-12-15, item 3) already names "a commodity the broker's statement lists as cash", and a currency is such a commodity. So:
1. An account holding only money is investment cash exactly when its own `open` carries `cash-position`; for plain brokerage cash its value is the currency (`cash-position: USD`), for a sweep fund the fund, as before.
2. A cash account Finzytrack opens at a broker carries it.

## Amendment (2026-12-30, the second): `cash-position` is a list, and the only mark (S3003 fix round 2, BL-3003)
The owner's answers, each option A. On money in an account that also holds securities: "No, only with the mark (recommended): one simple rule. You'd mark each brokerage account once, and unmarked money is listed." On an account whose dollars and money market fund are both cash: "Allow a list, such as `cash-position: "USD SPAXX"` (recommended): you can remove one without losing the other." This replaces item 1 of the amendment above:
1. `cash-position` holds one commodity code or several separated by single spaces, as `folio` and `ofx-bank-id`: a bare code (`cash-position: USD`) or a text (`"USD SPAXX"`).
2. Exactly the commodities it names are the account's investment cash, whatever else the account holds. Money it does not name is not investment cash; Investments names it to the user at every institution it lists, except in accounts whose `account-type` is checking or savings (owner, 2026-12-30: "All unmarked money at any institution shown there, except accounts you've marked as checking or savings (recommended)").
3. A value that is not a list of commodity codes (`FALSE`, `"no"`, an amount) marks nothing. `TRUE`, `FALSE` and `NULL` are never codes (Beancount reads them as values).
4. A writer adds a code to the list or removes one, and leaves the others.
