# S1019: One decoder of the mirror's `postings` rows, one home per kernel value, and a golden of `key_digest`

## Brief
- **Goal:** two backlog rows of one lane and one kind (Θ1 kernel values), batched.
  - **BL-1034 (Θ1 K2; broad review R-20 A-4, R-46 A-10/A-24, R-47 A-11, R-48 A-16).**
    - **One decoder.** S1018 moved the two decoders of the mirror's `postings` rows into the kernel unchanged:
      `kernel.booked.booked_of_rows` (the preview's old values, `effect.entries`) and `kernel.found.found_of_rows`
      (the TransactionId resolver, `targets.resolve`). They read the same columns with different validation, a
      different answer to an unreadable row (raise against skip or None) and two classes named `Shown`
      (`effect.Shown`, `found.Shown`). Now: one decoder in `kernel/booked.py` gives one `BookedTxn` (with
      `BookedPosting`s), under one validation; `effect` and `targets` project from it; the store's three reads of
      `postings` (sums, by digest, by reference) take their SQL text from that module. `found.py` goes; `found.Shown`,
      `ShownPosting`, `Found` and `booked.Booked` are replaced by `BookedTxn`; `booked.Leg` moves to `effect` (it is
      the preview's display of a posting, not a decoded row).
    - **Where the two disagreed, the stricter rule that fails closed** (each stated in the decoder's docstring and
      tested on both former behaviours): any value of another shape makes the whole read fail (the store answers
      None: the preview lists no entries; `txn.batch` refuses `targets_unread`), where `found_of_rows` skipped a row
      whose id, hash or ordinal was not of its shape and marked a transaction "unreadable" (refused only for that
      reference, after the earlier checks) and `booked_of_rows` accepted a non-integer ordinal, metadata that was not
      a JSON object, an amount that is not a number, and took any `filename`/`lineno` values as the place. Per
      column: the ordinal an integer; id and content hash text; the key digest text or NULL; metadata NULL or a JSON
      object; the date ISO text of a date or date-time and the flag text or NULL (fix round 1, V-2: what the row
      builder writes; first drafted as canonical date text and a flag never NULL); payee text or NULL; narration text;
      tags and links JSON lists of text; account text; amount NULL or the text of a finite decimal (`booked` took any
      text); currency text or NULL; `source_posting_index` NULL or an integer; every row of one transaction agrees on
      the transaction's columns (`found` took the first row's); the place is Beancount's own (text `filename`,
      integer `lineno`; `booked` took any values).
    - **One exact decimal context:** `values.EXACT` is the engine's only exact context; `targets._SUM` (prec 200,
      other traps) and `contract`'s ad hoc `Context(prec=MAX_PREC)` use it (fix round 1, V-1: `precision`'s fill
      keeps its own context, which must not trap `Rounded`; a reviewed site). Guard: an AST
      check that no other `decimal.Context(...)` is made, nor a `localcontext(...)` with settings of its own, in the
      engine's code, beside reviewed sites (Beancount's own context in the port, precision's quantize and normalize
      contexts).
    - **One home for an entry's place:** `kernel/place.py` holds every reader of the `filename` and `lineno`
      metadata: `Place.of` (Beancount's own place: text file, integer line), `lineno` (Beancount's own line), `key`
      (the raw pair as an identity, ex `values.place`), `location` (the pad pairing's lossy pair, ex
      `values.location`) and `line` (a parsed entry's line, `int(meta["lineno"])`). Each existing reader moves to the
      one whose rule it already has; the few with a rule of their own (a fingerprint, a probe parse, a warning's
      source, an error's source) are reviewed sites. Guard: an AST test refuses `meta["lineno"]` and
      `.get("lineno")` in the engine outside the home and the reviewed sites.
    - **One `.gpg`/`.asc` constant** in a Beancount-free module (`kernel/paths.py`), imported by the overlay, the
      writer and the splicer; the two tests that pinned three copies equal go. Guard: an AST test that the suffix text
      is written nowhere else in the engine's code (docstrings and comments aside; Beancount's own `is_encrypted_file`
      mirror in the overlay is a reviewed site).
    - **Guard for the decoder:** an AST test that only `kernel/booked.py` (and the table's definition,
      `mirror/core/schema.py`) names a column of `postings` that only that table has, in code (docstrings aside).
  - **BL-1035 (Θ1 K3, the "now" part).** `key_digest` is `sha256(repr(beancount namedtuple))` and is persisted in
    the trail and staged drafts. Now: a golden test of fixed entries (each directive kind the mirror keys, with the
    features whose `repr` a dependency bump could change: costs, prices, metadata of each value type, tags, links, a
    missing number) and their digests; and the upgrade rule in `engine/CLAUDE.md`: before any Beancount or Python
    bump, the golden must still pass, or a versioned canonical serialization lands first. The versioned serialization
    is out of scope (it migrates stored trail records: rubric item 3, the owner's call when that slice is planned).
- **Out of scope:** A-24 (`postings.Cost.facts` and `txn_build` re-read a plain number with `Decimal(text)` after
  `txn_add.amount_refusal` checked it): exact and safe; the row's fix names only the context. The backend's readers of
  `lineno` (`transactions/moves.py`, `propose.py`, reading the mirror's JSON): another package, which never imports
  the kernel; a stated limit of the guard.
- **Vertical design:** none.
- **Implements:** ARCHITECTURE §2.4 (the kernel's values); EP-23 (one home per concept); `design/specs/mirror/`
  README and surface (the `postings` columns' meaning: unchanged); A-transactions B.2.2 (the resolver's rules:
  unchanged but for the stricter reading of rows); shared-layer §2.4 item 1 (the preview's `entries`: unchanged).
- **Capabilities:** none (structure); the capability check runs unchanged.
- **Invariants touched:** INV-22 (an unreadable baseline fails closed: now one rule), INV-06 (exact numbers: one
  context), INV-12 (layering; `found` leaves the kernel, the contracts stay green).
- **Kind:** product code (shipped). Weight: **Full, "hardening an existing write path: a gate's input"**: the decoder
  feeds `targets.resolve` (which decides whether and where `txn.batch` plans an edit of the ledger) and the preview's
  `entries` (what the user is told a save will change). The guards are tooling (Light). Reviews: verifier; the
  data-safety red team joins if the verifier reports an (a) finding; mutants on the decoder's validation, the place
  rules and the golden.
- **Risk class / lane:** High / full lane.
- **The bytes it protects:** the ledger bytes `txn.batch` edits (a reference resolves to the one written entry it
  names, never a plugin's copy or a guess from a row it could not read) and the truth of the preview's list of
  changed entries (exact or absent).
- **Which real setup needs this, and can a policy forbid the rest?** Every ledger (the decoder reads every
  reference and every preview of an edit); not a mechanism a policy could forbid. The stricter rules only refuse rows
  the mirror never writes (a hand-edited or damaged generation).
- **Has this mechanism or its family needed two or more fix rounds before?** Yes: the resolver (S0330 rounds 1-3)
  and the preview's entries (S0268 round 1). This slice adds no mechanism and no policy choice; it joins two
  decoders and tightens their reading to the stricter of the two, so no options note is due before coding.
- **Acceptance tests (new, failing on the base):**
  - `engine/tests/kernel/test_booked_decoder.py`: one decoder, one class; for each column of the table above, a
    malformed value fails the decode, with the case each former decoder accepted (the "both former behaviours"
    cases); the rows of a transaction that disagree; a NULL digest, a NULL metadata, a user `lineno:` (no place)
    and a plugin's NULL-amount posting decode; the amount text survives the decode and `values.number` exactly;
    `SqliteStore.booked` and `referenced` give None on such a row in a real generation.
  - `engine/tests/kernel/test_place.py`: each rule of `place` on Beancount's own place, a user's `lineno:` number,
    `lineno: TRUE`, a missing key, a non-text file.
  - `engine/tests/architecture/test_kernel_homes.py`: the four AST guards, each with planted
    violations it must refuse (one per kind of site it claims to cover) and the real tree passing.
  - `engine/tests/ledger/test_key_digest_golden.py` (`@regression-guard`: it pins today's values, so it passes on
    the base by design; its mutants show it bites).
  - Existing tests of `found_of_rows`, `booked_of_rows`, `resolve` and `effect` updated to the one class; their
    expectations change only where the stricter rule applies (recorded under Golden changes).
- **Expected doc impact:** `engine/CLAUDE.md` (the kernel's homes; the upgrade rule), ARCHITECTURE.md §2.4's kernel
  listing, the docstrings of `effect` and `targets`; the backlog rows. No user docs (no behaviour a user sees, except
  that a damaged mirror now refuses every reference of a batch at once, with the same reason).
- **Neighbours (PROCESS.md §3 step 2):**
  - *After an internal error:* a decode failure raises inside the store's read, which answers None (the existing
    `except (sqlite3.Error, TypeError, ValueError)`); the preview then lists no entries, `txn.batch` refuses
    `targets_unread`. Tests: `test_booked_decoder.py` (the store on a damaged generation), the existing
    `test_read_booked_is_none_for_a_generation_it_cannot_read`.
  - *Stale or racing:* unchanged: both reads pin the generation by name (`read_booked`, `read_targets`). No new wait,
    pool or loop.
  - *Keyboard only:* no UI.
  - *What must stay silent:* a good generation decodes exactly as before: the preview's entries, `net_effect` and
    every resolver test unchanged (the engine suite, `test_preview_ops.py`, the txn.batch suites).
- **Dependencies added:** none.
- **Open questions:** none for the owner. The versioned key serialization (BL-1035's later part) stays the owner's
  rubric item 3 when planned.

## Decisions
- **One decoder, one failure rule** (agent): any value of another shape fails the whole read, never one transaction
  of it. The former per-transaction "unreadable" of `found_of_rows` refused only after the resolver's earlier checks
  and skipped rows whose id, hash or ordinal it could not read, so a damaged row standing at a referenced entry's
  place passed unseen; the whole read failing is the stricter rule and the simpler one. The refusal's reason stays
  `targets_unread`; the cause is best effort (IMP-0078).
- **Legitimate NULLs are values, not damage** (agent): a NULL key digest (a padding transaction, one no written entry
  stands at), NULL metadata (an entry without any), a NULL payee, amount, currency or posting index are what the
  mirror writes, and decode; the flag is text (the spec gives every transaction a flag; `found` allowed NULL).
  **Superseded in fix round 1 (V-2):** the spec was not the evidence; the row builder is. `rows.posting_rows` writes a
  plugin's `flag=None` as NULL and a plugin's `datetime` as a date-time's ISO text, so the decoder accepts every value
  the builder can write (a NULL flag; a date or date-time's ISO text, kept as text) and refuses only what it cannot.
  Each consumer keeps its former answer on such a value: the preview lists no entries (`effect._listable`), the
  resolver refuses that one transaction as a plugin's (its head differs).
- **The place readers keep their rules** (agent): R-47 asked for one rule; the readers serve different needs (Beancount's
  own place for the resolver; the raw pair as an identity for the mirror's keys; a parsed file's line, a user's
  `lineno:` number included, for the splicer; a lossy pair for the pad pairing), and joining them would change the
  mirror's rows or the splicer's refusals. One home with each rule named, and a guard against a reader anywhere else,
  meets the finding's aim (no ad hoc reader) without a behaviour change; the readers whose rule is their own are
  reviewed sites with reasons.
- **The guards are AST tests, not ruff's banned API** (agent): a banned `decimal.Context` would need a `noqa` at each
  reviewed site, and a new `noqa` would pass unseen; the AST test holds the reviewed sites as a list with reasons and
  fails on a stale one, as `scripts/concept_counters.py` does.
- **Found while writing the golden** (agent, recorded as a stated limit in the test, no row): `Amount`'s text drops
  the sign of a zero, so `-0.00 USD` and `0.00 USD` written in one place have one key; a key that only a zero's sign
  changes is not seen as changed by the contract's step 2 (the bytes are still held by step 2b).
- **The guards' scope is the engine** (agent): the kernel is the engine's; the backend's `decimal.Context` sites
  (`domain/money.py`, `importing/core/sheet_rows.py`) round on purpose and its `lineno` readers read the mirror's JSON.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- **Checks that accept, tag or refuse, each with its must-not-pass test:**
  - `kernel.booked.decode` (one validation; any value of another shape fails the whole read) →
    `tests/kernel/test_booked_decoder.py`: `test_a_transaction_column_of_another_shape_fails_the_whole_read` (18
    cases, each naming the former decoder that accepted it), `test_a_posting_column_of_another_shape_fails_the_whole_read`
    (9), `test_the_rows_of_one_transaction_that_disagree_fail_the_read` (10 columns),
    `test_the_place_is_beancounts_own_or_none` (7); must pass: `test_the_mirrors_legitimate_nulls_decode`,
    `test_an_amount_keeps_its_text_through_the_decode_and_the_mirrors_notation`.
  - `SqliteStore.booked` / `referenced` answer None on such a row → `test_the_store_answers_none_for_a_generation_with_a_damaged_row`
    (a real generation, one column damaged in SQLite); through the producer:
    `test_txn_batch.py::test_a_row_at_the_place_that_cannot_be_read_refuses` (4 columns, a damaged copy at the
    entry's place: `targets_unread`) and `test_a_reference_s_own_row_that_cannot_be_read_refuses_and_plans_nothing`.
  - `kernel.booked.referenced` (the resolver's selection, rule unchanged) → `test_referenced_gives_each_references_transactions_and_those_at_their_places`
    (other place, other file, other digest, no digest, no place).
  - `kernel.place` rules → `tests/kernel/test_place.py` (each rule on Beancount's place, a user's number,
    `TRUE`, a fraction, a non-text file, missing keys; the parser's own values pinned).
  - `targets.resolve`'s "line claimed by a `lineno` key" (now `place.lineno`) → existing
    `test_txn_batch.py::test_a_lineno_key_never_moves_the_edit_to_another_entry`; the shown-unreadable branch is gone (the decoder fails the
    whole read first; `txn_batch`'s `rows is None` refusal is the one left).
  - `effect.entries`' booked match by `BookedTxn.place` → `tests/ledger/test_effect_entries.py` (unchanged
    expectations).
  - The exact sums now in `values.EXACT` (`targets.postings_as_written`, `precision._exact`, `contract._off`) →
    the existing `test_txn_batch_postings.py`, `test_precision.py`, `test_contract.py` cases (unchanged).
  - The four home guards → `tests/architecture/test_kernel_homes.py`: planted violations per kind of site (4
    `postings` readers, 6 context forms, 5 `lineno` reads, 4 suffix texts), a docstring and a written place as must-pass,
    a reviewed list that fails on an unreviewed or a stale site.
  - The `key_digest` golden → `tests/ledger/test_key_digest_golden.py` (13 entries, every kind `rows.KEYED`, a
    document on POSIX; `@regression-guard`: it passes on the base by design, its mutants below show it bites).
- **Self-mutation** (`scripts/mutants.py`, plan in the session scratchpad; the copy's `engine/src` on `PYTHONPATH`,
  checked by the command itself): 16 loosening mutants on the decoder's validation (bool ordinal, metadata not an
  object, another date spelling, a non-finite amount, rows that disagree, a short row, a NULL flag, tags holding a
  number), the selection, the place rules (a bool line, a non-text file), the resolver's `lineno` check, the
  preview's place match, the store's catch and the key (location kept, tags unsorted): 14 killed, 2 survived.
  `effect-place-match` (a booked transaction with no place taken as the entry): killed after adding
  `test_effect_entries.py::test_a_booked_transaction_without_beancounts_own_place_is_never_the_entry` (rerun: 1/1
  killed). `referenced-none-place-key` (a key with no place admitted to `named`): equivalent, since the second loop
  skips every transaction with no place, so such a key is never looked up (the two guards are redundant by design).
- **Tests fail on the base** (ef543e9a, a `git archive` tree with `PYTHONPATH=<tree>/engine/src`; `ledger_engine`
  imported from the tree): `tests/kernel/*` fail to import (`kernel.place`, the new `booked` names);
  `test_kernel_homes.py` 4 failed (the postings, context, place and suffix checks find the old sites), 27 passed
  (the plants run on the check's own code); the golden passes (by design).

## Verifier
- Round 1, head bf09a965: PASS WITH FINDINGS (2 Medium, 3 Low, 1 optional Low). Repros: a false precision warning,
  a plugin's NULL flag in a real generation, guard plants; 15 mutants of the verifier's own (M14 survived).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V-1 | Medium | b | Running Beancount's fill in `values.EXACT` (traps `Rounded`) warned falsely when only trailing zeros pass 64 digits. The fill keeps its own context (`precision._FILL`, as `_SUM` was), a reviewed site with its reason; must-not-pass `test_precision.py::test_a_fill_whose_product_has_more_than_64_digits_only_in_zeros_is_exact`. |
| V-2 | Medium | e | The mirror writes a NULL flag (a plugin's `flag=None`), which the decoder refused, so a batch was refused whole as unreadable. The decoder accepts what the row builder can write (NULL flag, a date-time's text); `test_txn_batch.py::test_a_plugins_copy_with_no_flag_at_the_place_is_the_plugins_not_unreadable` (the verifier's real plugin), `test_a_copy_at_the_place_with_a_date_time_is_the_plugins`, `test_effect_entries.py::test_a_booked_transaction_a_plugin_gave_no_flag_or_a_date_time_lists_no_entries`, `test_booked_decoder.py::test_a_plugins_null_flag_and_date_time_decode`. |
| V-3 | Low | c | The suffix guard now reads any letter case and a bare `gpg`/`asc`; the context guard refuses `getcontext()` and the predefined contexts; plants added in `test_kernel_homes.py`. |
| V-4 | Low | c | `test_txn_batch_postings.py::test_a_posting_booked_in_parts_is_summed_exactly_past_28_digits` (a 32-digit buy split over two lots) kills M14. |
| V-5 | Low | d | `kernel/place.py`'s docstring says the guard holds `lineno` readers, and why a `filename` reader alone is not checked. |
| V-6 | Low (optional) | c | The golden gains a key with no value, a tag as a value and a price without a cost (one more transaction); the tag-as-text equality is stated in its docstring. |

- **Fix round 1 mutants** (on the changed lines, plan in the scratchpad, the copy's `engine/src` on `PYTHONPATH`):
  8 tried, 8 killed: the decoder's date check dropped, a NULL flag listed, the preview's listable check dropped, the
  fill without `Inexact`, the fill back in `values.EXACT`, M14 (`total + a`), the suffix guard's case and the
  `getcontext` branch.
- **V-2's re-check, every "the mirror never writes it" claim against `rows.posting_rows` and the DDL (all columns
  nullable):** the TransactionId is always text (`transaction_ids`: `meta_text` or the hash); the content hash is a
  hex digest; the ordinal an `int`; the key digest text or NULL; the metadata NULL or `json.dumps` of a dict; the date
  `txn.date.isoformat()`, a date's or (a plugin's `datetime`) a date-time's text (**was refused: fixed**); the flag
  `txn.flag` as is, text or NULL (**fixed**), or any value SQLite binds if a plugin sets one (a number: still refused,
  a stated limit in the decoder's docstring); the payee as is (the same limit); the narration `narration or ""`,
  text; tags and links `json.dumps(sorted(...))`; the account text; the amount `values.number` of the units' number,
  NULL without units, `NaN` only if a plugin sets a `NaN` number (still refused, stated); the currency text; the index
  an `int` or NULL. So the only values the builder writes that the decoder refused were the NULL flag and the
  date-time; both now decode.

- Round 2, head a7b9b992: PASS (V-1..V-5 closed). Two Low notes, fixed in the landing commit:

| ID | Severity | Class | Disposition |
|---|---|---|---|
| N-1 | Low | d | The decoder's stated limit overstated: SQLite's TEXT affinity stores a plugin's numeric flag or payee as text, which decodes; only a `NaN` amount fails the whole read. Docstring narrowed. |
| N-2 | Low | c | `_date` took any `datetime.fromisoformat` text; it now takes exactly `date.isoformat()` or `datetime.isoformat()` spellings; `test_booked_decoder.py` cases "a date in another ISO spelling" and "a date-time in another ISO spelling" restored, a full date-time with fraction and offset decodes; mutant `date-any-spelling` killed (1/1). |

## Golden changes
- `tests/ledger/test_txn_batch.py`: `test_found_of_rows_groups_by_ordinal_and_skips_other_shapes` and
  `test_found_of_rows_adds_every_other_transaction_at_a_named_place` removed: they pinned the former decoder's
  per-transaction `None` and skipped rows, which the stricter rule replaces (each case moved to
  `tests/kernel/test_booked_decoder.py` with its new expectation: the whole read fails; the selection's cases to
  `test_referenced_...`). The two `targets_unread` tests now damage a real row of the in-memory mirror instead of
  handing `resolve` a `Found` with no fields (that state no longer exists). Verifier verdict: accepted (round 2 PASS).
- `tests/mirror/test_publish.py`: `test_booked_rows_of_another_shape_read_as_none` removed (its three shapes and the
  disagreeing rows are cases of the new decoder test); `test_read_booked_reads_only_...` reads `BookedTxn`'s place
  and `BookedPosting`s (the same values). Verifier verdict: accepted (round 2 PASS).
- Fix round 1 (V-2): `tests/kernel/test_booked_decoder.py`'s cases "a flag that is NULL" and "a date in another ISO
  spelling" removed (both are values the decoder now accepts; the first is the mirror's own), "a flag that is a
  number" added; the store's damaged-row case `transaction_flag = NULL` replaced by a date that is no date;
  `test_txn_batch.py::test_a_row_at_the_place_that_cannot_be_read_refuses[transaction_flag]` replaced by
  `[transaction_tags]` (the NULL flag is now the plugin rule's, tested apart). Verifier verdict: accepted (round 2 PASS).
- `tests/ledger/test_save.py`, `test_source_edit.py`: the two pins of three equal suffix constants removed (one
  constant now; the guard refuses a second). Verifier verdict: accepted (round 2 PASS).

## Retro
- Build ~3 h, fix ~1 h, 2 verifier rounds, findings 0H/2M/3L (+1 optional Low, 2 Low notes at landing). Cheaper gate: the brief's "the mirror never writes it" claims should have been checked against the row builder (`rows.posting_rows`) and the column types, not the spec, before choosing the stricter rule (V-2). Process checks: privacy scan 1 catch (64-hex digests; the hash-pin form) / 0 false positive; pre-commit ruff 1 catch.
- Owner batch: the `key_digest` golden is in place; before any Beancount or Python bump, the versioned key serialization (BL-1035's later part, your migration call) must land or the golden must still pass.
