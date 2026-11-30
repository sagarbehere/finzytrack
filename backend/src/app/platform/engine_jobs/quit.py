"""The quit's server half (engine-jobs §9.3 steps 2-3, §4 "Quit anyway", §11; failure-modes S7; S0189, BL-0154).

`Quit` is what the quit's routes call (`app.api.quit`): `begin` (the quiesce with no target), `anyway` (Quit anyway)
and `view`. It holds no state of its own: the quit's state is the queue table's (`QueueState.quitting` and the jobs),
each action is one step of the scheduler's table, and every answer is `text.quit_view` of the scheduler's published
state, read after the step. So nothing can be published apart from its effects and nothing is marked or repaired.

**Quit anyway acts only on what the user confirmed** (round 1, RT-F1): `anyway` carries the facts of the confirmation
the user saw (`QuitFacts`, from `QuitData`); the table acts only while Quit anyway is offered and the facts at its own
step are those, so a confirmation that became untrue (a waiting save started) is never acted on: nothing happens and
the answer is the view of now, with its own confirmation. Before any quit, and once nothing is left, nothing is offered,
so nothing happens.

**After an internal error** (a raise in the quit's table step, logged by the scheduler): the action raises `INTERNAL`
and claims no quit outcome. A raise in `transition` takes nothing; a raise in one of the step's effects (a job's
worker told it ended included, round 1, RT-F3) is logged and the step's other effects still happen, so the action
did run; a raise after that (the slot's books) leaves the step taken but answers `INTERNAL`. In every case the next
`view` reads what is true from the table. The quit is not refused afterwards (unlike the switch's fail-stop): its
actions only remove work, so pressing again is safe, and refusing Quit anyway would leave only the shell's stop,
whose outcome for a running save is Quit anyway's without its confirmation.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.platform.engine_jobs.queue import QuitFacts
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

    def anyway(self, confirmed: QuitFacts) -> QuitView:
        """§9.3 step 3: Quit anyway on the confirmation built from `confirmed` (the module's docstring); raises
        `INTERNAL` when the step did not run."""
        if not self.jobs.quit_anyway(confirmed):
            raise error(ErrorCode.INTERNAL)
        return self.view()
