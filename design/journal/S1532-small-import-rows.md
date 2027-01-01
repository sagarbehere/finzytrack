# S1532: small import rows (BL-1550, BL-1565, BL-1573; BR-43, BR-66, BR-67)

## Brief
- Policy question (PROCESS.md §3.1): (1) no new mechanism and no write outcome; each item refuses what has no meaning, or gives one definition to a fact that had several. (2) No family here had two fix rounds. (3) Inferences:

  | Where | What is inferred | Acts on instead |
  |---|---|---|
  | An `open`'s currencies, read by the import | A value that is no list of codes meant "any currency" | Nothing: the mirror is refused (`MIRROR_UNAVAILABLE`) |
  | The ids of `ofx-bank-id` | Where one id ends and the next begins. ADR-0026 states single spaces; a hand-written ledger may hold a tab or a line break | Kept, and one way now: any white space, as the engine's edit of the set and the Accounts page part it. The account still comes from an id equal to the file's, held by exactly one account |
  | `Dr`, `Db`, `Debit`, `Cr`, `Credit` in a number format | Which side the amount is on | Unchanged: the words of S0321's answers ("(b) for F1"); only their list moved |
  | `expected_revision`, `scope.all` | That `true`, `"2"` or `1` meant 1, 2 or `true` | The value of the stated type only |
  | A statement check of the kind `agent` | That the caller is an AI app | `stated`; who read the rows is `read_by`, from the caller the kernel admitted |

- Goal: the five small rows the orchestrator named, each checked against today's code first. None was already done.
- Vertical design: A-import B.2 ("Rules", "The statement check", "Spreadsheets"), B.8 IR13 (c).
- Implements: ADR-0026, ADR-0027 (one RuleStore), EP-23, EP-33 (nothing here depends on timing).
- Capabilities: CAP-IMP-RULES-TABULAR, CAP-IMP-ANCHOR-CHECK, CAP-IMP-OFX-DETECT; no status changes.
- Invariants touched: INV-06 (no amount is read differently), INV-09.
- Kind and weight: product code, Light, batched (§3.7).
- Write path: none. Dependencies added: none. Boards: none.
- Acceptance tests: in the hand-off's table.
- Expected doc impact: A-import, the backlog, the roadmap's row, the contracts (a statement's `kind`).
- Open questions: none (two were settled by the orchestrator, in Decisions).

## Decisions
- **BR-66 gives the words one list and reads none of them differently** (agent). S0321's fix round 2 (V2-4) had already weighed making the two readers agree: widening the kernel's amount parser is a finance change of its own (Full). It could also list a line that is read today: of the debits `5.00` and `6.00 Debit`, the first would become `debit_sign_mixed`. That half is BL-1574. **`500.00 Debit` stays listed until a real bank's file needs it** (the orchestrator, 2027-01-01).

  | Word (any case) | Beside an amount, in a CSV or a sheet's text; before and after | In a sheet's number format, alone; before and after |
  |---|---|---|
  | `Dr` | read, money out | read, money out |
  | `Cr` | read, money in | read, money in |
  | `Db`, `Debit` | listed, `amount_not_a_number` | read, money out |
  | `Credit` | listed, `amount_not_a_number` | read, money in |

  A rule's `dr_cr` column takes only the texts the rule states, and a Balance column's words label the balance; neither used either list.
- **BR-67: the kind is `stated`, not the caller's kind** (agent; differs from the record's words "use the caller kind's vocabulary"). In that vocabulary an AI app is `agent`, the word to be retired. The window and the assistant can send balances too, and the source already says who in `read_by` (`ai_app`, `ai_assistant` or null). One fact in one place. Confirmed by the orchestrator, 2027-01-01.
- **An import already on disk that holds `agent`** (written by 8dd64640's code, read by this slice's): `import.sessions.list`, `sessions.get`, `drafts.list`, `drafts.totals`, `drafts.update` and `sessions.discard` all answer as before, since none of them gives the check's kind. One call fails: the same `import.stage_rows` sent again under its old `request_id` is `INTERNAL`, and writes nothing. No released build wrote one (BR-48). No compatibility code. **It stays as it is** (the orchestrator, 2027-01-01; BR-48).
- **BL-1565: looked for once, before any key is read** (agent), at most three levels deep, so a YAML alias inside itself costs nothing. When no rule is named, such a rule fits no file, as any invalid rule (`RULE_NONE_FITS`). A surrogate pair written as two escapes (`"\ud83d\ude00"`) is refused too: the YAML loader gives two halves.
- **BL-1550 whole** (agent): BR-43 extends it, and its two other parts are as small. `RECONCILED_KINDS` stays as a name, its value now `STATEMENT_KINDS`, so no file of Accounts or the categorizer changes.
- **BL-1573's test judges yes-or-no fields and texts too** (agent): the same conversion. It found eleven fields outside Import, kept by name with a reason (BL-1575), and one that is meant (`TransactionFilters.unbalanced`).
- Not changed: `knows_currency` looks a code up in `currencies_json` inside SQL. It asks whether any `open` lists one code, not what an account allows.

## Hand-off
- Tests first: against 8dd64640's code (`app.__file__` in that tree; `mirror/opens.py` laid beside it so its tests could load), 32 of the new and changed cases fail: each surrogate case but those keys already refused, each strict-type case, the import's read of the currencies, the id sets, and the kind `stated`. The side words' table passes there by design: it pins that nothing changed.

  | Check | Must-not-pass test |
  |---|---|
  | A rule's text UTF-8 cannot write, every key of the model's own set | `test_rule_model.py::test_a_text_utf_8_cannot_write_is_refused_by_its_key`, `test_a_refusal_names_the_place_by_our_own_keys`; near miss `test_what_no_key_reads_refuses_nothing`; through the operation `test_parse_tabular_hostile.py::test_a_rules_account_that_utf_8_cannot_write_is_the_rules_fault`, `test_import_currency.py::test_a_rules_text_that_utf_8_cannot_write_makes_the_rule_invalid` |
  | A revision is a whole number; `all` is `true` | `test_drafts_update.py::test_a_revision_is_a_whole_number_and_nothing_that_equals_it`, `SHAPES` |
  | No stage or propose takes another kind | `test_strict_inputs.py`, with a planted model of each shape |
  | An `open`'s currencies are a list of codes | `tests/mirror/test_opens.py` |
  | The side words | `test_parse.py::test_the_words_that_name_a_side` |
  | `agent` as a statement's kind in the documents | `test_check_retired_terms.py::Terms` |

- Population of the strict-input test: the registry's 23 stages and 8 proposes, every field of each input model and of the models it reaches, by behaviour. In: 31 operations; out: queries and the one apply.
- Test changed because the behaviour did: a rule's broken currency is `RULE_INVALID`, where it was `CURRENCY_UNKNOWN`.
- New regexes: none in the product (the two side-word patterns moved unchanged).
- Mutants: 10 on the rule's text check, the currencies' reader, the strict types and the side words; 10 killed.

## Verifier
- Round 1 (Light), head 5d8adef9: PASS WITH FINDINGS, 0 High, 0 Medium, 4 Low. It also read an import staged by the old code with the new: as Decisions says.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V-1 | Low | e | A rule was refused for a text under an unknown key inside `match` or `columns`, which nothing reads. Fixed: what no key reads refuses nothing, at every level, and a warning tells such a key with `?` (`test_what_no_key_reads_refuses_nothing`). |
| V-2 | Low | e | `RULE_INVALID` told a key of the file as `details.key`, of any length. Fixed: only the format's own keys name a place (`test_a_refusal_names_the_place_by_our_own_keys`). |
| V-3 | Low | c | The reads through the mirror were tried with one bad value only. Fixed: each read with every value of `NO_LIST`; the verifier's mutant of `anchor_facts` is killed. |
| V-4 | Low | d | A-import's detection text did not say how ids stand apart. Fixed: any white space. |

## Decisions, fix round 1
- A key's own name refuses nothing any more (agent): a key nobody reads is only told, in a warning.

## Hand-off, fix round 1
- Tests first: 9 new cases failed on 5d8adef9's code (V-1, V-2); V-3's pass there, as they close a gap in the tests.
- Mutants on the changed lines: 4 (`anchor_facts` reading an empty value as any; the key's text; the text inside a mapping; the warning's text); all killed.

## The merge of `next` (19d9b43a, S1077) at the landing
- It holds lane/import 8dd64640 already, so it brings S1070, S1074 and S1076, EP-33 and the other lanes' work.
- One conflict, the roadmap's §1: `next`'s row as `next` wrote it, the lane's as the lane wrote it, with this slice; the history below is `next`'s. The generated files are what their generators give from the merged tree.
- `next` adds no operation: the strict-input test reads the same 31 stages and proposes and finds the same twelve names. No new read of an `open`'s currencies beside `mirror/opens.py`.

## Retro
- Build 75 min, fix 25 min, 1 verifier round, findings 0H/0M/4L. Cheaper gate: none. Process checks: check_invariants 1 catch / 0 false positive, test_globals 1 catch / 0 false positive.
