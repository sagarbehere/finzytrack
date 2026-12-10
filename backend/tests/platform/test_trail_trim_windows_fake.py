"""The trim's tests that log or fail the trail's calls (`test_trail_trim.py`, through `trail_faults.trail_logged`), run
again over the Windows form's model of its calls on macOS and Linux (S0283 verifier F1; BL-0491). On the Windows runner
the same tests run over the real Windows calls in `test_trail_trim.py` itself; here they check, off Windows, that
`trail_logged` logs and fails the Windows form's calls in the same words as the POSIX form's. Every folder is the
test's own (INV-24).
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterator

import pytest

from tests.windows_pending import TRAIL_WINDOWS_MODEL

if sys.platform == "win32":
    raise pytest.skip.Exception(TRAIL_WINDOWS_MODEL, allow_module_level=True)

from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.trail_files import TrailFiles, WinCalls
from tests.platform import test_trail_trim as trim
from tests.platform import trail_faults
from tests.platform.test_trail_windows_fake import FakeWin

pytestmark = pytest.mark.inv("INV-13")

# the tests of `test_trail_trim.py` that log or fail the trail's calls, collected here again, and the fixture they take
app = trim.app
test_outcomes_and_markers_go_then_the_folder_is_synced_then_the_pending_records = (
    trim.test_outcomes_and_markers_go_then_the_folder_is_synced_then_the_pending_records
)
test_a_failure_before_the_pending_records_go_deletes_no_pending_record = (
    trim.test_a_failure_before_the_pending_records_go_deletes_no_pending_record
)
test_a_stop_while_the_pending_records_go_leaves_pending_records_alone_never_an_outcome = (
    trim.test_a_stop_while_the_pending_records_go_leaves_pending_records_alone_never_an_outcome
)
test_with_nothing_to_delete_the_trim_writes_nothing = trim.test_with_nothing_to_delete_the_trim_writes_nothing
test_a_listing_that_fails_refuses_and_deletes_nothing = trim.test_a_listing_that_fails_refuses_and_deletes_nothing

type Logged = Callable[..., tuple[TrailFiles, list[str]]]


@pytest.fixture(autouse=True)
def windows_form(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[FakeWin]]:
    """Each `trail_logged` of the tests above runs the Windows form over a fresh `FakeWin`; all handles end closed."""
    fakes: list[FakeWin] = []
    real: Logged = trail_faults.trail_logged

    def logged(
        folder: AppFolder, *, before: Callable[[str], None] | None = None, windows: WinCalls | None = None
    ) -> tuple[TrailFiles, list[str]]:
        assert windows is None
        fake = FakeWin()
        fakes.append(fake)
        return real(folder, before=before, windows=fake.calls())

    monkeypatch.setattr(trim, "trail_logged", logged)
    yield fakes
    assert fakes, "the test ran the Windows form"
    for fake in fakes:
        assert fake.handles == set(), f"every handle is closed: {fake.log}"
