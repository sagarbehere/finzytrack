# S1533: the email and OFX readers' cost is held by counted steps, not by the clock

## Brief
- Policy question (PROCESS.md §3.1): none; tests change, no product code. Its family has a long history (BL-0521, S0304, S0307, S1031, S1043, S1513), each round a better clock; the policy now is the owner's EP-33: no clock. No inference: a step is counted or the guard fails.
- Goal: both linear-time guards (`tests/importing/linear_time.py`, `tests/importing/email/linear_time.py`) give the same answer on every machine and under any load. Seen: `test_email_hostile.py::test_the_linear_time_guard_fails_a_quadratic_reader` failed on CI (`gh run view 53128709011`), its OFX twin on this machine on 2027-01-01 and on CI at `next` 19d9b43a (`gh run view 53142825908`: the planted quadratic reader measured 12.06 to 19.44, and one try of a run under the bound took the run for linear).
- **What is counted.** The reader runs from a copy of its own source, compiled with its calls, loops, slices, joins of text and comparisons charged (`tests/counted_steps.py`), and so do the library modules in Python it uses (`email`, `html.parser`, `_markupbase`, `html`, `ofxtools.header`, ...). The product's files are not touched. Python costs one step a call and a turn of a loop. A call into C costs the characters or items it may look at: all it is given and makes, unless a short list says less (`find` from a place costs what it passed). A regular expression costs the steps of a backtracking match of the same pattern (`tests/regex_steps.py`), whose every answer is compared with `re`'s.
- **What it cannot see**, stated: what the machine does under the code (the allocator, caches, freeing memory: what S1513's V-1 measured), a hash table's collisions, and a wrong entry in the short list. A call it has no rule for costs all its text, and a Python function outside the counted modules fails the guard, so what is not known is loud.
- Considered: lines or calls under `sys.monitoring` (S1527's way): it shows no work inside C, and its call event gives only the first argument, so neither a backtracking pattern nor `message[pos:]` a tag is seen, and those are what these readers have failed on. Hardware instruction counts: not on the CI runners nor on macOS.
- Implements: EP-33, EP-28, EP-29; PROCESS.md §9.5; IMP-0146 (the caps' ratio). Capabilities: CAP-IMP-OFX, CAP-IMP-EMAIL, unchanged. Invariants touched: none.
- Kind and weight: test-only, Light. Write path: none. Dependencies added: none. Boards: none.
- Acceptance tests: the two guards over every shape; each shape with a quadratic look back planted in the real reader, in Python and inside C; ofxtools' own header patterns (S0304's finding) failed by the OFX guard.
- Expected doc impact: `backend/CLAUDE.md`'s rule on linear-time tests; a backlog row for the other clock tests.
- Open questions: none.

## Decisions
- The rule compares increments: what 4n adds over 2n against what 2n adds over n (2 when linear, 4 when quadratic; the bounds 2.1 and 1.9), in place of 4n against n under 5 times. The first form let three planted quadratic changes of the walk pass (one step for each pair of lines, under 3,500 linear steps a line); an exact count needs no room for noise, and a fixed part cancels out. The reader gives 2.000 on every email shape and on eight of the OFX ones, 1.92 to 1.98 on the other six (the first 64 KiB it slices for the header stop growing). (agent)
- A count stops at its bound, the smallest input's at 6 million steps, so a quadratic or cubic reader ends in seconds: no process of its own, no time limit. (agent)
- The sizes are smaller than the clock's (OFX 100 to 10,000, was 100 to 1,000,000; email 2,000, was 20,000): a count needs none of the size a clock did. Not seen therefore: a cost that starts only past them. The email shapes are still answered at 50,000 by `test_each_hostile_shape_is_answered`. (agent)
- Removed: both harnesses' processes of their own, `compare`, the references, tries, windows, `mallopt` on glibc, the odds ("Test states odds", 2026-12-26: there are none now). `tests/cpu_time.py` stays for its other users. (agent)
- No shape's cost needs a clock to be seen. What a clock saw and a count does not is the machine's own part (V-1 of S1513: page faults of freed memory), which was a false alarm here. (agent)

## Where each shape's steps lie
Steps for one unit more of the input, and the share of them in percent: calls and loops in Python; regular expressions; other work inside C (finds, slices, joins, the tree), measured with the guard's own meter at 34bc6c46 (fix round 1). Each row is held by the real reader's count.

| Shape | Steps a unit | Python | Regex | Other C |
|---|---|---|---|---|
| cdata-closed | 3,895 | 24 | 26 | 50 |
| cdata-openers | 110 | 0 | 0 | 100 |
| deep-nesting | 147 | 29 | 32 | 39 |
| leading-tabs | 9 | 78 | 0 | 22 |
| lt-spaces | 2 | 0 | 0 | 100 |
| many-statements | 11,084 | 20 | 23 | 58 |
| ofx-declaration-spaces | 7 | 0 | 43 | 57 |
| plain-statement-v1 | 3,856 | 23 | 25 | 52 |
| plain-statement-v2 | 4,260 | 21 | 23 | 56 |
| rejected-rows | 1,979 | 14 | 12 | 74 |
| unclosed-aggregates | 65 | 31 | 32 | 37 |
| v1-header-spaces | 4 | 0 | 50 | 50 |
| xml-attribute-spaces | 6 | 0 | 67 | 33 |
| xml-declaration-spaces | 6 | 0 | 67 | 33 |
| boundary-parameters | 823 | 15 | 2 | 83 |
| direction-controls | 136 | 0 | 22 | 78 |
| encoded-words | 430 | 8 | 14 | 78 |
| flowed-lines | 123 | 19 | 6 | 76 |
| folded-subject | 148 | 9 | 28 | 63 |
| from-comments | 101 | 23 | 6 | 71 |
| from-list | 1,500 | 32 | 2 | 66 |
| header-bomb | 394 | 23 | 4 | 74 |
| html-attributes | 118 | 0 | 39 | 61 |
| html-attributes-closed | 297 | 9 | 25 | 66 |
| html-cells | 358 | 28 | 16 | 56 |
| html-comment-open | 21 | 0 | 10 | 90 |
| html-deep-then-ignored | 234 | 29 | 14 | 57 |
| html-entities | 136 | 4 | 15 | 80 |
| html-foreign | 929 | 23 | 16 | 60 |
| html-foreign-nested | 467 | 19 | 15 | 66 |
| html-ignored-end-tags | 226 | 19 | 16 | 65 |
| html-inline-styles | 1,021 | 18 | 20 | 62 |
| html-lingering | 997 | 24 | 17 | 59 |
| html-lt | 115 | 27 | 23 | 50 |
| html-nested-divs | 312 | 27 | 14 | 59 |
| html-nested-hidden | 494 | 17 | 17 | 66 |
| html-nested-templates | 632 | 20 | 12 | 68 |
| html-one-line | 37 | 0 | 19 | 81 |
| html-open-then-close | 194 | 34 | 15 | 51 |
| html-script-double-escapes | 365 | 5 | 7 | 88 |
| html-script-escapes | 472 | 6 | 11 | 83 |
| html-script-unended | 349 | 7 | 11 | 82 |
| html-self-closed-raw-text | 711 | 19 | 13 | 67 |
| html-style-display-colons | 281 | 0 | 32 | 68 |
| html-style-display-spaces | 242 | 0 | 21 | 79 |
| html-style-escapes | 131 | 10 | 19 | 71 |
| html-style-many-declarations | 450 | 1 | 24 | 75 |
| html-style-sheet | 437 | 0 | 5 | 95 |
| html-styles | 872 | 15 | 19 | 67 |
| html-table-rows | 1,025 | 27 | 17 | 56 |
| html-template-outer-ends | 202 | 21 | 17 | 62 |
| html-unknown-element-late | 526 | 32 | 20 | 48 |
| html-unopened-end-tags | 226 | 19 | 16 | 65 |
| mixed-parts | 34 | 0 | 38 | 62 |
| part-bomb | 56 | 0 | 0 | 100 |
| split-words | 539 | 8 | 13 | 79 |
| type-parameters | 1,055 | 18 | 2 | 80 |

Changes planted where a shape's steps lie, each failed: for every OFX shape but `lt-spaces` (refused at its second character; its steps are the read's) `test_ofx_hostile.py`'s `PLANTED`; for the email reader eight, by kind (`test_email_hostile.py`'s `PLANTED`): in Python a search of the open elements and a walk of the headers, inside C a backtracking pattern, a slice in the reader and in `html.parser`, a joined text, a list filled from its front, a paragraph joined at each line.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks and their must-not-pass tests: both guards → `test_the_linear_time_guard_fails_a_quadratic_pass` (28 cases), `..._a_quadratic_reader` (84), the planted changes (13 and 8), ofxtools' own XML pattern (2); each kind of work counted → `test_counted_steps.py::test_each_kind_of_work_is_counted` (20 kinds, each quadratic form beside its linear twin); the bounds → `test_the_rules_bounds_are_the_specified_ones`; code no rule counts → `test_python_that_is_not_counted_is_refused`; the pattern matcher → every answer compared with `re`'s, `test_the_counted_match_answers_as_re_does`, `test_a_match_that_is_not_res_is_refused`; the copy reads as the product does → `test_the_counted_copy_reads_as_the_reader_does` (both).
- Population: every shape of both tables (14 OFX, 42 email; the same as at 19d9b43a), none dropped. The clock tests of the three folders: BL-1577.
- New regexes: none in the product. Mutants: optional on tooling; the planted changes are the guards'.

## Verifier
- Round 1 (Light), head 2a840e27: FAIL on F1 alone. Counting in place of the clock is right, exact and repeatable, and the historic defects are caught. 2 Medium, 5 more findings (told to the implementer without their severity; counted Low below).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | c | Work with no rule passed in silence (operators on sets and dicts, chains, `<`, unpacking, patterns, a dict's views, an iterator or a C method given to C). Fixed: one charged path, and what has no case is refused; each shape is a row of `KINDS`. |
| F2 | Medium | c | Sound `extend`, `update` and `heappush` failed, and a failure named no place. Fixed: what is added is charged (`test_sound_code_that_grows_a_container_is_linear`); a failure names its places (`test_a_failure_names_the_places_that_grew`). |
| F3 | Low | c | Possessive repeats and atomic groups, the usual repair of a slow pattern, were refused. Built; what the matcher lacks says where to add it. The case-folding pairs stay a limit: `re` and the matcher then disagree, which fails. |
| F4 | Low | c | Work not charged could run without a bound. What is left is in the docstring; each reading has a stop that detects a hang alone. |
| F5 | Low | c | No shape had many attributes in one closed tag: `html-attributes-closed`, with its planted change. |
| F6 | Low | c | `OFXHeaderV1.regex.search` was no planted case: three shapes (`test_ofxtools_own_header_patterns_in_the_reader_fail_the_guard`). |
| F7 | Low | d | The reader's docstring told of timed passes: it tells of counted ones. |

No second round follows: the slice is Light and the fix is in tests and one comment (PROCESS.md §3.5). The verifier's own scripts were run again instead, below.

## Decisions, fix round 1
- **The generic path, longer than what it replaces** (the orchestrator, 2027-01-01, "option 1, the generic path. It closes F1 by construction, and a longer file that refuses what it does not know is better than a shorter one that lets it pass"). Every call, operator, comparison, subscript and deletion is one charged call, with one table of exceptions (`LESS`). Option 2 was a guard that promises less: F2 and the message mended, F1's shapes written down as limits. `counted_steps.py` goes from 540 lines to about 650: the old one was short because it let most kinds of syntax pass.
- `s += t` on a text stays charged as a copy, a stated limit: CPython may copy it. The message says so at its place, with the cure. (orchestrator)
- The 300 s stop detects a hang and decides nothing (EP-33). (orchestrator)
- `look_back` runs on two shapes a reader, in Python and inside C; each other OFX shape but `lt-spaces` has its own planted change. The email sizes are halved, and the two nested OFX shapes'. (orchestrator; the OFX two: agent)

## Hand-off, fix round 1
- Must-not-pass tests: `KINDS` has 35 kinds, each quadratic form beside its linear twin; code not counted, a value of no known size and a file given to C are refused; every node type of this Python's `ast` is counted or refused (`test_every_kind_of_syntax_is_counted_or_refused`).
- The verifier's scripts on the new counter (linear is right where the reason says so):

| Script | Plant | Verdict | Why, when linear or refused |
|---|---|---|---|
| plants.py | `frozenset \| {x}` | fails |  |
| plants.py | `dict display {**d,k:v}` | fails |  |
| plants.py | `dict \| dict` | fails |  |
| plants.py | `set - set` | fails |  |
| plants.py | `list == list` | fails |  |
| plants.py | `first,*rest unpack` | fails |  |
| plants.py | `match [first,*rest]` | fails |  |
| plants.py | `sum(dict.values())` | fails |  |
| plants.py | `x in d.values()` | fails |  |
| plants.py | `islice skip` | fails |  |
| plants.py | `deque(reversed)` | fails |  |
| plants.py | `text < text` | fails |  |
| plants.py | `a==b==c` | fails |  |
| plants.py | `ofx list==list` | linear | the plant's `if False` never runs the comparison |
| plants.py | `ofx text<text` | fails |  |
| b2.py | `map(text.count, words) in C` | fails |  |
| b2.py | `map(PAT.match..) lines` | fails |  |
| b2.py | `n^1.5 python` | fails |  |
| b2.py | `sorted each row` | fails |  |
| b2.py | `deque copy` | fails |  |
| b2.py | `bytes +=` | fails |  |
| b2.py | `list.index` | fails |  |
| b2.py | `ofx V1 unanchored \s*` | linear | the reader skips the spaces before it matches, so the pattern meets none |
| b2.py | `html lib: count before` | linear | the tag is never closed, so no attribute is read: F5's shape is for that |
| b2.py | `out.extend per row` | linear | sound code |
| b2.py | `dict.update per row` | linear | sound code |
| b2.py | `set.remove` | an error | the plant itself raises `KeyError` |
| b2.py | `set.update` | linear | sound code |
| b2.py | `str +=` | fails | the stated limit, with its cure |
| b2.py | `defaultdict.get` | linear | sound code |
| b2.py | `OrderedDict.pop/Counter` | refused | `collections` is no root: the message says where to add it |
| b2.py | `heappush` | linear | sound code |
| b2.py | `deque.extend` | linear | sound code |
| b2.py | `possessive a*+ (a FIX)` | linear | sound code |
| b2.py | `atomic (?>) (a FIX)` | linear | sound code |
| b2.py | `sub count=` | linear | sound code |
| b2.py | `chained ==/in` | linear | sound code |
| b2.py | `dataclass replace` | linear | sound code |
| b2.py | `re.sub by module` | linear | sound code |
| b2.py | `itertools.groupby` | linear | sound code |
| b3.py | `V1.search` on xml-declaration-spaces | fails |  |
| b3.py | `XML.match` on xml-declaration-spaces | fails |  |
| b3.py | `V2.search` on xml-declaration-spaces | linear | the pattern is sought by its first characters, `<?OFX` and a space, which stand once at most |
| b3.py | `V1.search` on xml-attribute-spaces | fails |  |
| b3.py | `XML.match` on xml-attribute-spaces | fails |  |
| b3.py | `V2.search` on xml-attribute-spaces | linear | the pattern is sought by its first characters, `<?OFX` and a space, which stand once at most |
| b3.py | `V1.search` on leading-tabs | fails |  |
| b3.py | `XML.match` on leading-tabs | linear | the pattern stops at the text's first character: it needs `<?xml` |
| b3.py | `V2.search` on leading-tabs | linear | the pattern is sought by its first characters, `<?OFX` and a space, which stand once at most |
| b3.py | `V1.search` on v1-header-spaces | fails |  |
| b3.py | `XML.match` on v1-header-spaces | linear | the pattern stops at the text's first character: it needs `<?xml` |
| b3.py | `V2.search` on v1-header-spaces | linear | the pattern is sought by its first characters, `<?OFX` and a space, which stand once at most |
| b3.py | `V1.search` on lt-spaces | fails |  |
| b3.py | `XML.match` on lt-spaces | linear | the pattern stops at the text's first character: it needs `<?xml` |
| b3.py | `V2.search` on lt-spaces | linear | the pattern is sought by its first characters, `<?OFX` and a space, which stand once at most |
| b3.py | `V1.search` on ofx-declaration-spaces | fails |  |
| b3.py | `XML.match` on ofx-declaration-spaces | linear | the XML declaration there is whole, so the pattern matches at once |
| b3.py | `V2.search` on ofx-declaration-spaces | linear | the pattern is sought by its first characters, `<?OFX` and a space, which stand once at most |
| b3.py | `real reader` on closed-attrs | linear | the reader as it is |
| b3.py | `real reader u` on closed-attrs-uniq | linear | the reader as it is |
| b3.py | `dup attrs check, new shape` on closed-attrs-uniq | fails |  |
| b4.py | `[*d,..] counted twin` | fails |  |
| b4.py | `list+list twin` | fails |  |
| mem.py | `alt star backtrack` | fails | at most 35 MB |
| mem.py | `lazy groups` | fails | at most 34 MB |
| mem.py | `endless append` | fails | at most 35 MB |
| mem.py | `kept dict copies` | fails | at most 437 MB |
| mem.py | `kept rest` | fails | at most 73 MB |
| mem.py | `endless in C` | fails | at most 79 MB |

## The merge of lane/import (d175a60b) at the landing
- It brings S1531 and S1532, with `next` at 19d9b43a. One conflict, the backlog's rows at one place: all kept. Nothing of it touches the readers or the guards.

## Retro
- Build 160 min, fix 240 min, 1 verifier round, findings 0H/2M/5L. Most of both was waiting for a heavy slot. Cheaper gate: the test over `ast`'s node types, had it stood at the first hand-off. Process checks: none fired.
