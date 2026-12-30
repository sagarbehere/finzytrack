"""@regression-guard: the runtime the email reader relies on (A-email-import B.6 "MIME", the technical review's Q3):
the packaged CPython is 3.13.16 or later within 3.13, past the 2025 security fixes to `html.parser` and to `email`'s
header parsing, and `requires-python` stays `==3.13.*`."""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

import pytest

pytestmark = [pytest.mark.cap("CAP-IMP-EMAIL")]

PYPROJECT = Path(__file__).resolve().parents[3] / "pyproject.toml"


def test_the_runtime_is_at_least_3_13_16() -> None:
    assert sys.implementation.name == "cpython"
    assert sys.version_info[:2] == (3, 13)
    assert sys.version_info[:3] >= (3, 13, 16)


def test_requires_python_stays_3_13() -> None:
    project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]
    assert project["requires-python"] == "==3.13.*"
