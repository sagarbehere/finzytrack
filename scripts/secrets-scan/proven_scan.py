"""detect-secrets' own command line, given every line of a file, and saying what it read (INV-23; S3004, S3005).

`scripts/privacy_scan.py` runs this in the pinned environment with detect-secrets' arguments. The output is the
tool's JSON with one more key, `read`: {file: SHA-256 of the bytes the tool read from it}. A file is in it only when
the tool itself opened it and its detectors went through every reading of it (below) without an error. detect-secrets
1.5.0 does not say so: a file it cannot open, cannot decode or no longer finds is left out with exit 0 and nothing on
stderr. Its `-v` log is no proof: it writes "Checking file" before it reads, and a pool process that is spawned (macOS,
Windows) imports the tool afresh with that log off.

The readings of a file (S3005, BL-3010). The tool alone gives its detectors one reading, and a second one only when the
first had no hit: of a text that reads as INI, just the `key = value` lines, without comments and section names; and a
hit that our rules excuse ended its work on the file. Here the detectors get all of these, whatever the others found:
  1. the file's lines as they are;
  2. and 3. the tool's own two readings, which put quotes around the values of INI and YAML texts;
  4. of each line, the unquoted values of 16 characters or more after a `=` or `:`, in quotes (`quoted_values`): the
     tool's entropy rules see quoted values only, and its INI reader gives up on a file for one line of prose. A package's
     hash (`sha512-...`, `sha256:...`) is not taken.
The tool keeps one hit for a value in a file, on the first line it found it; here `results` has every line of it, so a
mark or pin on one line never hides the value on another. So hits are only added to the tool's own.
Stated limits: an unquoted value not right after one of the signs, or a shorter one, is found only by the rules that
need no quotes; so is the value of a name of 16 characters or more that itself follows a sign (BL-3011).

How: the places in `detect_secrets.core.scan` where a file is opened, its lines are taken and its detectors run are
wrapped, and `SecretsCollection.scan_files` returns each file's digest beside its secrets, through the pool's own
result, so it holds however the pool starts its processes (this module's top level runs again in a spawned one). If an
update of the tool stops using these places, files are missing from `read` (or a name is gone: exit 1), and the scan is
refused.

One more thing `scan_files` does here: each pool process gets the command line's filters. In 1.5.0 a pool process
switches `is_non_text_file` on again (`Settings.configure_filters` restores the default filters), so with two or more
files a `.svg`, `.css` or `.lock` file was not read under its own suffix, whatever `--disable-filter` said.

It refuses to scan files without `--no-verify`: a found value must never be sent to its vendor. Stated limit: only the
normal scan of files is held so, the one `privacy_scan.py` runs; the tool's other modes (`--string`,
`--only-allowlisted`, `audit`) do not pass here.
"""

from __future__ import annotations

import hashlib
import io
import multiprocessing
import os
import re
import sys

from detect_secrets.core import baseline, scan
from detect_secrets.core.potential_secret import PotentialSecret
from detect_secrets.core.secrets_collection import SecretsCollection
from detect_secrets.main import main
from detect_secrets.settings import configure_settings_from_baseline, get_settings

VERIFY = "detect_secrets.filters.common.is_ignored_due_to_verification_policies"
# An unquoted value: a run of the characters detect-secrets' entropy rules know. Not one that a quote ends (it is inside
# a quoted string), nor code (`name(`, `name[`, `name.member`), nor a package's hash (`sha512-...`, `sha256:...`).
VALUE = re.compile(
    r"""(?<!sha256)(?<!sha384)(?<!sha512)[=:][ \t]*(?!sha(?:256|384|512)-)"""
    r"""([A-Za-z0-9+/_-]{16,}+={0,2}+)(?!["'(\[]|\.\w)"""
)
opened: dict[str, tuple[bytes, str]] = {}  # file -> the bytes of the handle the tool then reads, and its encoding
readings: dict[str, list[list[str]]] = {}  # file -> every list of lines its detectors get
found: dict[str, dict[tuple[int, str], dict]] = {}  # file -> {(line, hashed value): the tool's row for it}
read: dict[str, str] = {}  # file -> digest, once its detectors went through all of them
tool_lines = scan._get_lines_from_file
tool_detectors = scan._process_line_based_plugins
tool_output = baseline.format_for_output


def open_and_keep(filename: str):
    f = open(filename)  # noqa: SIM115 (the tool's own call; it closes it)
    opened[filename] = (f.buffer.read(), f.encoding)
    f.seek(0)
    return f


def quoted_values(line: str) -> str:
    return " ".join(f'"{value}"' for value in VALUE.findall(line))


def every_reading(filename: str):
    """In place of the tool's readings, one at a time until a hit: the plain lines, once, with the rest in `readings`."""
    own = list(tool_lines(filename))  # empty when the text cannot be decoded
    if not own:
        return
    data, encoding = opened[filename]
    plain = io.TextIOWrapper(io.BytesIO(data), encoding=encoding).readlines()
    readings[filename] = [plain, *(lines for lines in own if lines != plain), [quoted_values(line) for line in plain]]
    yield plain


def detectors_on_every_reading(lines: list[tuple[int, str]], filename: str):
    for reading in readings.pop(filename):
        yield from tool_detectors(lines=list(enumerate(reading, start=1)), filename=filename)
    read[filename] = hashlib.sha256(opened.pop(filename)[0]).hexdigest()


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
        scanned = [scan_one(filenames[0])]
    else:
        settings = (get_settings().json(), list(get_settings().filters))
        with multiprocessing.Pool(num_processors or os.cpu_count(), pool_process, settings) as pool:
            scanned = list(pool.imap_unordered(scan_one, filenames))
    for filename, secrets, digest in scanned:
        for secret in secrets:
            self[secret.filename].add(secret)
            found.setdefault(filename, {}).setdefault((secret.line_number, secret.secret_hash), secret.json())
        if digest is not None:
            read[filename] = digest


def output_with_read(*args, **kwargs) -> dict:
    results = {name: list(rows.values()) for name, rows in found.items()}
    return {**tool_output(*args, **kwargs), "results": results, "read": read}


scan.open = open_and_keep  # the tool's module looks `open` up here before the builtins
scan._get_lines_from_file = every_reading
scan._process_line_based_plugins = detectors_on_every_reading
SecretsCollection.scan_files = scan_files
baseline.format_for_output = output_with_read

if __name__ == "__main__":
    sys.exit(main())
