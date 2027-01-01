"""A property test's draws do not change with the modules the run imported (S1534, BL-1028).

Hypothesis reads the literals of every local module in `sys.modules` and, where it draws a "constant" (about 1 draw in
20 of a number, a text or bytes), takes half of them from those literals. So another test order, another xdist worker,
a new module or a new literal in the product gave a derandomized test other draws: a rare case reached in one run was
missed in the next (BL-0404, S1014). Hypothesis 6.168.4 has no setting for this; `install` replaces the function that
collects them (`hypothesis.internal.conjecture.providers._get_local_constants`) by one that answers none. Its own
list of special values stays. `tests/conftest.py` calls `install`, for every property test of the package.

**What a derandomized test's draws then depend on:** its source (for a state machine, the class's source) and its
settings, the versions of Hypothesis and Python, and what the test and the code under it do with what was drawn (a
strategy that reads the disk, the clock or a set's order still changes them). A test is derandomized by
`derandomize=True`, and every test without a setting of its own is when Hypothesis sees a CI run (its `ci` profile). Any
other test draws from a random seed, and from `.hypothesis/`'s saved failures first, as before.

**What it costs:** Hypothesis no longer tries the product's literals by luck. A test that needs one names it
(`sampled_from`, `@example`).

`backend/tests/steady_draws.py` and `engine/tests/steady_draws.py` are the same file
(`scripts/tests/test_steady_draws.py`), and so is their test, `test_steady_draws.py`.
"""

from __future__ import annotations

import pytest
from hypothesis.internal.conjecture import providers
from hypothesis.internal.constants_ast import Constants

HOOK = "_get_local_constants"
_NONE = Constants()


def no_local_constants() -> Constants:
    return _NONE


def install() -> None:
    """Refuses the run when Hypothesis no longer has the function: the draws would silently change again."""
    if not callable(getattr(providers, HOOK, None)):
        raise pytest.UsageError(f"Hypothesis has no {providers.__name__}.{HOOK} any more: see tests/steady_draws.py")  # noqa: TRY003
    setattr(providers, HOOK, no_local_constants)
