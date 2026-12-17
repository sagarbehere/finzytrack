"""The parts of ofxtools the OFX reader uses (`header`'s classes, `Types.DT_REGEX`), loaded on first use without
ofxtools' package `__init__` (S1501).

That `__init__` imports `ofxtools.Client`, the network client, which imports `ofxtools.config`, whose module body asks
for the home folder (`Path.home()`): on Windows that raises when `USERPROFILE` is not set, so a process started
without it (a bare environment) could not import the app at all (CI on 22295f3f). The reader needs neither the client
nor the config, and `header`, `Types`, `utils` and `lib` import no other part of ofxtools (ofxtools 1.0.1). So the
package is entered as a module made from its spec and never run (its `__path__` finds the submodules), then the two
submodules are imported as usual. Nothing here reads an environment variable, and nothing acts when this module is
imported: the first call does the loading (a function-level import, as any lazy import), later calls find it loaded.

Stated limit: the `ofxtools` package in `sys.modules` is then that unrun module, for the whole process: a later
`from ofxtools import OFXTree` fails (nothing in Finzytrack does that; the reader's tests pin that the client is never
loaded). When ofxtools is already imported whole, that is used as it is.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ofxtools.header import OFXHeaderV1, OFXHeaderV2

__all__ = ["date_pattern", "header_classes"]


def _enter_unrun() -> None:
    if "ofxtools" in sys.modules:
        return
    spec = importlib.util.find_spec("ofxtools")
    if spec is None or spec.submodule_search_locations is None:
        raise ModuleNotFoundError(name="ofxtools")  # not installed, or not as a package
    sys.modules.setdefault("ofxtools", importlib.util.module_from_spec(spec))  # one module, whichever thread is first


def header_classes() -> tuple[type[OFXHeaderV1], type[OFXHeaderV2]]:
    """ofxtools' header classes, OFX 1.x's and 2.x's."""
    _enter_unrun()
    from ofxtools.header import OFXHeaderV1, OFXHeaderV2

    return OFXHeaderV1, OFXHeaderV2


def date_pattern() -> re.Pattern[str]:
    """ofxtools' pattern of an OFX date (`Types.DT_REGEX`)."""
    _enter_unrun()
    from ofxtools.Types import DT_REGEX

    return DT_REGEX
