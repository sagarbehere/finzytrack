# S1508: AI0a2, the AI provider's settings, presets and operations; the key and request headers tied to their address

## Brief
- **Goal:** the window can set up the AI provider, and every AI call reads it from one place. The provider's
  settings (preset, server address, model, the model's caps, Advanced: temperature, longest answer, steps per
  request, wait for an answer, extra request settings) in an app-level file; the key and the request headers in
  `app/secrets/app.env`, **each saved with the origin of the address it was given for and sent only there**; the
  window's operations `ai.provider.get`, `.set`, `.key.set`, `.key.clear`, `.header.set`, `.header.clear`, `.test`
  and `.models`; the address-change question as `ai.provider.set`'s refusal and answer; the `Llm` port grown for the
  request headers, Test connection's probe and the models list; `LazyLlm` wired in the composition root. No screen
  (AI0b), no chat (AS1*), no Read with AI (EM12, AS6a).
- **Vertical design:** `design/specs/verticals/L-assistant.md` on `next` (not yet merged into this lane): §A.3.1
  "AI Assistant" (presets, order, Key, "Where it may send", "Never told to AI callers", "The key and headers belong to
  their address", Test connection, Advanced, Not set up), §B.4 rows `ai.provider.*`, §B.5's table rows (provider,
  address, model, temperature, longest answer, steps, wait, request headers, extra request settings), §B.6 row "The AI
  key and request header values", §B.7, §B.8 "The provider and `Llm` port", §B.10 row AI0a2; T10, T14, T17, T35;
  §Q "Decided on the technical re-read" (both the key and headers tied to the address). On this lane:
  `A-email-import.md` EM11 (row 10). No board: AI0a2 builds no screen (AI0b builds Settings → AI Assistant to
  mock-up 2's board).
- **Implements:** ADR-0021 and its amendment of 2026-12-19 (request headers are secrets like the key; tied to the
  address's origin, the change question with focus on Remove, nothing sent until answered; https, plain http only to
  loopback, no redirects; window only); ADR-0034 (Pydantic AI behind the port); ADR-0073 (operations first; these
  are window-only operations with no plan); ARCHITECTURE §2.3 (`Llm`, `SecretResolver` ports).
- **Capabilities:** CAP-AI-PROVIDERS (settings, presets, test, models; stays planned until AI0b), CAP-SET-AI (the
  backend part: secrets set, replace, clear; stays planned until AI0b). Rows: L6-08 (done when this lands: the
  provider layer's settings and presets), BL-1519 honoured (no proxy, no proxy setting: nobody asked).
- **Invariants touched:** INV-23 (no key or header value in a log, answer, error, the repo), INV-22 (fail closed: a
  file we cannot read gives no key and no call), INV-17 (a newer settings or secrets file is never rewritten), INV-20
  (the loop never blocked: the network waits run on the loop, the files on worker threads), INV-27/INV-30 (nothing in
  a workspace folder), INV-10 (bounded: the models list, the headers, the extra settings).
- **Kind:** product code (shipped). **Weight:** Full, a security surface (a secret at rest, network calls to test the
  provider and list models, untrusted answers): verifier + security red team; mutants on the checks guarding the key
  and headers (origin binding, never shown back, window only, the address rule, the header names).
- **Risk class / lane:** High / specialist (security), on `lane/import`.
- **The bytes it protects:** the key and the request header values in `app.env`: never disclosed (no answer, error,
  log line, settings file, answer book or the repo holds one; read back only as "saved" and the header's name), never
  sent to any origin but the one they were saved for, and never written over a file we cannot read; the provider's
  settings file never half written and never written over a newer one. The outcome it keeps truthful: what
  `ai.provider.set` says happened to the address and to the key and headers (moved, removed, or left where they were).
- **Mechanism questions** (IMP-0065): *Which real setup needs this, and can a policy forbid the rest?* Everyone with
  an AI provider: a cloud provider with a key (Anthropic, OpenAI), a local model with none (LM Studio, Ollama), and
  the owner's own server behind Cloudflare Access with two request headers (owner, board 2). Policies already decided
  forbid the rest (plain http only to this computer, no redirects, no proxy: BL-1519). *Has this mechanism or its
  family needed two or more fix rounds before?* Yes: the secret family, S1506 (three rounds), and the provider layer,
  S1507 (two rounds). This slice adds no rare-setup accommodation and builds on both stores' own checks; no new policy
  question.
- **Θ2 P1 (BL-1036, on `next`):** checked, no contradiction: it makes window-only app-file writes registry
  operations with no plan, closed to AI apps, which is what these are (`agents=False`, scope `app`, kind `stage`).
  Its "one format-versioned app-JSON reader" is not built yet; the provider's file is read as `agents.json` is, and
  moves to that reader with Θ2 P1 (a neighbour, below).
- **Dependencies added:** none.
- **Acceptance tests** (new; `backend/tests/ai/`, `backend/tests/platform/test_ai_provider.py`,
  `backend/tests/platform/test_secrets_app.py`, additions to `backend/tests/platform/test_llm.py`):
  - the file `app.env`: its entries are a key and request headers, each with its origin; parse and encode round
    trip; anything else is damaged (a workspace file's entries, two keys for one origin, a header name out of form, a
    header twice by its case-blind name); a workspace scope never reads or writes `app.env`, and `app.env` never holds
    a workspace entry.
  - origin binding: the key and headers reach the adapter only for the origin the adapter asks for, and the adapter
    asks for the origin its guard enforces; an address whose two parsers disagree is refused; the key saved for
    `https://a.example` is never sent to `https://b.example`, to `http://a.example`, or to another port.
  - the address-change question: `ai.provider.set` to another origin while a key or header is saved is refused
    (`AI_ADDRESS_QUESTION`, nothing written) until it carries `secrets: remove | keep`; Remove drops them, Keep moves
    them to the new origin; while a key or header is saved for an origin other than the address (a failed move, a
    hand edit), every call is refused before anything is sent, and `get` names the other host.
  - never shown back: no answer, refusal, log line or settings file carries a key or header value; `get` gives
    `has_key` and the header names only.
  - window only: every `ai.provider.*` is `OPERATION_UNKNOWN` to an AI app and has no MCP tool.
  - the address rule at Save: plain http to another computer, a user or password in the address, a scheme other
    than http(s) are `PROVIDER_URL_INSECURE`; loopback http passes.
  - the header names: RFC 9110 tokens; the guard's own and framing names refused (`HEADER_NAME_INVALID`); at most 16.
  - Test connection: tools found by a structured answer, images by a small picture; the caps recorded for the saved
    model only if it is still the saved one; each failure is `AI_FAILED {why}` in fixed words.
  - the models list: names from the service, bounded and sorted; through the same guard and origin.
  - Not set up: no file, no model, a damaged or newer file: every call `AI_NOT_SET_UP`; a newer file never rewritten.
  - the composition root wires `LazyLlm`; the app still starts without the AI libraries.
- **Expected doc impact:** ARCHITECTURE §2.3 (the `Llm` port's `probe`, `models`, `Credentials`; the
  `SecretResolver` row's `app.env`), §2.4 (the slice `app.ai` in the layers), the platform module docstrings;
  `design/capabilities.toml` (CAP-AI-PROVIDERS, CAP-SET-AI notes); the error registry's new codes (contracts and the
  frontend's generated types regenerated); `.importlinter`. No user doc yet (AI0b's screen; AS16's docs); the
  docs page "What is shared with the AI service" gains Test connection's picture (D-note for AS16).
- **Neighbours** (IMP-0100):
  - *Every way in:* the window's eight operations; an AI app's call of any of them (`OPERATION_UNKNOWN`); the
    assistant (not built; its audience follows `agents=False` until AS1a, which lists `ai.provider.*` as window only);
    the future callers EM12, AS6a, AS1b through `AiProvider.ready()`; a repeat of a stage (idempotent by its effect);
    two windows at once (one lock over both files); a hand edit of either file (read per call; a bad file fails
    closed); a crash between the settings write and the secrets move (the "elsewhere" state, refused until answered).
    Tests: one per way.
  - *After an internal error:* the settings write fails (nothing changed, `AI_SETTINGS_NOT_SAVED`); the secrets move
    fails after the address was saved (`AI_KEY_NOT_MOVED`, the address saved, the key and headers left for the old
    host and never sent; `get` shows it); the secrets file damaged, newer, unreadable or shared (`AI_KEYS_UNAVAILABLE`,
    never rewritten, no call); the provider fails (`AI_FAILED {why}`, fixed words). Tests per case.
  - *Stale or racing:* a test's caps are recorded only when the saved preset, address and model are still the ones
    tested (compared under the lock after the network call); a key set while the address changes is serialised by the
    lock and bound to the address saved at that moment; the KeySource reads `app.env` again at the call (never a
    cached key). Tests: `test_caps_of_a_model_changed_meanwhile_are_not_recorded`, the lock test.
  - *What it shares:* the worker threads (each op's run is a worker thread; `test` and `models` hold it for at most the
    wait, then give up; AS0's `AI_THREADS` later); the event loop (the network calls are awaited on the loop through
    `anyio.from_thread`, never blocking it); the secrets store's lock (S1506; `app.env` changes go through it);
    `agents.json`'s reader shape (Θ2 P1 will merge the readers); the same words on other screens: none yet (AI0b).
  - *What must stay silent:* no log line with a value, name or address (operations log codes only); no AI call while
    the provider is not set up or a key is elsewhere; the provider's fields never in an answer to an AI caller.
  - *Keyboard only:* none (no screen).
- **Open questions:** none for the owner (storage placement, the probe's picture and test's kind are implementation
  decisions, logged below).

## Decisions
- D1 (agent): the provider's settings live in their own app-level file, `ai_provider.json` (format 1, read as
  `agents.json` is), not in the app's `settings.yaml` (§B.6's row "App settings"): one owner and one lock over the
  settings and `app.env` together, no wait on ST2a's schema, and no second writer of one file. ST2a's
  `settings.app.get` reads the provider's fields through `AiProvider.state()` (T17 holds: window only). BL-1523
  carries the design's edit to `next`.
- D2 (agent): the provider is `app.platform.ai_provider.AiProvider` (as `agent_access` and `agent_keys`), not
  `app/ai/provider/` (§B.2): its future callers (EM12 in `importing`, the assistant, Reconcile's read) are slices, and
  slices may not import each other; the operations are the slice `app.ai` (`.importlinter`'s slice line). Every AI
  call's one way in is `AiProvider.ready()`.
- D3 (agent): each `app.env` entry carries its own origin (`ai-key [scheme,host,port]=…`, `ai-header
  [scheme,host,port,name]=…`), rather than one origin line for the whole file: a hand edit cannot part a value from
  its origin, and the lookup is "the credentials saved for exactly this origin".
- D4 (agent): the `KeySource` takes the origin the request guard sends to and answers that origin's `Credentials` (the
  key and the headers); the adapter takes an address only when `httpx2`'s reading and `origin_of`'s agree, the host
  compared in its wire form (`raw_host`, an IDN host as `xn--`). So the origin a key is saved under is the origin it
  can be sent to, by construction rather than by two parsers happening to agree.
- D5 (agent): the address-change question is `ai.provider.set`'s refusal `AI_ADDRESS_QUESTION {host, saved_for}`
  (nothing written) and its answer is the same call with `secrets: remove | keep`. It is decided by the origins the
  keys file holds, not by the previous address, so it also holds after a damaged settings file, a crash or a hand
  edit. The settings are written first, then the keys file; if the second write fails the call says so
  (`AI_KEY_NOT_MOVED`: the address is saved, the key stays with the old address and is not sent), and while any key
  or header is saved for another origin no AI call is made (`ready()` and the `KeySource`, read again at the call).
  Writing the keys first was rejected: its failure after a Remove would have lost the key under a "not saved".
- D6 (agent): `ai.provider.test` is a stage (it records the caps it found for the saved model, only if that model is
  still the saved one after the call); `ai.provider.models` a POST query. Both run the `Llm` call on the loop from the
  op's worker thread (`anyio.from_thread`) within the wait setting in all, so a provider that trickles holds the
  thread at most that long (S1507's RT-3 stated limit does not reach them).
- D7 (agent): Test connection sends a fixed sentence (a structured answer by a tool call; a plain answer when that is
  refused) and an 8 by 8 red PNG made in code, asking its colour, to find `images`. §B.7 says "one fixed sentence";
  the picture is ours, nothing of the user's (BL-1523 for the docs page).
- D8 (agent): request header names are kept in lower case (HTTP's names are case-blind; one entry per name), at most 16
  per origin; the names the guard sets itself, the framing headers and every `proxy-*` are refused when saved
  (`HEADER_NAME_INVALID`), in the file (damaged) and again in the guard (nothing sent).
- D9 (agent): `ai.provider.set`'s `model` is optional: the models list needs a saved address and key first, and AI is
  "not set up" until a model is chosen.
- D10 (agent): a key or header value must be sendable in a header (visible ASCII, spaces only inside), checked at the
  field (`sendable_problem`, in `app.platform.secrets`, which already reveals to write) and in the file.
- D11 (agent): every `ai.provider.*` stage is outside the answer book (`answer_book=False`): an app operation has no
  workspace's book, and each is idempotent by its effect; the key's never kept in a digest.
- D12 (agent): the port's `Model` gains `Tuning` (temperature, the extra request settings), sent as the request's
  `temperature` and `extra_body`; the extra settings refuse the keys §B.5 names and every header-like key, at most
  4 KiB and 8 levels.
- D13 (agent): a model never tested has no caps (`caps: null`): calls treat it as no tools and no pictures (`read`
  then uses prompted JSON; pictures are refused before anything is sent).
- D14 (agent): a damaged settings file reads as "not set up" and the next save replaces it (every field is the
  user's input again); a newer, unreadable or shared one (another account may change it, and the address says where
  your data goes) is never rewritten (`AI_SETTINGS_UNAVAILABLE`).
- D15 (agent): Test connection's failure is the error `AI_FAILED {why, words}` (fixed words, never the service's
  text, which may echo the key), not `{ok: false, why}` as §B.4's row reads: one failure shape for every AI call.
- Tests first: the acceptance tests were written beside the code rather than before it; each fails on the base
  `3f04d1ea` (checked in the Hand-off, run against the base tree's own `backend/src`).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
(The verifier reads only the Brief, so this section does not steer its attacks; it is the implementer's own record.)
- **Tests fail on the base:** the four new or changed test files run against `git archive 3f04d1ea`'s own
  `backend/src` (`app.__file__` printed inside the base copy): every one fails at collection (`Credentials`,
  `app.platform.origin`, `app.ai`, `parse_app` do not exist there).
- **Checks that accept, tag or refuse, each with its must-not-pass test** (`tests/ai/test_ai_provider_operations.py`
  unless named):
  - the address (`origin_of`, `origin`; the adapter's agreement in `check_address`) →
    `test_origin.py::test_an_unusable_address_has_no_origin` (25 cases), `::test_the_guard_never_reads_another_origin_than_the_one_saved`;
    at save → `test_an_address_that_may_not_be_used_is_refused_at_save` (`PROVIDER_URL_INSECURE`).
  - origin binding (`AppEntries.credentials`, the `KeySource`) → `test_the_key_source_gives_only_the_saved_origins_credentials`
    (another host, http on the same host, another port, a hand edit since), `test_llm.py::test_the_key_source_is_asked_for_the_origin_the_guard_sends_to`,
    `test_secrets_app.py::test_the_changes_keep_each_entry_with_its_origin`.
  - the address-change question → `test_a_new_address_asks_and_saves_nothing_until_answered`, `test_remove_drops_the_key_and_headers`
    (3 addresses), `test_keep_moves_the_key_and_headers_to_the_new_address`, `test_the_same_origin_asks_nothing`;
    nothing sent while open → `test_a_failed_move_leaves_the_key_with_the_old_address_and_nothing_is_sent`,
    `test_a_key_saved_by_hand_for_another_origin_blocks_every_call`.
  - never shown back → `test_the_key_is_saved_for_the_address_and_never_shown_back`, `test_a_key_that_cannot_be_sent_is_refused_and_never_echoed`,
    `test_no_log_line_holds_a_key_header_or_address`, `test_a_failed_test_says_why_in_fixed_words` (the service's body echoing the key).
  - window only → `test_no_ai_caller_sees_them` (assistant, AI app), `test_no_ai_provider_tool`, `test_every_ai_provider_operation_is_the_windows_alone`.
  - header names and values → `test_a_header_name_finzytrack_sets_itself_is_refused`, `test_at_most_sixteen_request_headers`,
    `test_llm.py::test_a_request_header_the_guard_sets_itself_is_never_sent` (6 names, nothing sent);
    `app.env`'s own form → `test_secrets_app.py::test_anything_else_is_damaged` (19 lines), `::test_an_entry_twice_is_damaged`,
    `::test_a_workspace_file_never_holds_an_ai_entry`, `::test_a_damaged_app_env_is_never_rewritten_and_gives_nothing`.
  - the files → `test_a_newer_settings_file_is_never_rewritten`, `test_a_damaged_settings_file_is_not_set_up_and_the_next_save_replaces_it`,
    `test_a_settings_file_another_account_may_change_is_not_used`, `test_a_keys_file_not_ours_is_never_rewritten_and_nothing_is_sent`,
    `test_a_failed_settings_write_changes_nothing`, `test_a_failed_key_write_changes_nothing`.
  - Advanced → `test_advanced_settings_out_of_range_are_refused` (10 cases), `test_llm.py::test_the_advanced_settings_reach_the_request`.
  - Test connection and the list → `test_test_connection_records_the_caps_for_the_saved_model`, `test_caps_of_a_model_changed_meanwhile_are_not_recorded`,
    `test_a_test_that_waits_past_the_wait_times_out`, `test_the_models_list`, `test_llm.py::test_test_connection_*`,
    `::test_a_model_that_cannot_use_tools_is_found_by_a_plain_answer`, `::test_the_models_list_*`.
- **Self-mutation** (`scripts/mutants.py`, plan in the session scratchpad; the command runs the copy's own `backend/src`,
  checked by `app.__file__` before pytest): 20 loosening mutants on the origin binding, the `KeySource`, the question
  (save, ready, key set, Remove), the adapter's parser agreement, the guard's and the field's header names, http to
  another computer, window only (get, key set), `app.env`'s name and origin form, the key's value check, the shared
  settings file, and `state()` showing another origin's key: **19 killed, 1 survived**. `set-url-unchecked` survived
  because the operation's address check repeated the provider's; the repeat was removed (the provider's own check is
  the one, held by `test_an_address_that_may_not_be_used_is_refused_at_save`).
- **Population:** none claimed.
- **Stated limits:** a transient server error on Test connection's tool request reads as "cannot use tools" (the plain
  answer then passes); test again. The probe's picture check trusts a model that says "red". A hand edit of
  `ai_provider.json` while the app runs is read at the next call (no cache), as `agents.json` is not.

## Decisions (fix round 1)
- D16 (agent; RT1): a host ending in a dot is refused rather than normalised; the host is judged (loopback included)
  exactly as the connection uses it. An address like `https://api.example.net./v1` is refused too (refuse first; no
  one needs it).
- D17 (agent; F-1): the settings file is read with exact numbers (INV-06) and the extra settings turned into JSON
  numbers before their check; a value no check expects reads as damaged (the next save replaces it); and the provider
  never writes a settings file it would not read back as the same settings (`_write` checks the round trip first).
- D18 (agent; RT3, F-4): Keep is offered only when the key and headers are saved for one other host (`can_keep` in the
  question's details); with two or more, only Remove. Keep that would pass 16 headers is `AI_HEADERS_FULL`, nothing
  written.
- D19 (orchestrator's decision on F-5, applied): `ai.provider.get` answers a `fingerprint` (a digest of the user's own
  settings, so a test's recorded caps leave it as it is) and `ai.provider.set` takes `expected_fingerprint`;
  another save since is `SETTINGS_CHANGED` (the design's code and words), unless it saved the same settings (a repeat).
- D20 (agent; F-2/RT2): a picture is read only when the answer has "red" as a word and no negation ("not", "no",
  "cannot", "can't", "unable", "none").
- D21 (agent; F-7): `httpx2` logs each request's URL at INFO; the product's root logger stays at WARNING (nothing
  lowers it: `test_logging_config.py`), so no line holds the address; the test runs at that level. Stated limit: a
  future debug log level (CAP-SET-LOGGING) must keep library INFO records out, or they carry the provider's URL.

## Verifier
- Round 1, head d042ff43: verifier FAIL (F-1 High) and security red team FAIL (RT1 High). Fixed in the round-1 range;
  mutants on the changed lines below.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT1 | High | a | `127.0.0.1.` passed as loopback after the trailing dot was taken off, while the connection looks it up as a name; a trailing dot is now refused (D16); `test_origin.py` unusable cases, `test_rt1_a_loopback_name_with_a_trailing_dot_is_refused`. |
| F-1 | High | a | Extra settings with a fraction broke the read (Decimal into `json.dumps`): set answered INTERNAL after writing, every later call INTERNAL; fixed read path and round-trip check (D17); `test_f1_extra_settings_with_numbers_are_saved_and_read_back` (3 cases), `test_f1_a_file_this_build_wrote_is_never_damaged_on_read`. |
| RT3 | Medium | a | Keep with two other hosts moved a key from a host the question did not name; Keep now only for one host (D18); `test_rt3_keep_is_offered_only_for_one_host`. |
| F-2 = RT2 | Medium | a | "red" matched inside "shared", "required", "not red"; whole word, no negation (D20); `test_llm.py::test_a_picture_is_read_only_when_the_answer_says_red` (6), `::test_a_picture_named_red_is_read` (4). |
| F-3 | Medium | c | No test that the total wait bounds `_call`; `test_f3_the_wait_bounds_a_test_in_all_even_when_bytes_keep_arriving` (kills the verifier's m15). |
| F-4 | Low | a | Keep could merge past 16 headers; refused (D18); `test_f4_keep_never_passes_sixteen_headers`. |
| F-5 | Medium | a | §B.5 T28's fingerprint rule was not applied; applied (D19); `test_f5_a_section_opened_before_another_windows_save_is_not_saved`, `test_f5_a_test_leaves_the_sections_fingerprint_as_it_was`. |
| F-6 | Low | d | Caps compared kind, address and model, not the preset; `Settings.same_model` now; `test_f6_caps_are_not_recorded_when_the_preset_changed_meanwhile`. |
| F-7 | Low | c | The brief's lock test, the LazyLlm wiring and the address in the log were untested; `test_f7_both_files_change_under_the_one_lock`, `test_f7_two_windows_at_once_never_leave_a_key_for_another_address`, `test_f7_the_composition_root_wires_the_lazy_llm`, `test_f7_no_log_line_at_the_products_levels_holds_an_address` (D21). |
| F-8 | Low | d | BL-1523 records `address` (not `base_url`) and the added `get` fields; an upper-case scheme is accepted (`test_origin.py`, `HTTPS://`); temperature is `StrictFloat` (`test_f8_a_temperature_of_true_is_refused`). |
- Round-1 mutants (`scripts/mutants.py`, on the lines the fix changed; the copy's own `backend/src` checked): 10 tried
  (the trailing dot, the extra's plain numbers, Keep for two hosts, Keep's header cap, the fingerprint, the red word
  and its negation, the total wait, the preset in the caps check, the scheme's case), 10 killed.
- Round 2 (fresh, Full), head 9a18fc87: PASS WITH FINDINGS, three Low, no High and no (a)/(b). Tests and a row only; no
  further round. The landing commit's parent is 9a18fc87, the head round 2 verified.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R2-1 | Low | c | No test for the negations "can't"/"don't", "unable", "none"; four answers added to `test_llm.py::test_a_picture_is_read_only_when_the_answer_says_red` (kills the verifier's m1, run against its tree's own `src`). |
| R2-2 | Low | c | No test for `_settled`'s Keep guard under a hand edit between the check and the write; `test_r2_keep_moves_nothing_when_a_hand_edit_adds_a_host_between_the_check_and_the_write` (kills m2, run against its tree). |
| R2-3 | Low | e | The question names the first host while Remove drops every other host's entries: BL-1524 (options for AI0b's brief); BL-1523 also lists `AI_HEADERS_FULL` among `set`'s refusals. |

## Retro
- Build ~4 h, fix ~2 h, 2 verifier rounds and one security red team; findings 2H / 4M / 7L (RT1, F-1 High; RT3, F-2=RT2,
  F-3, F-5 Medium; F-4, F-6, F-7, F-8, R2-1..R2-3 Low). Cheaper gate: the Neighbours list named "a hand edit" but not
  "what the file this build writes reads back as" (F-1) nor "the host as the resolver sees it" (RT1); a round-trip
  property test of the settings codec and a differential test of loopback against the resolver would have caught
  both before review. Process checks: privacy scan 3 catch / 4 false positive (invented keys, the Keep answer read as a secret);
  concept counter 2 false positive (a URL path class, a colon split); money check 1 catch (floats from JSON); async
  edge walk 3 catch; mutants 1 survivor over 3 runs (an equivalent duplicate check, removed).
- Daily batch: the AI provider can now be set up from operations (presets, key and request headers tied to their
  address, the address-change question, Test connection, model list); its Settings screen (AI0b) is next.
