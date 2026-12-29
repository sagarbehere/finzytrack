# S2513: the run's plan and parameters, and the themes' read side (B-core BC6a part 2, BC6d, BC18)

## Brief
Parts 2 and 4 of `S2512-dashboards-run.md`'s Brief, one Light batch. That Brief settles the split, the policy question, the family history, the caps, the neighbours, the hot files and the acceptance tests; this one repeats only the inference list and names what is new.

- Policy question: S2512's, item 1 ("Step kinds and functions other slices own", "SQL that reads another step") and item 3. No recipe SQL runs here and nothing is written, so no outcome is reported.
- **Every place a rule could infer something, and what it acts on instead** (S2512's numbers):

| # | What could be guessed | What it acts on instead |
|---|---|---|
| 2 | Which widgets depend on which parameter | The names in the gate's `Passed.params`, the `{{params.…}}` and `{{period.…}}` tokens of the card and of the steps its output reads, and the parameters `period` names; through `inputs` and shared steps. A step whose SQL did not pass, or a `bql` step (nobody names its parameters before BC17), makes the card's list `null` |
| 7 | The default currency | The ledger's first `operating_currency`. With none stated: the one currency of the `currencies` list when it holds exactly one; else no value, and the card asks (the owner, 2026-12-29, "ask me for currency") |
| 8 | The default year or month | Only the generator the recipe names, from one `today` given to the whole resolution. No value and no default is `PARAM_UNSET`; the first option is never picked |
| 9 | What a URL's text means | The declared type; for a `select`, the option of equal value and type, else the one option written the same, else `rejected` with the default |
| 10 | A fractional number bound into SQL | Refused with a located issue; whole numbers bind as integers, yes/no as 1 or 0 |
| 11 | That a value outside a cut options list is wrong | Membership is asked of the whole list, never of the list as sent |
| 12 | The years, currencies and accounts to offer | B-boards B.8 item 15's rules on the mirror: postings' years; `account_kind`, never a root's English name |
| 13 | A kind's root | `account_kind` and the names under no other name, by `listing._parents`. A kind with no account has an empty list |
| 15 | How to sort or compare unlike cells | The column's type; money and numbers as decimals. An argument that does not fit is `BAD_ARG` |
| 16 | Which theme is active | Not answered (BC10). The answer carries the fallback, the shipped Quiet Slate |

  New here:

| # | What could be guessed | What it acts on instead |
|---|---|---|
| 17 | Whether a default outside the options is a mistake | It is kept: B-boards has the default currency stand when it has no income or expenses. Only its type is judged |
| 18 | Whether `min`, `max`, `minParam`, `maxParam` change a value | They bound the control, as in v0.3; the run changes no value for them |
| 19 | What a `{{…}}` token in a generator's argument means | Nothing: a parameter never reads another, so the checker refuses it (stage 4) |
| 20 | Where an empty cell sorts, and whether it differs from a value | First ascending, last descending, as SQLite; `notEquals` keeps it, as v0.3 |
| 21 | The currency of one amount taken out of its row (`firstValue`, `pluck`) | Its named currency column goes with it |
| 22 | An account's short label in a list | None is made: the label is the account's name until BC12c's labels |
| 23 | How visible a colour written as a name, `rgb()` or `hsl()` is | Not judged: the contrast note reads `#rgb` and `#rrggbb` only (advice, a stated limit) |

- Goal: everything `dashboards.run` (S2514) needs before it runs SQL, `dashboards.get`'s `param_deps`, and `dashboard_themes.list`.
- Vertical design: `B-dashboards-core.md` B.1 (Parameter, Templates, Generators), B.3, B.7 (Plan, Params), B.9, B.10, B.11, B.15 (BC6a, BC6d, BC18); `B-dashboards-boards.md` B.8 items 15, 19 (a), 21.
- Implements: ADR-0019, ADR-0024, ADR-0029, ADR-0038, ADR-0052.
- Capabilities: CAP-DASH-PARAMS, CAP-GEN-VALUE, CAP-GEN-OPTIONS, CAP-GEN-DATES, CAP-GEN-OPTIONS-FROM, CAP-DASH-THEMES go `planned` to `partial`. CAP-DASH-RUN and CAP-ENGINE-SQLITE stay `planned` until S2514 runs something.
- Invariants touched: INV-06, INV-07, INV-08, INV-09, INV-10, INV-11, INV-24.
- Kind and weight: product code (shipped); Light (S2512's Brief).
- Write path: none. Dependencies added: none. Boards: none (no screen).
- Caps, one per new input: a theme file 64 KiB; the themes folder 256 files (`TOO_MANY_THEMES`); 50 issues listed for a theme; 10,000 options sent of a list. The run's `params` input and its caps are S2514's.
- Acceptance tests (new): `backend/tests/recipes/test_plan.py`, `test_params.py`, `test_sources.py`, `test_functions.py`, `test_themes.py`, and `param_deps` in `test_store_operations.py`: S2512's Part 2 and Part 4 lists.
- Expected doc impact: B-core B.1, B.3, B.7, B.9, B.11, B.15; B-boards and Part 2's currency lines; ARCHITECTURE.md §2.5 needs no row (nothing is kept but in the check's own cache); capability rows; backlog BL-2506, BL-2515; generated files. User docs: none (BC22).
- Not here: `dashboards.run` (S2514), `help.lines_negated` (BC12a), anything that runs a recipe's SQL.
- Neighbours: S2512's. New ways in: `dashboards.get` (`param_deps`, kept with the cached check) and `dashboard_themes.list`, over HTTP and MCP.
- Open questions: none.

## Decisions
- **A ledger with several currencies and no main one** (owner, 2026-12-29, verbatim: "ask me for currency"; asked and recorded in S2512's Decisions). Built as: the first `operating_currency`; none stated and one currency in the `currencies` list, that one; several, `PARAM_UNSET`. B-boards (six places), Part 2 (three) and B-core B.1 say so now.
- **Tests seen failing first** (agent, base 1a8ac10c): the five new test files fail at import (their modules do not exist), `test_get_says_which_parameters_each_card_reads` with `KeyError: 'param_deps'`.
- **`param_deps` is a list of `{widget, params}`, not a map** (agent): a map's keys reach an AI app unwrapped (S2500 V1-F4), and a widget's id is the recipe's text. It names the dashboard's parameters only; a card's own parameter re-runs its card anyway.
- **Only the steps a card's output reads run** (agent): B.7 says "steps as a DAG over `inputs`"; a step nothing draws changes no figure.
- **A generator's argument takes no token** (agent): the catalog's models allowed one that nothing could ever resolve, and stage 3 did not check it. No 0.3 seed has one. The checker now refuses it, so no order among parameters is needed.
- **`{{params.x:format}}` in an argument is refused by the run** (agent), though B.1 lists it for `args` too: every format is for showing, and the window has the one formatter (ADR-0023). No 0.3 seed has one there. A value that holds a `{{…}}` is refused as well, or the arguments' model would take it for a token and pass it on.
- **`where` keeps the rows that meet every condition given** (agent): v0.3 silently used one of them. No seed gives two.
- **The issue codes come with this slice** (agent; S2512's hot-file table put them in part 3): the registry's rule is that a code comes with the slice that first gives it. `PARAM_UNSET`, `BAD_ARG` and the interim `NOT_BUILT_YET` are given by the functions here, which no operation calls yet; `LOW_CONTRAST` by `dashboard_themes.list`. `SHAPE` stays part 3's.
- **The ledger's facts are read all at once** (agent): `listing.choices`, 0.12 s on a synthetic mirror of 150,000 postings and 2,000 accounts, once per run. No reading on demand.
- **A theme is answered as its JSON text** (agent), as a recipe is: one untrusted text for an AI app. Stated limit: a folder at both caps answers up to 16 MiB of theme text.
- **`newer_shipped` for an edited theme is not answered** (agent): S2512's part 4 does not name it, and every shipped theme is at version 1.
- **The gates' catches on the first hand-off commit, fixed** (agent; suites, meta-tests at f3e816b7): the concept counters and the money-and-dates check refused a second regex on numbers (a parameter's text is now read as a JSON number), a token split by hand (stage 3's pattern has one home in `core.tokens`), a decimal limit that read as a tolerance, and a date cut from a text; `test_store.py` compared a whole `Checked`, which now holds `param_deps`.
- **A flaky test, its cause found and fixed** (agent; first sightings in the suites at f3e816b7 and 3c05b303, load about 8): `test_store.py::test_f1_a_call_holds_one_files_bytes_and_parse_at_a_time` counted 2,000 freed tuples of `canonical`'s stack, which CPython keeps in a free list, as memory the store holds, whenever an earlier full collection had emptied that list. The same 109 KB are there with the code of 1a8ac10c. The test now collects before it measures; its bound is unchanged.
- **For S2514** (agent): every parameter's list goes out with it, so a hostile recipe of 200 cards with 100 parameters each multiplies a list of accounts by 20,000; the run's answer needs one list per source, or a cap on options in all. A `Resolved.problem` belongs to the cards that read the parameter (`param_deps`, and the card's own).

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks that accept or refuse, each with its must-not-pass test:
  - `param_deps` → `test_plan.py` (a name in a string or a comment; a shared step under a card's own parameter; `null` for refused SQL, SQL over a step and `bql`).
  - The default currency → `test_params.py::test_with_none_stated_one_currency_is_used_and_several_are_asked_for`.
  - A value by its type → `test_a_value_that_does_not_fit_is_rejected_for_the_default`, `test_only_a_real_date_is_a_date`, `test_no_value_and_no_default_is_unset_never_the_first_option`, `test_a_long_list_is_cut_for_sending_but_still_judges_values`.
  - Binding → `test_sql_never_gets_a_fraction_or_a_name_nobody_declares`. Arguments after substitution (BL-2506) → `test_an_argument_is_read_again_after_substitution`, `test_a_value_holding_a_token_or_a_display_format_never_stands_in_an_argument`.
  - Sorting and comparing → `test_functions.py`. The lists and the roots → `test_sources.py`.
  - A theme → `test_themes.py` (a circle of series, eleven colours, markup, a link, a FIFO, both caps, a colour in another letter case, the fallback when the file of its id is broken).
- Self-mutation: not run. Nothing here guards ledger data, privacy or security (Light); colours and texts go through S2503's `colour_rule` and scan, unchanged.
- Population: `NOT_BUILT` equals the catalog minus what runs (`test_not_built_is_the_catalog_minus_what_runs`); the seven sources and the 14 generators each have a test; the three 0.3 themes are read and shipped byte for byte.
- New regexes: `colours._OPAQUE` (a fixed length, matched whole). `tokens._PARAM` is stage 3's own, moved to the tokens' one home.

## Verifier
- Round 1, head c894e6ef: PASS WITH FINDINGS (0 High, 3 Medium, 7 Low). Attacks: inheritance, tokens joined by values, cells against their types, amplified and error-dense input over HTTP and MCP, and mutants (7 survivors listed). `test_store.py`'s F1 test and its `gc.collect()` found sound; the CI run red from that flake is `gh run view 52515980320`.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | b | A card that inherits and cannot take the dashboard's value used its own default (dashboard INR, card USD). It now has no value and asks, for every parameter type: `test_a_card_that_cannot_take_the_dashboards_value_asks_and_never_uses_its_own_default`. |
| F2 | Medium | e | `param_deps` repeated names of any length for each card (422 KB answered in 40.9 MB). A parameter's name is at most 64 characters: `test_a_parameters_name_is_at_most_64_characters`. |
| F3 | Medium | e | Each `dashboard_themes.list` checks every file (28.7 s for 256 files of 64 KiB). A theme file is at most 16 KiB: `test_a_theme_file_is_at_most_16_kib`; what is left is stated below. |
| F4 | Low | a | Two values that join into a `{{…}}` passed as a token. The argument is searched after substitution: `test_values_that_make_a_token_together_never_stand_in_an_argument`. |
| F5 | Low | d | B.1 allowed `:format` in `args`, the checker was silent and the run refused it. B.1 is corrected and the checker refuses it: `test_a_text_argument_built_from_tokens_is_read_and_its_form_waits_for_the_run`. |
| F6 | Low | a | `where` on a date column took any text and found nothing. A text that is no date is `BAD_ARG`: `test_a_date_column_is_compared_with_dates_only`. |
| F7 | Low | d | `currencyOptions.currencies` took a token nothing resolves. The checker refuses it: `test_a_generators_argument_takes_no_token`. |
| F8 | Low | c | Tests added for the surviving mutants: a card's own and the dashboard's period, `where` with several conditions, what an inherited value says of itself. The one about one option listed twice showed a wrong refusal, fixed: `test_one_option_listed_twice_is_still_that_option`. |
| F9 | Low | d | That `where` applies every condition was in the code only. The catalog, B.1 and BC3a's row state it, with v0.3's order (`in`, `notEquals`, `equals`); `test_where_applies_every_condition_given`. |
| F10 | Low | e | "All" was offered for a date, a number and a yes/no, which refuse it. Only a `select` offers it: `test_all_is_offered_only_where_it_can_be_chosen`. |

- The verifier's question (a `bool` cell of SQLite's 1 never equals `true` in `where`) is S2514's: written into its notes in S2512's journal.

## Decisions, fix round 1
- **F1 holds for every type** (agent): B.8 item 21 makes no difference between types and names one exception, the dashboard's `"*"` (joint read L11), which is kept. A dashboard parameter with no value is the same case: the card has none either, whatever default it states. Item 15's rule for a value outside the options (the default stands in, `rejected`) is about a value given in the address and is kept.
- **One result to look at** (agent; for the owner): B-boards A1 says a default currency with no income or expenses stays, and "the cards then say they are empty". That currency is not in the Currency list when it has none in any year, so a card with its own Currency that inherits it now asks instead. A1 says so.
- **F2, 64 characters** (agent): 0.3's longest name has 12. A cap on the name, not a list of names referred to by place: no new answer shape.
- **F3, the file and not the folder** (agent): 0.3's largest theme has 1,767 bytes. Measured at the new cap (256 files full of mistakes, load 6): 9.1 s and 4.3 MB; full of texts to escape 1.1 s and 7.5 MB. Only a folder filled with broken themes on purpose costs this; no second cap and no cache.
- **F4 searches for a whole token**, `{{…}}` (agent), which is what the arguments' models take for one; a lone `{{` in a payee's name stays a text.
- **`test_store.py`'s F1 test reads new bytes for each file** (agent), as a disk gives: its folder handed out one shared object, so a store that kept the bytes passed it. Its bounds and `gc.collect()` are unchanged.

## Hand-off, fix round 1
- Tests first, at c894e6ef: 19 failed (F1 8, F10 3, one each for F2, F4, F5, F6 and F7, two for F3, one for the option listed twice). F8's and F9's tests pass there: they hold what was right.
- Mutants on the changed lines and the listed survivors: 16, 16 killed.
- Contracts: `recipe.v3.schema.json` (`maxLength` 64 on a parameter's name), `dashboard-catalog.json` (`where`'s words and the catalog's version). No operation or error changed.

## Retro
- Build about 55 min, fix about 40 min, 1 verifier round, findings 0H/3M/7L. Cheaper gate: each input a slice bounds gets one test filled to its cap with the densest mistakes, and each answer that repeats a text of the recipe one with the longest text. Process checks: none fired.
