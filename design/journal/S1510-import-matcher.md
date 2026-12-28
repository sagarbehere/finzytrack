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

## Verifier round 2, data-safety red team, security red team (at e17aa5af)

All three FAILED. This is the matcher's second fix round, so the orchestrator brought the owner the options (ADR-0068
D6). The owner's answers (2026-12-27, in session), verbatim:
- On the matcher, the owner picked **"Stricter exact (Rec.)"**, whose option text was: "Recommended and Cleanest. One
  matching over all the import's lines and the ledger together (no file order), so no line ever loses a flag.
  \"Already in your ledger\" needs the same ID, the same amount AND the same date. Anything near (same amount within the
  window, ~dup keys, a changed ID scheme with a payee that looks alike, i.e. v0.3's same-day rule) becomes a possible
  duplicate for you to review. Exact candidates are never cut by the 16-candidate bound, and legacy source_account is
  checked against the entry's real legs. Cost: a bank re-sending a line weeks later with a new date asks for one review
  click instead of being skipped. About 1.5 agent days, then a fresh verifier and both red teams. Recommended because
  it removes every silent outcome found, not just these four." (Rejected: "Fix the four", "Ledger only for now".)
- On the import session size, the owner picked **"Same 64 MiB cap (Rec.)"**: "Recommended and Cleanest. An import
  session holds at most 64 MiB of drafts, the same fixed bound as a Transactions draft and the same mechanism
  (`max_bytes` on the session family). That is well over 100,000 statement lines. A file that would cross it is refused
  with its reason, and nothing already in the session is touched. Each parse's cost is then bounded by the cap."
  (Rejected: "No cap, smarter reads", "Accept the growth".)

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R2-1 / DR-2 | High | a | Fixed (the owner's pick, and ADR-0026's amendment of 2026-12-17 item 2 as written): a `~dup` element never makes an exact match, and a FITID a file repeats is plain on its first line and `~dup<n>` on each later one, n the lowest no element held in the ledger postings the call reads or in the import holds. `test_new_lines_of_a_reused_id_bank_are_never_already_in_the_ledger` (the verifier's test, stronger), `test_a_reused_id_with_new_coffees_is_never_exact` (DR-2's probe A), `test_a_dup_element_is_never_exact`, `test_match_keys.py::test_a_dup_number_skips_what_the_ledger_or_the_import_holds`, `test_parse_match.py::test_a_dup_number_at_parse_skips_what_the_ledger_holds` (the ledger, then the import). |
| R2-2 / DR-3 | High | a | Fixed: exact candidates have their own list (element, amount, date), and nothing a crowd of other candidates fills; a line with a candidate is never silently new (rule 7). `test_a_redownload_of_a_crowded_reused_id_is_never_silently_new` (the verifier's test, both numberings; and at parse). |
| R2-3 / DR-1 | Medium / High | a | Fixed at the root (the owner's pick): one rank-maximal assignment over the import's lines and the ledger together; a line points at a posting or at a line of another file before it in one order (date, the file's number by its content, its place), so the order files were added changes nothing; a line left without a pair that had a candidate is a possible duplicate all the same. `test_the_import_marks_the_most_lines_across_its_files` (the verifier's test), `test_a_pending_line_keeps_its_flag_when_the_posted_line_arrives_later`, `test_a_file_added_again_never_clears_a_flag` (DR-1's re-add, every order), the property `test_the_order_files_are_added_never_changes_a_lines_match`, and at parse `test_files_added_in_any_order_give_every_line_the_same_match` (three files, three orders). |
| R2-4 / DR-10 | Medium / Low | a | Fixed: lines that read one list on one date take their own turn of a block that overflows their room, so a crowd of like lines meets a crowd of like candidates one to one (in reconcile mode too); a line points at a candidate another line holds only when every candidate went to another line (`Found.shared`, truthful: a possible duplicate). `test_a_crowd_of_like_lines_meets_a_crowd_of_like_postings_one_to_one`, `test_a_crowd_of_like_lines_in_two_files_meets_one_to_one`, `test_an_exact_class_larger_than_the_bound_matches_every_line`. |
| R2-5 | Low | c | Fixed by removal: `_fallback` is gone; rule 7's ranking (`_rank`) is pinned by `test_two_identical_lines_never_both_take_one_posting`, `test_a_later_files_closer_line_takes_the_posting_and_the_other_is_still_reviewed` and the property's rule-7 clause; its mutants below. |
| R2-6 | Low | d | Fixed: "whatever their dates" is gone (an import's twins are exact only on the same date: `test_the_same_key_on_another_date_in_another_file_is_only_possible`); B.2 and the CAP-IMP-DEDUPE note rewritten. |
| R2-7 | Low | c | Fixed: `test_match_cost.py` gains the key lists' shape (one FITID on every line, twice), the many files' shape (ten files) and the edit log's (a restatus of every earlier line, then a parse). |
| DR-4 | High (if it occurs) | a | Fixed (the owner's pick: "legacy source_account is checked against the entry's real legs"): the ledger read returns each transaction's other legs' accounts; a legacy key is another leg's only when `source_account` names a leg of the entry. `test_a_legacy_key_whose_source_account_names_no_leg_is_this_accounts`; the other direction stays `test_a_legacy_key_of_another_account_marks_its_transfers_other_leg` (now with a real savings leg). |
| DR-5 | Medium | a | Fixed (the owner's pick: v0.3's same-day rule): different ids, the same amount, the same date and payees at least `payee_alike` alike are a possible duplicate. `test_different_ids_on_one_date_with_one_amount_and_alike_payees_are_possible`, `test_the_alike_threshold_decides_the_same_day_rule`, at parse `test_a_changed_id_scheme_with_an_alike_payee_on_the_same_day_is_a_possible_duplicate`; must-not-pass `test_two_different_ids_of_one_kind_are_two_lines` (another date, or payees not alike). |
| DR-6 | Medium | a | Fixed by the owner's pick: an id reused across statements with the same amount is exact only on the same date; on another date it is a possible duplicate. `test_the_same_id_and_amount_on_another_date_is_only_possible`, `test_a_resent_line_with_a_new_date_is_only_a_possible_duplicate`. |
| DR-7 | Low | d | Fixed with R2-6 (the docs' wording). |
| DR-8 | Low | c | Stays BL-1529 (part 2 wires `transfer_halves`), as the dispatch says. |
| DR-9 | Low | c (latent) | Noted on the rule's `reference` column in A-import B.2 "Rules" and on `Line.reference`: a CSV reference, when that column is built, is keyed by its own kind, never `ofx` (today only the OFX reader sets it). |
| SR-H1 | High | e | Fixed at the root: `SessionStore.drafts` reads the edit log once per parse (not per page), streams each drafts file, folds each draft's edits, and asks the stop at each draft (`StoppedRead` → `MIRROR_UNAVAILABLE {busy}`). `test_the_earlier_lines_are_read_with_the_edit_log_read_once`, `test_a_stop_while_the_earlier_lines_are_read_decides_nothing`, the cost test's `editlog` shape. |
| SR-H2 | High | e | Fixed (the owner's pick): the import family's `max_bytes` is `MAX_DRAFT_BYTES` (64 MiB), and the bound now counts a session's drafts as well as its edit log (no change for the Transactions draft, which has no drafts); a source's drafts stop being written at the room left; a call past it is `IMPORT_TOO_LARGE {bound}`, nothing written. `test_an_import_holds_at_most_its_byte_bound` (the session's files unchanged, a file that fits still goes in), `test_a_new_import_whose_file_alone_passes_the_bound_is_refused` (the real bound pinned at 64 MiB). |
| SR-M | Medium | e | Fixed: the ledger is read only within 30 days of each line (merged windows): the account's postings between the first and last window are scanned once, streamed, and only those inside a window kept; the other legs are read only for those kept. `test_the_ledger_is_read_only_around_each_lines_date`. Stated limit: the scan itself is the account's postings in that span (no date index in the mirror). |
| SR-L | Low | e | Stated: a parse may give every earlier line of its account a new status (an edit each); each edit counts toward the import's 64 MiB and a fold keeps them compact, so it is bounded by the cap. |

## Decisions, fix round 2
- **Exact needs the same id, amount and date** (owner, 2026-12-27, above): everywhere a shared plain element is found
  (an `import-key` element, a legacy key, the import's own lines). The same id on another date within 30 days is a
  possible duplicate (reconcile mode: a pair to check, JA-16's mapping of a shared id that fails a check, as fix round
  1 did for another amount). **A bank reference alone** follows the same rule: exact only on the same date, where
  ADR-0027's amendment of 2026-12-17 said "the date within the narrow window"; the owner's words name no exception
  ("needs the same ID, the same amount AND the same date"), so the stricter rule is applied and noted on ADR-0027
  (flagged in the hand-off report: A-email-import's alerts dated a day from the statement become reviews).
- **`~dup` follows ADR-0026's amendment as written** (no conflict with the owner's pick: a `~dup` element never makes an
  exact match, so its number changes no outcome, only which element a kept line is written with): a FITID's first line
  in a file is plain, each later one takes the lowest n of 2 or more that no element "held in the ledger or in the
  import" holds. "Held in the ledger" is what the call reads: the anchor account's postings within 30 days of a line;
  the import's lines of the account. A posting outside those (another account, or further away) may hold the same
  element: no outcome reads it (it is never in a line's window), and BL-1529 (4) checks the number again against the
  whole ledger when it revalidates; I7 writes. Round 1's "numbered by the file alone" is withdrawn: it was what let a
  saved `0~dup2` and a new line's `0~dup2` look like one line (R2-1).
- **One order, the files by their content** (agent; the owner's "no file order"): the matcher takes the lines by date,
  then by the number the caller gives each file, then by their place in their file, and a line points only at a line
  of another file before it. Import numbers the files by a digest of their lines' dates, amounts, currencies, payees
  and key bases (`matching.signature`; never a `~dup` number, which depends on what the import held when the file was
  read), so the numbers, and every match, do not depend on the order the files were added. Two files of one content
  cannot be told apart; they keep the order they were added (only which copy is kept differs, never what is marked).
- **One assignment** (the owner's pick): the round-1 stages (twins, then the ledger, then the import's possible pairs)
  are one rank-maximal matching over the lines and the targets "the ledger's postings and the lines before each line".
  Twins no longer need to come first: an earlier copy's line and a later copy's are both marked by the most exact pairs
  (`test_twins_and_a_ledger_posting_are_all_marked`, either file first).
- **Never silently new** (agent, reading the owner's "removes every silent outcome" and the dispatch's "a line is never
  silently new when a same-amount candidate within the window exists"): a line left without a pair that had a
  candidate (by any rule, in the ledger or any other file) is a possible duplicate of its best candidate (`shared`).
  Two exclusions keep it from marking what is marked: a line whose chain of pairs ends at this one (the twin that
  points at it, or a line that points at that twin), and, as each such mark is added, any line whose chain would come
  back to it (a union-find over the chains; the lines are taken from the last in the one order to the first, so of two
  lines left without a pair the later points at the earlier). No chain of pairs ever comes back on itself (the
  property checks it), so two lines are never each other's "possible duplicate" and a user cannot drop both. The cost
  is noise in one shape: two files of identical lines of one amount with different texts mark the earlier file's lines
  too (each line's own pair is marked as well). **In reconcile mode** only a crowded line left over is marked (a pair
  to check, as round 1): any other line left over is "missing from your ledger", Reconcile's finding.
- **Crowds take turns** (agent; R2-4): when a block of one list on one date (the ledger's, or one file's on the line's
  own date, or the other files' on another date) holds more than the room a line has left, the lines that read that
  list on that date take `room` entries each from `turn × room` round the block; a crowd of like lines then meets a
  crowd of like candidates one to one (a regular bipartite graph has a perfect matching). Of the import's lines on its
  own date, a line reads the nearest files first, so a line held in many files chains file to file.
- **"Exact candidates are never cut"** (the owner's words) is met by the exact list: it holds only exact candidates
  (one line per file, and the ledger's postings of that element, amount and date), so no crowd of other candidates
  takes its room; in the one case it holds more than 16 (an import holding one line in more than 16 files, or a ledger
  repeating one key on one day), each line reads its own turn and chains, so every line of the list still finds an
  exact partner (`test_an_exact_class_larger_than_the_bound_matches_every_line`, 40 files). Reading every one would
  make that case quadratic.
- **Each rule's window in one place** (agent, from the mutants: two guards on one rule each made the other's mutant
  survive): a shared id's 30 days are the id lists' read window (`_edge` does not check them again); rule 5's "same
  date" is `_edge`'s check, and other ids are read in rule 4's amount lists, nearest dates first, so a crowd reads the
  line's own date first (stated limit: beyond 16 such candidates on its date the likeness is read for 16).
- **The transfer counterpart is unchanged** (T11, the design's own outcome, "the other half of a transfer already in
  your ledger", left out by default on the amount within the narrow window and a keyed other leg). The owner's pick
  speaks of "already in your ledger" by id; whether a transfer counterpart should become a review too is not settled by
  it: flagged in the hand-off report with options.
- **The byte bound counts the drafts** (the owner's "at most 64 MiB of drafts ... the same mechanism"): a session's
  bytes are its edit log and its sources' current drafts files (`FamilyBound.max_bytes`, now set on the import family to
  `MAX_DRAFT_BYTES`); the Transactions draft has no sources, so its bound is unchanged. A source's drafts stop being
  written as soon as they pass the room left (`_write_source`'s `room`), and the call is refused before its line;
  nothing of it stays. The refusal is a new code, `IMPORT_TOO_LARGE {bound}`, with the generic outcome text
  ("so this file was not added", IMP-0078).
- **The earlier lines are read in one pass** (SR-H1): `SessionStore.drafts` reads the unfolded edits once, keeping each
  draft target's edits as the bytes written (never every parsed value), streams each named source's drafts file and
  folds each draft; the matcher's view of each earlier line is kept with its status as canonical JSON text, not dicts.
- **The ledger read** (SR-M, DR-4): `listing.match_candidates` takes the merged windows, streams the account's postings
  of the span and keeps those inside a window, then reads the kept transactions' other legs once (their accounts, and
  whether one carries an `import-key`); `MatchRow.legs` carries the accounts for DR-4.
- **A draft's id is made before matching** (agent): a line may now point at a line of the file being read, so the ids
  are made first and given to `draft_of`.

## Hand-off, fix round 2
- **Checks changed, each with its must-not-pass test** (`backend/tests/domain/test_match.py` unless named):
  - exact needs the same id, amount and date → `test_the_same_id_and_amount_on_another_date_is_only_possible` (1, 4,
    30 days either side; legacy; reconcile), `test_a_reference_alone_otherwise_is_only_possible` (one and three days
    now), `test_a_shared_key_past_the_wide_window_is_no_match`, `test_parse_match.py::test_a_resent_line_with_a_new_date_is_only_a_possible_duplicate`;
  - a `~dup` element is never exact → `test_a_dup_element_is_never_exact`, `test_a_reused_id_with_new_coffees_is_never_exact`,
    `test_new_lines_of_a_reused_id_bank_are_never_already_in_the_ledger`;
  - the `~dup` number skips what is held → `test_match_keys.py::test_a_dup_number_skips_what_the_ledger_or_the_import_holds`,
    `test_parse_match.py::test_a_dup_number_at_parse_skips_what_the_ledger_holds` (the ledger, then the import);
  - rule 5, the same-day rule → `test_different_ids_on_one_date_with_one_amount_and_alike_payees_are_possible`,
    `test_the_alike_threshold_decides_the_same_day_rule`; must-not-pass `test_two_different_ids_of_one_kind_are_two_lines`
    (another date; payees not alike), `test_a_legacy_id_that_differs_is_another_line_too`;
  - one assignment, the one order, the files by content → the property `test_the_order_files_are_added_never_changes_a_lines_match`,
    `test_a_pending_line_keeps_its_flag_when_the_posted_line_arrives_later`, `test_a_file_added_again_never_clears_a_flag`,
    `test_twins_and_a_ledger_posting_are_all_marked`, `test_a_chain_of_twins_ends_at_one_kept_line`,
    `test_the_import_marks_the_most_lines_across_its_files`, `test_ties_go_to_the_earlier_line_in_the_one_order`,
    `test_a_line_reads_only_other_files`, `test_two_lines_of_one_file_are_never_matched_with_each_other`; at parse
    `test_files_added_in_any_order_give_every_line_the_same_match`, `test_an_overlapping_second_file_is_matched_within_the_import`;
  - never silently new, never a cycle → `test_two_identical_lines_never_both_take_one_posting` (and reconcile mode's
    leftover), `test_a_possible_pair_never_takes_an_exact_pairs_place`, `test_a_later_files_closer_line_takes_the_posting_and_the_other_is_still_reviewed`,
    `test_in_reconcile_mode_only_a_crowded_line_left_over_is_a_pair_to_check`, and the brute-force property's rule-7
    clause (every line left with no match has no candidate but lines whose chain ends at it; no chain comes back on
    itself);
  - crowds and the exact list → `test_a_crowd_of_like_lines_meets_a_crowd_of_like_postings_one_to_one` (both modes),
    `test_a_crowd_of_like_lines_in_two_files_meets_one_to_one`, `test_an_exact_class_larger_than_the_bound_matches_every_line`,
    `test_an_exact_partner_is_found_behind_a_crowd_of_its_ids_other_lines`, `test_a_redownload_of_a_crowded_reused_id_is_never_silently_new`
    (and at parse), `test_a_crowded_line_still_reads_its_nearest_candidates`, `test_a_line_with_few_candidates_is_never_shared`;
  - the legacy key's leg (DR-4) → `test_parse_match.py::test_a_legacy_key_whose_source_account_names_no_leg_is_this_accounts`,
    `test_a_legacy_key_of_another_account_marks_its_transfers_other_leg`;
  - the windowed ledger read → `test_parse_match.py::test_the_ledger_is_read_only_around_each_lines_date`;
  - the one-pass read of the earlier lines → `test_parse_match.py::test_the_earlier_lines_are_read_with_the_edit_log_read_once`,
    `test_a_stop_while_the_earlier_lines_are_read_decides_nothing`;
  - the import's 64 MiB → `test_parse_match.py::test_an_import_holds_at_most_its_byte_bound`,
    `test_the_bound_counts_the_drafts_held_and_the_files_own` (one byte over refused, exactly at it accepted),
    `test_a_new_import_whose_file_alone_passes_the_bound_is_refused` (the real bound pinned);
  - the cost → `tests/importing/test_match_cost.py` (seven shapes against their plain twins).
- **The brute-force oracle** (`_brute` and `_check` in `test_match.py`): extended to the import's files (a line may take
  a line of another file before it in the one order), `~dup` elements (`v1:ofx:A~dup2` in the pool), the same-day rule
  (payees `P` and `Q`, not alike), transfer legs; it checks the tiers' counts against the best assignment, every pair's
  kind against the spec written out in the test, one to one, the orientation, never silently new and no cycles; 400
  examples, and the file-order property 200.
- **Self-mutation** (`scripts/mutants.py`, plans `s1510-fix2/mutants*.toml` in the session scratchpad, under the heavy
  gate, each run on its copy's own `backend/src`, asserted by the command), on the lines this round changed, at least
  one per changed check. First run, 25 mutants: 18 killed, 7 survived. Survivors and what was done: `id-list-wider` and
  `shared-id-any-distance` (the 30 days checked twice, in the read and in `_edge`: each guard hid the other's mutant)
  and `same-day-rule-any-day` (the same date checked twice, in the read and in `_edge`): each rule's window now lives
  in one place (decision above), and the re-seeded mutants are killed; `exact-list-not-read` (the exact candidate
  also reached through the id, relatives and amount lists): `test_an_exact_partner_is_found_behind_a_crowd_of_its_ids_other_lines`
  crowds all three; `one-order-ignores-date` (ties): `test_ties_go_to_the_earlier_line_in_the_one_order`;
  `bound-counts-log-only` and `bound-ignores-new-drafts`: `test_the_bound_counts_the_drafts_held_and_the_files_own`
  (one byte over, exactly at). Second and third runs (the survivors, the changed lines, and `drafts-stream-unbounded`,
  killed by the bytes-written assertion in `test_a_new_import_whose_file_alone_passes_the_bound_is_refused`): 10
  tried, 10 killed. Fourth run, the two lines changed after the first: `shared-id-no-date-for-exact` killed;
  `amount-lists-wider` survived, **equivalent**: the narrow window is `_edge`'s check (`days > t.window_days` → no
  pair), the amount lists' read window only bounds the cost. Overall: 36 tried, 35 killed or answered by a test, one
  equivalent.
- **Base-commit runs** (`PYTHONPATH=<git archive of e17aa5af>/backend/src`, `app.__file__` printed inside the tree; the
  two Import helpers `file_numbers` and `signature` copied into the test for that run, the base having none): 56 of the
  195 tests of `test_match.py`, `test_match_keys.py` and `test_parse_match.py` fail there: every test this round
  adds for a finding, and every changed test whose expectation the owner's rules change. The ones that pass there
  guard behaviour this round keeps, rewritten for the new fixtures or names: the narrow and wide windows' edges, the
  reference reversal and other-amount cases, two different ids on other dates or with unalike payees, a legacy key on
  its date, the rank-maximal cases that keep their exact pairs, a line never reading its own file, the import's twin
  and near line on one date, the transfer rules, and at parse the matched shapes the ledger's moved F-1 keeps exact.
  Some fail there only on the renamed field `shared` (was `crowded`). The three new cost shapes pass at the base too
  (they guard against a regression; SR-H1's own guard is the read-once test, which fails there).
- **Measured** (3,000 lines; times on a loaded machine): `session_same` 0.96 s / 162 MB against 0.55 s / 152 MB;
  `ledger_same` 0.74 s / 154 MB against 0.39 s / 144 MB; `keylist_same` 0.79 s / 160 MB against 0.51 s / 150 MB (base
  0.96 s / 158 MB against 0.43 s / 139 MB); `files_same` 0.64 s / 174 MB against 0.36 s / 158 MB (base 0.65 s / 165 MB
  against 0.43 s / 149 MB); `editlog_same` 1.19 s / 223 MB against 0.39 s / 169 MB (base 1.04 s / 215 MB against
  0.42 s / 154 MB). All within 1.5 times the memory and 5 times the time.

## Decisions, fix round 3
Asked (2026-12-27, question dialog): "Import matcher (S1510): your "Stricter exact" pick said "already in your ledger" needs the same ID, amount AND date. Earlier you had confirmed (2026-12-17, ADR-0027) that a match on a bank reference alone (UPI, IMPS, NEFT, RRN, with no shared OFX or email ID) is exact on the same amount within the narrow window (default 3 days). The agent applied your newer rule to bank references too: an email alert dated a day away from its statement line now asks you to review it, instead of being skipped automatically. Should that stand?" The owner's answer: **"Same date for all (Rec.)"**. Asked (same dialog): "Import matcher (S1510): a transfer between your own accounts, e.g. checking to savings, is today left out automatically as "the other half of a transfer" when the same amount appears within the narrow window (3 days) on the other account and that other leg carries an import key. Your "anything near becomes a possible duplicate" could be read to cover this. No reviewer found harm. Should it change?" The owner's answer (verbatim, as recorded): "I'm concerned by what you mean when you said "..inspect out automatically". I hope the import isn't trying to guess things and leave out transactions.. if yes, we need to first talk about that. My view is that import should raise for review its findings, not automatically discard anything". The orchestrator explained that exact matches ("Already in your ledger", "Already in this import") and transfer halves then started unticked (left out of the save by default, visible, re-tickable, reported in the toast), and offered: A "Flag everything, decide nothing (Recommended, Cleanest): every match is a flagged row with its evidence; nothing starts unticked; Save waits until each flagged row is decided; one button per group (e.g. "Leave out all 37 already in your ledger") keeps re-importing an overlapping statement to one click; never save a line twice still holds because Save can't pass an undecided match"; B "pre-decide only exact repeats"; C "keep the design". The owner answered: **"1. A"**.
- **A bank reference alone: the same date** (the first answer): fix round 2 already built it; recorded here, in A-import
  B.2 and its Reviews, and in ADR-0027's amendment of 2026-12-27.
- **Nothing left out by default** (the second answer, "1. A"): the matcher's statuses stay (exact, transfer
  counterpart, possible, each with its evidence); every matched line's `needs` gains `review` (`reading.draft_of`,
  `matching.restatus`), so no match kind leaves a line out until the user decides. No other "left out by default"
  existed in code: the draft has no include or decision field yet (I6 adds the decision), and the default was only
  `needs` lacking `review` on an exact match or a transfer half. The docstrings that said "left out by default" are
  rewritten.
- **Save's gate and the per-group buttons are not built here** (Import's Save and review slices): A-import Part A (job
  4, Flow 1 steps 3 and 6, the chips, the direct transfer, revalidation, the review's re-match at propose, the boards'
  unticked rows) and B.2 say what they build; B.7's I8, I10 and I10b carry a note; BL-1542 names the gate and the bulk
  actions with the owner's answer. "Never save a line twice" (job 4) is now the gate's: Save cannot pass an undecided
  match.

## Hand-off, fix round 3
- **Checks changed, each with its must-not-pass test:** every match needs review →
  `tests/importing/test_parse_match.py::test_no_match_kind_leaves_a_line_out_by_default` (exact against the ledger,
  exact within the import, a transfer counterpart, a possible duplicate; must not pass: a match kind whose line carries
  no `review`), and `test_each_line_is_matched_against_the_ledger_before_it_is_staged` (exact and transfer now
  `["category", "review"]`; a line with no match never needs review), `test_an_earlier_line_given_any_match_needs_review`
  (the restatus of an earlier file's line, each kind). Run against a `git archive` of 53383c19 with `PYTHONPATH` in the
  tree (`app.__file__` printed there): all fail except the `possible` case, which already held.
- **Self-mutation** (plan `s1510-fix2/mutants5.toml`, under the heavy gate, each run on its copy's own `backend/src`): an
  exact match's draft not flagged, a transfer half's draft not flagged, an earlier line's exact restatus not flagged:
  3 tried, 3 killed.

## Verifier round 3 and data-safety red team run 2 (at ebd6f557)

Both failed. This is the matcher's fourth round; the owner decided it (2026-12-27, question dialog), verbatim:
Asked (2026-12-27, question dialog): "Import matcher (S1510), fourth round: everything is now flagged and nothing is silent, but with two overlapping statements in one import the flags can chain. The 03-10 coffee's "already in this import" copy points at a line that is itself flagged "possible duplicate" of the 03-08 coffee. If you then press "Leave out all already in this import" and confirm the possible duplicates, real coffees are lost (in the red team's example, 1 of 4 survives). This happens whenever two overlapping statements in one import share an amount within 3 days. How should it be fixed?" The owner's answer: **"Group copies first (Rec.)"**, whose option text was: "First group the exact copies of one bank line across files into one transaction, kept once with its copies flagged against it. Then look for possible duplicates only between those groups and the ledger, so a possible flag never points at a line that is itself a copy. Removes the chain at its root." Asked (same dialog): "Your "Stricter exact" rule flags lines with DIFFERENT bank IDs only on the same day with payees at least 80% alike (v0.3's rule). So when a bank changes its ID scheme, a line dated a day off from its ledger twin, or with a reworded payee ("POS 4411 SWIGGY" vs "UPI/SWIGGY/BLR"), comes in as new with no flag, and could be saved twice. Should every same-amount candidate within the 3-day window be flagged, whatever the IDs and payee?" The owner's answer: **"Flag them all (Rec.)"**: "Any line with a same-amount candidate within the window gets a possible-duplicate flag, whatever its ID or payee. More review clicks on busy days with repeated amounts (each a one-click "keep"), never a silent double save."

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT2-1 | High | a | Fixed (the owner's "Group copies first (Rec.)"): copies are grouped before matching; a flag never points at a copy; groups holding lines of one file are never compared. `test_copies_are_one_line_and_no_flag_points_at_a_copy` (probes 7 and 7b's shapes, both file orders: every real coffee kept by "leave out all already in this import" plus keeping the possibles), `test_a_copy_of_a_line_in_the_ledger_points_at_its_first_line_never_at_the_ledger`, `test_two_lines_of_one_file_never_join_one_group`, at parse `test_leaving_out_the_copies_keeps_every_real_line`; the brute-force property checks the groups (no flag at a copy, one first line per group, no two lines of one file, exact copies apart only where they share a file). |
| RT2-2 / V3-1 | High | a | Fixed (the owner's "Flag them all (Rec.)"): every same-amount candidate within the window is a possible duplicate whatever its id and payee, so every candidate read qualifies (the amount lists are no longer split by kind). `test_every_candidate_of_the_amount_in_the_window_is_possible_whatever_its_id_and_payee`, `test_a_line_behind_a_crowd_of_other_ids_is_never_silently_new` and `test_a_day_read_again_under_a_new_id_scheme_flags_every_line` (the verifier's tests; payees reworded so they depend on the owner's rule), at parse `test_a_reworded_line_a_day_from_its_ledger_twin_is_flagged`. |
| RT2-3 | High | a | Fixed: `restatus` never clears a flag: a line that was flagged keeps `review` when its match goes (its decision re-opened); BL-1529 item 1, BL-1542 (4) and A-import B.2 "Revalidation" say a decision is re-opened when its line's match changes. `test_an_earlier_line_given_any_match_needs_review`. |
| RT2-4 | Medium | d | Fixed: `shared` reaches the draft's evidence (`MatchEntry.shared`). `test_a_line_with_no_pair_of_its_own_says_so_in_its_evidence`. |
| RT2-5, RT2-6 | Low | – | Deferred as the red team graded them (no change here). |
| V3-2 | Medium | d | Fixed: the stale "left out" texts rewritten per "1. A": BL-1529 item 1, A-import B.2 "Revalidation", B.3 item 3, the F2 row, Flow 2's overlapping files, the agent's reply, CAP-IMP-DEDUPE's v04_note. |
| V3-3 | Medium | c | Fixed: `test_a_file_in_another_currency_never_clears_an_earlier_lines_flag` (the verifier's test, made strict). It passes at ebd6f557 too: it is the test that kills the currency filter's mutant (M22). |
| V3-4 | Low | c | Fixed: the reconcile crowd test counts the two lines left over. |
| V3-5, V3-6 | Low | c/d | Not addressed: the inputs I had named them only as "the tests and wording", with no detail; to be read from the verifier's report. |
| V3-7 | Low | a (latent) | Noted on B.7's I8 row and BL-1542 (5): a kept possible duplicate whose plain id another kept line or posting holds is written with the next free `~dup<n>`. |

## Decisions, fix round 4
- **Copies first** (the owner's first answer): `_copies` joins the import's lines that share a plain element, the
  amount and the date, in the one order (each key's lines joined to its first line's group), never two lines of one
  file in one group (a join that would is not made: they are two bank lines). The group's first line in the one order
  stands for it (its elements all the copies'); every other line is "already in this import" against that first line.
  Matching then runs on the groups. Two groups that hold a line of one file are never compared (two bank lines of
  one statement), which is round 2's "two lines of one file are never compared" for groups. The brief's "the one
  matching the ledger if the group is exact against the ledger" needs no rule of its own: every line of a group has
  the group's id, amount and date, so the first line is exact against that posting as any copy would be.
- **Every candidate of the amount** (the second answer): round 2's rule 5 (other ids only on the same day with alike
  payees) and rule 4's exception for differing ids are withdrawn; the amount lists are one per currency and amount.
  Reconcile mode keeps its "alike" requirement for a probable pair (JA-16), unchanged.
- **Only qualifying candidates take room** (V3-1): with the owner's rule every same-amount candidate in the window
  qualifies; the one remaining non-candidate, a group sharing a file with the reader, is skipped without taking
  room, looking at most at 128 entries of one block (`SCAN_LIMIT`, a cost bound; stated limit).
- **A flag is never cleared by a later file** (RT2-3): `restatus` keeps `review` on a line that had it when its match
  goes; the line then shows no match and needs review (its decision re-opened). Under copies-first a line keeps a
  match whenever it has a candidate (rule 7), so this guards the rare case; Save's gate and I6's decision re-open
  are BL-1542 (4).
- **`shared` in the evidence** (RT2-4): a new required field of `MatchEntry` (the contract regenerated).

- **Each rule's window in its reads, again** (from the mutants): the narrow window now lives in the amount lists'
  read window (`_edge` no longer checks it twice), as the 30 days live in the id lists'.

## Hand-off, fix round 4
- **Checks changed, each with its must-not-pass test** (`backend/tests/domain/test_match.py` unless named):
  - copies grouped first → `test_copies_are_one_line_and_no_flag_points_at_a_copy` (RT2-1's shapes, both orders),
    `test_a_copy_of_a_line_in_the_ledger_points_at_its_first_line_never_at_the_ledger`,
    `test_two_lines_of_one_file_never_join_one_group`, `test_groups_sharing_a_file_are_never_compared_even_in_a_crowd`,
    `test_parse_match.py::test_leaving_out_the_copies_keeps_every_real_line`; the brute-force property (`_check`:
    no flag points at a copy, one first line per group, never two lines of one file in a group, exact copies left apart
    only where they share a file, the tiers' counts over the groups against `_brute`, never silently new, no cycle);
  - every candidate of the amount → `test_every_candidate_of_the_amount_in_the_window_is_possible_whatever_its_id_and_payee`,
    `test_a_line_behind_a_crowd_of_other_ids_is_never_silently_new`, `test_a_day_read_again_under_a_new_id_scheme_flags_every_line`,
    `test_parse_match.py::test_a_reworded_line_a_day_from_its_ledger_twin_is_flagged`; must-not-pass
    `test_another_amount_or_a_day_past_the_window_is_no_candidate_whatever_the_ids`;
  - a flag never cleared → `test_parse_match.py::test_an_earlier_line_given_any_match_needs_review`;
  - `shared` in the evidence → `test_parse_match.py::test_a_line_with_no_pair_of_its_own_says_so_in_its_evidence`;
  - V3-3 and V3-4 → `test_parse_match.py::test_a_file_in_another_currency_never_clears_an_earlier_lines_flag`,
    `test_in_reconcile_mode_only_a_crowded_line_left_over_is_a_pair_to_check`.
- **Base-commit run** (`git archive` of ebd6f557, `PYTHONPATH` in the tree, `app.__file__` printed there): the new
  and changed tests fail there except the guards (`test_two_lines_of_one_file_never_join_one_group`,
  `test_ties_go_to_the_earlier_line_in_the_one_order`, `test_another_amount_or_a_day_past_the_window_is_no_candidate_whatever_the_ids`,
  and V3-3/V3-4's tests, which kill the verifier's surviving mutants M22 and M30).
- **Self-mutation** (plans `s1510-fix2/mutants6.toml`, `mutants7.toml`, under the heavy gate, each run on its copy's
  own `backend/src`): no copy groups, a group ignoring files, a copy pointing at a copy, groups of one file compared, a
  read ignoring the file check, the amount window checked nowhere, a flag cleared by restatus, `shared` not carried:
  first run 8 tried, 6 killed, 2 survived (`take-ignores-keep`: a crowd test added; `amount-any-distance`: the window
  checked twice, now once, in the read); second run 2 tried, 2 killed. In all 10 tried, 10 killed.

## Decisions, fix round 5 (a redesign: "Show, don't pair")
Asked (2026-12-27, question dialog): "Import matcher: four fix rounds in, every round's review finds new ways that automatic pairing of lines goes wrong. The latest: (1) at a bank that reuses transaction IDs, two real same-day, same-amount purchases downloaded in a different order get grouped as one, so one is marked "already in this import" and a duplicate goes unflagged; (2) chains of possible duplicates across two downloads, where following every flag keeps 1 of 4 real purchases (the same shape as an email alert plus a statement line, so a common path). All of it comes from the importer deciding which line IS which. How should we go on?" The owner's answer: **"Show, don't pair (Rec.)"**, whose option text was: "The matcher stops pairing. For each line it lists every same-amount candidate within the window (ledger entries and other files' lines) with the evidence: same ID, same date, payee likeness, and "this bank repeats IDs". Every line with a candidate is flagged for you, and no line ever points at another as its one twin, so chains and wrong groups can't happen. Bulk buttons work by evidence ("leave out lines with an identical candidate: same ID, amount and date"). About 1.5-2 agent days, mostly removing code, then a fresh verifier and red team. More decisions on overlapping imports; never a wrong automatic link." (Rejected: "One file at a time", "Keep fixing pairing".) Earlier answers stay in force where compatible: "1. A" (flag everything, decide nothing), "Flag them all", "Same
date for all", "Same 64 MiB cap".
- **Two entry points** (agent): `find` (Import; Investments' duplicate advice) lists each line's candidates with their
  evidence and decides nothing; `pair` (Reconcile, Investments' cash matching) keeps the one-to-one pairing against the
  ledger only. ADR-0028 (owner, 2026-10-24) decided Reconcile's "one-to-one assignment" and rejected "first-match
  pairing"; conventions.md says "probably the same line" (Reconcile) is about pairing; the owner's question was about
  Import ("automatic pairing of lines" across an import's files and the ledger). Reconcile pairs statement lines with
  postings, never lines with lines, so no chain or group across files can form there. No conflict with the answer:
  stated in A-import B.2 "Matching" and ADR-0027's amendment. JA-16's "mode parameter" becomes the two functions; their
  outcomes are JA-16's (Reconcile's `matched`, `probable`, `pair_to_check`).
- **Removed** (Import): one-to-one assignment for Import, the copy groups (round 4), the rank-maximal assignment over
  the import, `_never_silent`'s fallback and its union-find, `shared`, the `exact`/`possible`/`transfer_counterpart`
  kinds and `against` at the line's level, the `files`-sided reads (`_read_lines`, `_take`'s `keep`, `SCAN_LIMIT`),
  `DISTINCT_KINDS`, the `payee` basis, and `transfer_halves`' one-to-one and "which half stays" rule (now each line's
  list of other halves). Their tests went with them; the reconcile ones were kept and rewritten for `pair`.
- **The evidence** (agent, from the option text "same ID, same date, payee likeness, and \"this bank repeats IDs\""):
  `identical` (a shared plain id the bank does not repeat, the same amount and date: the owner's "Stricter exact"),
  `transfer` (T11), `same_id`, `nearby`; each candidate also carries the shared id's kind, `id_repeated`,
  `same_amount`, `days_apart`, `payee_likeness`. **"The bank repeats an id"** is what the call sees: the id with a
  `~dup<n>` anywhere (the import's lines or the postings read), on two postings, or on two lines of one file. A
  repeated id is never `identical`: a bank that gives one id to two purchases (p1_order) cannot have them told apart by
  it. Stated limit: a bank that reused an id only in a statement the call does not see is not known to.
- **The order of a list** (agent; found by a test of DR-2's probe A): identical, then transfer, then the rest by days
  apart (a shared id first on a tie), then ledger before import, date, file, place. Ordering `same_id` above `nearby`
  by kind alone put a repeated id 17 days away before the same amount on the same day. `strongest` is the strongest
  evidence among the listed candidates, not the first one's.
- **The bound** (agent): at most `MAX_LISTED` = 5 listed, `total` all of them (those by amount counted by bisection, so
  a crowd is counted, never read); ids read nearest first, at most `ID_SCAN` = 256 per id and list, past which `total`
  is a lower bound (`total_exact` false; IMP-0146: a stated limit of a local input's resource bound). 8 was tried first:
  a crowded import of 1,000-character payees reached the 64 MiB cap at 6,000 lines, and memory rose with it.
- **The bulk actions by evidence** (agent, from the option text; BL-1542 (2)): "Leave out all already in your ledger"
  = an `identical` candidate in the ledger; "Leave out all already in this import" = an `identical` candidate in a file
  added before the line's own. Identical evidence is symmetric between two copies, so a plain "leave out lines with an
  identical candidate" would drop both copies of one coffee; the file-added-first rule keeps the first file's copy. It
  uses the order files were added only to choose which copy stays, never what is flagged. No bulk leave-out by
  `transfer`, `same_id` or `nearby`: two real lines may share one candidate. Modelled in the tests (`_left_out`), built
  by I6/I10.
- **Restatus** (the dispatch): every parse lists all the import's lines of the account again; an earlier line whose
  list or count changes gets its new status; `review` is never cleared (RT2-3), so a line that loses its candidates is
  re-opened. Each status is now made as its draft is written (`status_of`), and an earlier line keeps its match as a
  digest, not its text.
- **The session store's tail read** (agent; found by the cost test): `sessions._backwards` re-copied the growing
  remainder of a line at every 64 KiB block, and `_tail_of` re-copied its buffer; reading a 10 MB edit line back took
  about 670 MB. Both now keep the blocks and join once. A read path of the store (shared with the Transactions draft),
  changed with an equivalence property and a memory test.
- **The cost test's memory bound: 1.5 to 2.5 times the plain twin** (agent; changing an expected bound, justified here
  per PROCESS.md §8): with every line of the crowded shapes carrying up to five candidates and every earlier line
  restatused when it gains one, the stored statuses are about five times round 4's. Measured after the changes above
  (3,000 lines): `editlog_same` 2.33 times (351 MB against 151 MB; its fold parses the whole edit log at once, filed as
  BL-1543), `files_same` 1.50, `session_long_same` 1.28, `session_same` 1.11, `keylist_same` 1.13, `ledger_same` 1.00.
  2.5 still catches a quadratic cost (round 1's V-4 was 19 times, this round's tail read 7 times). Time stays 5 times,
  now in CPU time (`time.process_time`, as S1043 made the backend's linear-time checks): the edit log's shape folds its
  session in the measured parse, and the fold's rewrite of the drafts files was 1.86 s of `write` calls in 3.8 s
  (profiled), 6.1 times its twin in a loaded full-suite run at f80cc4d1 and 3.5 times alone; wall-clock time measured
  the disk the other lanes were using, not the parse.
- **Each window in its read only** (agent, round 2's lesson): `_evidence` no longer re-checks the windows the reads
  enforce (a second guard hides the first's mutants).
- **A consequence to state** (for the owner, via the orchestrator): at a bank that gives one FITID to several lines,
  a re-imported OFX statement's lines are never `identical`, so no leave-out button applies: each is decided one by one.
  A CSV's `h:` keys are unaffected.

## Hand-off, fix round 5
- **Checks changed, each with its must-not-pass test** (`backend/tests/domain/test_match.py` unless named):
  - each line's candidates, by the spec written out in the test (`_spec`) → the property
    `test_every_line_lists_its_candidates_by_the_spec` (500 examples: ids with `~dup`, legacy keys, transfer legs,
    other currencies, 0/1/3-day windows, files or none); never silently new: a line with a candidate is never None
    there, and `test_an_identical_candidate_behind_a_crowd_is_listed_first`, `test_a_crowd_is_listed_to_the_bound_and_counted_whole`;
  - identical needs a plain id the bank does not repeat, the amount and the date → `test_the_same_id_amount_and_date_is_identical`,
    `test_the_same_id_and_amount_on_another_date_is_only_the_same_id`, `test_a_shared_key_with_another_amount_is_only_the_same_id`,
    `test_a_dup_element_is_never_an_id`, `test_an_id_the_bank_repeats_is_never_identical` (a `~dup` in the ledger, two
    postings, a legacy one), `test_an_id_its_own_file_repeats_is_never_identical`, `test_a_reused_id_with_new_coffees_is_never_identical`,
    `test_a_reference_alone_otherwise_is_only_the_same_id`;
  - the windows (each in its read only) → `test_a_shared_key_past_the_wide_window_is_no_candidate`,
    `test_the_narrow_windows_edges_are_inside`, `test_one_day_past_the_narrow_window_is_no_candidate`,
    `test_a_window_rule_key_is_used`, `test_a_transfer_leg_otherwise_is_no_candidate`;
  - a line never lists its own file's lines; counts exclude them → `test_a_line_never_lists_a_line_of_its_own_file`,
    `test_without_files_the_lines_are_never_each_others_candidates`;
  - no line points at one twin → `test_no_line_points_at_one_twin_each_lists_the_other`, at parse
    `test_an_overlapping_second_file_is_matched_within_the_import`, `test_two_lines_and_one_posting_each_list_the_posting`;
  - the bound and the count → `test_a_crowd_is_listed_to_the_bound_and_counted_whole`, `test_a_candidate_found_by_id_and_by_amount_is_counted_once`,
    `test_one_id_on_more_postings_than_the_scan_says_the_count_is_a_lower_bound`, at parse `test_a_crowd_is_listed_to_its_bound_and_counted`;
  - the order → `test_every_candidate_is_listed_identical_and_transfer_first_then_the_nearest`,
    `test_the_ledgers_candidates_come_before_the_imports_of_the_same_evidence_and_days`, the property
    `test_the_order_files_are_added_never_changes_a_lines_list`, at parse `test_files_added_in_any_order_give_every_line_the_same_match`;
  - the bulk actions by evidence never leave out a real purchase (modelled, BL-1542 (2)) →
    `test_overlapping_csv_downloads_keep_every_real_coffee` (RT2-1's probes 7 and 7b), `test_the_red_teams_shapes_list_every_candidate_and_never_lose_a_purchase`
    (H1's p1_order P1-P4 and H2's p2_chain C1-C3, both add orders, each against `_spec`), `test_leaving_out_by_evidence_keeps_every_real_line_once`
    (the verifier's round-4 recovery oracle, 600 random imports), at parse `test_leaving_out_by_evidence_keeps_every_real_line_once`,
    `test_a_bank_that_reuses_ids_keeps_both_purchases`;
  - every line with a candidate needs review; restatus never clears it and follows the list → at parse
    `test_no_candidate_leaves_a_line_out_or_decides_it`, `test_an_earlier_line_given_any_candidate_needs_review`,
    `test_a_later_file_joins_an_earlier_lines_candidates`, `test_a_file_in_another_currency_never_clears_an_earlier_lines_flag`;
  - Reconcile's `pair`, ledger only, one to one, rank-maximal → `test_reconcile_keeps_the_tiers_order_and_pairs_the_most`
    (400 examples against a brute force), `test_more_pairs_never_cost_an_exact_one` (Irving's three cases),
    `test_a_crowd_of_like_lines_meets_a_crowd_of_like_postings_one_to_one`, `test_in_reconcile_only_a_crowded_line_left_over_is_a_pair_to_check`,
    `test_a_not_alike_pair_takes_no_posting_in_reconcile`, `test_the_alike_threshold_is_a_rule_key`;
  - the direct transfer's other halves listed → `test_every_other_half_is_listed_the_nearest_first`, `test_otherwise_no_transfer_half`;
  - the store's tail read → `backend/tests/platform/test_session_tail.py` (equivalence with a plain split at block sizes
    1-9, 300 examples; a 10 MB line read in at most four times its size);
  - the cost → `tests/importing/test_match_cost.py` (seven shapes; memory bound 2.5 times, the decision above).
- **Fuzz** (scratch `s1510-fix5/fuzz5.py`, the verifiers' fuzz4 adapted to lists): 3 seeds by 3,000 random imports (up
  to 4 files of up to 8 lines, copies across files, up to 12 postings, legacy and transfer legs), each against `_spec`
  and against a permutation of its files: 0 differences.
- **Self-mutation** (`scripts/mutants.py`, plan `s1510-fix5/mutants.toml`, under the heavy gate, each run on its copy's
  own `backend/src`, asserted by the command): 24 mutants on the changed lines (identical's repeat, date and amount;
  the repeat flag and its three sources; the own-file exclusion in the read and in the count; the id, amount and
  transfer windows; a transfer from any keyed leg; nearby never read; the id-only count; restatus clearing a flag or
  ignoring a changed list; a draft not flagged; Reconcile's crowd left unmarked and its turn taking one short; the
  halves' window; the tail read's split and its trailing break): 24 tried, 24 killed, 0 survived.
- **Base-commit run** (`PYTHONPATH=<git archive of d1b6583f>/backend/src`, `app.__file__` printed inside the tree):
  `test_match.py` fails to import there (`EVIDENCE`, `find`, `pair`, `Listing`); 27 tests of `test_parse_match.py`,
  `test_session_tail.py` and `test_encoder.py` fail (every changed shape, the bulk and red-team shapes, the long-line
  memory test); the rest pass there (the byte bound, the one-pass read, the stop, the windows' read, the keys, the
  store's tail equivalence: guards of behaviour this round keeps). The old matcher's failure on H1 and H2 is the red
  team's own run at d1b6583f (`s1510-rt-data3/rerun.txt`).
- **Removed:** in `app.domain.match`, the Import half of `match` (one-to-one assignment over the import, `_copies`,
  `_unit`, `_copy_basis`, `_never_silent` with its union-find, `shared`, `_read_lines`, `_take`'s file filter,
  `SCAN_LIMIT`, `DISTINCT_KINDS`, the `files`-sided reads, the `payee` basis) and `transfer_halves`' pairing; in
  Import, `status.match`'s `kind`/`against`/`matches`/`shared` (`backend/src`: 577 lines removed, 588
  added, the store's tail read and the contract's fields included). Of `test_match.py`'s 79 test functions, 61 were
  removed or renamed and 47 new ones written (65 now); the tests of the removed machinery
  (copies, groups, chains, the never-silent fallback, the assignment over files) are gone; the Reconcile ones were
  rewritten for `pair`.


## Data-safety red team run 3 and verifier round 4 (at be0fb56e)
Red team: FAIL (RT3-1 High, RT3-2 Medium, RT3-3 Low). Verifier: PASS WITH FINDINGS (V4-1 Medium = RT3-3, V4-2 to V4-4
and V4-6 Low, V4-5 a note).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT3-1 | High | a | Fixed at the root by the owner's "Bank IDs only (Rec.)": `h:` is never identical. The red team's two tests are `test_parse_match.py::test_two_look_alike_purchases_split_across_two_statements_are_both_kept` and `::test_a_look_alike_of_a_saved_line_is_never_already_in_your_ledger`; in the domain `test_two_look_alike_purchases_either_side_of_a_statements_cut_off_are_both_kept`, `test_a_look_alike_of_a_ledger_line_is_never_already_in_your_ledger`. |
| V4-2 | Low | a | Fixed by the same rule: `test_a_line_the_bank_redated_never_makes_a_later_purchase_already_in_your_ledger` (the verifier's test). |
| RT3-2 | Medium | a | Fixed: each line's own file's window for the ledger, the wider of the two for a pair of lines (decision below). `test_a_later_files_window_never_relists_an_earlier_line`, `test_two_files_with_other_windows_list_each_other_whatever_the_order` (the red team's), `test_an_earlier_files_own_window_is_kept_when_a_later_file_is_read`; domain `test_each_line_reads_the_ledger_with_its_own_window`, `test_two_lines_of_two_files_take_the_wider_of_their_windows`, the spec property with a window per line. |
| RT3-3 / V4-1 | Low / Medium | a | Fixed: the files are numbered in the order they were added (decision below). `test_parse_match.py::test_more_downloads_than_the_bound_keep_one_copy` (seven downloads, the first added the one its content ranked last), `test_more_copies_than_the_bound_keep_one_after_the_bulk_actions` (7-9 downloads, shuffled). |
| V4-3 | Low | d | Stated limit in A-import B.2 "As built" (re-adding an overlapping statement eight times reaches the 64 MiB; refused cleanly). |
| V4-4 | Low | c | Fixed: `test_a_key_shared_beside_a_legacy_reference_is_a_key` (the verifier's test; kills m17). |
| V4-5 | note | – | BL-1543 kept on this branch; lane/import-email's renumbers at the merge (the verifier's reading). |
| V4-6 | Low | c | Fixed: a memory bound per shape, 1.75 times (2.5 for the edit log's shape, BL-1543), from two measured runs. |

## Decisions, fix round 6 ("Bank IDs only")
Asked (2026-12-27, question dialog): "Import matcher (S1510), 6th round. A real purchase can be lost through the bulk leave-out on the default CSV path. Two look-alike purchases (same day, amount and payee) on either side of a statement's cut-off get the same Finzytrack-made CSV key, so they are called 'identical' and the bulk leave-out drops one. A bank re-dating a line between downloads does the same. Finzytrack's content key cannot tell two such purchases apart. What should the bulk 'Leave out all already in your ledger / this import' rely on?" The owner's answer: **"Bank IDs only (Rec.)"**, whose option text was: "Cleanest. 'Identical', and so the bulk buttons, need a shared bank-given ID (OFX transaction ID, or a reference column the CSV rule maps), plus the same amount and date. Lines that match only on Finzytrack's content key (date, amount, payee) are flagged 'same date, amount and payee' and decided one by one. Re-importing an overlapping CSV with no reference column means a click per overlapping line. Your nightly email lines never match statement lines as identical anyway. About half a day, mostly removal, then a verifier and a red team on the bulk only." (Rejected: "Remove the bulk buttons", "Keep it, state the limit".) The owner added: "Am aghast that we're in the 6th round of reviews/fixes here and want to note the pattern: Whenever we try to do something clever or make a guess about the data, edge cases come back to bite us. So we end up simplifying by policy. How come, in this case, we didn't do so earlier? I'd have really loved to avoid 6 rounds on this. I'm almost tempted to remove the bulk buttons, which would have made the 6 rounds utterly wasted".
- **Which kinds are the bank's** (agent; the brief: "decide and justify"): `BANK_KINDS` = `ofx` (an OFX FITID; a CSV
  rule's `reference` column, when built, is keyed by a bank kind and joins it, DR-9), `email` (the hash of the bank
  email's Message-ID, which the sender's mail system gives, in the role of a FITID; A-email-import keeps a fetched-again
  alert "Already in your ledger" by it), and the payment references `upi`, `imps`, `neft`, `rrn`. A legacy key is read
  as one of these kinds (`ofx_id`; `external_id` typed `OFX`, `UPI`, `IMPS`, `NEFT`, `RRN`): v0.3 wrote them only from
  a parsed OFX FITID (its import view's `tx.FITID`) or an email's bank reference; its `CSV` and `EMAIL_MESSAGE_ID`
  types were never read. An allowlist, so a kind that is neither (an unknown `v1:x:`, text with no kind) is never
  identical either. Open for lane/import-email (hand-off): the `email` element's fallback for a mail with no Message-ID
  hashes the raw `From`, `Date` and body, which Finzytrack makes from content.
- **`same_details`** (the owner's "flagged 'same date, amount and payee'"): a shared `h:` element with the same amount
  and date and no identical bank id. An `h:` shared with another amount or date (a saved line edited since) stays
  `same_id`: still flagged, by its key. Order: identical, transfer, then by days, and on a tie `same_details`, `same_id`,
  `nearby`. No bulk action reads it (`_left_out` and BL-1542 (2) unchanged: identical only).
- **The windows (RT3-2), the simplest correct rule:** a ledger posting is read with the line's own file's window; two
  lines of two files with the wider of their windows. "Each line its own" alone would let a line list a line that does
  not list it back (the red team's add-order case), against round 5's "each lists the other"; the wider keeps the
  relation symmetric. Built as one more key in the amount lists (`(currency, amount, window)`), each list read with
  `max(own, its window)`, so each window still lives in its read alone. The source's window is held in its meta
  (`window_days`); a source staged before this round has none and takes the rule key's default (no released build
  staged one).
- **The files by the order added (RT3-3/V4-1), by removal:** `matching.signature` and `file_numbers` are removed and the
  operation passes the order each file was added. The bulk action already keeps "the first file's" copy; with the files
  numbered that way, a line's identical candidates sort the first added first, so the bound of 5 never hides the copy
  that decides whether the line is left out (identical sorts before every other evidence, the ledger's first, and a
  ledger identical candidate leaves the line out by itself). Round 2's content numbering served "no file order" for the
  one-to-one assignment, superseded by "Show, don't pair"; what still holds without it: whether a line is flagged, its
  count and its evidence never depend on the order (the property `test_the_order_files_are_added_changes_no_flag_count_or_candidate`).
  What depends on it: which of more than five equal candidates are listed (stated in B.2). "Never cut identical
  candidates" was the alternative: it needs no order, but one line re-added in many files makes each line's list as
  long as the files (quadratic in the import's lines); a status flag would be new mechanism.
- **Why it took six rounds** (for the owner's question, through the orchestrator): from round 1 the `h:` key was
  treated as an id like a FITID, because ADR-0026 made it an `import-key` element beside the bank's and the exact tier
  was written over "an import-key element". It is a guess (two lines that look the same are the same), and each round
  fixed the mechanism around it (pairing, groups, chains, the bound) instead of asking whether the key could carry
  "identical" at all. The rubric's "simplify option after the second failed round" (2026-12-27) came after round 4.

## Hand-off, fix round 6
- **Checks changed, each with its must-not-pass test** (`backend/tests/domain/test_match.py` unless named):
  - identical needs a bank-given kind (`BANK_KINDS`) → `test_a_bank_given_id_with_the_same_amount_and_date_is_identical`
    (each kind), must-not-pass `test_no_other_kind_is_ever_identical` (`h:` in v1 and v2, an unknown kind, text with
    no kind), `test_a_content_key_alone_is_only_the_same_details_in_the_ledger_and_in_the_import`,
    `test_a_bank_id_beside_a_content_key_is_identical`; the spec property (`_spec` now with `same_details`, a window per
    line, `v1:h:y` and `v1:csv:z` in its pool);
  - `same_details` → the tests above, `test_a_content_key_with_another_amount_or_date_is_only_the_same_id`,
    `test_no_line_points_at_one_twin_each_lists_the_other`, at parse `test_overlapping_csv_downloads_are_flagged_line_by_line_and_never_left_out`;
  - the bulk never loses a purchase by a content key (RT3-1, V4-2) → `test_two_look_alike_purchases_either_side_of_a_statements_cut_off_are_both_kept`,
    `test_a_look_alike_of_a_ledger_line_is_never_already_in_your_ledger`, `test_a_line_the_bank_redated_never_makes_a_later_purchase_already_in_your_ledger`,
    at parse `test_two_look_alike_purchases_split_across_two_statements_are_both_kept`,
    `test_a_look_alike_of_a_saved_line_is_never_already_in_your_ledger`; the recovery oracle
    `test_leaving_out_by_evidence_never_loses_a_purchase_and_keeps_a_bank_line_once` (4 seeds x 120 imports: look-alike
    purchases, OFX and CSV downloads mixed, up to nine downloads, a window per download, ledger entries keyed by FITID or
    by content; against `_spec`; never a purchase lost, never an OFX purchase kept twice nor kept when the ledger holds
    its FITID, every line with another copy flagged);
  - each line's own window, the wider for a pair (RT3-2) → `test_each_line_reads_the_ledger_with_its_own_window`,
    `test_two_lines_of_two_files_take_the_wider_of_their_windows`, `test_a_window_out_of_range_or_missing_is_refused`,
    at parse `test_a_later_files_window_never_relists_an_earlier_line`, `test_an_earlier_files_own_window_is_kept_when_a_later_file_is_read`,
    `test_two_files_with_other_windows_list_each_other_whatever_the_order`;
  - the files numbered as added (RT3-3, V4-1) → `test_more_copies_than_the_bound_keep_one_after_the_bulk_actions`, at
    parse `test_more_downloads_than_the_bound_keep_one_copy`; what the order may not change:
    `test_the_order_files_are_added_changes_no_flag_count_or_candidate`, at parse
    `test_files_added_in_any_order_give_every_line_the_same_match`;
  - V4-4 → `test_a_key_shared_beside_a_legacy_reference_is_a_key`; V4-6 → `tests/importing/test_match_cost.py` (1.75,
    2.5 for the edit log's shape).
- **Base-commit run** (a full `git archive` of be0fb56e with this round's two test files copied in,
  `PYTHONPATH=<tree>/backend/src:.`, `app.__file__` printed inside the tree): `test_match.py` fails to import there
  (`BANK_KINDS`); in `test_parse_match.py` 10 fail (the changed order test, the three CSV-overlap cases, both RT3-1
  tests, the three window tests' cases but one, the seven-downloads test) and the rest pass, among them the guards
  `test_overlapping_ofx_downloads_keep_every_real_line_once` (the bank-id path the round keeps) and the window test's
  `window_0_first` case (there the later file's window was the wider one). The red team's own `test_h1_split_day.py`
  and `test_p2_window.py` pass at this round's head.
- **Self-mutation** (`scripts/mutants.py`, plan `s1510-fix6/mutants.toml`, under the heavy gate, each run on its
  copy's own `backend/src`, asserted by the command): `h:` as a bank id, `h` in `BANK_KINDS`, `email` out of it,
  identical ignoring the repeat, `same_details` for any kind or never, its repeat flag dropped, the pair's window the
  line's own or the candidate's only, the count by the line's own window, the windows' range and length unchecked,
  the files numbered in reverse, every line given the current file's window, the stored window ignored or not stored:
  16 tried, 16 killed, 0 survived. `BANK_KINDS` was then written as a literal (the globals check could not read the
  starred form); its three mutants (`h` in, `email` out, `rrn` out; `mutants2.toml`) run again on it: 3 tried, 3 killed.
- **Cost** (V4-6, two runs per shape, `s1510-fix6/measure_cost.py`): memory against the plain twin `files_same` 1.50,
  `session_long_same` 1.29, `session_same` 1.12, `keylist_same` 1.12, `ledger_same` 1.01, `ledger_long_same` 1.00,
  `editlog_same` 2.32-2.37; CPU 1.3-1.9, the edit log's 3.4.
- **Removed:** `matching.signature` and `matching.file_numbers` (the files' content numbering), and `h:` from the
  kinds that make a line identical.

## Data-safety red team run 4 and verifier round 5 (at 4929f727)
Red team (bulk only): FAIL (R4-1 High). Verifier: PASS WITH FINDINGS (V5-1 Medium, V5-2 to V5-4 Low).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R4-1 | High | a | Fixed at the root by the owner's "Remove the bulk buttons (Rec.)": no action leaves lines out by their evidence. A bank that renumbers its FITIDs per download (R4-1, R4-2), builds them from the date, amount and payee (R4-3), or a v0.3 legacy OFX id (R4-4) gives two purchases one id the call cannot see as repeated; `identical` still labels them, and both rides stay flagged. The red team's four probes are tests: domain `test_r4_1_ids_renumbered_per_download_flag_both_rides`, `test_r4_a_saved_ride_with_the_same_fitid_leaves_both_new_rides_flagged[R4-2-saved, R4-4-legacy]`, `test_r4_3_a_fitid_made_from_the_content_flags_the_second_ride`; at parse `test_r4_1_ids_renumbered_per_download_leave_both_rides_flagged`, `test_r4_a_saved_ride_sharing_a_fitid_leaves_both_new_rides_flagged[...]`, `test_r4_3_a_fitid_made_from_the_content_leaves_the_second_ride_flagged`. |
| V5-1 | Medium | b | Filed: BL-1546 (a CSV rule's `reference` column; the next free number after this branch's BL-1543 and lane/import-email's BL-1544 and BL-1545, read from both checkouts; lane/import holds none in the 154x block). |
| V5-2 | Low | a | Fixed: `same_details` is read from the stated fields (decision below). `test_look_alikes_have_the_same_details_whatever_their_ordinal` (the verifier's probe), `test_a_saved_line_whose_payee_was_edited_is_only_the_same_id`, `test_the_payees_are_compared_as_written`, `test_no_payee_on_either_side_is_not_the_same_details`; at parse `test_look_alikes_in_two_csvs_have_the_same_details_whatever_their_ordinal`. |
| V5-3 | Low | a | Fixed: Reconcile's `matched` needs a shared bank-given id the bank does not repeat (ADR-0028's amendment of 2026-12-28). `test_reconcile_never_calls_a_content_key_or_an_unknown_kind_matched` (the verifier's probe, four kinds), `test_reconcile_never_calls_an_id_the_bank_repeats_matched` (two postings, two lines, a `~dup`), the brute force `_pair_tier` with the repeat. |
| V5-4 | Low | a | Fixed: each candidate carries `id_source` (`bank`, `content`, `other`, or null) on the wire. `test_no_other_kind_is_ever_identical` (each kind's source), `test_overlapping_ofx_downloads_flag_every_copy_identical`, `test_each_line_lists_its_ledger_candidates_before_it_is_staged` (the wire's whole entry), the spec property. |

## Decisions, fix round 7 ("Remove the bulk buttons")
Asked (2026-12-28, question dialog): "Import matcher (S1510): 'Bank IDs only' still loses a real purchase when a bank breaks the OFX rule that its transaction IDs are unique (it renumbers IDs per download, or builds them from date, amount and payee). Two same-day, same-fare rides then share an ID, and 'Leave out all already in your ledger / this import' drops one. It is rare, and Finzytrack cannot always detect such a bank. What should happen to the bulk leave-out buttons?" The owner's answer: **"Remove the bulk buttons (Rec.)"**, whose option text was: "Cleanest, and the simplest code (removal). Every flagged line is decided by you one by one; the candidate list with its evidence stays and makes each decision quick. No bulk action trusts a bank's ID anymore. Cost: overlapping re-imports take a click per overlapping line. Overlaps are avoidable: each file's row already shows where your ledger's lines for that account end, so you download from there. The rounds aren't wasted: the per-line evidence and flags built in rounds 5-6 are what you'd use." (Rejected: "Keep them, state the limit", "Distrust self-contradicting IDs".) This supersedes "bulk button per group" (2026-12-27, "1. A") and the bulk parts of "Show, don't pair" and "Bank IDs only".
- **What was removed** (the bulk actions were specified and modelled in the tests, never built): both leave-out actions from A-import Part A item 4, B.2 "Matching" and its As built, Flow 1 step 3, Flow 2's overlapping files, the review table's chips, B.7 (I9's row), BL-1542 (2) and ADR-0027 (a new amendment bullet; the earlier bullets stay as history); in the tests `_left_out` (both files), `_check_bulk` (now `_check_flagged`: the spec and "every copy is flagged", nothing left out), `test_more_copies_than_the_bound_keep_one_after_the_bulk_actions`, `test_more_downloads_than_the_bound_keep_one_copy`, and every assertion on what a bulk action leaves out; the recovery oracle keeps its generator and checks the spec and the flags only.
- **The files' numbers** (the brief: "keep add-order numbering only if something else needs it"): kept, as each file's place in the session (`_earlier`'s `order[src.source_id] = k`, the new file `max + 1`). Something else needs a number per file: a line never lists its own file's lines (`find`'s `files`, the reads' `own` spans), and ties between equal candidates need a stable order. The place in the session is the number the operation already has; nothing was added to make it. What existed only for the bulk was the reason given for it ("so the bound never hides the copy the bulk action keeps", RT3-3) and the two tests above, both removed. The order still decides which of more than five equal candidates are listed (a stated limit, kept in B.2).
- **`same_details` from the stated fields** (V5-2; the brief): the same date, the same amount and the same payee, compared as written (the line's payee, else its narration, as the draft shows it; the posting's payee, else its narration), whatever the keys. Not empty: two lines with neither payee nor narration are not "the same payee" (a label must not claim what it cannot see). An `h:` shared with another payee (a saved line whose payee was edited) is `same_id`. A line with an id the bank repeats and the same details is `same_details` with `id_repeated` true (the label says what is the same; the flag says the id tells nothing).
- **The list's order on a tie** (agent; found by the spec property after V5-2): fix round 6 ordered equal days by evidence (`same_details`, `same_id`, `nearby`). With `same_details` now found by amount too, that order promoted a look-alike from the amount's crowd, which `find` reads nearest first and at most five per list, past candidates it never read: the listed five differed from the spec's. On a tie a candidate sharing an id now comes first (round 5's rule: ids are read whole, up to `ID_SCAN`), then the ledger's, date, file, place. Stated: among more than five same-amount candidates on one day, a `same_details` one may be counted and not listed (the count says "5 of N").
- **Reconcile's `matched`** (V5-3; the brief: "apply 'Bank IDs only' to Reconcile's `pair`"): a shared plain element of a bank kind the bank does not repeat (read as `find` reads it, every statement line one file), the same amount and date. A pair sharing any other id within the narrow window with the same amount is judged by the amount rule (`probable` when the payees are alike), else `pair_to_check`. Without that fall-through a shared content key would make a same-day, same-amount, same-payee pair weaker (`pair_to_check`) than the same pair with no key (`probable`). The tiers and the assignment are unchanged (both kinds are the possible tier). Recorded in ADR-0028's amendment of 2026-12-28.
- **`id_source`** (V5-4): `bank` when a `BANK_KINDS` element is among the shared ones, else `content` for `h:`, else `other`; null with no shared id. A new field beside `shared_id` (key, legacy, reference), which says what the element is, not who made it.
- **Restatus** unchanged: every line with a candidate stays flagged; a flag is never cleared by a later file.
- **"Keep all" removed too** (the orchestrator's decision, 2026-12-28, after this round's hand-off asked; it applies the owner's own option text, "Every flagged line is decided by you one by one"): "Keep all" was still on every chip (BL-1542 (2), A-import B.2). It cannot lose a purchase, but one click could save true copies twice. Removed from BL-1542 (2), A-import (the chips, B.2 and its As built, B.7's I9 row) and ADR-0027's amendment: no chip makes a bulk decision of either kind. Docs only; nothing was built.

## Hand-off, fix round 7
- **Checks changed, each with its must-not-pass test** (`backend/tests/domain/test_match.py` unless named):
  - no action leaves a line out by its evidence (R4-1 to R4-4; the bulk actions removed): every line whose purchase
    is on another file's line or in the ledger is flagged, whatever its evidence → `_check_flagged` in
    `test_the_red_teams_shapes_list_every_candidate_and_never_lose_a_purchase` (P1-P4, C1-C3),
    `test_every_copy_of_a_purchase_is_flagged_by_the_spec` (4 seeds x 120 imports, both add orders),
    `test_overlapping_csv_downloads_flag_every_copy`, the R4 tests (`test_r4_1_...`, `test_r4_a_saved_ride_...[R4-2-saved,
    R4-4-legacy]`, `test_r4_3_...`), the RT3-1 and V4-2 tests (now "both flagged"); at parse the R4 tests,
    `test_overlapping_ofx_downloads_flag_every_copy_identical`, `test_overlapping_csv_downloads_are_flagged_line_by_line`,
    `test_a_bank_that_reuses_ids_flags_both_purchases`, `test_no_candidate_leaves_a_line_out_or_decides_it` (kept);
    restatus never clears a flag: `test_an_earlier_line_given_any_candidate_needs_review`,
    `test_a_file_in_another_currency_never_clears_an_earlier_lines_flag` (kept, unchanged);
  - `same_details` from the stated fields (V5-2) → `test_look_alikes_have_the_same_details_whatever_their_ordinal`,
    `test_a_saved_line_whose_payee_was_edited_is_only_the_same_id`, `test_the_payees_are_compared_as_written`,
    `test_no_payee_on_either_side_is_not_the_same_details`, `test_no_other_kind_is_ever_identical` (each kind with the
    same and another payee), the spec property (`_spec`: details by the fields; lines' payees now include the empty
    text); at parse `test_look_alikes_in_two_csvs_have_the_same_details_whatever_their_ordinal`;
  - `id_source` (V5-4) → `test_no_other_kind_is_ever_identical` (`content`, `other`),
    `test_a_bank_id_beside_a_content_key_is_identical` (`bank`), `test_two_coffees_with_their_own_fitids_in_one_file_read_twice_are_each_flagged_identical`,
    the spec property; at parse `test_each_line_lists_its_ledger_candidates_before_it_is_staged` (the wire's whole
    entry), `test_overlapping_ofx_downloads_flag_every_copy_identical`, `test_two_look_alike_purchases_split_across_two_statements_are_both_flagged`;
  - the list's tie order (a shared id first) → the spec property and `test_every_copy_of_a_purchase_is_flagged_by_the_spec`
    (both compare the listed five with the spec's; the evidence-first order failed them);
  - Reconcile's `matched` needs a bank-given id the bank does not repeat (V5-3) →
    `test_reconcile_never_calls_a_content_key_or_an_unknown_kind_matched`, `test_reconcile_never_calls_an_id_the_bank_repeats_matched`,
    `test_in_reconcile_a_shared_id_past_the_window_is_a_pair_to_check_however_alike`, `test_an_id_on_a_crowd_of_postings_is_never_matched`,
    `test_reconcile_keeps_the_tiers_order_and_pairs_the_most` (400 examples against the brute force, which now reads
    the repeat), `test_more_pairs_never_cost_an_exact_one`, `test_exact_pairs_are_a_maximum_matching_too` (its ids no
    longer repeated, so it still tests the exact tier's maximum).
- **Base-commit run** (the working tree at 4929f727 with only this round's three test files changed;
  `backend/.venv/bin/python -c 'import app; print(app.__file__)'` printed `<s1510 checkout>/backend/src/app/__init__.py`,
  the base's source; under the heavy gate): 60 failed, 192 passed (`s1510-fix7/base_run.txt`). Most fail for the
  missing `id_source` (the spec property, every test through `_check_flagged`, the wire's entry) and for V5-2 and V5-3
  (`test_look_alikes_...`, `test_a_saved_line_whose_payee_was_edited_...`, `test_the_payees_are_compared_as_written[Cafe-Cafe]`,
  `test_reconcile_never_calls_...` (all seven), `test_an_id_on_a_crowd_of_postings_is_never_matched`, the three
  `test_more_pairs_never_cost_an_exact_one` cases, the Reconcile brute force). The R4 tests fail at the base only by
  `id_source`: their flags held there too, since the bulk actions were never built; what the red team's probes caught
  was the tests' `_left_out` model, now removed. A removal of an unbuilt, modelled action has no other must-not-pass.
- **Self-mutation** (`scripts/mutants.py`, plan `s1510-fix7/mutants.toml`, under the heavy gate, each run on its
  copy's own `backend/src`, asserted by the command): `same_details` ignoring the payee, allowing empty payees,
  casefolding them, ignoring the date, only with a shared id, never with one, from the `h:` key again; `id_source`
  without `other`, or `content` before `bank`; identical ignoring the repeat or of any kind; the tie order by evidence,
  or none; Reconcile's `matched` of any kind, ignoring the repeat, with no repeat read; a shared id always a pair to
  check, past the window not checked, or dropped when not alike; the wire dropping `id_source`: 20 tried, 19 killed,
  1 survived (`pair-shared-window-ignored`: `test_in_reconcile_a_shared_id_past_the_window_is_a_pair_to_check_however_alike`
  added; `mutants2.toml` run again: 1 tried, 1 killed). In all 21 tried, 21 killed after the added test.
- **Removed:** the tests' bulk model (`_left_out` in both test files, `_check_bulk`, two bulk-only tests, every
  left-out assertion), the bulk actions from A-import (Part A item 4, Flow 1 step 3, Flow 2, the chips, B.2 and its
  As built, B.7's I9 row), BL-1542 (2) and ADR-0027 (a superseding bullet); the reason "so the bound never hides the
  copy the bulk action keeps" from `match.py`, `matching.py`, the operation's comment and the docs. No production
  code existed for the bulk actions. Diff, `backend/src`: 96 added, 64 removed (`match.py` 78/54, of which most is
  the docstring); tests 397 added, 232 removed.
- **Stated limits kept or added:** a bank that gives two purchases one id the call cannot see repeated has them
  labelled identical (a label only); among more than five same-amount candidates on one day, a `same_details` one
  may be counted and not listed; which of more than five equal candidates are listed depends on the order the files
  were added.

## Verifier round 6 (at a577427d)
PASS WITH FINDINGS (V6-1 Medium; V6-2 to V6-4 Low). Its probes (`s1510-verify6/probes/test_v6_probes.py`, in the
session scratchpad) pass on a577427d: they show the case behind V6-1 (a renumbered FITID gives a new ride `identical`
evidence against a saved one) and that Reconcile's one-to-one pairing still accounts for both rides; no code changed.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V6-1 | Medium | b | Fixed (docs): the spec no longer shows `identical` as the fact "Already in your ledger" or "Already in this import" (decision below). A-import Part A item 4 (the chip "Same bank ID · N", the line's Status, the Status kinds, the ⋯ menu's wording), item 3 (the file's state), item 5 (the counts), item 1 (the "Needs review" set), Flow 1 steps 3 and 6, the AI path's reply, "The ledger changed" state, Part A "Finance meaning", B.2's toast, the boards' superseded words; A-transactions' Status registry line; ADR-0027 (a new amendment bullet); BL-1542 (2). |
| V6-2 | Low | b | Fixed: A-import "Finance meaning" says identical rests on an ID the bank gave (B.2's bank kinds), never Finzytrack's own `h:` content key, as B.2 does. |
| V6-3 | Low | b | Fixed: A-accounts B.3 "Matching" 1 states Reconcile's exact tier as ADR-0028's amendment of 2026-12-28 (a shared bank-given id the bank does not repeat, with the same amount and date; another shared id at most `probable`). `lane/accounts` carries this edit at its next merge of `lane/import` or `next`. |
| V6-4 | Low | c | Fixed: job 4 says importing the same file twice "adds nothing you do not keep"; Flow 2 names the evidence of overlapping copies (`identical` by a bank ID, `same_details` for the same date, amount and payee, `nearby` otherwise). |

## Decisions, landing
- **Labels state evidence, never a conclusion** (V6-1; the orchestrator's decision, 2026-12-28, under the owner's
  rules "Show, don't pair" (evidence, never a verdict) and "make no guess about the data"). "Already in your ledger"
  is a verdict: at a bank that reuses ids a new purchase carries a saved one's id, its evidence is `identical`, and a
  person deciding one by one on that label would leave a real purchase out. So the chip counts the evidence ("Same bank
  ID · N"), a line's Status names it and where it was found ("Same bank ID, amount and date as a ledger entry" or "...
  as a line in march.ofx"), and one chip covers both the ledger and the import's other files. Recorded in ADR-0027's
  amendment ("Labels state evidence, never a conclusion").
- **The same rule applied to the neighbouring words** (agent, applying the decision above; docs only): the transfer
  chip and Status say "Possible other half of a transfer" (the transfer evidence is the same amount on a leg with
  another account's key inside the window, which two transfers of one amount share); the footer counts "to decide ·
  left out by you · to save" (since "1. A" nothing is left out but by you, so "already in your ledger" was a count of
  a default that no longer exists); the toast and the AI path's reply say "You left out 1"; "The ledger changed" names
  the evidence. Kept as written: Part A's finance example of a transfer counterpart (it narrates what the example's
  ledger holds, not a label) and every quoted owner answer and earlier review record.
- **Not changed here** (stated): A-email-import still says "Already in your ledger, set aside by default" in many
  places, which "1. A" (2026-12-27) and this rule supersede; its own slices (EM matcher work on `lane/import-email`)
  align it; the boards keep their words, and the text wins (A-import's "Superseded on the boards" note names them).
  The operation's field description (`operations.py`, `contracts/operations.json`) describes `transfer` as "the other
  half of a transfer already in your ledger": a description of the evidence kind for a caller, with "A label only"
  beside it; left for I10's wire review.
- **Backlog at landing:** no row is `in-progress` for this slice (its work is A-import B.7 I5 part 1). Carried open,
  each filed by this slice: BL-1529 (I5 part 2, revalidation), BL-1530 (v0.2.x email ids), BL-1542 (the rest of "flag
  everything": the Save gate, one-by-one decisions, counts, re-open, `~dup` at save), BL-1543 (the fold's memory),
  BL-1546 (a CSV rule's `reference` column). CAP-IMP-DEDUPE and CAP-IMP-TRANSFER-PAIR stay `planned` until I8/I10.
- **Roadmap:** `lane/import`'s row lists its landed slices, S1510 with them.

## Retro
Seven rounds on one mechanism: every guess the matcher made about the data (pairing, a content key as identity, a
bank's id as identity, a verdict as a label) was a finding until the owner simplified it by policy. EP-30 and IMP-0051
already ask for simplify-first and an options note before a second fix round; they were not applied here until the
sixth. Owner batch: the simplify option goes in the second failed round's options note (owner, 2026-12-27).
