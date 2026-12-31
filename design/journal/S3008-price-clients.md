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
| Which decimals of a Yahoo figure are real | The number, and `priceHint` | Both returned as stated, nothing rounded ("Open for P3" below) |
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
- **Open questions:** none that stops this slice; two rules other slices must settle are under "Open for".

### What leaves the machine
One GET per look-up, over https, to `query1.finance.yahoo.com` or `api.mfapi.in`, with three headers: `Host`, `Accept: application/json`, `Accept-Encoding: identity`. No `User-Agent`, cookie, referrer or key. In the address: a Yahoo symbol and, for history, two instants (the start of the first day asked for, and the end of today); or a scheme code; or the text typed in Find by fund name. The `on` date of a look-up is used here and never sent. The design's egress list ([T12]) is the ceiling: "symbols; date ranges for back-fill; the typed text of Find by fund name; nothing else". v0.3 sent `beanprice`'s and `requests`' own headers.

### The caps (one per input)
Per answer: 2 MiB and 20,000 rows; 15 seconds in all, from the connection to the last byte (a hanging name look-up is ended by the system's resolver, a stated limit). A symbol: 32 characters of a short alphabet. A scheme code: 1 to 10 digits. A typed text: 100 characters. Find by fund name looks up at most 20 of the schemes found, four at a time, and says how many matched.

### v0.3, read from `legacy-final` (`price_fetcher.py`, `amfi_source.py` and their tests; not run: its client is `beanprice` and reaches the network)
Kept: Yahoo for any symbol but `amfi:<code>`; the four minor units; INR for NAVs; an NAV of 0 is a price (a written-off portfolio); an unknown scheme is told from a service that changed; rows that cannot be read are left out unless none can be. Changed: `clean_price` rounded to 4 decimals or 6 significant digits (flaw S.23): no rounding; the ledger's currency filled in when Yahoo gave none: refused; `amfi:` took any text as a code: digits only; a price of 0 from Yahoo was written: refused; the scheme code answered was not compared: it is.

### Owner's decision recorded with this slice (2026-12-31): U1 waits for the full "Needs you" list
Asked: "The "Needs you" list on the holdings screen. Your design lists everything about your investments that needs attention. Part of it needs price and income calculations that aren't built yet. A. Start with a shorter list (recommended). B. Wait for the full list. The screen would be complete from the start, but the pricing and income work comes first. C. Build the screen without the list for now." Answer: **"B"**. So U1 comes after D2b, which waits for M1 and M2 (BL-3000, BL-3002, B.10's U1 row).

## Decisions
- `app.prices` is a layer of its own below the slices' line, as `app.categorizer` is: a slice joins the line with its first operation (`.importlinter`), and P6 brings it. (agent)
- `httpx`, not `httpx2`: the design and ARCHITECTURE.md name it, and the `llm-in-one-adapter` contract keeps `httpx2` to the `Llm` adapter; an exception there would loosen a gate. (agent)
- The adapter uses `httpx`'s transport without its client: the client is what adds a `User-Agent`, cookies, redirects, `.netrc`, proxies from the environment and a log line with the address. (agent)
- History is asked for from a first day through today, never to an earlier end: Yahoo restates closes for every later split but lists only the splits inside the range, so a range that stops early would hide that its closes are restated. It also tells Yahoo less (not when a holding was sold). (agent)
- mfapi.in's history is asked for whole, with no dates: one answer serves every month end and `nav_on` ([V7UX-6]: "no extra request"), and no date is sent. (agent)

### Open for P3 (`price.write`): which decimals of a Yahoo figure are written
The design says both "numbers as the source gave them" with the must-not-pass "a fetched price whose digits differ from the response", and "no rounding below the source's `priceHint`". They part where Yahoo's closes carry noise: v0.3 saw 709.43 arrive as `709.4299926757812`, and Yahoo states `priceHint` 2 beside it. This slice keeps the figure and the hint, so nothing is lost and nothing is decided. P3 writes the ledger's price file, so what it writes is the owner's to say (BL-3014).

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
