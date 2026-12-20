# S1507: AI0a1, the `Llm` port and its Pydantic AI adapter

## Brief
- **Goal:** the one way the backend talks to an AI model. A port `app.platform.llm` (framework-free types: the
  content parts `Text` and `Image`, `ModelCaps(tools, images)`, the model's address, the limits, tools, usage, the
  turn's result, one failure type) and its adapter `app.platform.adapters.llm` (the only module importing
  `pydantic_ai`, `openai`, `anthropic` and `httpx2`): `read` (one structured answer, no tools: every Read with AI)
  and `converse` (one chat turn with tools, the AI SDK v7 stream written through `emit`, the history opaque bytes the
  adapter alone reads and writes). The key comes from the caller as a reader run on a worker thread; the adapter
  reveals it in one place, the request guard that puts it on the wire. No operation, route, setting or screen: AI0a2
  adds the provider's settings, presets and the key's file, AS1b the chat route, EM12 and AS6a the reads.
- **Vertical design:** `design/specs/verticals/L-assistant.md` on `next` (S1026; not yet merged into this lane): §B.2
  "The `Llm` port", §B.3 items 4 and 10, §B.7, §B.8 "The provider and `Llm` port", §B.9, §B.10 row AI0a1; the T13,
  T14, T15 and T35 notes of the IMP-0124 re-read (§Q "Decided on the technical re-read"). On this lane:
  `design/specs/verticals/A-email-import.md` EM11 (row 10), B.2 "adapters", B.9 (Pydantic AI, T11).
- **Implements:** ADR-0034 (Pydantic AI behind the port, the Vercel AI adapter with `sdk_version=7`); ADR-0021 and its
  amendment of 2026-12-19 (the key never in a log, answer or file but `app.env`); ARCHITECTURE.md §2.3 (the `Llm` port;
  only `platform.adapters` imports `pydantic_ai`), §4.3 (the chat stream), §10 (pins).
- **Capabilities:** CAP-AI-PROVIDERS (part: the provider layer; settings and presets are AI0a2). Backlog rows taken
  `in-progress`: L6-08 (provider layer: Pydantic AI, model capabilities, server history), L6-11 (LLM JSON from
  structured outputs).
- **Invariants touched:** INV-20 (the event loop never blocked: EP-25's walk covers the adapter), INV-23 (no secret
  in the repo, a log or an answer), INV-09 and INV-13 (untrusted model output: typed and bounded here; marked and
  proposed-only in AS1a/AS1c).
- **Kind:** product code (shipped). **Weight:** Full, the security-surface row (the network, a secret passed through,
  untrusted model output): verifier + security red team; mutants on the checks that guard the key and the output.
- **Risk class / lane:** High / specialist (security), on `lane/import`.
- **The bytes it protects:** none in the ledger (nothing here writes). What it keeps true: **the key is never
  disclosed**: sent only to the model's own address (one origin, https, or plain http to this computer), only in the
  provider's own auth header; never in a log line, an exception's text, the stream to the window, the history bytes,
  a redirect or a header the environment or the provider SDKs add; and an untrusted answer reaches the caller only
  as the caller's schema validated, or as the stream's text and tool parts, bounded in bytes.
- **Mechanism questions** (IMP-0065): *Which real setup needs this, and can a policy forbid the rest?* Everyone with
  an AI provider: a cloud provider with a key over https, or a local model (LM Studio, Ollama) over http on this
  computer. Policies already decided forbid the rest: plain http only to this computer (owner, draft 3 Q1: "A"), no
  redirects (§B.7); a proxy from the environment is refused-first (not used; a stated limit, BL-1519). *Has this
  mechanism or its family needed two or more fix rounds before?* The secret family has: S1506 (EM0) needed three
  rounds. No new rare-setup accommodation is built here, and the policies above are the owner's, so no new policy
  question goes to the owner.
- **Dependencies added** (exact pins, each at least 14 days old today, 2026-12-20; licences checked against the main
  sidecar's list by `scripts/check_licences.py`; no OSV advisory for any package of the closure on 2026-12-20):
  - direct: `pydantic-ai-slim[anthropic]==2.55.0` (MIT; 2026-10-09; ARCHITECTURE §10's pin), `openai==3.27.0`
    (Apache-2.0, pending legal advice as `licences.allow.toml` already names "the openai SDK"; 2026-10-09),
    `anthropic==1.13.0` (MIT per its wheel; the check reads it; 2026-10-09), `httpx2==2.18.0` (BSD-3-Clause;
    2026-12-04): the adapter imports it to build the client and its request guard. The SDKs and 2.55.0 use `httpx2`,
    not `httpx` 0.28.1 as A-email-import B.9 and ARCHITECTURE §10 say; corrected there.
  - through the lock: `pydantic-graph` 2.55.0, `genai-prices`, `griffelib`, `logfire-api`, `httpcore2`, `truststore`,
    `jiter`, `docstring-parser`, `sniffio` (versions and licences in the hand-off, from the lock).
  - **not** the `[openai]` extra (ADR-0034 writes `pydantic-ai-slim[openai,anthropic]`): it adds only `openai` and
    `tiktoken`; `tiktoken` (with `requests`, `urllib3`, `charset-normalizer`, `regex`) is imported only by Pydantic
    AI's embeddings and realtime modules, which we never use, downloads its encodings from the network on first use,
    and brings `regex` (Apache-2.0 AND CNRI-Python, not on the sidecar's list). `openai` is pinned directly instead:
    the same capability, a smaller closure (decision D1).
- **Acceptance tests** (all new, `backend/tests/platform/test_llm*.py`; no network: Pydantic AI's `FunctionModel`
  for the agent logic, and a scripted provider behind an `httpx2.MockTransport` for the real SDK path, OpenAI chat
  completions and Anthropic messages, plain and streamed):
  - `read`: text and image parts reach the model as text and `BinaryContent`; the answer is the caller's schema; an
    image to a model without `images` refused before the key is read or anything is sent (`cannot_read_images`); a
    model without `tools` reads through prompted JSON, one with `tools` through a tool call; an answer not matching
    the schema after the one retry is `bad_answer`.
  - `converse`: the stream's frames are v7 parts (`start`, `start-step`, `text-*`, `tool-input-*`,
    `tool-output-available`, `finish-step`, `finish`, `[DONE]`); the history round-trips (a second turn sees the
    first); `finished_calls` and usage are returned; tools run one at a time in order with parallel calls off;
    tools to a model without `tools` refused; bad history bytes refused; the step limit ends the turn as
    `too_many_steps`.
  - The key: read on a worker thread, never on the loop; sent only in the kind's auth header (`Authorization:
    Bearer` or `x-api-key`), to the model's origin only; every other auth-like header (the SDKs' environment headers
    `OPENAI_CUSTOM_HEADERS`/`ANTHROPIC_CUSTOM_HEADERS`, `OPENAI_ORG_ID`, a `.netrc` entry) is not sent; the key never in
    an `LlmFailed`'s text, the stream, the history or a log line, including when the provider's error body echoes it.
  - The guard: a request to another origin, plain http to another computer, or a redirect is refused before any
    byte is sent; a response larger than the bound is cut and the call fails `bad_answer`.
  - Failures map to fixed words: 401/403 `key_refused`, 429 `rate_limited`, 5xx and other statuses `provider_error`,
    connection failure `unreachable`, no byte within the wait `timed_out`; no SDK retry.
  - Cancellation: cancelling a `read` or `converse` on a provider that never answers returns at once and leaves no
    thread or connection behind.
- **Expected doc impact:** ARCHITECTURE.md §2.3 (the port's final shape), §10 (pins: `pydantic-ai-slim[anthropic]`,
  `openai`, `anthropic`, `httpx2`), `.importlinter` (a contract: only the adapter imports `pydantic_ai`, `openai`,
  `anthropic`, `httpx2`), A-email-import B.9 (`httpx2`, not `httpx`), `THIRD_PARTY_NOTICES` regenerated,
  `tests/architecture/test_secret_reveal.py`'s list (the adapter's guard; its docstring said AI0a2). No user doc: no
  user-visible behaviour yet. L-assistant.md is on `next`; its §B.2 signature change (D2) is recorded here and goes to
  `next` with the lane's next merge (BL-1520).
- **Neighbours** (IMP-0100):
  - *After an internal error:* a provider error, an SDK exception, a validation failure or a bug in a tool ends the
    call as one `LlmFailed(why)` with fixed words (never the exception's text, which may echo the key or the answer);
    in `converse` the stream gets one `error` part in the same words and its `finish`; the caller's history is
    unchanged (test per mapping; `test_failure_words_never_carry_the_key`).
  - *Stale or racing:* two calls at once share nothing (each builds its own client and closes it; test
    `test_two_reads_at_once_do_not_share_a_client`); history bytes from another adapter version cannot occur (chats
    are dropped at restart, ADR-0033) and any bytes that do not parse are `bad_history`.
  - *Cancellation and a provider that hangs:* the caller's cancel scope cancels the request and closes the
    connection (`test_cancel_*`); the wait is the caller's per-call setting (§B.3 item 10, 10-600 s), applied as the
    longest silence between bytes (hang detection: a long answer that keeps streaming is not cut), never a fixed
    budget in the adapter; Stop's partial history (T1) is AS1b's (the library's `RunCancelled.all_messages`).
  - *The threads it holds* (T13): the key reader and the client's construction (SSL context, the SDK client, the
    price table's load) run on a worker thread from the limiter the caller passes (AS0's `AI_THREADS`; until AS0 the
    default pool); the request itself is async on the loop. EP-25's walk covers every `async def` here
    (`tests/architecture/test_async_edge.py`).
  - *What must stay silent:* no log line from the adapter (default-deny; the operations log names and codes);
    the SDKs' own environment (keys, base URLs, custom headers, profiles on disk) is never consulted for what is sent.
  - *Keyboard only:* none (no screen).
- **Open questions:** none for the owner. Dependency choice is within ARCHITECTURE §10's pins (rubric: library
  choice within the decided stack), D1 recorded.

## Decisions
- D1 (agent): `pydantic-ai-slim[anthropic]` plus `openai` pinned directly, not the `[openai]` extra (the Brief's
  dependencies); `httpx2` pinned directly because the adapter imports it.
- D2 (agent): `converse` takes the new message (`prompt`, content parts) beside the history: §B.2's signature
  `converse(model, instructions, history, tools, limits, emit)` has no way to pass the user's message, since the
  history is opaque and only the adapter writes it.
- D3 (agent): the key is a `KeySource` (a function returning the `Secret` or None), called on a worker thread before
  anything is built; the SDK clients get a fixed placeholder and the request guard replaces the auth header with the
  key, so the key lives in one place (the guard) and the SDKs never hold it.
- D4 (agent): one request guard (an `httpx2` transport) for every request: the model's origin only, http only to a
  loopback address, headers from an allow list plus the kind's auth header, no redirects, no proxy or `.netrc` from
  the environment (`trust_env=False`), a bound on the bytes read.
- D5 (agent): no SDK retries (`max_retries=0`): a failure shows at once with its reason ("rate limit reached") and
  the user retries; the wait stays the one setting.
- D6 (agent): `read` uses a tool call for the structured answer when the model has `tools`, else prompted JSON
  (CAP-AI-PROVIDERS' "JSON-mode fallback for local models"); one output retry.
- D7 (agent): the adapter is loaded at the first AI call (`LazyLlm`, on a worker thread): importing Pydantic AI and
  both SDKs costs about 70 MB of memory and half a second (measured here: `app.main` alone 83 MB and 0.42 s; with
  the AI libraries 153 MB and 0.93 s), which the app should not pay at start (memory-frugal hosting).
- D8 (agent): the library's first-run banner is turned off when the adapter loads (`pydantic_ai.BANNER_ENABLED`):
  2.55.0 prints it to stderr for a terminal or a coding agent, and the sidecar owns its output.
- D9 (agent): `anyio` 4.15.1 becomes a direct pin (already in the lock and the sidecar's runtime; ARCHITECTURE §10's
  `to_thread` row): the adapter runs its blocking work on worker threads with the caller's limiter (T13).
- D10 (agent): the backend lock resolves for the three shipped OSes only (`[tool.uv] environments`): `httpx2` names
  `httpx2-jsfetch` for a browser's Python (`sys_platform == 'emscripten'`), which the licence check would otherwise
  ask to judge as "bundled on another OS". No other locked package changed (the lock's package list compared before
  and after).
- D11 (agent): the contract `llm-in-one-adapter` forbids `pydantic_ai`, `openai`, `anthropic` and `httpx2` outside the
  adapter; that nothing imports the adapter at start is a run-time test instead, since an import contract cannot
  forbid a module of its own source package (a plant of `import app.platform.adapters.llm` passed: tried and dropped).
- D12 (agent): the address is parsed with `httpx2.URL` on both sides of the guard's comparison (the address and each
  request's URL), so a host the client normalises (an IDN host, an IPv6 literal) is compared like with like.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
(The verifier reads only the Brief, so this section does not steer its attacks; it is the implementer's own record.)
- Checks that accept, tag or refuse, each with its must-not-pass test (all in `backend/tests/platform/test_llm.py`
  unless named):
  - the address (`check_address`, `_origin`, `_loopback`): plain http to another computer, a non-http scheme, text
    that is no URL, a user or password in it, `127.0.0.1.example.test` and `localhost.example.test` are refused
    before the key is read → `test_plain_http_to_another_computer_is_refused_before_the_key_is_read`; loopback
    http passes → `test_plain_http_to_this_computer_is_allowed`.
  - the guard's origin per request → `test_a_request_to_another_origin_is_refused_by_the_guard` (another host, the
    same host over http, another port).
  - the guard's headers (allow list plus the kind's auth header; none without a key) →
    `test_the_key_goes_only_in_the_kinds_auth_header`, `test_no_key_sends_no_auth_header`,
    `test_the_environment_adds_nothing_to_the_request` (the SDKs' key, header, org, base-URL variables, a proxy and
    a `.netrc` entry, both kinds).
  - no redirect → `test_a_redirect_is_not_followed`.
  - the wait (to the answer, and between its bytes) → `test_a_provider_that_never_answers_times_out_after_the_wait`,
    `test_a_stream_that_goes_silent_times_out_after_the_wait`.
  - the answer's bound → `test_an_answer_larger_than_the_bound_is_cut_and_bad_answer`.
  - the caps: images → `test_an_image_to_a_model_that_cannot_read_pictures_is_refused_before_anything`,
    `test_an_image_in_the_prompt_to_a_model_that_cannot_read_pictures_is_refused`; tools →
    `test_tools_to_a_model_that_cannot_use_tools_are_refused`.
  - the history → `test_bad_history_bytes_are_refused_before_anything`; the key never in it →
    `test_the_history_never_holds_the_key`.
  - the failure words and no context → `test_status_answers_map_to_fixed_words` (12 cases, the provider's body
    echoing the key), `test_a_provider_error_mid_turn_streams_fixed_words_never_the_providers_text`,
    `test_a_tool_that_raises_ends_the_turn_as_tool_failed`, `test_failure_words_never_carry_the_key`.
  - the schema of `read`'s answer → `test_an_answer_that_does_not_match_the_schema_after_one_retry_is_bad_answer`.
  - the reveal list → `tests/architecture/test_secret_reveal.py`; the contract → `test_contracts.py`'s four plants;
    the start without the AI libraries → `test_the_app_starts_without_the_ai_libraries`; the banner →
    `test_the_library_banner_is_never_shown`.
  - no library's log record holds the key, at DEBUG, on an answer and on a failure whose body echoes it →
    `test_no_log_record_of_any_library_holds_the_key`.
- Self-mutation (`scripts/mutants.py`, 18 loosening mutants on the guard, the address, the caps, the failure words,
  the history, the tool's exception and the banner; run against the copy's own `backend/src`, checked by the plan's
  command before pytest): 16 killed, 2 survived. `no-answer-bound` survived because the fake answered with a body
  already read, which never passes the guard's stream; the test now streams a well-formed answer just under and just
  over the bound, and the mutant is killed on a re-run. `client-trusts-env` (`trust_env=True`) is equivalent: with a
  transport given the client takes no proxy from the environment, and a `.netrc` header is dropped by the guard's
  allow list (`test_the_environment_adds_nothing_to_the_request` holds both).
- Population: none claimed. The environment variables tested are the ones the two pinned SDKs read
  (`openai/_client.py`, `anthropic/_client.py`, read in the 3.27.0 and 1.13.0 wheels), plus `HTTPS_PROXY` and `NETRC`;
  the guard's allow list makes the result independent of that list.

## Decisions (fix round 1)
- D13 (agent; F1/RT-1): the answer's bound holds on the decoded answer by asking for `identity` and refusing any answer
  that carries a content encoding (`bad_answer`), not by counting decoded bytes: counting would mean decoding inside the
  guard beside the client's own decoders (gzip, deflate, brotli or zstd when installed, and stacked encodings), and
  any decoder the guard missed would pass unbounded; a refusal of every encoding has nothing to miss. Cost: answers
  travel uncompressed (text, small beside the request).
- D14 (agent; F2): the wait is one cancel scope whose deadline every piece of the upload (the body is handed to the
  transport in 64 KiB pieces) and every chunk of the answer moves; no total. Stated limits in the adapter's
  docstring: the system's send buffer drains unseen; `read` is not streamed, so its wait must exceed the model's time
  to answer (streaming `read` would mean Pydantic AI's streamed structured output, a larger change than this round).
- D15 (agent; F4/RT-2): `key_unreadable` and `setup_failed` join the failure words.
- D16 (agent; RT-4): the guard passes only `KEPT_ANSWER_HEADERS` of the answer to the SDKs, rather than pinning their
  loggers at WARNING: logging is configured only by the composition root (`test_logging_config.py`), and the SDKs set
  their own level again when they are imported, which is after start (the adapter loads lazily).
- D17 (agent; Q1): plain http to `localhost` is allowed only when every address the name resolves to is loopback,
  resolved on the worker thread before the key is read; IP literals are judged as before.
- S1506's CI fix rides in this range as its own commit (20346a51), recorded in S1506's journal.

## Verifier
- Round 1, head 84fa6ab4: verifier FAIL (one High); security red team PASS WITH FINDINGS (no High). Fixed in the round-1
  range; mutants on the changed checks: 9 tried (8 on the checks plus a total-budget mutant of the answer's wait), 9
  killed.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 = RT-1 | High | a | The bound counted compressed wire bytes; now `identity` is asked for and an encoded answer is `bad_answer` (D13); `test_a_compressed_answer_is_refused_in_read`, `test_a_compressed_stream_is_refused_in_converse` (gzip and deflate, both kinds). |
| F2 | Medium | a | The wait was a total over the upload; now the longest silence both ways (D14); `test_a_slow_steady_upload_is_not_cut` (production transport, a slow server on this computer). |
| F3 | Medium | c | No test that a long answer keeps flowing; `test_a_long_answer_that_keeps_arriving_is_not_cut` (kills a total-budget mutant). |
| F4 = RT-2 | Medium | a | A raising `KeySource` or build leaked its text; now `key_unreadable` / `setup_failed` without context (D15); `test_a_key_source_that_raises_*`, `test_a_failure_while_building_*`. |
| RT-4 | Low | c | SDK debug logs printed answer headers; the guard filters them (D16); `test_the_sdks_debug_switches_log_no_response_header`. |
| Q1 | Low | c | `localhost` trusted unresolved; resolved, all loopback (D17); `test_plain_http_to_localhost_only_when_the_name_is_this_computer`. |
| F5 | Low | c | Weak tests strengthened (the v7 order exact, two reads proven in flight together on their own transports, cancellation proven to leave the request and close the transport, the production transport run); docstring and BL-1519 corrected on what keeps environment proxies out. |
| F6 | Low | d | ADR-0034 implementation note (2026-12-20) records D1. |
| F7 | Low | d | CAP-AI-PROVIDERS' `adrs`, `code`, `tests` filled; `check_capabilities` and `check_generated` green. |
| F8 | Low | d | Three doc slips: the new `[mapping.*]` entries moved from under the acknowledgments' comment to the mapping block; ARCHITECTURE §2.3's Fake column names the files (the OpenAI-compatible stub does exist: `LlmStub` in `scripts/acceptance/launcher.py`, S0030; its streaming is BL-0072); `Reply`'s `hang` and `pad` docstrings were already back in order in 7ebf50e9. |
| RT-3, Q2, Q3, verifier question | — | — | Recorded for the chat's briefs as BL-1521 (no fix now, as dispatched). |
- Round 2, head a446e72d: PASS WITH FINDINGS (fresh round, Full). Two Low (c), fixed with tests and docs only; no
  further round.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R2-1 | Low | c | The SDKs' `*_CUSTOM_HEADERS` values still reach the wire under names the guard sends; the test found six such names, not three: `accept`, `anthropic-beta`, `anthropic-version`, and the framing headers `content-type`, `content-length`, `transfer-encoding` (which can break the request; it then fails). No key or auth header can. Stated in the adapter's docstring and pinned by `test_only_six_non_secret_header_names_can_carry_the_environments_values`. The product option for a later round: build the SDK clients with their environment headers emptied, or set the framing headers from the body in the guard. |
| R2-2 | Low | c | `test_the_localhost_lookup_runs_off_the_loop_and_before_the_key` (kills the verifier's `lookup_after_key` mutant, re-run here: killed). |
| Q-a | — | c | CI on a446e72d was red on it, as asked: Linux's loopback buffers drained unseen past the 1 s wait. The test now uploads faster (about 20 MB/s) and longer (49 MB) with a 2 s wait, so the unseen drain (about 0.5 s) stays within it. The same run on Windows: `test_the_lazy_llm_loads_the_adapter_on_a_worker_thread` saw `timed_out` (Windows retries a refused connection) and now accepts either answer; run alone on macOS it also showed that its import hook refused the libraries' own two-argument imports (`setup_failed`), fixed. Both test-only. `test_keys_gate` failed there too, a Windows file-sharing race outside this slice (BL-1522). S1506's Windows tests passed. |

- Landing: verifier round 2 ran on a446e72d; its findings (tests and docs only) and CI's two OS-dependent test fixes are in 8fbe8453, the landed commit's parent. CI on 8fbe8453 green on every job (Linux, Windows, macOS backends included). L6-08 and L6-11 stay in-progress as their rows say (AI0a2's settings; the first callers of `read`).

## Retro
- Build ~3 h, fix ~3 h (round 1, one High: the answer's bound on wire bytes), 2 verifier rounds and one security red team;
  findings 1H / 4M / 7L (F1-F8, R2-1, R2-2; red team RT-1..RT-4, Q1-Q3). Cheaper gate: the Neighbours list should have
  named "a compressed answer", "a slow upload" and "a key reader that raises" beside "a provider that hangs"; each was a
  round-1 finding. Process checks: privacy scan 2 catch / 3 false positive (invented keys in tests, a run id read as an
  account number); retired terms 1 catch; licence check 2 catch (the emscripten-only package, the classifier names);
  the async-edge walk and the error-model scan 1 catch each (the history's parse and dump moved off the loop);
  mutants 3 survivors over three runs (all closed or shown equivalent).
- Daily batch: the AI provider's first layer is built (the `Llm` port and its Pydantic AI adapter, the key revealed in
  one place, no compressed or unbounded answer); AI0a2 (provider settings) is next.
