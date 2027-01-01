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
Steps for one unit more of the input, and the share of them in percent: calls and loops in Python; regular expressions; other work inside C (finds, slices, joins, the tree), measured with the guard's own meter. Each row is held by the real reader's count and by a look back planted in the reader in Python and inside C, both failed at the shape's own size.

| Shape | Steps a unit | Python | Regex | Other C |
|---|---|---|---|---|
| cdata-closed | 3,563 | 24 | 27 | 49 |
| cdata-openers | 110 | 0 | 0 | 100 |
| deep-nesting | 139 | 26 | 32 | 41 |
| leading-tabs | 13 | 38 | 0 | 62 |
| lt-spaces | 2 | 0 | 0 | 100 |
| many-statements | 10,184 | 21 | 24 | 56 |
| ofx-declaration-spaces | 7 | 0 | 43 | 57 |
| plain-statement-v1 | 3,511 | 24 | 26 | 50 |
| plain-statement-v2 | 3,915 | 21 | 24 | 54 |
| rejected-rows | 1,806 | 16 | 13 | 71 |
| unclosed-aggregates | 61 | 30 | 33 | 38 |
| v1-header-spaces | 4 | 0 | 50 | 50 |
| xml-attribute-spaces | 6 | 0 | 67 | 33 |
| xml-declaration-spaces | 6 | 0 | 67 | 33 |
| boundary-parameters | 693 | 14 | 2 | 84 |
| direction-controls | 135 | 0 | 22 | 78 |
| encoded-words | 372 | 9 | 16 | 76 |
| flowed-lines | 104 | 17 | 7 | 76 |
| folded-subject | 138 | 9 | 30 | 61 |
| from-comments | 92 | 16 | 7 | 77 |
| from-list | 1,344 | 29 | 2 | 68 |
| header-bomb | 280 | 31 | 5 | 64 |
| html-attributes | 102 | 0 | 45 | 55 |
| html-cells | 256 | 30 | 20 | 49 |
| html-comment-open | 17 | 0 | 12 | 88 |
| html-deep-then-ignored | 165 | 32 | 18 | 51 |
| html-entities | 121 | 5 | 17 | 78 |
| html-foreign | 660 | 24 | 21 | 55 |
| html-foreign-nested | 326 | 22 | 18 | 60 |
| html-ignored-end-tags | 179 | 18 | 18 | 64 |
| html-inline-styles | 833 | 16 | 23 | 60 |
| html-lingering | 727 | 27 | 21 | 52 |
| html-lt | 107 | 18 | 24 | 58 |
| html-nested-divs | 206 | 34 | 18 | 47 |
| html-nested-hidden | 356 | 20 | 22 | 58 |
| html-nested-templates | 461 | 22 | 15 | 63 |
| html-one-line | 37 | 0 | 19 | 81 |
| html-open-then-close | 134 | 37 | 19 | 44 |
| html-script-double-escapes | 273 | 5 | 9 | 86 |
| html-script-escapes | 372 | 8 | 13 | 79 |
| html-script-unended | 269 | 9 | 13 | 79 |
| html-self-closed-raw-text | 538 | 21 | 16 | 63 |
| html-style-display-colons | 265 | 0 | 34 | 66 |
| html-style-display-spaces | 226 | 0 | 22 | 78 |
| html-style-escapes | 109 | 7 | 23 | 70 |
| html-style-many-declarations | 420 | 1 | 26 | 73 |
| html-style-sheet | 345 | 0 | 7 | 93 |
| html-styles | 698 | 13 | 22 | 65 |
| html-table-rows | 765 | 29 | 20 | 50 |
| html-template-outer-ends | 160 | 21 | 19 | 61 |
| html-unknown-element-late | 411 | 30 | 23 | 46 |
| html-unopened-end-tags | 179 | 18 | 18 | 64 |
| mixed-parts | 35 | 0 | 36 | 64 |
| part-bomb | 46 | 0 | 0 | 100 |
| split-words | 459 | 9 | 15 | 76 |
| type-parameters | 885 | 17 | 2 | 81 |

Changes planted where a shape's steps lie, each failed: for every OFX shape but `lt-spaces` (refused at its second character; its steps are the read's) `test_ofx_hostile.py`'s `PLANTED`; for the email reader eight, by kind (`test_email_hostile.py`'s `PLANTED`): in Python a search of the open elements and a walk of the headers, inside C a backtracking pattern, a slice in the reader and in `html.parser`, a joined text, a list filled from its front, a paragraph joined at each line.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks and their must-not-pass tests: both guards → `test_the_linear_time_guard_fails_a_quadratic_pass` (28 cases), `..._a_quadratic_reader` (84), the planted changes (13 and 8), ofxtools' own XML pattern (2); each kind of work counted → `test_counted_steps.py::test_each_kind_of_work_is_counted` (20 kinds, each quadratic form beside its linear twin); the bounds → `test_the_rules_bounds_are_the_specified_ones`; code no rule counts → `test_python_that_is_not_counted_is_refused`; the pattern matcher → every answer compared with `re`'s, `test_the_counted_match_answers_as_re_does`, `test_a_match_that_is_not_res_is_refused`; the copy reads as the product does → `test_the_counted_copy_reads_as_the_reader_does` (both).
- Population: every shape of both tables (14 OFX, 42 email; the same as at 19d9b43a), none dropped. The clock tests of the three folders: BL-1577.
- New regexes: none in the product. Mutants: optional on tooling; the planted changes are the guards'.
