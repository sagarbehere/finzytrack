# S1531: window-only fields (A-import I6, part P7; BL-0498 part 3)

## Brief
Part P7 of `S1515-import-draft-edits.md`: that brief binds here, and this one adds only what is P7's own.

- **Policy question** (PROCESS.md §3.1):
  1. **The setup:** a statement file no rule reads, or a rule not yet confirmed. The user needs to see the file's own text to go on; an AI app has no need of it (A-import T15, accepted). P8's raw rows are the next. Policy already forbids the rest: an operation no AI may call is `agents=False`; this is for a field of one it may call.
  2. **The family's history:** none. The two fields were blanked by hand since S1509; S1513 fixed who counts as an AI there.
  3. **What a rule could infer that nobody stated:**

     | # | The guess | The stated fact acted on instead |
     |---|---|---|
     | W1 | Who calls, from a header, a claimed client name or the shape of the call | `Caller.kind`, which the edge sets after the caller is authenticated: the window on the operations' routes (the shell token, held by the caller gate), an AI app on `POST /mcp` (the signed exchange and its key), the assistant by its own code |
     | W2 | A kind of caller that did not exist when this was written may have the field | `is_ai_caller`: every kind but the window's is an AI. It is taken out |
     | W3 | Which fields are private, from their name or text | The mark its slice wrote on the field. Nothing else is looked at |
     | W4 | What a value is, from the type its place declares | The value's own class says its marks, so a union's branch or a subclass needs no guess |
     | W5 | A kept answer fits whoever asks for it again | The caller who gets it is judged, each time, after it was looked up |
     | W6 | A null or an empty list says "left out" | Nothing is said: the field is not there (below) |

     None is kept.
- **Goal:** one mark for a field that is for the window alone, acted on in one place for every AI caller; `RULE_NONE_FITS.first_line` and `COLUMNS_NOT_CONFIRMED.titles` moved onto it.
- **What an AI gets for a removed field: no key.** An output's field is missing from the tool's `outputSchema` too, so nothing the AI was promised is missing. Null or `[]` would be a false statement about the file: until now `COLUMNS_NOT_CONFIRMED` told an AI `title_row: 2` and `titles: []`. Not "said to be left out" either: an AI can do nothing with it, and the refusal's message and next step are whole without it.
- **Vertical design:** A-import B.2 (T15, B-J14); shared-layer §2.1.
- **Implements:** BL-0498 part 3; ADR-0033, ADR-0073, ADR-0076.
- **Capabilities:** none of its own (kernel).
- **Invariants touched:** INV-11, INV-22, INV-23, INV-28.
- **Kind and weight:** product code (shipped); Full: what file text leaves for an AI app. Verifier, security red team, mutants.
- **Write path:** none.
- **A mechanism that exists already:** `agents=False` hides a whole operation; `not_for` is tool guidance; an operation may ask `is_ai_caller` itself (what the two sites did, one slip from a leak each). The MCP encoder follows `x-ft-type` marks by schema, but only for MCP, and refuses unions. None does this for every AI caller, errors included.
- **Dependencies added:** none. **Boards:** none.
- **Not here:** `raw_line` and the row file (P8); what Finzytrack itself sends to the user's AI provider (its own rules: A-email-import, L-assistant); text an operation copies out of a marked field.
- **Acceptance tests:** `backend/tests/architecture/test_window_only_fields.py` (every registered operation), `backend/tests/ops/test_window_only.py`, `backend/tests/importing/test_parse_tabular.py`. *Must not pass:* a marked field in an AI caller's answer, in its error details, in a stored or shared answer given to it, in the envelope beside the bytes, or in the MCP `outputSchema`; a caller of an unknown kind given it; the window losing one; a mark that nothing acts on.
- **Neighbours:** the answer book, the joined run, a session's queue, the session store's own answers; an assistant reading the error object; the contract and its generated client.
- **Expected doc impact:** shared-layer §2.1, §2.8; A-import B.2; contracts and the generated types; the backlog; the roadmap.
- **Open questions:** none.

## Decisions
All by the agent.

- **The dispatcher acts, not the encoders:** `Dispatcher.call` is the one path of every AI caller. `_answer` takes the fields out just before the caller's encoder, `_refusal` as a refusal leaves `call`, both on a worker thread. The MCP encoder only leaves them out of the schema.
- **Taken out means gone from the object,** not only from the JSON: the assistant will read the error and the envelope in process. Reading the field raises, so a later mistake ends as `INTERNAL`.
- **The walk follows values, not the schema:** P8's rows may be a union of kinds, which a walk of the schema cannot follow without guessing. Cost: 20 to 50 ms for 10,000 rows of 28 cells, on the worker thread, for AI callers only.
- **The registry refuses a mark the walk would miss** (on a list's item, a union's branch, a computed field, in a set, a `TypedDict`, an input), when the app is built.
- **The mark is a class in `app.platform`,** below `ops`, because the error registry carries it; it imports nothing, so pure cores stay pure.
- **When a detail was taken out, the message and next step are the registry's own,** as when one was wrapped: words composed from the details could quote it.
- **The operation's serializer no longer warns:** pydantic warns of a union member with a field missing, and quotes its values into the log. The tests compare the bytes instead.
- **`contracts/operations.json` keeps the mark:** it is the operation's own form; only the tools' schemas are an AI's.
- **Inferences added:** none.

## Hand-off
Built: `app.platform.window_only` (the mark), `app.ops.window_only` (`taken_out`, `offered`, `problems`), its two calls in `app.ops.dispatcher`, the registry's rule, the MCP schema; the two details moved onto it. Tests: `tests/architecture/test_window_only_fields.py` (F), `tests/ops/test_window_only.py` (W), `tests/importing/test_parse_tabular.py` (P).

- **Seen failing on `2fbe71ff`** (its source by `PYTHONPATH`, `app.__file__` checked there): P's three changed cases (`first_line: null`, `titles: []` where no key is expected). F and W name modules the base does not have; with those two modules added and nothing calling them, 26 of their 44 cases fail: the text reaches every kind of AI caller, a kept answer, a refusal and the schema, and the registry refuses nothing. The other 18 state what must stay as it was.
- **Ways out, each with its must-not-pass test:**

  | Way out | Held by |
  |---|---|
  | An answer over MCP, by any operation, and the envelope an assistant reads | F `test_no_ai_caller_gets_a_marked_field_of_any_operation` (an AI app, the assistant, a kind added later); W `test_over_http_the_window_gets_the_line_and_over_mcp_an_ai_app_does_not` |
  | HTTP with an AI app's key | The caller gate: the agent token opens `POST /mcp` only (`tests/api/test_callers.py`); the operations' routes are the window's |
  | A nested model, a list (also one written in slices), a union, a dictionary, a tuple, a field of any type, a subclass, extra fields | F, the same test; W `test_a_subclass_answered_in_its_parents_place_is_judged_by_every_mark_of_its_line` |
  | A kept answer, and a run that several callers share | F `test_an_answer_made_for_the_window_and_given_to_an_ai_loses_them`, with a book that does not tell callers apart |
  | An error's details, by every code an operation may answer | F `test_no_refusal_an_ai_gets_holds_a_marked_detail`; W `test_an_errors_details_lose_theirs_at_every_depth`; P `test_no_rule_fits_and_the_window_alone_gets_the_first_line`, `test_s1513_the_assistant_gets_no_text_of_a_refused_file`, `test_a_rule_without_a_column_count_answers_its_proposal` |
  | An error's message and next step | W `test_a_refusal_that_lost_a_detail_gives_the_registrys_words_not_composed_ones`. No composed message quotes a marked detail today |
  | The MCP `outputSchema`, and a definition only a removed field used | F `test_no_output_schema_an_ai_is_offered_names_a_marked_field`, `test_the_products_tools_name_no_marked_field`; W `test_the_offered_schema_drops_the_field_and_what_only_it_used` |
  | A mark nothing acts on | W `test_every_way_to_write_a_mark_in_an_output_is_refused_or_acted_on`, `test_the_registry_refuses_a_mark_in_an_input`; F `test_the_schema_key_is_written_by_the_mark_alone` |
  | A computed field that reads a marked one | Refused when the app is built (fix round 1); W `test_a_model_that_writes_or_describes_itself_is_refused` |
  | The log | No operation gives an AI the log. No serializer warning quotes a value (both files run with warnings as errors) |
  | A validation error | Names the rule, never the value (`app.ops.dispatcher._validated`, unchanged) |
  | The activity trail | Keeps no field of a refusal or of a staged answer; what it answers leaves through the dispatcher |
  | The window losing a field | F `test_the_window_gets_every_field`; W `test_the_value_given_is_never_changed` |
- **Stated limits** (`app.ops.window_only`): the mark holds the field, not its text. An operation that copies the text into another field, a message, a log line or a page's cursor (which carries the sort keys), filters by it, or answers a plain dictionary made from a marked model, has let it out itself. For P8: no sort and no search by `raw_line` for an AI, and a reason that quotes no cell.
- **Mutants:** 43 on the two calls, the walk, the schema, the registry's rule, the marks and the encoder: 43 killed. Then `_refusal` was moved to a worker thread, and 4 on the changed lines: 4 killed
- **Population:** every operation of the registry (69, 48 offered to AI apps), each with marked fields added to its output, since no product output has one yet; every code with details that each may answer. Marked today: the two details, pinned by F `test_the_marked_details_are_these` and `test_the_marked_outputs_are_these`.
- **Tests changed because the behaviour did:** the three in P: the keys are gone where they were null and empty. `tests/architecture/test_async_edge.py` names `Dispatcher._call`, where `call`'s reviewed calls moved.
- **Contracts:** `x-ft-window-only` on the two details; no shape changed for the window.
- **New regexes:** none. **Dependencies:** none.

## Verifier
- Round 1, head `cc9cd091`: PASS WITH FINDINGS (0 High as V ranked them, 3 Medium, 3 Low), beside the red team's run 1. Nothing leaks in today's product; the faults are in what the kernel accepted. V-F1 is RT-2 and V-F2 is RT-1.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V-F1, RT-2 | High | a | An output with no model inside kept the marked field in the schema offered. Fixed: `test_a_schema_with_no_definitions_loses_the_field_too`, and for every operation `test_what_an_ai_is_sent_conforms_to_the_schema_it_was_offered`. |
| V-F2, RT-1 | High | a | Marks through generic aliases, `NewType`, `Any`, sets and others were accepted and not acted on. Fixed by default-deny: `test_every_way_to_write_a_mark_in_an_output_is_refused_or_acted_on`, `…in_details…`, `test_a_model_that_writes_or_describes_itself_is_refused`. |
| V-F3 | Medium | a | A malformed answer lost its error and its warning for the window too. Fixed: `test_a_missing_field_is_an_error_for_the_window_marked_or_not`, `test_the_window_keeps_pydantics_warning_of_a_malformed_value`. |
| V-F4 | Low | e | The walk ran outside the encoding lock. Fixed: `Dispatcher.encoding` holds the walk and the encoding (`test_one_answer_is_cleaned_and_encoded_at_a_time`). |
| V-F5 | Low | c | No test held a cleaned refusal's issues: `test_a_refusal_that_lost_a_detail_keeps_its_issues_its_code_and_its_class`. |
| V-F6 | Low | d | The message about `Sequence` and `Mapping` was not true. One message for every refused form, and the docstring lists what is allowed. |

## Security red team
- Run 1, head `cc9cd091`: FAIL (2 High, 1 Medium, 2 Low). About 70 shapes, a signed `/mcp` end to end. RT-1 and RT-2 are above.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT-3 | Medium | a | Dictionaries in a model's place, a subclass that unmarks a field, and values made while encoding passed the walk. Fixed: `test_what_the_walk_does_not_know_is_refused_and_not_quoted`, `test_a_subclass_answered_in_its_parents_place_is_judged_by_every_mark_of_its_line`. |
| RT-4 | Low | d | `Dispatcher.call` said every way out is cleaned; an unexpected exception is not. The docstring says so, and L-assistant's AS1a row must catch it; `repr()` of cleaned details no longer raises. |
| RT-5 | Low | d | The schema's own words are sent. A stated limit (`app.ops.window_only`; shared-layer §2.1). |

## Decisions, fix round 1
All by the agent, in the direction the orchestrator gave ("default-deny").

- **The rule holds every output and every detail, marked or not:** a form is known or refused. All 69 operations and all 62 details pass as they are, here and on `next`, `lane/dashboards` and `lane/investments` (read there, not merged), so nothing was excepted.
- **`Any`, generic aliases, `NewType`, `Sequence` and the like are refused, not resolved:** no operation uses one. A slice that needs one teaches it to `_Look`, `_leads` and `_fits` with a test.
- **A model's own writing is refused too** (computed fields, serializers, schemas by hand, aliases, defaults, extra fields), since a value or a schema made there is made after the walk. ADR-0038 already forbids defaults in answers.
- **The walk refuses what it does not know** and raises `CannotClean`, which the AI gets as `INTERNAL`. A model that lacks a field ends the same way: before, an AI got it with the field silently missing.
- **A mark of a parent counts for its child,** in the value and at registration.
- **A detail taken out holds the mark,** where it was an unset attribute: a dataclass's `repr`, `==` and `asdict` then work. A model's field stays absent, which pydantic handles.
- **A cleaned model says so** (`is_cleaned`, in pydantic's private attributes, which also drops its own ones): only it may skip a field or be written without warnings.
- **V-F4, the lock rather than the skip:** a subclass with a mark in an unmarked parent's place is only found by the walk, so no operation's declaration makes skipping safe. Measured with four AI answers at once, the longest wait of the event loop, median of 9, in ms:

  | Answer | No walk | Walk outside the lock (before) | Walk inside (now) | The walk alone |
  |---|---|---|---|---|
  | `query.sql`, 1,000 rows of 29 cells | 24 | 39 | 45 | 1.0 |
  | 1,000 transactions of 4 postings, a marked field each | 32 | 84 | 44 | 23 |
  | the same, unmarked | 30 | 74 | 42 | 24 |

  A row of plain cells is now told at once, so the first line's walk costs 1 ms. The machine was busy: read the columns against each other.
- **Inferences added:** none.

## Hand-off, fix round 1
- **Seen failing on `cc9cd091`:** 126 of the 197 cases of W and F (its own source by `PYTHONPATH`; the two names it lacks added as stubs). The other 71 are forms that were right already.
- **Checks and their must-not-pass tests:** the tables above; F is `tests/architecture/test_window_only_fields.py`, W `tests/ops/test_window_only.py`, with the shapes in `tests/ops/window_only_shapes.py`.
- **Mutants:** 43 on the changed checks, the walk, the schema, the lock and the encoder. First run: 39 killed. Three survivors showed missing cases (a marked row beside plain cells, a dictionary by key, a dictionary where a model or a text is declared), now in W, and are killed. The fourth, the check that a model is complete, is equivalent today: an unresolved name is refused as a form nobody knows; the check stays, so that this does not rest on how pydantic stores such a name.
- **Population:** 58 ways to write a field, each in a model and in a dataclass, and 21 whole models: the red team's and the verifier's shapes. Every one is refused, or its text is absent from the answer, its `repr` and the schema. The allowed ones are listed by name in `window_only_shapes.py`.
- **Stated limits,** exactly: text an operation copies out of a marked field (a message, another field, a cursor, a log line, a `JsonValue` or a dictionary of texts); the schema's own words; the words of an exception that is no `DomainError`, which the MCP server answers `INTERNAL`.
- **Not covered:** a marked model and a `JsonValue` in one union: a dictionary there fits the second. No operation has one.

## Retro
- Build 120 min, fix 150 min, 1 verifier round, findings 2H/2M/5L. Cheaper gate: the whole `tests/architecture` folder and the meta-tests before the first commit. Process checks: event-loop scan 1 catch / 0 false positive; module-state scan 0 catch / 1 false positive; pyright 1 catch / 0 false positive; check_invariants 1 catch / 0 false positive; check_money_dates 0 catch / 1 false positive.
