"""The OFX reader's linear-time guard, measured in a process of its own (S1031, BL-0521).

`python -m tests.importing.linear_time <shape> [--reader read|quadratic]` (cwd `backend/`) times one hostile shape and
prints one JSON line: `{"shape", "size", "tries": [[ratio, bound], ...], "linear": bool, "seen", "tick", "window"}`
(the last size's tries, every try of every size, the CPU clock's step and the window, in seconds). The test
(`test_ofx_hostile.py::test_every_pass_costs_linear_time`) starts one such process per shape.

Why (BL-0521): `[unclosed-aggregates]` and `[deep-nesting]`, the two shapes whose tree is one deep chain, failed in two
settings. (1) Late in long local runs, passing run alone (ratio 10-11 against a bound of about 8; S0307, S0320,
S0321): so the timing runs in a fresh process, never in a test process that a long suite has grown. (2) On the Windows
runner early in its shard (CI at f490000e: ratios 8.4-12.8 against bounds of 8.0-8.1, so the old reference grew at
most 4.06 times): the reader paid more per element for the large deep tree than for the small one, and the old
reference (a flat list of tuples) did not, so the bound stayed at 8. The reference now builds a tree nested as the
file nests it, so whatever a deep tree of that size costs on the machine raises its ratio too. Neither setting
reproduced here (Apple silicon: the reader's ratio stays 4.0-4.2 from 2,000 to 200,000 nested tags, in a fresh process
and at the same place in a full sequential run), so the mechanism on those machines is inferred, not shown (the
journal, S1031).

The rule (S0304, its fix rounds 2-3 and verifier round 4): for each size n, four times the input costs under eight
times the time (linear gives about 4, quadratic 16), a ratio, never a fixed budget (owner, "no fixed time budgets").
The bound is widened by as much as a reference grew past four: a linear pass over the same bytes that shares no code
with the reader (`_reference`), timed in the same moments, so what the machine does to a deep tree's cost falls on
both alike, while a super-linear walk in the reader is still caught (relative hang detection). Each cost is CPU time
(`tests.cpu_time`, S1043): the mean per call over calls made until 0.2 s of CPU time, and at least 25 of the clock's
steps, are spent; load delays the process but adds no CPU time to its calls. Small and large, the reader and the
reference, are costed in turn, the best of three, and a failed comparison is measured again, up to six tries, failing
only if every try fails. `GROWTH` and `BOUND` are pinned by `test_ofx_hostile.py`. The first size
is small enough that ofxtools' own super-linear patterns fail it in seconds (base `8250453e`); the last is large
enough that the work, not the call, is what is timed.

`--reader quadratic` is the guard's own must-not-pass: a pass whose cost grows with the square of the tags it meets
(`_quadratic`), which the rule must fail.

**The guard catches a quadratic pass in most runs, not in every run** (owner, 2026-12-26, question dialog: "Test states
odds (Rec.)"). Since one try under the bound is enough to call a shape linear (the rule above, which keeps the linear
shapes from false alarms), a single noisy try lets a quadratic pass through. Seen on CI twice by the wall clock (at
640c5da4: 7.58 against a bound of 10.74 on one try; at bc5a1136, S1043: one run of three called linear), whose
noise on a busy machine also lifted the reference's ratio and the bound with it (to 15.6 here under 42 busy
processes). In CPU time (S1043, 20 runs quiet and under 28 and 42 busy processes on a 14-core machine): the quadratic
measured 13.5-15.7 on every try against bounds of 8.0-9.2, the two deep shapes 3.9-4.4 on the first try. So the
must-not-pass measures the quadratic in up to three fresh processes and requires two of them to fail it; with no
miss in 20 runs it fails rarely (the S1043 journal), and a real quadratic regression in the reader is caught on
nearly every push.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import sys
from collections.abc import Callable
from functools import partial

from app.importing.adapters.ofx import read_ofx
from app.importing.core.buckets import UnreadableFile
from tests import cpu_time
from tests.importing.ofx_files import bank, header_v1, trn, v1, v2


def _read(data: bytes) -> None:
    with contextlib.suppress(UnreadableFile):
        read_ofx(io.BytesIO(data))


_TAGS = re.compile(rb"<([^<>]{0,64})>([^<]*)")


def _reference(data: bytes) -> None:
    """A pass linear by construction and independent of the reader (verifier round 4, F1): every tag of `data` and
    the text after it, nested as the file nests them (a tag with text is a leaf, one without opens an aggregate that
    its closing tag ends), so it holds a tree of the same shape and size as the reader's, deep where the file is deep,
    and pays what such a tree costs on the machine (memory, its caches, freeing it), as the reader does (S1031)."""
    root: list[object] = []
    open_children = [root]
    for match in _TAGS.finditer(data):
        tag, text = match[1], match[2].strip()
        if tag.startswith(b"/"):
            if len(open_children) > 1:
                open_children.pop()
            continue
        children: list[object] = []
        open_children[-1].append((tag, text, children))
        if not text:
            open_children.append(children)


def _quadratic(data: bytes) -> None:
    """The must-not-pass reader: at every 16th tag, a look back over everything before it (quadratic in the tags; the
    step keeps the test's run short)."""
    for i, match in enumerate(_TAGS.finditer(data)):
        if i % 16 == 0:
            data.count(b"<", 0, match.start())


READERS: dict[str, Callable[[bytes], None]] = {"read": _read, "quadratic": _quadratic}

_BIG = 1_000_000
SHAPES: dict[str, tuple[Callable[[int], bytes], tuple[int, ...]]] = {
    # ofxtools' header patterns, which the reader no longer runs (verifier F1, red team F1 and F2): cubic, quadratic.
    "xml-declaration-spaces": (lambda n: b"<?xml" + b" " * n + b"!\n", (100, _BIG)),
    "leading-tabs": (lambda n: b"\t" * n + b"y\n", (20_000, _BIG)),
    "v1-header-spaces": (lambda n: b"OFXHEADER:100" + b" " * n + b"x\n", (10_000, _BIG)),
    "lt-spaces": (lambda n: b"<" + b" " * n + b"x", (20_000, _BIG)),
    "xml-attribute-spaces": (lambda n: b'<?xml version="1.0"' + b" " * n + b"\n", (200, _BIG)),
    "ofx-declaration-spaces": (lambda n: b'<?xml version="1.0"?><?OFX' + b" " * n + b"?>", (200, _BIG)),
    # the tokenizer (ofxtools' own took 7.9 s on 176 KB of unclosed CDATA openers, Characterisation)
    "cdata-openers": (lambda n: header_v1().encode() + b"<OFX>" + b"<A><![CDATA[xxxxxxxxxx" * n + b"</OFX>", (20_000,)),
    "cdata-closed": (
        lambda n: v1(bank("".join(trn(name="<![CDATA[N]]>", memo="<![CDATA[M]]>").rstrip() for _ in range(n)))),
        (2_000,),
    ),
    # the walk (verifier R2-2)
    "plain-statement-v1": (lambda n: v1(bank(*(trn() for _ in range(n)))), (2_000,)),
    "plain-statement-v2": (lambda n: v2(bank(*(trn() for _ in range(n)))), (2_000,)),
    "many-statements": (lambda n: v1(bank(trn()) * n), (500,)),
    "rejected-rows": (lambda n: v1(bank(*(trn("NaN") for _ in range(n)))), (2_000,)),
    "deep-nesting": (lambda n: v1(bank(trn())).replace(b"</SONRS>", b"<X>" * n + b"</X>" * n + b"</SONRS>"), (20_000,)),
    "unclosed-aggregates": (lambda n: v1(bank(trn())).replace(b"</SONRS>", b"<X>" * n + b"</SONRS>"), (20_000,)),
}


GROWTH = 4  # each shape's large input is this many times its small one
BOUND = 8  # and must cost under this many times its time, widened by the reference (module docstring)


def compare(
    read: Callable[[bytes], object], reference: Callable[[bytes], object], small: bytes, large: bytes, span: float
) -> tuple[bool, list[tuple[float, float, float]]]:
    """The rule (module docstring) for one pair of inputs, `large` being `GROWTH` times `small`, each cost taken over
    `span` seconds of CPU time: whether `read` is linear, and every try (ratio, the reference's own ratio, bound). The
    email reader's guard asks it too (`tests.importing.email.linear_time`, S1513)."""
    calls = {
        "small": partial(read, small),
        "ref_small": partial(reference, small),
        "large": partial(read, large),
        "ref_large": partial(reference, large),
    }
    seen: list[tuple[float, float, float]] = []
    for _ in range(6):
        costs = dict.fromkeys(calls, float("inf"))
        for _ in range(3):
            for key, call in calls.items():
                costs[key] = min(costs[key], cpu_time.cost(call, span))
        ratio, grown = costs["large"] / costs["small"], costs["ref_large"] / costs["ref_small"]
        allowed = BOUND * max(1.0, grown / GROWTH)
        seen.append((round(ratio, 2), round(grown, 2), round(allowed, 2)))
        if ratio < allowed:
            return True, seen
    return False, seen


def measure(shape: str, reader: str = "read") -> dict[str, object]:
    """The rule (module docstring) for `shape`'s sizes, judged by `reader`; stops at the first size that fails.
    `tries` holds the tries (ratio, bound) of the last size measured, `seen` every try of every size."""
    make, sizes = SHAPES[shape]
    tick = cpu_time.tick()
    span = cpu_time.window(tick)
    out: dict[str, object] = {}
    seen: list[tuple[int, float, float, float]] = []  # (size, ratio, the reference's own ratio, bound), every try
    for n in sizes:
        linear, tries = compare(READERS[reader], _reference, make(n), make(GROWTH * n), span)
        seen += [(n, *row) for row in tries]
        pairs = [(ratio, bound) for ratio, _, bound in tries]
        out = {"shape": shape, "size": n, "tries": pairs, "linear": linear, "seen": seen, "tick": tick, "window": span}
        if not linear:
            break
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="time one hostile OFX shape in this process (S1031, BL-0521)")
    ap.add_argument("shape", choices=sorted(SHAPES))
    ap.add_argument("--reader", choices=sorted(READERS), default="read")
    args = ap.parse_args(argv)
    sys.stdout.write(json.dumps(measure(args.shape, args.reader)) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
