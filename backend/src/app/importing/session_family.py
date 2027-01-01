"""Import's stage family over the platform's session store (A-import B.2 "The session"; S0307). Declared here, in the
slice's shell, not in its core: the store (`app.platform.sessions`) reads and writes files, and a core imports none
(ARCHITECTURE.md §2.4 rule 3; S1018, BL-1033). The chart and the fold are the core's (`app.importing.core.session`).
"""

from __future__ import annotations

from typing import Final

from app.importing.core.session import CHART, FOLDER, fold_draft, makes_draft
from app.platform.sessions import Family

__all__ = ["FAMILY"]

FAMILY: Final = Family(name="import", folder=FOLDER, chart=CHART, fold=fold_draft, makes=makes_draft)
"""Import's family: its folder, statechart, fold and which edit adds a line by hand (`app.platform.sessions.Family`)."""
