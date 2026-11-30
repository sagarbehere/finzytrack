"""The quit's server half (engine-jobs §9.3 steps 2-3, §4 "Quit anyway", §11; failure-modes S7; S0189, BL-0154).

`Quit` is what the quit's routes call (`app.api.quit`): `begin` (the quiesce with no target), `anyway` (Quit anyway)
and `view`. It holds no state of its own: the quit's state is the queue table's (`QueueState.quitting` and the jobs),
each action is one step of the scheduler's table, and every answer is `text.quit_view` of the scheduler's published
state, read after the step. So nothing can be published apart from its effects and nothing is marked or repaired.

**After an internal error** (a raise in the quit's table step, logged by the scheduler): the action raises `INTERNAL`
and claims no quit outcome; the table kept its state from before (a raise in `transition` takes nothing), so the next
`view` tells what is true. The quit is not refused afterwards (unlike the switch's fail-stop): its actions only remove
work, so pressing again is safe, and refusing Quit anyway would leave only the shell's stop, whose outcome for a
running save is Quit anyway's without its confirmation.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.platform.engine_jobs.scheduler import EngineJobs
from app.platform.engine_jobs.text import QuitView, quit_view
from app.platform.errors import ErrorCode, error


@dataclass(frozen=True, slots=True)
class Quit:
    """The quit's actions over the scheduler (the module's docstring); frozen: it holds only the scheduler (INV-10)."""

    jobs: EngineJobs

    def view(self) -> QuitView:
        return quit_view(self.jobs.status().queue)

    def begin(self) -> QuitView:
        """§9.3 step 2: the quiesce with no target; raises `INTERNAL` when the step did not run."""
        if not self.jobs.quit():
            raise error(ErrorCode.INTERNAL)
        return self.view()

    def anyway(self) -> QuitView:
        """§9.3 step 3: Quit anyway (it also begins the quit); raises `INTERNAL` when the step did not run."""
        if not self.jobs.quit_anyway():
            raise error(ErrorCode.INTERNAL)
        return self.view()
