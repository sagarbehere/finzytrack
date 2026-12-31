# S3008: the price clients (I-investments P4)

## Brief
- **Policy question.**
  1. *Which real setup needs each mechanism, and can a policy forbid the rest?* Every user with a share, an exchange-traded fund or an Indian mutual fund (Yahoo for exchange symbols, mfapi.in for `amfi:<code>`: owner, IQ4, OA4). Refused, never accommodated: an answer in a shape these readers do not know, an answer about another symbol, a currency Yahoo does not state or that is not money, a compressed answer, a redirect, a symbol outside a short alphabet. No retry, no second address, no cookie or crumb, no proxy. Reported outcomes are a price with its day and currency, or one refusal with its reason; nothing is saved here.
  2. *Two or more fix rounds before?* No price client exists on `next`. The nearest family, the `Llm` adapter (S1507), took more than one round on what is sent and how much is read; its rules are taken here from the start: identity encoding only, a byte cap on what is read, no environment proxy, `.netrc`, cookie or redirect, a failure that carries no text of the provider.
  3. *What would a rule infer that the data does not state?* The table below.

| Where a rule would infer | What the source states | What the code does |
|---|---|---|
| The currency of a Yahoo price | `meta.currency`, or null | Only the stated one. Null, or a code that is no currency with a minor unit in ISO 4217, is refused. v0.3 put the ledger's own quote currency there: dropped |
| Pence, cents, agorot (`GBp`, `GBX`, `ZAc`, `ILA`) | Yahoo's own code for a hundredth of the main unit | A closed table of those four (v0.3's, kept by V 5.14), the decimal point moved exactly. Any other code (`KWF`, `usd`) is refused, never assumed to be a main unit |
| The currency of an NAV | Nothing in mfapi.in's answer | INR: a fact of the source (AMFI publishes Indian schemes' NAVs in rupees; the design writes them "2,835.6120 INR"), held in one constant of that source, never per answer |
| The day of a Yahoo price | An instant, and the exchange's zone by name (`exchangeTimezoneName`) | The civil date of the instant in that zone: the trading day. Never UTC's day, never the user's (a New York close is already the next day in Kolkata), never by `gmtoffset`, today's offset, which is an hour wrong for half of a year's history. No zone, or an unknown one: refused |
| The day of an NAV | Its own date, DD-MM-YYYY | That date. Another form is not read as a date |
| Two figures for one day | Yahoo: today's bar and a live one, each with its instant. mfapi.in: no instant | Yahoo: the later instant (the design: a later fetch of a day replaces the earlier). mfapi.in: two different NAVs for one day refuse the answer |
| The latest price | `regularMarketPrice` with `regularMarketTime`; NAV rows with dates | Yahoo: that pair, as stated (during trading hours it is the price so far). mfapi.in: the row with the newest date, not the first row |
| `nav_on` for a day with no NAV (a holiday) | No row | No NAV; never the day before's |
| Which decimals of a Yahoo figure are real | The number, and `priceHint` | Both returned as stated, nothing rounded ("For P3" below) |
| Whether an old close is the price of its day | `events=split` lists the splits; Yahoo restates every close before a split | Closes before a listed split are returned apart (`restated`), never as prices of their days ("Open for P6" below) |
| A missing close | null | No price for that day |
| That the answer is about the symbol asked | `meta.symbol`, `meta.scheme_code` | Must be equal, else refused |
- **Goal:** pure request builders and readers for Yahoo and mfapi.in behind one table of sources, the app's outgoing HTTP port with its caps, and the look-up behind `prices.suggest_symbols`, so that P6 only has to add the consent, the planner and the operations.
- **Vertical design:** `design/specs/verticals/I-investments.md`: B.10 P4, B.10a [T1] and [T10], B.5 (Sources, Egress), B.2 (`prices.suggest_symbols`, `price.write`'s "numbers as the source gave them"), §6 (Find by fund name, [V7UX-6], [V7UX-7]), §3 (the refusal words), Finance meaning 2.
- **Implements:** ADR-0030 (sources behind one registry of pure request builders and parsers; history unadjusted), ADR-0050 item 2 (requests as data), ADR-0023 (written scale kept), ADR-0026 (`fetch-symbol`), ADR-0054 (no `beancount`, so no `beanprice`, in the main sidecar).
- **Capabilities:** CAP-PRICE-UPDATE (its sources), CAP-INV-AMFI-FINDER (its look-up). Both stay `planned`: nobody can use them yet.
- **Invariants touched:** INV-06 (exact figures), INV-07 (civil dates), INV-09 (what a provider answers is text, never markup), INV-11 (no state), INV-12 (layering), INV-23 (invented fixtures only).
- **Principles:** EP-01, EP-05, EP-06, EP-07, EP-08, EP-10, EP-13, EP-26, EP-27, EP-29, EP-30.
- **Kind and weight:** product code; **Full** (a money input from outside, and data leaving the machine): verifier and security red team; mutants.
- **Write path:** none. Nothing is written.
- **Not offered to anyone.** `prices.suggest_symbols` sends the typed text "under the consent" (B.2, [T12]), and P6 builds the consent. So the look-up is a function with no operation: no route, no MCP tool, no entry in `contracts/`. P6 adds the operation with its `CONSENT_NEEDED`.
- **The Http port does not exist yet.** The dispatch reads "the platform's Http port as it exists"; ARCHITECTURE.md §2.3 names it, but no module of `app` holds it (only the `Llm` adapter speaks HTTP, over `httpx2`). This slice builds it: `app.platform.http` (the port) and `app.platform.adapters.http` (over `httpx`).
- **Dependencies added:** none new to the lock. `httpx` 0.28.1 moves from the development group to the sidecar's runtime, as I-investments B.8 ("already chosen") and ARCHITECTURE.md §10 ("Http port") say; `httpcore` 1.0.9 and `certifi` 2026.7.22 come with it. `tzdata` on Windows is **not** moved (a row; see Decisions).
- **Boards:** none (no screen).
- **Acceptance tests** (new; they fail on the base, where the modules do not exist): `backend/tests/prices/test_yahoo.py`, `test_mfapi.py`, `test_sources.py`, `test_lookups.py`, `backend/tests/platform/test_http.py`. The carried findings' must-not-pass: [T1] a symbol Yahoo refuses fails alone, and the sidecar imports neither `beanprice` nor `beancount`; [T10] a figure whose digits differ from the response.
- **Expected doc impact:** I-investments (B.1, B.5 "As built", B.10's P4 and U1 rows), ARCHITECTURE.md (§2.3, §2.4, §10), `capabilities.toml`, backlog, roadmap, `THIRD_PARTY_NOTICES`. No user docs: nothing a user can see.
- **Neighbours:** none of the running app calls this yet. P6 will, from its own threads: the port blocks its caller's thread and is never called on the event loop.
- **Open questions:** none that stops this slice; one rule the owner has since settled ("For P3") and one for P6's brief ("Open for P6") are below.

### What leaves the machine
One GET per look-up, over https, to `query1.finance.yahoo.com` or `api.mfapi.in`, with three headers: `Host`, `Accept: application/json`, `Accept-Encoding: identity`. No `User-Agent`, cookie, referrer or key. In the address: a Yahoo symbol and, for history, two instants (the start of the first day asked for, and the end of today); or a scheme code; or the text typed in Find by fund name. The `on` date of a look-up is used here and never sent. The design's egress list ([T12]) is the ceiling: "symbols; date ranges for back-fill; the typed text of Find by fund name; nothing else". v0.3 sent `beanprice`'s and `requests`' own headers.

### The caps (one per input)
Per answer: 2 MiB and 20,000 rows; 15 seconds in all, from the connection to the last byte (a hanging name look-up is ended by the system's resolver, a stated limit). A symbol: 32 characters of a short alphabet. A scheme code: 1 to 10 digits. A typed text: 100 characters. Find by fund name looks up at most 20 of the schemes found, four at a time, and says how many matched.

### v0.3, read from `legacy-final` (`price_fetcher.py`, `amfi_source.py` and their tests; not run: its client is `beanprice` and reaches the network)
Kept: Yahoo for any symbol but `amfi:<code>`; the four minor units; INR for NAVs; an NAV of 0 is a price (a written-off portfolio); an unknown scheme is told from a service that changed; rows that cannot be read are left out unless none can be. Changed: `clean_price` rounded to 4 decimals or 6 significant digits (flaw S.23): no rounding; the ledger's currency filled in when Yahoo gave none: refused; `amfi:` took any text as a code: digits only; a price of 0 from Yahoo was written: refused; the scheme code answered was not compared: it is.

### Owner's decision recorded with this slice (2026-12-31): U1 waits for the full "Needs you" list
Asked: "The "Needs you" list on the holdings screen. Your design lists everything about your investments that needs attention. Part of it needs price and income calculations that aren't built yet. A. Start with a shorter list (recommended). B. Wait for the full list. The screen would be complete from the start, but the pricing and income work comes first. C. Build the screen without the list for now." Answer: **"B"**. So U1 comes after D2b, which waits for M1 and M2 (BL-3000, BL-3002, B.10's U1 row).

## Decisions
- `app.prices` is a layer of its own below the slices and the kernel's `ops`, `boot` and `workspaces`, beside `app.categorizer`: a slice joins the line with its first operation (`.importlinter`), and P6 brings it. (agent)
- `httpx`, not `httpx2`: the design and ARCHITECTURE.md name it, and the `llm-in-one-adapter` contract keeps `httpx2` to the `Llm` adapter; an exception there would loosen a gate. (agent)
- The adapter uses `httpx`'s transport without its client: the client is what adds a `User-Agent`, cookies, redirects, `.netrc`, proxies from the environment and a log line with the address. (agent)
- History is asked for from a first day through today, never to an earlier end: Yahoo restates closes for every later split but lists only the splits inside the range, so a range that stops early would hide that its closes are restated. It also tells Yahoo less (not when a holding was sold). (agent)
- mfapi.in's history is asked for whole, with no dates: one answer serves every month end and `nav_on` ([V7UX-6]: "no extra request"), and no date is sent. (agent)

### For P3 (`price.write`): which decimals of a Yahoo figure are written (decided)
The design says both "numbers as the source gave them" with the must-not-pass "a fetched price whose digits differ from the response", and "no rounding below the source's `priceHint`". They part where Yahoo's closes carry noise: v0.3 saw 709.43 arrive as `709.4299926757812`, and Yahoo states `priceHint` 2 beside it. This slice keeps the figure and the hint, so nothing is lost and nothing is decided. P3 writes the ledger's price file, so what it writes is the owner's to say (BL-3014).

**Decided by the owner, 2026-12-31** (relayed by the orchestrator, after an explanation of a rule that would tidy a figure only when it is exactly the 32-bit form of a decimal of at most 7 digits, `709.4299926757812` written as `709.43`): **"A. Always exactly as received"**. So P3 writes the digits as sent, and `priceHint` changes nothing that is written; I-investments no longer asks for "no rounding below the source's `priceHint`". The clients keep the exact figure. The hint (`decimals`) is read by nothing now; BL-3014 leaves it to P3.

### Open for P6 (back-fill): closes before a split
ADR-0030: "history unadjusted, or units adjusted consistently". Yahoo's closes before a split are restated, so they are not the prices of their days. This slice returns them apart with the splits; whether P6 multiplies them back or leaves those months without a price is for its brief (BL-3015).

### To confirm by hand (BL-3016)
Nothing here was checked against the live services. Once, by a person, before P6 offers a look-up (invented examples; use a public symbol, not one you hold):

    curl -sv -H 'User-Agent:' -H 'Accept: application/json' -H 'Accept-Encoding: identity' 'https://query1.finance.yahoo.com/v8/finance/chart/VOO?range=1d&interval=1d'

1. Yahoo answers 200 to that request, with no `User-Agent`, cookie or crumb, and does not compress the answer.
2. `meta` holds `currency`, `symbol`, `exchangeTimezoneName`, `priceHint`, `regularMarketPrice` and `regularMarketTime`; London shares say `GBp`; `symbol` is the one asked for, also for an exchange rate (`INR=X`).
3. With `period1`, `period2`, `interval=1d` and `events=split` on a share that has split: `timestamp`, `indicators.quote[0].close`, `events.splits` (`date`, `numerator`, `denominator`); closes before the split are restated and `close` is not adjusted for dividends.
4. A symbol that does not exist answers with `chart.error.code` "Not Found".
5. mfapi.in, with the same three headers: `/mf/search?q=…` answers a list of `schemeCode` and `schemeName`; `/mf/<code>` and `/mf/<code>/latest` answer `meta.scheme_code`, `meta.scheme_name` and `data` rows of `date` (DD-MM-YYYY) and `nav` as text; an unknown code answers 200 with an empty `meta` and `data`; no answer is compressed or a redirect.

## Hand-off
**Checks that refuse or cap, each with its must-not-pass test** (`backend/tests/prices/` but the last group):

| Check | Must not pass |
|---|---|
| A symbol's form; a typed text's | `test_text_that_is_no_symbol_is_refused_unsent`, `test_a_text_that_is_no_fund_name_is_refused_unsent`, `test_T1_a_symbol_yahoo_refuses_fails_alone` (the text is never sent) |
| The currency | `test_a_currency_not_stated_or_not_known_is_refused`, `test_a_price_in_the_main_unit_is_not_divided` |
| The day | `test_a_past_day_uses_the_offset_of_that_day_not_todays`, `test_a_zone_not_stated_or_not_known_is_refused`, `test_an_instant_not_stated_or_out_of_range_is_refused`, `test_the_nav_of_a_day_is_that_very_days` |
| The number ([T10]) | `test_T10_a_price_keeps_the_digits_of_the_answer`, `test_T10_an_nav_keeps_its_text`, `test_a_figure_that_cannot_be_a_price_is_refused`, `test_a_long_figure_in_pence_loses_no_digit` |
| Whose answer it is | `test_an_answer_about_another_symbol_is_refused`, `test_an_answer_about_another_scheme_is_refused` |
| The answer's status and shape | `test_a_status_is_read_before_the_body`, `test_an_answer_of_another_shape_is_refused`, `test_lists_that_do_not_match_are_refused`, `test_an_answer_that_is_not_utf8_is_refused_whole` |
| Closes before a split | `test_closes_before_a_split_are_never_the_prices_of_their_days` |
| Rows; schemes looked up; a service that is down | `test_the_row_cap` (both sources), `test_at_most_twenty_schemes_are_looked_up_and_the_count_says_how_many_matched`, `test_a_service_that_fails_is_not_asked_for_every_scheme` |
| Offered to nobody; no `beanprice` or `beancount` ([T1]) | `test_no_operation_reaches_a_price_source_before_the_consent`, `test_T1_the_price_clients_import_neither_beanprice_nor_beancount` |
| What is sent (`backend/tests/platform/test_http.py`) | `test_exactly_this_is_sent` (the request's bytes as a socket on this computer read them), `test_a_redirect_is_never_followed`, `test_the_network_is_reached_with_the_certificate_check_on_and_no_environment`; `test_the_nav_on_the_last_price_date_and_the_date_never_sent` |
| Bytes, time, compression | `test_an_answer_at_the_byte_cap_is_read_and_one_past_it_is_refused`, `test_reading_stops_at_the_byte_cap`, `test_the_wait_is_one_deadline_not_one_per_byte`, `test_a_compressed_answer_is_refused` |

**Self-mutation:** 102 loosening mutants (figures, days, currency, caps, what is sent), the unmutated copy passing first: 95 killed, 7 survived. Three got tests (bad bytes in a name, a 206 with a good body, more closes than instants), killed in a second run (7 of 7, four nearby ones among them). Three guarded nothing: the zone name's pattern and length (`ZoneInfo` refuses such names itself) and the cap on the count of splits (the byte cap holds it); that code is removed. One is equivalent here: without `OSError`, a name that is a folder of zones is still refused on Linux with this Python; kept for other systems.

**Population:** none claimed. **New regexes:** a symbol, a scheme code (two) and a date, each matched whole; on a text of 2,000,000 characters each takes at most twice its time on a plain one (ratios 0.9 to 2.0). `PLAIN_NOTATION` is existing and runs on at most 25 characters.

**Stated limits.** The answers' shapes are not confirmed against the live services (above). A hanging name look-up ends with the system's resolver, not at 15 s. A network that needs a proxy or its own certificate cannot be used. During trading hours the latest price is the price so far. A Yahoo price can be dated a day after the user's own today (Tokyo, seen from California): the exchange's day is kept, and P6 decides what to do with it.

**Deviations.** From the dispatch: the `Http` port had to be built. From the design: none in what is built; `prices.suggest_symbols` waits for P6's consent, as the design says.

**The whole backend suite** ran once, at `71762db4`: 18,851 passed, 27 skipped, 11 expected failures, and 3 failed, all in `tests/architecture/test_contracts.py` and all one cause: `app.prices` stood on the line just above `app.ops`, which is the slices' line. It now stands above `app.categorizer`; only `.importlinter` changed after that run.

## Verifier
- Round 1, head `7eb24824`: PASS WITH FINDINGS (0 High). 38 mutants, 35 killed; 43,040 instants in ten zones read to the right day.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V-F1 | Medium | a | One scheme's 503, timeout, 3xx or 403 refused every scheme not asked yet. Now it is that scheme's; the rest stay unasked only when four or more were asked, all failed and none was answered: `test_T1_schemes_that_fail_leave_the_others` |
| V-F2 | Medium | e | One unusable close refused the whole history. The bar is left out and counted; refused when none can be read: `test_a_bar_that_cannot_be_read_is_left_out_and_counted` replaces the test that held the old rule |
| V-F3 | Low | b | Splits in another shape read as "no splits". Refused: `test_events_of_another_shape_are_never_read_as_no_splits` |
| V-F4 | Low | b | Of two closes for one instant the first won. Refused in any order: `test_two_closes_for_one_instant_are_refused_and_the_same_one_twice_is_not` |
| V-F5 | Medium | b | A price dated after today was taken as the latest. Left out and counted past tomorrow: `test_a_row_dated_after_tomorrow_never_hides_the_latest`, `test_a_latest_price_may_be_one_day_ahead_of_the_user_and_no_more` |
| V-F6 | Low | a | A history reaching before 1970 was refused as having no day. It is read, back to 1900: `test_a_history_reaches_before_1970` |
| V-F7 | Medium | c | Any module could import `httpx`. Four import contracts and a lint ban, each with planted violations in `test_contracts.py` and `test_gates.py` |
| V-F8 | Low | e | The look-ups dropped the count of rows left out. Carried for both sources: `test_the_count_of_rows_left_out_is_carried` |
| V-F9 | Low | d | The old name `prices/registry` in B.5 and ARCHITECTURE: now `prices/core` |

- Round 2, fresh, head `18d1ef4d`: PASS WITH FINDINGS (0 High). 18,000 well-formed answers read as at `7eb24824`; about 205,000 look-ups over mutated answers with no exception; 52 mutants, 35 killed.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V2-F1 | Medium | a | V-F1 was not fully closed: four failures stopped the search while a slower scheme's good answer was still under way, so schemes never asked were refused as "mfapi.in is not working now". The early stop is removed and the search has one deadline (the owner's choice, below): `test_failures_beside_a_slow_good_answer_stop_nothing`, `test_the_whole_search_ends_at_its_one_deadline` |
| V2-F2 | Low | c | Tests for the survivors that matter, each killing its mutant: `test_every_look_up_hands_the_users_day_to_the_reader`, `test_answers_that_cannot_be_read_do_not_stop_the_search`, `test_every_bar_left_out_is_counted_and_a_day_with_no_close_is_not`, `test_the_floor_of_1900`, `test_a_split_dated_tomorrow_is_read`, and cases added to two others |
| V2-F3 | Low | a | `SSLKEYLOGFILE` naming a missing folder makes every look-up fail as "Could not reach"; a usable path gets an empty file (no key is written). BL-3017, before P6; ARCHITECTURE says it exactly |
| V2-F4 | Low | a | Two refusals name a cause that is not the real one. BL-3018, before P6 |

- Round 3, fresh, head `0edc4456` (fix round 2 alone): PASS WITH FINDINGS (0 High, 0 Medium, 3 Low). 1,200 random searches on a virtual clock: every cause true, the deadline held, at most four at once; 6 mutants, 4 killed.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V3-F1 | Low | c | The test for V2-F1 passed on the old code in some runs, by the threads' order. Six failures in place of four: 20 of 20 runs fail on the old code |
| V3-F2 | Low | c | Two mutants lived: wall time as the default clock, and a good answer dropped at the deadline itself. `test_the_deadline_is_kept_by_a_clock_that_never_jumps`, `test_an_answer_that_came_by_the_deadline_is_kept` |
| V3-F3 | Low | d | A line of this journal still gave BL-3015 the deadline: corrected |

## Security red team
- Round 1, head `7eb24824`: PASS WITH FINDINGS (0 High). About 35 hostile server shapes and 30,000 mutated answers, on loopback only.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| S-F1 | Medium | e | A zone name of many parts escaped as `RecursionError`. At most three parts of 32 characters before the look-up: `test_a_name_of_many_parts_is_no_zone` |
| S-F2 | Medium | b | As V-F5 |
| S-F3 | Medium | c | As V-F7; `socket` and `http` are held to their users of today, `urllib.request` is banned |
| S-F4 | Low | e | `SSLKEYLOGFILE` was honoured. Cleared on the context: `test_the_network_is_reached_with_the_certificate_check_on_and_no_environment` |
| S-F5 | Low | d | `sources.py` promised more than its alphabet refuses: reworded, with the limit (one short word or number passes) |
| S-F6 | Low | e | Splits had no cap. They count with the bars: `test_splits_count_towards_the_row_cap` |
| S-F7 | Low | d | `MAX_BYTES` counts the body alone: said, with the limit for an answer that streams overhead until its deadline |

Text for P6's brief: BL-3013 (certifi's file in the packaged app), BL-3015 (today's unfinished bar, a 400, the digits' bound; the one deadline for Find was there too until fix round 2 built it), BL-3016.

## Decisions, fix round 1
- **The slack is one day:** a price may be dated up to the day after the user's today, since an exchange ahead of the user is already there. The readers take `today` from their caller, who reads the `Clock` (P6); none reads a clock. (agent)
- **mfapi.in is taken to be down** only from what was asked: four or more schemes, all failed, none answered. Stated limit: good schemes that stand after four bad first ones are not asked. A search that itself fails ends the look-up, as before. (agent)
- A single latest price dated too late is refused with a reason of its own ("dates this price after today"). A split that cannot be read, or dated after tomorrow, still refuses the whole history: nothing then says which closes are restated. (agent)
- The TLS context is made before the request's own loop starts; a certificate list that cannot be read answers "unreachable". Python opens (and leaves empty) the file `SSLKEYLOGFILE` names before we clear it; no key is written. (agent)
- An `events` that holds only `dividends` or `capitalGains`, which we do not ask for, is an answer with no splits. (agent)

## Hand-off, fix round 1
- **Failing first:** the new tests ran against `7eb24824`'s code, given only the new parameter and field: 34 failed, at least one for each finding with code; the import contracts' plants fail there for want of the contracts.
- **Checks and their must-not-pass tests:** the tables above. `test_a_service_that_only_fails_is_not_asked_for_every_scheme` and `test_a_bar_that_cannot_be_read_is_left_out_and_counted` replace the first hand-off's tests of nearly those names.
- **Self-mutation** on the changed lines: 35 mutants, the unmutated copy passing first: 34 killed, 1 survived (a history whose only bar in the range asked for cannot be read, beside a good one outside it, is "no price"); its test, `test_a_bad_bar_beside_a_good_one_out_of_range_is_no_price`, kills it in a second run.
- **New regex:** the zone's name, matched whole, at most 98 characters.

## The owner's choice on V2-F1 (2026-12-31)
- Options note: the owner was asked, with an option to simplify by removing the early stop, and chose it. Asked: "The fund search by name can give up too early. It finds up to 20 matching funds and fetches each one's latest price, four at a time. If four fail quickly, the app decides the whole service is down and skips the rest, even when another fund is slow but about to answer. Those funds then say "mfapi.in is not working now", which isn't true." "A. Patch the rule: give up only when four have failed and none is still being fetched. It's a small change, but it keeps guessing when a service is "down", and that guess has now been wrong twice. B. Drop the guess and use one time limit (recommended): every fund is asked, and the whole search gets 30 seconds. Any fund without an answer by then says it didn't answer in time. That's simpler and always true. The cost is that you may wait up to 30 seconds when the service really is down. C. Leave it for now: land it with this as a known limit, and fix it when the search is offered to you." Answer: **"Drop the guess and use one time limit"**.

## Decisions, fix round 2
- `suggest_schemes` has one deadline, 30 s from its start. Each request waits 15 s or what is left, whichever is less, so at most eight schemes are asked when the service hangs, and the rest are refused unasked as "did not answer in time". (owner, above)
- **When the request for the names itself fails**, or has no answer within its own 15 s, the search is that one refusal: no scheme is known. A late answer leaves the schemes what is left; with nothing left, each is refused unasked. (agent)
- The module took no clock for this (only `today`), so the function takes `monotonic`, `time.monotonic` by default, as `app.mirror.prepare_apart` does. The `Clock` port gives wall time, which can jump. (agent)
- The deadline holds through the port's `wait`. The TLS context, made before each request's `wait` starts, can add a few hundredths of a second, and a hanging name look-up stays the port's stated limit. (agent)

## Hand-off, fix round 2
- **Failing first:** on `990a118f`'s code the seven new cases fail; the five of the deadline for want of the clock parameter, the other two on what they check.
- **Tests:** `test_failures_beside_a_slow_good_answer_stop_nothing`; `test_twenty_failures_are_all_asked_and_each_says_its_own_cause` (in place of the test that held the early stop); `test_the_whole_search_ends_at_its_one_deadline`, on the fake's own clock: which requests were sent, how long each may wait, each scheme's cause, and no thread left.
- **Self-mutation** on the changed lines: 14 mutants, the unmutated copy passing first: 13 killed, 1 survived (a search that gives up with five seconds left); a case with four seconds left kills it in a second run.

## Retro
- Build 75 min, fix 45 min, 3 verifier rounds, 1 security red team, findings 0H/8M/15L (two of them in both reviews), 2 fix rounds. Cheaper gate: for each reader, a test with one bad row among good ones; and run `tests/architecture` before the whole suite when a package is added. Process checks: privacy scan 0 catch / 1 false positive (an invented scheme code of 11 digits); concept counters 1 catch / 1 false positive (the scale built by hand now uses the kernel's exact context; a comparison rewritten); node id guard 1 catch / 0 false positive; layer contracts 1 catch / 0 false positive.
