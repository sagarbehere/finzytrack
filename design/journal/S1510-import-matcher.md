# S1510: The import matcher, part 1 (A-import I5: keys, the matcher core, matching at parse)

## Brief
- **Goal:** A-import slice I5, the matcher, first part. Every line `import.parse_file` reads is checked against the
  ledger and against the import's earlier files before it is staged: a line already in your ledger (the same import
  key, OFX id or legacy id) or the other half of a transfer already there is marked and left out by default; a line with
  the same amount a few days from a ledger line is marked "possible duplicate" and needs review; the same for a line
  that an earlier file of the same import already holds. Each draft carries the import keys `import.commit` (I7) will
  write. The matcher is a pure domain module that Reconcile (A-accounts RC3b) and Investments call with a mode.
- **The split** (I5 is 4-5 agent days; the dispatch asks for a split when over two): **this slice (part 1)** builds the
  frozen v1 keys (T19), the pure matcher (`app.domain.match`: exact by element, the wide and narrow windows (T20), the
  reference-only rule, the transfer counterpart (T11), one-to-one assignment, the within-session rules (T1), the
  thresholds as rule keys and the mode `import` | `reconcile` (JA-16, JB-18, JA-5)), the mirror's candidate read, and
  matching **at parse** (against the ledger, then against the import's earlier files of the same account). **Part 2,
  BL-1529** (filed by this slice): revalidation on a ledger version change and on a category edit (the edit is I6's
  `drafts.update`, so the cross-account "direct transfer" pair within one import, which needs a category, is wired
  there; the core already decides it here), the "left out whatever its earlier decision" rule, and JB-10 (a draft whose
  category or anchor account is no longer open). The status filter on `drafts.list` stays BL-1503 (not in scope).
- **Vertical design:** `design/specs/verticals/A-import.md`: Part A "Finance meaning" (Already in your ledger /
  possible duplicate; Transfers), Flow 1 step 3, Flow 2 (overlapping files, direct transfer), B.2 "The Draft", "The
  import key", "Matching" (with JA-16, JB-18, JA-5, the reference-only rule of A-email-import H4), B.7 row I5, B.8 IR5;
  `A-accounts.md` B.3 "Matching" 1 (Reconcile's use of the mode; on `lane/accounts`).
- **Implements:** ADR-0026 (the `import-key` element set; legacy exact refs read forever), ADR-0027 and its amendments
  of 2026-12-09 (never merge; transfer halves within one import) and 2026-12-17 (a reference alone), ADR-0028 (reconcile
  is a mode of the same matcher; one-to-one), ADR-0077 (the matcher is a domain calculation, `app/domain/match.py`,
  BL-0639 A-8).
- **Capabilities:** CAP-IMP-DEDUPE (part), CAP-IMP-TRANSFER-PAIR (part); review rows L4-05 (posting-level, every
  writer), L4.M8 (no account in the key), backlog I5 (the legacy content hash tolerated, never matched).
- **Invariants touched:** INV-21 (the legacy exact refs `external_id`, `external_id_type`, `ofx_id` read by the
  matcher: its "planned" clause for CAP-IMP-DEDUPE becomes enforced for the matcher's read), INV-14 (no row dropped: a
  matched line stays a draft, marked), INV-09 (file and ledger text stays untrusted), INV-02 (exact `Decimal`), INV-23.
- **Kind / weight:** product code (shipped), backend / **Full** (it decides what is written: a line marked "already in
  your ledger" is left out of the save by default). Review row "Hardening an existing write path" (a new check on
  `import.commit`'s input), so the verifier, the data-safety red team when the verifier reports an (a) finding (the
  orchestrator may add it at once), mutants on every check (PROCESS.md §3 step 4).
- **Risk class / lane:** High / full (it decides which lines are saved).
- **The bytes it protects / the outcome it keeps truthful:** the user's ledger is not written twice with one statement
  line (a re-imported or overlapping file), and no line is left out that is not in the ledger: "already in your
  ledger" and "the other half of a transfer" must be true whenever they are said, since they are left out by default.
- **Which real setup needs this, and can a policy forbid the rest?** Every user who downloads overlapping statements
  (monthly files that overlap by a few days, a re-download) or types lines by hand and imports the statement later:
  the common path, not a rare setup. Nothing to forbid.
- **Has this mechanism or its family needed two or more fix rounds before?** The matcher is new. It is called inside
  `import.parse_file`, whose slices needed several rounds (S1500: 4 fix rounds; S1509: 3), on the reader and the
  session store, which this slice does not change (it adds fields to each draft and reads earlier drafts with the
  store's own page read). No policy question follows.

### Finance meaning of each match rule (worked examples; amounts in EUR, invented)
1. **The import key** (T19, frozen; ADR-0026): every line gets one element unique to it. An OFX line: `v1:ofx:<FITID>`
   (a FITID outside `[A-Za-z0-9._/-]` is hashed: decided below). Any other line: `v1:h:` and the first 16 hex digits of
   SHA-256 over `v1|<date>|<amount>|<currency>|<description>|<ordinal>`. Example: "2026-03-04, CORNER BAKERY, −12.50"
   in a CSV gives `v1|2026-03-04|-12.5|EUR|corner bakery|0`; the same row in next month's overlapping file gives the
   same key, so it is recognised; a second identical row in the same file (two coffees at 3.00 on one day) has ordinal
   1, so it is a different line. No account and no other column goes in: two rules for one bank that differ only in
   the memo or balance column give the same keys.
2. **Exact: already in your ledger.** A ledger posting on the statement's account whose `import-key` holds one of the
   line's elements, or whose transaction carries the legacy `ofx_id` or `external_id` (type OFX) equal to the line's
   OFX id, dated within 30 days of the line (the wide window: a bank may re-send a line weeks later). Left out by
   default. Example: March's OFX line F-1 (−12.50 on 03-04) was saved with `import-key: "v1:ofx:F-1"`; February-15 to
   March-15's overlapping file brings F-1 again: already in your ledger, not saved twice.
3. **A reference alone** (ADR-0027 amendment of 2026-12-17): a bank payment reference (`upi`, `imps`, `neft`, `rrn`)
   shared with no shared `ofx`, `email` or `h` element is exact only with the same signed amount and the date within
   the narrow window; otherwise a possible duplicate (reconcile mode: a pair to check). Example: a debit −500.00 and its
   reversal +500.00 carry one UPI reference: different signs, so never a duplicate.
4. **Possible duplicate.** A ledger posting on the account with the same amount and currency, dated within
   `match_window_days` (default 3) of the line, when no reference tells them apart (a posting whose own `ofx` or bank
   reference differs from the line's is a different line). Needs review; nothing is left out. Example: you typed
   "2026-03-04 Honda Financial Services −389.00" by hand; the statement's line of 03-04 for −389.00: possible
   duplicate, 0 days apart, payee 100% alike.
5. **Transfer counterpart** (T11). A posting on the account with no `import-key`, whose transaction's other leg carries
   another account's `import-key`, with the same amount, within the narrow window. Example: the savings statement was
   imported first and wrote `Assets:Bank:Savings +250.00 / Assets:Bank:Checking −250.00` (the key on the savings leg);
   the checking statement's "−250.00 TRANSFER TO SAVINGS" two days later is that transaction's checking leg: already
   in your ledger as the other half of a transfer, left out by default.
6. **One to one** (ADR-0028's rejected first-match pairing): two identical lines never both match one ledger posting.
   Exact pairs first, then the closest dates, then the most alike payees, then file order; and the most lines matched
   (two 10.00 lines on 03-04 and 03-06 with two 10.00 ledger postings on 03-02 and 03-05 are both possible
   duplicates, never one of them left unmarked because the first took the posting the second needed).
7. **Within the import** (T1): a line whose key an earlier file of the same account in this import already holds is
   "already in this import", left out; the same amount within the window is a possible duplicate against that file's
   line. (Across accounts, the direct transfer's other half, needs a category: part 2.)
8. **Payee likeness** ("91% alike"): the best of four `rapidfuzz` scores on the two payees in lower case (v0.3's own
   measure, inventory 8.3); only ranks candidates in import mode, and in reconcile mode a possible pair is a match
   ("Probably the same line") only when it is at least `payee_alike` (default 80).
9. **Mode** (JA-16, JB-18, JA-5): `import` gives exact, possible and transfer counterpart as above; `reconcile` gives a
   match for an exact or a transfer counterpart, a probable match for a possible pair whose payees are alike, a pair
   to check for a reference-only pair that fails the amount or date, and nothing for a possible pair whose payees are
   not alike (Reconcile's leftover pass takes it).

### Acceptance tests (each fails on the base `6a3e244b`: the module, the fields or the keys do not exist there)
- `backend/tests/domain/test_match_keys.py`: the `h:` vectors (frozen; description rules: NFKC, casefold, whitespace,
  payee else narration; the amount text; the ordinal); the `ofx:` element and its hashed form; element sets read from a
  ledger value (spaces, `~dup` compared with its suffix).
- `backend/tests/domain/test_match.py`: every rule above, each with its must-not-pass: a match on another account, in
  another currency, outside the wide window (exact) or the narrow window (possible); the legacy `content_hash` never
  matches; two different OFX ids never possible; a reference alone with the other sign or 4 days apart is not exact;
  one posting never matched twice; the most lines matched; reconcile mode's mapping; thresholds from the rule.
- `backend/tests/importing/test_parse_match.py`: `import.parse_file` end to end (HTTP and MCP): drafts carry `keys`
  and `status.match` (`against: ledger`), a possible adds `needs: review`, an exact adds none; an overlapping second
  file is matched `against: session`; the legacy `ofx_id` matches; a repeat answers the first answer; a matcher fault
  stages nothing; the rule's `match_window_days` and `payee_alike` are read.
- `backend/tests/importing/test_rule_model.py`: the two rule keys (defaults, ranges, refusals).

### Neighbours (PROCESS.md §3 step 2)
- **After an internal error:** a fault in the candidate read or the matcher raises before the store writes, so nothing
  is staged (`test_a_matcher_fault_stages_nothing`); a mirror that cannot be read is `MIRROR_UNAVAILABLE` as the
  anchor check's read is (same reader, same `_mirror`).
- **Stale or racing:** the candidates are read from the one generation the call pinned (`ctx.read().reader`, as the
  anchor check and `ledger_ends`), never kept between calls; the answer names that generation's `ledger_version`. A
  repeat of the request id answers the first answer (its first match statuses), even after the ledger changed
  (`test_a_repeat_keeps_its_first_matches`); revalidation is part 2. Two parse calls into one session are serialised by
  the session's queue (existing, `_parse_queue`), so the second sees the first's drafts
  (`test_an_overlapping_second_file_is_matched_within_the_import`). A stop is checked before the candidate read and
  before matching (`MIRROR_UNAVAILABLE {busy}`, as the reader's stop).
- **Keyboard only:** no screen in this slice (the comparison and ⌥J are I10's).
- **Shares:** the mirror reader of the call (one more query, a scan of the anchor's postings in the lines' dates ± 30
  days); the session store's page read (earlier sources of the same account only); no new thread, loop or wait.
  `import.drafts.list` answers the new fields unchanged in shape for the window and an AI caller (ledger payees are
  `Untrusted`, as every ledger text).
- **Must stay silent:** a line with no candidate keeps exactly the S1509 draft (needs a category only, `status.match`
  null; V-7); a ledger posting on another account (a sub-account included), in another currency, or of a pad (no file holds
  it) never matches; the legacy content hash never matches (backlog I5).

### Expected doc impact
- `A-import.md` B.2: "As built (S1510)" (the keys' exact forms, the candidate read, the outcomes in the Draft, the
  rule keys and their defaults, the stated limits); B.7 row I5 marked part 1 built, part 2 BL-1529.
- `capabilities.toml`: CAP-IMP-DEDUPE and CAP-IMP-TRANSFER-PAIR notes (part built; status stays `planned` until I8/I10).
- `INVARIANTS.md` INV-21: the matcher's read of the legacy exact refs moves from "planned" to the enforced list.
- `ARCHITECTURE.md` §10: `rapidfuzz` pinned (already listed at 3.14.6; re-checked: age and licence).
- No user docs (nothing visible until I10).

### Dependencies added
- `rapidfuzz==3.14.6` (MIT; ARCHITECTURE §10 and A-import B.6 name it): exact-pinned, at least 14 days old (`uv`'s
  `exclude-newer`), licence read from its wheel.

### Open questions
- None for the owner. The agent decisions below (the `ofx:` hashed form, the amount text in the `h:` hash, the ordinal
  base, the likeness threshold default and comparison) are format details ADR-0026 and T19 leave to the slice that
  freezes them, or thresholds the rubric leaves to agents; each is recorded with its reason and vectors.

## Decisions
- **The split** (agent, 2026-12-26): I5 is 4-5 agent days; part 1 here (keys, the pure matcher with every rule and
  both modes, the ledger read, matching at parse against the ledger and the import's earlier files); part 2 is BL-1529
  (revalidation on a ledger change and on a category edit, the direct-transfer pair wired with I6's category edit,
  JB-10). The core of the direct-transfer rule (`transfer_halves`) is built and tested here so part 2 only wires it.
- **The `ofx:` hashed form** (agent; ADR-0026 says "refs outside `[A-Za-z0-9._/-]` are hashed" without the digest):
  the first 32 hex digits of SHA-256 over the reference's UTF-8 bytes, the email element's length (ADR-0026 amendment
  of 2026-12-17, item 1). A raw FITID that is itself 32 hex digits cannot be confused with a hashed one except by a
  SHA-256 preimage. Frozen by vectors; no ledger holds one yet (no writer until I7). An empty reference is hashed too
  (the OFX reader gives none for an empty FITID, so the line takes an `h:` key).
- **The `h:` amount text and ordinal base** (agent; T19 says "a normalised Decimal" and "the ordinal counts identical
  rows"): plain digits with no exponent and no trailing zeros, `0` for any zero (`Decimal.normalize()` alone writes
  `1E+3`); the ordinal from 0, as the mirror's content-fallback ordinal (`ledger_engine.mirror.core.rows`).
  `-0.00` and `0.00` give one key.
- **"Two ids tell lines apart"** (agent, reading B.2 "possible: ... the reference is missing on one side" and Part A's
  "the same reference (OFX id, UPI reference)"): a possible duplicate is not offered when both sides carry an `ofx` or
  bank-reference element of one kind and they differ (two coffees with two FITIDs are two lines). An `h:` key never
  tells lines apart: the bank may change a line's text between downloads (a pending text replaced by the posted one).
- **Legacy keys belong to the `source_account`'s leg** (agent; inventory `keys.toml`: v0.2.x wrote `external_id` on
  the transaction with `source_account`): attributing them to every posting would make a v0.2.x-imported savings
  statement's FITID a "different id" on the checking leg of the same transfer and hide the transfer counterpart.
- **Exact by key needs no equal amount** (superseded in fix round 1 by the owner's "Same amount, else review (Rec.)") (design B.2 as written; v0.3 also required the amount for `external_id`). A
  FITID re-sent with another amount is a bank correction, which the OFX reader already refuses (`CORRECTACTION`).
- **One to one across the import's files at parse** (superseded in fix round 1: one assignment over the import, V-3): a ledger transaction an earlier file's line matched is not offered
  to a later file's line, which then finds that earlier line ("already in this import"), so two overlapping files never
  leave the same line twice as a mere possible duplicate the user could keep both of.
- **A maximum matching for possible pairs** (agent; superseded in fix round 1 by the rank-maximal matching, V-2): greedy by the design's order, then augmenting paths, since greedy
  alone can leave a line unmarked that has a candidate (rule 5's example); the exact tier is greedy only (its pairs
  share a key, so conflicts are only repeats of one key).
- **`payee_alike` default 80, at least** (agent; the rubric leaves thresholds to agents): v0.3's fuzzy threshold
  (`duplicate_detector.py`: "> 0.8" on the best of four scores); a whole percent rounded down, so the number shown
  ("79% alike") never says alike when the comparison does not.
- **`needs` keeps `category` on a line left out by default** (agent): `needs` states what the line lacks; whether it is
  left out is its match kind and, from I6, its decision. This keeps I6 from recomputing `needs` on ⌥K.
- **Response fields are required** (the OpenAPI export refuses server-side defaults): `keys` is always present and
  `status.match` is null when there is none, as `memo` and `reference` are.
- **One home per concept** (EP-23, the meta-test `concept_counters` at the first hand-off commit): the `h:` amount text
  goes through `app.domain.money.plain`; the element's kind is read by a pattern, not by splitting at `:` (which the
  counter reads as account grammar), and the days apart by `_apart`, not `abs` (read as a balance check); the kind's
  form is now `v<digits>:<kind>:` exactly.
- **Kept out of this slice:** a `basis` field on the Draft (the domain answers it; the contract's `kind` suffices for
  I10's words until the comparison needs it); `written_by` (optional in the contract; from the trail, I10).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- **Checks that accept, tag or refuse, each with its must-not-pass test** (`backend/tests/domain/test_match.py` unless
  named):
  - exact by a shared key element within 30 days → `test_a_shared_key_element_31_days_apart_is_no_match`,
    `test_a_posting_in_another_currency_never_matches`, `test_an_element_is_compared_with_its_dup_suffix`;
  - a bank reference alone → `test_a_reference_alone_otherwise_is_only_possible` (reversal, other amount, 4 days,
    20 days), `test_a_reversal_is_never_exact`;
  - possible within the narrow window → `test_one_day_past_the_narrow_window_is_no_match`,
    `test_another_amount_is_no_match`, `test_two_different_ids_of_one_kind_are_two_lines`,
    `test_a_legacy_id_that_differs_is_another_line_too`, `test_a_window_rule_key_is_used`;
  - transfer counterpart → `test_a_transfer_leg_otherwise_is_no_counterpart`, `test_a_keyed_leg_is_no_counterpart_but_may_be_possible`,
    `test_a_leg_with_no_keyed_other_leg_is_only_possible`; legacy attribution:
    `tests/importing/test_parse_match.py::test_a_legacy_key_of_another_account_marks_its_transfers_other_leg`;
  - one to one and maximal → `test_two_identical_lines_never_match_one_posting`, `test_as_many_lines_as_possible_are_matched`,
    the property `test_one_to_one_and_maximal` (against a brute-force maximum);
  - reconcile mode's alike threshold → `test_in_reconcile_mode_a_possible_pair_counts_only_when_the_payees_are_alike`,
    `test_the_alike_threshold_is_a_rule_key`, `test_a_not_alike_pair_takes_no_posting_in_reconcile_mode`;
  - the candidates (`listing.match_candidates`) → `tests/importing/test_parse_match.py::test_padding_and_a_sub_accounts_posting_are_never_candidates`,
    the quiet lines of `test_each_line_is_matched_against_the_ledger_before_it_is_staged` (another account, the legacy
    `content_hash`);
  - within the session → `test_another_accounts_file_in_the_same_import_is_not_matched_against`,
    `test_an_overlapping_second_file_is_matched_within_the_import` (F-8: another id, no match);
  - the rule keys → `tests/importing/test_rule_model.py::test_a_matcher_key_out_of_range_or_not_a_whole_number_is_refused`;
  - the transfer halves core → `test_otherwise_no_transfer_half`, `test_a_transfer_half_is_one_to_one`;
  - a fault or a stop stages nothing → `tests/importing/test_parse_match.py::test_a_matcher_fault_or_stop_stages_nothing`;
    `test_a_stop_decides_nothing`.
- **Self-mutation** (`scripts/mutants.py`, plan in the session scratchpad, run under the heavy gate, each run on its
  copy's own `backend/src`, asserted by the command): 18 loosening mutants on the matcher's rules (both windows, the
  reference-alone rule, the amount, the transfer rule, two ids, one to one, the augmenting paths, the reference kinds,
  the alike threshold, the legacy basis, the days apart, the element's kind), Import's use (the legacy attribution, the taken targets, the other account's
  file, `needs: review`), the ledger read (padding, a sub-account) and the rule keys' bound: 20 tried, 20 killed, 0 survived.
- **Population:** the legacy exact keys from the INV-21 inventory (`corpora/ledgers/inv21/keys.toml`, read by
  behaviour: every key a released version wrote whose reader is "the import matcher's exact tier"): `external_id`,
  `external_id_type`, `ofx_id`: 3 in, 3 read (`external_id_type`'s value `EMAIL_MESSAGE_ID` out, BL-1530).
- **Base-commit runs:** the new and changed tests run against a `git archive` of `6a3e244b` with
  `PYTHONPATH=<tree>/backend/src` (`app.__file__` printed inside the tree): the three new files fail to import
  `app.domain.match`; `test_rule_model.py`'s 14 new cases and `test_parse_file.py`'s changed first test fail; the rest
  pass there.
- **Dependency added:** `rapidfuzz==3.14.6` (MIT, uploaded 2026-08-30; `THIRD_PARTY_NOTICES` regenerated).

## Verifier round 1 (at 6962278e)

Verifier: FAIL (three High, one Medium, three Low); the orchestrator reproduced V-1 and V-2. V-1 went to the owner
(2026-12-26, in session): asked "when an imported bank line carries the same bank transaction ID (OFX FITID or legacy
external_id) as a ledger entry within 30 days, but a DIFFERENT amount, what should happen?", the owner picked **"Same
amount, else review (Rec.)"**: "\"Already in your ledger\" only when the ID AND the amount match (v0.3's rule). Same ID
with a different amount becomes a possible duplicate, flagged for you to review, never silently dropped or silently
added. B.2 is amended." (Rejected: "Same amount, else new" and "Keep the design".)

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V-1 | High | a | Fixed (owner's pick): a shared key is exact only with the same amount, else possible within 30 days (ledger, legacy keys, the import's lines); a FITID repeated in one file is `~dup2`, `~dup3` on its later lines. `test_a_shared_key_with_another_amount_is_only_a_possible_duplicate`, `test_a_reused_id_with_another_amount_is_a_possible_duplicate`, `test_an_id_repeated_in_one_file_gives_each_line_its_own_key`, `test_an_id_a_file_repeats_is_numbered_so_each_line_has_its_own`. |
| V-2 | High | a | Fixed: the assignment is a rank-maximal matching (most exact, then transfer, then all pairs; Hopcroft-Karp per tier). `test_transfer_counterparts_are_a_maximum_matching_too`, `test_exact_pairs_are_a_maximum_matching_too`, the property `test_the_assignment_keeps_the_tiers_order_and_matches_the_most` (against a brute-force lexicographic best, keyed exact and transfer pairs included), `test_transfer_counterparts_are_matched_the_most_at_parse`. |
| V-3 | Medium | a | Fixed: every parse matches all the import's lines of the account together and edits earlier drafts whose status changes. `test_a_later_files_closer_line_takes_the_posting_from_an_earlier_files_line`, `test_a_later_files_closer_line_takes_the_hand_typed_posting` (reads the earlier draft back). |
| V-4 | High | e | Fixed at the root: indexes by key and by amount, at most `MAX_PAIRS` (16) nearest candidates per list, likeness on 64 characters and only where it orders pairs, earlier drafts kept as their matched fields; a crowded unmatched line is a possible duplicate. `tests/importing/test_match_cost.py` (relative to a plain twin), `test_a_crowded_line_left_unmatched_is_a_possible_duplicate_never_new`. |
| V-5 | Low | e | Fixed with V-4's indexes (bisection, no per-line scan); the `ledger_*` shapes of the cost test. |
| V-6 | Low | b | Fixed: `amount_text` normalises under `exact_context()`. `test_the_amount_text_keeps_every_digit_whatever_the_threads_context`. |
| V-7 | Low | d | Fixed: the brief's "Must stay silent" line says `status.match` null. |
| notes | – | c | `test_likeness_is_rounded_down` pins 95 (floor of 95.65) from the spec; the threshold test uses 95/96; the old wide-window test now asserts the owner's rule. |

## Decisions, fix round 1
- **The within-file `~dup` number** (agent; the brief's item 1, ADR-0026 and its amendment of 2026-12-17, item 2):
  the k-th line of one file with a given FITID (k ≥ 2, file order) is `v1:ofx:<ref>~dup<k>` (the hashed form too). The
  ADR's "lowest n no element with that base holds in the ledger or in the import" is the rule for a line kept beside
  its match (⌥K, I8), where n must avoid the ledger; a key made at parse must be a function of the file alone, or a
  second download of the file would get other keys (T19). `~` is outside `[A-Za-z0-9._/-]`, so no raw FITID ends in
  `~dup<n>`. Rule 4 reads an id and its `~dup` as one id, so next month's file holding only the second line (as
  `v1:ofx:X`) is a possible duplicate of the saved `X~dup2` (`test_an_id_and_its_dup_are_one_id_so_the_amount_may_make_them_possible`).
- **The same id with another amount** follows the owner's pick everywhere a shared non-reference element is found:
  inside the wide window it is a possible duplicate (basis `key` or `legacy`); in reconcile mode a pair to check, as a
  reference alone failing the amount (JA-16's mapping, the nearest existing kind; no new kind for A-accounts).
- **Tier priority is a rank-maximal matching** (agent; V-2: "a maximum matching across tiers, keeping tier priority"):
  Irving, Kavitha, Mehlhorn, Michail and Paluch (2006): the most exact pairs, then the most transfer pairs among
  those, then the most pairs. A possible pair never takes an exact pair's place even when that would mark more lines
  (`test_a_possible_pair_never_takes_an_exact_pairs_place`): a shared id with the same amount is stronger evidence.
- **One assignment over the import, twins first** (agent; V-3): every parse reads the earlier files' lines of the
  account (kept as `Earlier`, a page at a time) and matches them with the new file's: (1) a line with the same key and
  amount as an earlier file's line is "already in this import"; (2) the rest against the ledger, one rank-maximal
  assignment over every file's lines; (3) the lines left against earlier files' lines by amount. Twins come before the
  ledger because otherwise a re-sent line dated closer to the saved posting takes it from the earlier file's line,
  which then has nothing (it may point only at earlier files) and is written twice
  (`test_a_later_files_twin_is_already_in_this_import_whatever_its_date`). Lines point only at earlier files'
  lines, so no two lines are ever each other's. An earlier line whose status changes gets an edit
  `{set: {status}}` in the parse's own stage (the store's fold), `needs` recomputed (`review` for a possible only).
  B.2's "drafts are matched against drafts, after the ledger" is amended for the twins.
- **The bound and the crowded line** (agent; V-4: "state the bound and what a line past it gets"): `MAX_PAIRS = 16`
  nearest candidates per list (a line's keys' lists and its amount's lists; a daily 3.00 coffee has 7 within ±3 days).
  A line with more that ends unmatched is a possible duplicate of its best candidate (`Found.crowded`; the ledger's
  first), which another line may hold: truthful and reviewable, never silently new. Rule 4 is applied by index (the
  amount lists are split by the kinds that tell lines apart), so a crowd of other ids is never scanned.
- **The likeness reads 64 characters** (agent; measured with rapidfuzz 3.14.6: the four scores cost about 7 µs per
  pair at 64 characters, 186 µs at 256 and 19 ms at 1,024; payees are at most 1,024 characters): real payees differ in
  their first words; stated in B.2.
- **The ledger read covers every line matched** (agent): the window is the earliest to the latest date of the
  import's lines of the account ± 30 days, not only the new file's, or the earlier lines would lose their matches
  (`test_an_earlier_files_matches_stay_when_a_later_file_is_far_away`).
- **The matcher's API** (agent): `match(lines, ledger, *, files=…)` replaces `session=`: the import's lines are one list
  with each line's file order. No caller outside Import exists yet (Reconcile and Investments call it from their own
  slices).
- **The cost test's bounds** (agent): relative, as `tests/recipes/test_bounds.py` on lane/dashboards: each shape and its
  plain twin in a child process; memory at most 1.5 times, time at most 5 times (measured 1.03-1.12 and 1.6-2.3 on an
  idle machine).

## Hand-off, fix round 1
- **Checks changed, each with its must-not-pass test** (`backend/tests/domain/test_match.py` unless named):
  - exact needs the same amount → `test_a_shared_key_with_another_amount_is_only_a_possible_duplicate` (ledger, legacy,
    sign, reconcile, session), `test_a_shared_key_with_another_amount_past_the_wide_window_is_no_match`,
    `tests/importing/test_parse_match.py::test_a_reused_id_with_another_amount_is_a_possible_duplicate`;
  - the within-file `~dup` number → `tests/domain/test_match_keys.py::test_an_id_a_file_repeats_is_numbered_so_each_line_has_its_own`,
    `test_parse_match.py::test_an_id_repeated_in_one_file_gives_each_line_its_own_key`;
  - rule 4 with bases → `test_an_id_and_its_dup_are_one_id_so_the_amount_may_make_them_possible`,
    `test_a_crowd_of_other_ids_never_hides_a_line_with_none`;
  - the rank-maximal assignment → `test_transfer_counterparts_are_a_maximum_matching_too`,
    `test_exact_pairs_are_a_maximum_matching_too`, `test_a_possible_pair_never_takes_an_exact_pairs_place`,
    `test_more_possible_pairs_never_cost_an_exact_one` (three fuzz-found cases, one per Irving step), the property
    `test_the_assignment_keeps_the_tiers_order_and_matches_the_most` (against a brute-force lexicographic best);
  - one assignment over the import → `test_a_later_files_closer_line_takes_the_posting_from_an_earlier_files_line`,
    `test_a_later_files_twin_is_already_in_this_import_whatever_its_date`,
    `test_a_twin_of_a_possible_line_is_in_this_import_and_the_earlier_line_is_reviewed`,
    `test_unmatched_lines_point_only_at_earlier_files`, `test_two_lines_of_one_file_are_never_matched_with_each_other`,
    `test_a_line_an_earlier_files_twin_took_is_offered_to_no_other_line`, `test_a_crowded_line_reads_only_earlier_files`;
    at parse `test_a_later_files_closer_line_takes_the_hand_typed_posting` (the earlier draft read back),
    `test_an_earlier_files_matches_stay_when_a_later_file_is_far_away`;
  - the bound and the crowded line → `test_a_crowded_line_left_unmatched_is_a_possible_duplicate_never_new`,
    `test_a_crowded_line_still_reads_its_nearest_candidates`, `test_a_line_with_few_candidates_is_never_crowded`;
    the cost: `tests/importing/test_match_cost.py` (four shapes against their plain twins);
  - the likeness → `test_likeness_is_rounded_down` (95, pinned), `test_likeness_reads_only_the_first_characters`,
    `test_the_alike_threshold_is_a_rule_key` (95 and 96);
  - the amount text → `tests/domain/test_match_keys.py::test_the_amount_text_keeps_every_digit_whatever_the_threads_context`.
- **Self-mutation** (`scripts/mutants.py`, plan `s1510-fix1/mutants.toml` in the session scratchpad, under the heavy
  gate, each run on its copy's own `backend/src`, asserted by the command): 22 mutants on the lines this round changed
  (the amount rule, the wide window, the `~dup` number, the exact context, the likeness cut, augmenting, Irving's
  closing of lines and of candidates and its dropped pairs, rule 4's bases and its index, the crowd count, the
  fallback, the nearest pick, the earlier-files filter both ways, twins first, the taken twins, the likeness order,
  the restatus, the new file's order, the ledger window). First run: 18 killed, 4 survived (Irving's three steps and
  rule 4's index): each got a test (the three `test_more_possible_pairs_never_cost_an_exact_one` cases, found by a
  brute-force fuzz of each mutant, and `test_a_crowd_of_other_ids_never_hides_a_line_with_none`). Second run: 22
  tried, 22 killed, 0 survived.
- **Base-commit runs** (`PYTHONPATH=<git archive of 11e1fc25>/backend/src`, `app.__file__` printed inside the tree):
  every new test of `test_parse_match.py` and `test_match_keys.py` fails there (6); `test_match.py` fails to import
  there (new names), and a copy with the two constants defined locally fails 20 of its tests there (the `files` API,
  `crowded`, and every V-1/V-2/V-3/V-4 case). The cost test: at the base, `ledger_same` took 45.1 s and 2.47 GB against
  its twin's 2.4 s and 126 MB (19 and 20 times), and `session_same` ran past the test's 600 s child timeout.
- **Measured at the fix** (an idle machine, 3,000 lines): `session_same` 0.88 s / 153 MB against 0.56 s / 144 MB;
  `session_long_same` 1.71 s / 167 MB against 0.78 s / 156 MB; `ledger_same` 1.20 s / 148 MB against 0.65 s /
  136 MB; `ledger_long_same` 1.48 s / 167 MB against 0.74 s / 159 MB.
