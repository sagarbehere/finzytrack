"""A process that takes the app-instance lock of an app folder with the sidecar's own call and holds it until its
stdin closes or it is ended: another Finzytrack, as the lock sees it (S0176, BL-0100). Prints `held` once it holds
the lock, else the outcome's class name.

    python instance_holder.py APP_LOCAL_DATA
"""

import sys
from pathlib import Path

from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.instance_lock import InstanceLock, take_instance_lock


def main() -> None:
    outcome = take_instance_lock(AppFolder.of(Path(sys.argv[1])))
    sys.stdout.write(("held" if isinstance(outcome, InstanceLock) else type(outcome).__name__) + "\n")
    sys.stdout.flush()
    sys.stdin.read()  # until the test closes our stdin or ends us


if __name__ == "__main__":
    main()
