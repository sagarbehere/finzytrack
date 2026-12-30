"""detect-secrets' own command line, which also says what it read (INV-23; S3004 fix round 1, V1).

`scripts/privacy_scan.py` runs this in the pinned environment with detect-secrets' arguments. The output is the
tool's JSON with one more key, `read`: {file: SHA-256 of the bytes the tool read from it}. A file is in it only when
the tool itself opened it and took lines from it. That proves the reading, not that every line reached a detector:
detect-secrets hands its detectors only the `key = value` lines of a text that reads as INI (BL-3010). Stated limit:
an OSError raised inside a detector is swallowed by the tool too (`scan_file`), and the digest stays. detect-secrets 1.5.0 does not say so: a file it
cannot open, cannot decode or no longer finds is left out with exit 0 and nothing on stderr. Its `-v` log is no
proof: it writes "Checking file" before it reads, and a pool process that is spawned (macOS, Windows) imports the tool
afresh with that log off.

How: the two places in `detect_secrets.core.scan` where a file is opened and its lines are taken are wrapped, and
`SecretsCollection.scan_files` returns each file's digest beside its secrets, through the pool's own result, so it
holds however the pool starts its processes (this module's top level runs again in a spawned one). If an update of the
tool stops using these places, files are missing from `read` (or a name is gone: exit 1), and the scan is refused.

One more thing `scan_files` does here: each pool process gets the command line's filters. In 1.5.0 a pool process
switches `is_non_text_file` on again (`Settings.configure_filters` restores the default filters), so with two or more
files a `.svg`, `.css` or `.lock` file was not read under its own suffix, whatever `--disable-filter` said.

It refuses to scan files without `--no-verify`: a found value must never be sent to its vendor. Stated limit: only the
normal scan of files is held so, the one `privacy_scan.py` runs; the tool's other modes (`--string`,
`--only-allowlisted`, `audit`) do not pass here.
"""

from __future__ import annotations

import hashlib
import multiprocessing
import os
import sys

from detect_secrets.core import baseline, scan
from detect_secrets.core.potential_secret import PotentialSecret
from detect_secrets.core.secrets_collection import SecretsCollection
from detect_secrets.main import main
from detect_secrets.settings import configure_settings_from_baseline, get_settings

VERIFY = "detect_secrets.filters.common.is_ignored_due_to_verification_policies"
opened: dict[str, str] = {}  # file -> digest, from the handle the tool then reads
read: dict[str, str] = {}  # the files whose lines it got
tool_lines = scan._get_lines_from_file
tool_output = baseline.format_for_output


def open_and_digest(filename: str):
    f = open(filename)  # noqa: SIM115 (the tool's own call; it closes it)
    opened[filename] = hashlib.sha256(f.buffer.read()).hexdigest()
    f.seek(0)
    return f


def lines_and_note(filename: str):
    try:
        for lines in tool_lines(filename):  # it ends without lines when the text cannot be decoded
            read[filename] = opened[filename]
            yield lines
    except Exception:  # a read that failed on the way, which the tool swallows
        read.pop(filename, None)
        raise


def scan_one(filename: str) -> tuple[str, list[PotentialSecret], str | None]:
    return filename, list(scan.scan_file(filename)), read.get(filename)


def pool_process(settings: dict, filters: list[str]) -> None:
    configure_settings_from_baseline(settings)
    get_settings().disable_filters(*(set(get_settings().filters) - set(filters)))


def scan_files(self: SecretsCollection, *filenames: str, num_processors: int | None = None) -> None:
    """As the tool's: one file in this process, more in a pool; and `read` gets every file's digest."""
    if VERIFY in get_settings().filters:
        sys.exit("proven_scan: refused: run it with --no-verify")
    if len(filenames) == 1:
        found = [scan_one(filenames[0])]
    else:
        settings = (get_settings().json(), list(get_settings().filters))
        with multiprocessing.Pool(num_processors or os.cpu_count(), pool_process, settings) as pool:
            found = list(pool.imap_unordered(scan_one, filenames))
    for filename, secrets, digest in found:
        for secret in secrets:
            self[secret.filename].add(secret)
        if digest is not None:
            read[filename] = digest


def output_with_read(*args, **kwargs) -> dict:
    return {**tool_output(*args, **kwargs), "read": read}


scan.open = open_and_digest  # the tool's module looks `open` up here before the builtins
scan._get_lines_from_file = lines_and_note
SecretsCollection.scan_files = scan_files
baseline.format_for_output = output_with_read

if __name__ == "__main__":
    sys.exit(main())
