"""The engine's scaling rules, each measured in a process of its own (S1037, BL-1130).

`python -m tests.ledger.scaling <case> <folder> [--keys real|quadratic]` (cwd `engine/`) builds the case's small and
large inputs in `folder`, times them and prints one JSON line: `{"case", "tries": [[small s, large s, ratio], ...],
"linear", "peak": [small bytes, large bytes] | null, "tick", "window"}` (the CPU clock's step and the window, in
seconds). The tests start one such process per case:

- `txn.add`, `txn.batch` (`test_error_cost.py`, S1022's rule): one transaction of k postings, each drawing its own
  error, previewed; four times the postings (200, 800) under 8 times the time (linear about 4, quadratic 16) and under
  6 times the peak memory.
- `deletes` (`test_txn_batch_delete_add.py`, B.2.8's rule): `txn.batch` deleting k transactions of one file; ten
  times the deletes (200, 2,000) under 40 times the time (linear about 10, quadratic 100).

Why (BL-1130): the preview test timed one preview of 200 and one of 800 postings (about 8 and 30 ms here), the faster
of two runs each, inside the test process. Twice on a push gate with three heavy runs on the machine (S1035's landing
on `next`, S1509's on `lane/import`) one large measured about 0.12 s, four times its usual cost, against a usual small
(ratio 9.6-9.9 against 8). The preview grows linearly here (36-47 us a posting from 100 to 3,200 postings, both
producers), so the outlier was the machine's, not the preview's. The deletes test had the same weakness (one run of
each size, small about 20 ms, in the test process), with more headroom (ratio about 10 against 40) and no sighting.
So every case now (1) runs in a fresh process, never one a long suite has grown; (2) costs each size in CPU time
(`time.process_time`; each case's calls run on one thread): the mean per call over calls made until at least 0.2 s of
CPU time is spent (two calls at least, and 25 of the clock's ticks, so a coarse clock is off by about 4% at most). Load
on the machine delays the process but adds no CPU time to its calls. Wall time could not do this: S1037's first round
kept the fastest call by the wall clock, and under 42 busy processes on this 14-core machine no 33 ms large call ran
without a preemption while some 8.6 ms small calls did, so the ratio rose to 9.6-15 on a linear preview; (3) takes the
best of three such costs, small and large interleaved, so what load does to CPU time itself (cold caches, a slower core)
falls on both; (4) measures again on a failed comparison, up to six tries, failing only if every try fails (the rule
S1031 gave BL-0521). The bounds are unchanged, and `test_error_cost.py` pins them to S1022's and B.2.8's values. No
reference pass widens them: BL-0521's reference answered a cost that grew with the input's shape on some machines; these
cases grow linearly and CPU time leaves the machine's load out, so there is nothing for one to absorb (the S1037
journal).

`--keys quadratic` is the rule's own must-not-pass, on the preview cases: the error keys made as before S1022 (an
error's entry read and serialised again, here for every 4th error, `_quadratic_digests`), the regression the preview
test was written against, at a quarter of its strength (ratio 11-16 here; at full strength 16, but 25 s a run).
**The rule catches it in most runs, not in every run**, as BL-0521's must-not-pass (owner, 2026-12-26: "Test states
odds (Rec.)"): one try under the bound is enough to call a case linear, so the must-not-pass measures in up to three
processes and requires two caught; the odds measured are in the S1037 journal. It guards a bound below its own ratio
only (11-16): a bound loosened to 11 would still pass it, which is why the bounds are pinned.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import tracemalloc
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from ledger_engine.fs import this_os
from ledger_engine.ledger import contract
from ledger_engine.ledger.core import entry_keys, txn_add, txn_batch
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.policy import DESKTOP
from ledger_engine.mirror.core import rows
from tests.ledger.contract_support import baseline
from tests.ledger.txn_batch_support import Ledger

HEAD = 'option "operating_currency" "USD"\n2024-01-01 open Assets:Cash USD\n2024-01-01 open Expenses:Food USD\n'
STEP = 4  # the must-not-pass re-serialises the entry for every 4th error (module docstring)

Call = Callable[[], object]


def legs(k: int, amount: str) -> list[dict[str, Any]]:
    """k postings, each in a commodity the accounts' `open` does not allow, so each draws its own error."""
    pairs = [
        [
            {"account": "Expenses:Food", amount: "1", "commodity": "ZZZ"},
            {"account": "Assets:Cash", amount: "-1", "commodity": "ZZZ"},
        ]
        for _ in range(k // 2)
    ]
    return [leg for pair in pairs for leg in pair]


def _previewed(prepare: Callable[[], contract.Prepared | contract.Refused], k: int) -> Call:
    def run() -> contract.Prepared:
        out = prepare()
        assert isinstance(out, contract.Prepared), out
        assert len(out.new_errors) == k  # one per posting: the commodity, never a balance error
        return out

    return run


def by_txn_add(folder: Path, k: int) -> Call:
    root = folder / "main.beancount"
    root.write_text(HEAD, encoding="utf-8")
    current = {str(root): root.read_bytes()}
    request: dict[str, Any] = {
        "date": "2024-02-03",
        "flag": "*",
        "payee": None,
        "narration": "split",
        "tags": [],
        "links": [],
    }
    made = txn_add.produce(se.Snapshot(current), {**request, "postings": legs(k, "amount")}, str(root))
    assert isinstance(made, sd.Produced), made
    base = baseline(str(root))
    return _previewed(lambda: contract.prepare(current, made, str(root), base, DESKTOP, baseline_sums={}), k)


def by_txn_batch(folder: Path, k: int) -> Call:
    lg = Ledger.make(folder, {"main.beancount": HEAD})
    add = {"date": "2024-02-03", "flag": "*", "narration": "split", "postings": legs(k, "units")}
    made = txn_batch.produce(se.Snapshot(lg.files), {"adds": [add]}, lg.root, lg.mirror().lookup)
    assert isinstance(made, sd.Produced), made
    base = baseline(lg.root)
    return _previewed(lambda: contract.prepare(lg.files, made, lg.root, base, DESKTOP, baseline_sums={}), k)


def by_deletes(folder: Path, n: int) -> Call:
    """`txn.batch` deleting all n transactions of one file (B.2.8: one sorted pass per file)."""
    body = "".join(f'2024-01-{1 + i % 28:02d} * "t{i}"\n  Expenses:Food  1.00 USD\n  Assets:Cash\n\n' for i in range(n))
    lg = Ledger.make(folder, {"main.beancount": HEAD + body})
    m = lg.mirror()
    refs = [m.target(f"t{i}") for i in range(n)]

    def run() -> sd.Produced:
        made = txn_batch.produce(se.Snapshot(lg.files), {"deletes": refs}, lg.root, m.lookup)
        assert isinstance(made, sd.Produced), made
        assert len(made.intent.removes) == n
        return made

    return run


@dataclass(frozen=True)
class Case:
    build: Callable[[Path, int], Call]
    small: int
    large: int
    bound: float  # the large's time under `bound` times the small's
    peak_bound: float | None  # and its peak memory under this many times the small's, when given


CASES: dict[str, Case] = {
    "txn.add": Case(by_txn_add, 200, 800, 8, 6),
    "txn.batch": Case(by_txn_batch, 200, 800, 8, 6),
    "deletes": Case(by_deletes, 200, 2_000, 40, None),
}
PREVIEWS = ("txn.add", "txn.batch")

_WITHOUT_LOCATION = entry_keys._without_location  # pyright: ignore[reportPrivateUsage]
_DUMPS = entry_keys._DUMPS  # pyright: ignore[reportPrivateUsage]


def _quadratic_digests(errors: rows.ErrorRows) -> list[str]:
    """The must-not-pass keys: an error's entry read and serialised again for every `STEP`th of its errors, the
    pre-S1022 cost at a quarter of its rate (the full rate makes each caught run take 25 s), so one entry of k
    postings with k errors still costs k / 4 times its own size; the digests are `error_digests`' own."""
    entries: dict[rows.Value, str] = {entry_id: str(entry_json) for entry_id, entry_json in errors.entries}
    parts: dict[rows.Value, str] = {}
    out: list[str] = []
    for i, (_, source_file, _, message, error_type, entry_id) in enumerate(errors.errors):
        if entry_id is None:
            entry = "null"
        elif i % STEP == 0 or entry_id not in parts:
            entry = json.dumps(_WITHOUT_LOCATION(json.loads(entries[entry_id], parse_float=Decimal)), **_DUMPS)
            parts[entry_id] = entry
        else:
            entry = parts[entry_id]
        text = entry_keys.message_without_locations(str(message), None if source_file is None else str(source_file))
        kind = json.dumps(str(error_type), **_DUMPS)
        out.append(entry_keys.digest(f"[{kind}, {entry}, {json.dumps(text, **_DUMPS)}]"))
    return out


Clock = Callable[[], float]


def _tick(clock: Clock = time.process_time) -> float:
    """The CPU clock's step: the largest of three observed changes of `clock`. A microsecond or less on
    macOS and Linux (`clock_gettime`); on Windows `GetProcessTimes` reports 100 ns units but moves in scheduler ticks
    (about 15.6 ms), longer than the small preview's call (the S1037 journal)."""
    steps: list[float] = []
    for _ in range(3):
        start = clock()
        while (now := clock()) == start:
            pass
        steps.append(now - start)
    return max(steps)


def _window(tick: float) -> float:
    """The CPU time each size's cost is taken over: 0.2 s, and at least 25 of the clock's steps (`_cost`)."""
    return max(0.2, 25 * tick)


def _cost(call: Call, window: float, clock: Clock = time.process_time) -> float:
    """The CPU time per call, over calls made until `window` seconds of CPU time are spent (two at least). CPU time,
    never wall time: a pause or a preemption of the process adds wall time but no CPU time, so a loaded machine
    cannot make a large call look slower than a small one (wall time could: S1037's verifier saw no 33 ms call
    escape preemption under 42 busy processes, while 8.6 ms calls did). Summed over a window, never per call: the
    clock moves in steps (`_tick`), so the window's two readings put its CPU time within one step of the truth, and
    with `window` at least 25 steps the mean is off by one step in 24 at most, about 4%, on any OS (`_window`)."""
    calls, started = 0, clock()
    while (spent := clock() - started) < window or calls < 2:
        call()
        calls += 1
    return spent / calls


def _peak(call: Call) -> int:
    """The peak memory Python's allocator traced in one call."""
    tracemalloc.start()
    try:
        call()
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return peak


def measure(case: str, folder: Path) -> dict[str, object]:
    """The rule (module docstring) for `case`, its inputs built in `folder`."""
    c = CASES[case]
    (folder / "small").mkdir()
    (folder / "large").mkdir()
    small, large = c.build(folder / "small", c.small), c.build(folder / "large", c.large)
    small()  # warm: the first call's imports and caches are no size's cost
    large()
    tick = _tick()
    window = _window(tick)
    tries: list[tuple[float, float, float]] = []
    linear = False
    for _ in range(6):
        best = {"small": float("inf"), "large": float("inf")}
        for _ in range(3):
            best["small"] = min(best["small"], _cost(small, window))
            best["large"] = min(best["large"], _cost(large, window))
        ratio = best["large"] / best["small"]
        tries.append((round(best["small"], 5), round(best["large"], 5), round(ratio, 2)))
        if ratio < c.bound:
            linear = True
            break
    peak = None if c.peak_bound is None else [_peak(small), _peak(large)]
    return {"case": case, "tries": tries, "linear": linear, "peak": peak, "tick": tick, "window": window}


ENGINE = Path(__file__).resolve().parents[2]


def measured(case: str, folder: Path, keys: str = "real") -> dict[str, Any]:
    """The rule for `case`, timed by this module in a process of its own (this interpreter, cwd `engine/`): never in
    the test process, which a long suite has grown. PYTHONPATH passes through, so a run against another tree times
    that tree."""
    done = subprocess.run(  # noqa: S603 (this interpreter, this module, a case from CASES)
        [sys.executable, "-m", "tests.ledger.scaling", case, str(folder), "--keys", keys],
        cwd=ENGINE,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="time one of the engine's scaling cases in this process (S1037)")
    ap.add_argument("case", choices=sorted(CASES))
    ap.add_argument("folder", type=Path)
    ap.add_argument("--keys", choices=("real", "quadratic"), default="real")
    args = ap.parse_args(argv)
    if not this_os.pin_placeholder_mode():  # as every engine process does at its start (S0150)
        sys.stderr.write(f"the placeholder mode could not be pinned: {this_os.pin_refused()}\n")
        return 2
    if args.keys == "quadratic":
        if args.case not in PREVIEWS:
            ap.error("--keys quadratic times a preview case only")
        entry_keys.error_digests = _quadratic_digests  # new_errors and error_keys call it by its module name
    sys.stdout.write(json.dumps(measure(args.case, args.folder)) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
