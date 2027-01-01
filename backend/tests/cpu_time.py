"""What a call costs in CPU time, for the backend's tests that compare the costs of two sizes (S1043).
A new linear-time guard counts steps instead (`tests/counted_steps.py`, S1533, EP-33); this serves those still timed.

The rule is the engine's (`engine/tests/ledger/scaling.py`, S1037; the backend's tests cannot import the engine's, so
it is written again here, small enough to keep in step by hand): a call's cost is the CPU time of all calls made until
a window of CPU time is spent, divided by the calls. CPU time, never wall time: a process the machine's load holds
back is not running, so its calls gain wall time but no CPU time, and a large call (which no scheduler slice holds
whole) cannot look slower than a small one because of load (S1037's verifier: no 33 ms call escaped a preemption under
42 busy processes on a 14-core machine, while 8.6 ms calls did; BL-0521's must-not-pass: a quadratic OFX pass measured
under its bound on one try on CI, S1043). Summed over a window, never per call: the clock moves in steps (`tick`; about
15.6 ms on Windows, a microsecond or less on macOS and Linux), so the window's two readings put its CPU time within
one step of the truth, and a window of at least 25 steps is off by one step in 24 at most, about 4%, on any OS.

Which clock: `time.process_time` in a process of its own whose work runs on one thread;
`time.thread_time` inside a test process, where threads other tests left (an engine client's reader, a served loop)
would add their CPU time to the process's.
"""

from __future__ import annotations

import time
from collections.abc import Callable

Clock = Callable[[], float]
Call = Callable[[], object]


def tick(clock: Clock = time.process_time) -> float:
    """The clock's step: the largest of three observed changes of `clock`."""
    steps: list[float] = []
    for _ in range(3):
        start = clock()
        while (now := clock()) == start:
            pass
        steps.append(now - start)
    return max(steps)


def window(step: float) -> float:
    """The CPU time a cost is taken over: 0.2 s, and at least 25 of the clock's steps (`cost`)."""
    return max(0.2, 25 * step)


def cost(call: Call, span: float, clock: Clock = time.process_time) -> float:
    """The CPU time per call of `call`, over calls made until `span` seconds of `clock` are spent (two at least)."""
    calls, started = 0, clock()
    while (spent := clock() - started) < span or calls < 2:
        call()
        calls += 1
    return spent / calls
