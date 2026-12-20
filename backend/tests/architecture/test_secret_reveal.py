"""A secret is unwrapped in one place (A-email-import B.2 "Typing", T23: "a value is a `Secret` from the request to the
IMAP adapter's `login` ... unwrapped in one place"; B.6 "Credentials"; S1506 D1).

Spec: the value of a `Secret` is reached only through `reveal()`, and only the modules listed here call it: the secrets
file's encoder, which writes it to the owner-only file, and the `Llm` adapter's request guard, which puts the AI key in
its auth header (S1507, AI0a1). EM3 adds the IMAP adapter's sign-in in its own slice. A new caller anywhere else fails
this test, so a secret cannot drift into a log, an answer or a file of another kind without a reviewed change to this
list.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = [pytest.mark.cap("CAP-WS-SECRETS")]

SRC = Path(__file__).resolve().parents[2] / "src" / "app"
ALLOWED = frozenset({"platform/secrets.py", "platform/adapters/llm.py"})


def callers(root: Path) -> set[str]:
    found: set[str] = set()
    for path in root.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr == "reveal":
                found.add(path.relative_to(root).as_posix())
    return found


def test_only_the_listed_modules_reveal_a_secret() -> None:
    assert callers(SRC) == ALLOWED


def test_the_check_sees_a_planted_caller(tmp_path: Path) -> None:
    (tmp_path / "platform").mkdir()
    (tmp_path / "platform" / "secrets.py").write_text("def f(s):\n    return s.reveal()\n", encoding="utf-8")
    (tmp_path / "log.py").write_text("def g(s):\n    return getattr(s, 'x') or s.reveal\n", encoding="utf-8")
    assert callers(tmp_path) == {"platform/secrets.py", "log.py"}
