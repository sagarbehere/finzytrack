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

- Round 2, fresh, head `d791c8df`: PASS WITH FINDINGS (0 High, 2 Medium, 3 Low). 5,533 real answers of all 69 operations probed, none blocked, the window's bytes as at `2fbe71ff`; `lane/dashboards` `a6687b4a` and `lane/investments` `21dc2770` build under the rule.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V2-F1 | Medium | a | A union of a marked model and a `JsonValue` or a `dict` let a dictionary through. Refused when the app is built (the shapes "a marked row or JSON" and its neighbours). |
| V2-F2 | Medium | c | Mutants of the walk and the registration survived. Most of those lines are gone; the rest have tests ("Hand-off, fix round 2"). |
| V2-F3 | Low | a | An enum whose value is a model was accepted. An enum has texts or numbers only. |
| V2-F4 | Low | e | A `StrEnum` key ended as `INTERNAL`. It is a text: `test_a_key_may_be_an_enums_text`. |
| V2-F5 | Low | d | The docstring and §2.1 were not exact about `Field(ge=…)` and the model config. Limits are allowed, and both texts say so. |

- Round 3, fresh, head `2f661acc`: PASS WITH FINDINGS (0 High, 2 Medium, 2 Low). The window byte for byte as at `2fbe71ff`; `INTERNAL` after an effect is no false outcome.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V3-F1 | Medium | a | A `Literal` was compared by its type, so any text in it was sent as our own word. Its words, and an enum's members, are compared (`NOT_AS_DECLARED`'s rows). |
| V3-F2 | Medium | c | Near misses had no rows, and nine mutants survived. Rows for each in `test_what_is_not_exactly_as_declared_is_refused_with_its_place`. |
| V3-F3 | Low | d | `op.not_as_declared` had neither `correlation_id` nor `ws` on a direct call. `test_the_log_is_told_where_and_which_types_and_the_ai_only_internal`. |
| V3-F4 | Low | d | L-assistant §B.3 item 2 said the kernel takes nothing out. Corrected. |

- Round 4, fresh, head `8735aaf8`: PASS WITH FINDINGS (0 High, 0 Medium, 4 Low). 5,432 real answers unchanged, the window's path untouched; 330,228 forced moments and 73,814 generated answers, by it and the red team, without a leak.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V4-F1 | Low | c | Four rows were missing (JSON read whole as a list and as a dictionary, a tuple too short, a plain text for a `StrEnum`). Taken in. |
| V4-F2 | Low | e | A `Flag`'s members and a `Literal` of bytes were accepted when the app is built and refused in every answer. Refused when it is built (the shapes). |
| V4-F3 | Low | d | The docstring said a `Field` has no function in it. It says what the allow-list is, and what passes it and cannot be a mark. |
| V4-F4 | Low | d | It said each container is read once; in a union it is read once for each branch tried. Corrected. |

## Security red team
- Run 1, head `cc9cd091`: FAIL (2 High, 1 Medium, 2 Low). About 70 shapes, a signed `/mcp` end to end. RT-1 and RT-2 are above.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT-3 | Medium | a | Dictionaries in a model's place, a subclass that unmarks a field, and values made while encoding passed the walk. Fixed: `test_what_the_walk_does_not_know_is_refused_and_not_quoted`, `test_a_subclass_answered_in_its_parents_place_is_judged_by_every_mark_of_its_line`. |
| RT-4 | Low | d | `Dispatcher.call` said every way out is cleaned; an unexpected exception is not. The docstring says so, and L-assistant's AS1a row must catch it; `repr()` of cleaned details no longer raises. |
| RT-5 | Low | d | The schema's own words are sent. A stated limit (`app.ops.window_only`; shared-layer §2.1). |

- Run 2, fresh, head `d791c8df`: FAIL by the strict bar (1 High, 1 Medium, 2 Low). Nothing leaks in today's product.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT2-1 | High | a | A subclass in its parent's place, whose mark was written in a form nobody had checked, sent its text. An AI gets exactly the declared types or `INTERNAL`: `test_what_is_not_exactly_as_declared_is_refused_with_its_place`. |
| RT2-2 | Medium | a | A mark on a plain mixin that the model declares again was lost. A parent that is no model may declare no field (`MixedIn`, `MixedInAgain`). |
| RT2-3 | Low | d | An input's mark by an alias, a `NewType` or by hand passed. Refused by the input's schema: `test_the_registry_refuses_a_mark_in_an_input`. |
| RT2-4 | Low | a | A model inside a `JsonValue` was walked by its own class. Refused with RT2-1. |

- Run 3, fresh, head `2f661acc`: PASS WITH FINDINGS (0 High, 2 Medium, 2 Low). No leak today.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT3-1 | Medium | c | A mark in a wrong form was accepted and nothing acted on it. An allow-list for `Annotated`, for parents and for a dataclass field's metadata (the shapes; `test_details_have_no_other_way_to_say_the_mark`). |
| RT3-2 | Medium | a | A value with no mark inside came back itself, so a row added before the encoder read it went out whole (7 of 200 calls). The encoder gets the walk's own copy: `test_a_copy_shares_nothing_that_can_change_with_the_value` and the three after it. |
| RT3-3 | Low | c | A member an enum makes at run time passed. Only a declared member does. |
| RT3-4 | Low | d | A detail never set ended as another exception. It is a missing field: `test_a_detail_that_was_never_set_is_told_as_missing`. |

- Run 4, fresh, head `8735aaf8`: PASS WITH FINDINGS (0 High, 1 Medium, 3 Low).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT4-1 | Medium | e | A refusal's `issues` are written as they are, so a marked field on a subclass of `Issue` goes out. Code of S0232, and no class has one: BL-1583, before P8's first line. |
| RT4-2 | Low | e | A mark misspelt inside a `Field` (its description, a key in `json_schema_extra`) is words. A stated limit, with what shows it today. |
| RT4-3 | Low | e | A `Literal`'s enum members were not judged as an enum is. They are (the shapes). |
| RT4-4 | Low | e | In details the mark as a field's default passed. Refused (`ByDefault`, `ByFactory`). |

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

Options note: asked of the owner on 2027-01-01, after round 2 at `d791c8df`, before a second fix round on this mechanism. Option A simplifies it: the code that read marks off a class nobody declared is removed. The question: how to close the remaining gaps in the safeguard for window-only fields? Example: the app plans to return a plain record but returns a special version of it whose hidden field is marked the wrong way; its text would go to an AI app without a warning.
- **A** (recommended, the simplest rule): an AI app gets an answer only if every record in it is exactly the type Finzytrack declared for that answer. Anything else becomes an error, never text. It closes all the serious gaps the reviews found. The cost: one more fix round with fresh reviews, and future code must declare every type it returns. The builder will first confirm that none of today's answers would be blocked.
- **B** (cheapest): land it as it is, the gaps written down as known limits for P8's builder.
- **C:** patch each gap separately.

The owner: "A".

## Decisions, fix round 2
- **Nothing real is blocked** (checked before any product code changed): a probe compared every answer and every error's details that the backend suite makes (17,374 tests, without `tests/mirror`, `tests/domain`, `tests/content` and `tests/importing/email`) with its declaration, for every caller: 6,564 answers of all 69 operations and 8,537 refusals of 73 codes. All are exactly as declared, plain values included. The 14 that differ are this slice's own cleaned details and one test's deliberately malformed refusal. The six subclasses of output models are each the declared output of their own operation, so no declaration changes.
- **The walk follows the declaration,** not the value: a value is only compared with its declared type. The code that read marks off a run-time class is gone (a class's parents, values made on writing, private attributes, unknown containers). The module did not get smaller: 317 lines of code before, 378 now. The walk itself is shorter in rules but is made once per type and call, and it says where a value misfits; the registration gained the union, the mixin and the enum (agent).
- **Plain values are compared too:** a text where a number is declared is refused. The same comparison, and no exception to state (agent).
- **Details are compared with the class the error registry names for the code,** so a refusal with another code's details is refused before it reaches the MCP encoder (agent).
- **The place goes to the log,** in an event of its own, `op.not_as_declared`: the operation, the path of fields, the two type names. In a strict dispatcher (tests) the exception itself is raised, with the same words (agent).
- **An input is refused by its schema's text:** every form that carries the mark writes the key there, so one look replaces a search of types (agent).
- **What limits a value is allowed** (`Field(ge=1)`, `Strict`, a pattern), told by what it lacks: none of pydantic's hooks to read, write or describe a value (agent).
- **The check that a model is complete is gone:** an unresolved name is refused as a type nobody knows (`Unresolved` in the shapes).
- **Cost:** the walk takes 16 ms for 1,000 transactions of 4 postings with a marked field each (23 before), 8 ms unmarked (24), 0.5 ms for 1,000 rows of 29 cells (1.0).
- **Inferences added:** none; one is gone (a class's parents' marks).

## Hand-off, fix round 2
- **Seen failing on `d791c8df`:** 57 of the 257 cases of W and F (its own source by `PYTHONPATH`, with `taken_out`'s second argument and the new event's name added as stubs).
- **Checks and their must-not-pass tests** (W `tests/ops/test_window_only.py`, with `window_only_shapes.py`):

  | Check | Test |
  |---|---|
  | Every record is exactly as declared, in outputs and in a `JsonValue` (RT2-1, RT2-4) | W `test_what_is_not_exactly_as_declared_is_refused_with_its_place`, `test_an_answer_that_is_itself_another_class_is_refused` |
  | The same in details | W `test_details_that_are_not_exactly_as_declared_are_refused`, `test_a_refusal_with_another_codes_details_is_refused_whole` |
  | No dictionary beside a marked model (V2-F1); an enum of texts or numbers (V2-F3); a mixin (RT2-2) | W `test_every_way_to_write_a_mark_in_an_output_is_refused_or_acted_on`, `…in_details…`, `test_a_model_that_writes_or_describes_itself_is_refused`, `test_a_parent_of_details_that_is_no_dataclass_declares_nothing` |
  | An enum's text as a key (V2-F4); a limited field (V2-F5) | W `test_a_key_may_be_an_enums_text`, `test_a_field_may_be_limited_and_a_model_forbid_or_ignore_extra_fields` |
  | A mark in an input in any form (RT2-3) | W `test_the_registry_refuses_a_mark_in_an_input` |
  | The log names the place and the AI gets `INTERNAL` | W `test_the_log_is_told_where_and_which_types_and_the_ai_only_internal` |
- **V2-F2's survivors:** the lines that compared a run-time class, followed an alias or a tuple, looked for a mark in an input, checked that a model is complete, or raised an untouched refusal again are gone. Killed by new tests: a schema changed by a function, an excluded field, an alias that names itself, a detail taken out inside a dictionary, the set of fields a cleaned model says it has. One was equivalent and its code is gone: an alias for reading, which pydantic copies to the one for writing.
- **Mutants:** 50 on the walk, the registration, the input's check and the dispatcher's two calls: 45 killed at first. Two survivors were missing cases (a dictionary among plain cells, a model of marked rows beside JSON), now in W. Three showed code that changed nothing, which is gone. The five places again, with the new cases: 5 killed.
- **Stated limits:** as in round 1, without the `JsonValue` in a union, which is refused now.

Options note: asked of the owner on 2027-01-01, after round 3 at `2f661acc`, before a third fix round on this mechanism. Option A simplifies the walk: it always copies, so the code that told whether a copy was needed is removed. The question: "S1531: three small gaps in the safeguard that only future code could fall into. A mistyped window-only mark is ignored. An answer that code is still filling in while it's sent can let hidden text out. And a field that should only hold one of a few fixed words isn't checked for those words."
- "A (recommended): close all three now."
- "B: land S1531 now and make the three fixes the first step of P8."
- "C: land it and only write the gaps down as limits."

The owner, of this and two other questions: "All as recommended" (here A).

## Decisions, fix round 3
- **The walk always copies,** every record, list and dictionary, whether or not its type leads to a mark (agent). Each is read once, whole, into a container nobody else holds (`list(…)`, `dict(…)`), and only that is judged and written. Copying only where a mark can stand would leave a second rule and the same question for the next reader; no answer rests on timing (the owner's EP-33, on `next`).
- **The walk of `2f661acc` could be made endless,** the same fault as RT3-2: it stepped through the operation's own list, so a list that grows as fast as it is read never ends. The first form of `test_a_change_during_the_walk_is_judged_or_not_there` did that: run on that code it took 50 GB and ended the session (2027-01-01, 17:52); alone under a 2 GB limit it was killed after 11 s. It now adds 50 rows at most, whatever code it runs on. The new walk steps only through copies of a fixed length, so it ends; a value that holds itself ends in Python's recursion limit (`test_a_value_that_holds_itself_ends_in_an_error`).
- **No test here rests on threads:** the one that did passed on the old code too. The moment of the change is set by the test (`test_an_answer_filled_between_the_walk_and_the_encoder_goes_out_as_judged`).
- **Nothing real is blocked** by comparing the words (a probe compares each with its declaration and its words): over the whole backend suite, the tests with a real engine among them, 6,565 answers of all 69 operations and 9,268 refusals of 73 codes. What differs are this slice's own cleaned details and planted values, and one test's deliberately malformed refusal.
- **A copy no mark can stand in equals its original:** 16 tests of the dispatcher compare an AI's answer with the model itself, so only a copy a mark can stand in carries the note that it was cleaned (agent).
- **Limits are not compared** (`Field(ge=1)`, a length, a pattern): pydantic did so when the value was made, and a value out of its limits is still a value of its type (agent; stated in the docstring and in §2.1).
- **What `Annotated` may add is told by where it is defined:** pydantic's `Field` and the limits it and `Strict` make. Everything else is refused, whatever it looks like (agent).
- **The request's id is made in `Dispatcher.call`,** one step earlier, so the log line has it. The workspace is named only when it is open, never as the caller wrote it (agent).
- **Cost,** in ms, before and now (median of 9; the machine was busy):

  | Answer | The walk alone | Longest wait of the event loop, four at once |
  |---|---|---|
  | `query.sql`, 1,000 rows of 29 cells | 0.5, 0.6 | 31, 35 to 40 |
  | `query.sql`, 10,000 rows of 28 cells | 4, 11 to 14 (its encoding: 102 to 115) | not measured |
  | 1,000 transactions of 4 postings, a marked field each | 9, 17 to 26 | 38, 43 to 55 |
  | the same, unmarked | 8, 16 | 53, 43 to 47 |
- **Inferences added:** none.

## Hand-off, fix round 3
- **Seen failing on `2f661acc`:** 38 of the 302 cases of `tests/ops/test_window_only.py` (its own source by `PYTHONPATH`; capped at 4 GB and 300 s). Of the rows for near misses only the `Literal`'s and the enum's fail there: the others were refused already and had no test. One row was added later.
- **Checks and their must-not-pass tests:** the two tables of round 3 above; all in `tests/ops/test_window_only.py`.
- **Mutants:** 37 on the copying, the comparison, the allow-lists, the refusal and the log line: 35 killed, and 3 on the note of a cleaned copy, written after: 3 killed. One survivor was a missing case (an enum's member or null), now a row, and is killed. The other is equivalent: a cleaned model's extra fields as an empty dictionary or as null, where no model has any. Of V3-F2's list, two more change nothing a caller sees: the cache of an alias's cleaning (slower without it), and a limit inside a `Field`'s own list, whose code is gone.
- **Stated limits:** as in round 2, and a field's limits, which are not compared.

## Hand-off, landing
- **Round 4's Lows** are fixed on must-not-pass tests, with no confirming round (IMP-0157): 14 cases fail on `8735aaf8`; the four rows of V4-F1 pass there, and hold what was right. Mutants on the changed lines: 6, all killed.
- **Merged:** `lane/import` at `b0936352` (S1532, and `next` at `19d9b43a`). Two conflicts: the import block of `app/ops/dispatcher.py`, and two rows filed at one place of the backlog, both kept. S1532's strict inputs and the registry's rule on inputs hold together: the rule reads an input's schema only for the mark.

## Retro
- Build 120 min, fix 570 min, 4 verifier rounds, findings 3H/10M/21L. Cheaper gate: the whole `tests/architecture` folder and the meta-tests before the first commit. Process checks: event-loop scan 1 catch / 0 false positive; module-state scan 0 catch / 1 false positive; pyright 1 catch / 0 false positive; check_invariants 1 catch / 0 false positive; check_money_dates 0 catch / 1 false positive.
