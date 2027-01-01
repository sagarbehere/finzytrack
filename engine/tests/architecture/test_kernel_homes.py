"""One home per kernel value in the engine (S1019, BL-1034; broad review R-20, R-46, R-47, R-48; EP-23).

Four values had several definitions or readers, which drifted apart: the `postings` rows read back (two decoders),
the exact decimal context (five), an entry's place (at least five readers) and the encrypted files' suffixes (three).
Each now has one home, and a check below refuses a second one in the engine's code (`src/ledger_engine`), by what
the code does (its syntax tree), never by a name:

- `postings`: a text naming a column only the `postings` table has, outside `kernel/booked.py` (the decoder and its
  statements) and `mirror/core/schema.py` (the table's definition). The mirror's row builder writes the rows by
  position (`mirror/core/rows.posting_rows`), so it names none.
- the exact context: a `decimal.Context(...)` made, a `decimal.localcontext(...)` given settings of its own, the
  thread's context (`getcontext()`) or a predefined one (`ExtendedContext`, `BasicContext`, `DefaultContext`) used,
  outside `kernel/values.py` (`EXACT`), except the reviewed sites in `CONTEXTS`.
- the place: a `X["lineno"]` or `X.get("lineno")` outside `kernel/place.py`, except the reviewed sites in `PLACES`.
- the suffixes: a text that holds `.gpg` or `.asc`, or is `gpg` or `asc`, in any letter case (ADR-0059), outside
  `kernel/paths.py`, except the reviewed sites in `SUFFIXES`.
- the padding (S1070, broad review BR-8: the mirror and the contract read Beancount's padding two ways): the text `P`
  (Beancount's padding flag) or a name `FLAG_PADDING`, outside `kernel/padding.py`, except the reviewed sites in
  `PADDINGS` (none).

Docstrings and comments are prose, never counted. A reviewed site is a function (or `<module>`) of a file, with its
reason; a site no longer there fails too (stale). Each check is run on planted files, one per kind of site it claims
to refuse (EP-29), beside the real tree, which must pass.

Stated limits: a reader that names only the columns in `GENERIC` (or `SELECT *`) is not seen; nor is a context
reached through `sys.modules` or another module's name for it; nor is a value
reached through a name built at run time (`meta[key]` with `key = "line" + "no"`), a column named only in text read
from a file, a context made by `copy()` of another (`EXACT.copy()` is the home's own value)
or by `Context.__new__`, a suffix spelled in parts. The backend is not checked: it never imports the kernel, its
contexts round on purpose (`domain/money.py`, the import's sheet rows) and its readers of `lineno` read the mirror's
JSON (`transactions/moves.py`, `propose.py`).
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Final

import pytest

from ledger_engine.mirror.core import schema

SRC: Final = Path(__file__).resolve().parents[2] / "src" / "ledger_engine"

POSTINGS_HOMES: Final = frozenset({"kernel/booked.py", "mirror/core/schema.py"})
CONTEXT_HOME: Final = "kernel/values.py"
PLACE_HOME: Final = "kernel/place.py"
SUFFIX_HOME: Final = "kernel/paths.py"
PADDING_HOME: Final = "kernel/padding.py"

CONTEXTS: Final[dict[tuple[str, str], str]] = {
    ("ledger/beancount_port.py", "<module>"): "Beancount's own context (Python's default), every load runs in it",
    ("ledger/precision.py", "<module>"): "Beancount's fill reproduced with 64 digits: its sum refuses a nonzero "
    "digit cut but not trailing zeros (`values.EXACT` traps `Rounded`, which would warn falsely: S1019 V-1), its "
    "quantize step, and a context wide enough to normalize a written number",
}

PLACES: Final[dict[tuple[str, str], str]] = {
    ("ledger/loads_same.py", "summary"): "the copy's fingerprint of a load: a file and line compared as given, "
    "any `int` (a `TRUE` line included) as written; changing it changes what loads the same",
    ("ledger/precision.py", "Lexed.as_written"): "a warning's line of text: any `int` line",
    ("ledger/precision.py", "filled_in"): "a warning's source copies the posting's place as Beancount gave it",
    ("ledger/core/source_edit.py", "_probe"): "the probe's own parse: its line compared as parsed",
    ("ledger/core/source_edit.py", "pushed"): "the lines a parse's entries claim, a user's `lineno:` number "
    "included (it may claim a probe's line)",
    ("mirror/core/rows.py", "error_rows"): "an error's source, written to the row as Beancount gave it",
}

SUFFIXES: Final[dict[tuple[str, str], str]] = {
    ("ledger/overlay.py", "_beancount_decrypts"): "Beancount's own `is_encrypted_file` mirrored: `.gpg` by name, "
    "`.asc` by its header",
}

PADDINGS: Final[dict[tuple[str, str], str]] = {}

GENERIC: Final[dict[str, str]] = {
    "amount": "a request's and the protocol's key for a posting's number",
    "transaction_id": "v0.2.2's metadata key, which the TransactionId reads (`rows.transaction_ids`)",
}
"""Columns only `postings` has whose names are also words of another meaning in the engine, not counted."""

UNIQUE_POSTINGS_COLUMNS: Final = frozenset(
    {c.name for c in next(t for t in schema.TABLES if t.name == "postings").columns}
    - {c.name for t in schema.TABLES if t.name != "postings" for c in t.columns}
    - set(GENERIC)
)


def _prose(tree: ast.AST) -> set[int]:
    """Every bare text statement: a module's, class's or function's docstring, or a constant's after it."""
    out: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            out.add(id(node.value))
    return out


def _functions(tree: ast.Module) -> Iterator[tuple[str, ast.AST]]:
    """Each node with the qualified name of the function it stands in (`<module>` at the top)."""

    def walk(node: ast.AST, name: str) -> Iterator[tuple[str, ast.AST]]:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                inner = child.name if name == "<module>" else f"{name}.{child.name}"
                yield inner, child
                yield from walk(child, inner)
            else:
                yield name, child
                yield from walk(child, name)

    yield from walk(tree, "<module>")


def _texts(tree: ast.Module) -> Iterator[tuple[str, str]]:
    prose = _prose(tree)
    for where, node in _functions(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in prose:
            yield where, node.value


def postings_columns(rel: str, tree: ast.Module) -> list[str]:
    if rel in POSTINGS_HOMES:
        return []
    return [
        f"{rel}:{where}: names the postings column `{c}`"
        for where, text in _texts(tree)
        for c in sorted(UNIQUE_POSTINGS_COLUMNS)
        if re.search(rf"\b{c}\b", text)
    ]


_PREDEFINED: Final = frozenset({"BasicContext", "ExtendedContext", "DefaultContext"})


def _decimal_names(tree: ast.Module) -> tuple[set[str], dict[str, str]]:
    """The names a module binds to `decimal`, and each name it imports from it (alias -> the name in `decimal`)."""
    modules: set[str] = set()
    imported: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {a.asname or a.name for a in node.names if a.name == "decimal"}
        elif isinstance(node, ast.ImportFrom) and node.module == "decimal":
            imported |= {a.asname or a.name: a.name for a in node.names}
    return modules, imported


def _decimal_attr(node: ast.AST, modules: set[str], imported: dict[str, str]) -> str | None:
    """The name in `decimal` an expression reads (`decimal.Context`, `Context` imported from it), or None."""
    if isinstance(node, ast.Name):
        return imported.get(node.id)
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in modules:
        return node.attr
    return None


def contexts(rel: str, tree: ast.Module) -> list[tuple[str, str]]:
    """`(where, what)` of each context made, changed or borrowed outside the home: `Context(...)`, a
    `localcontext(...)` with settings of its own, `getcontext()` (the thread's context, read to change it), and
    Python's predefined contexts."""
    if rel == CONTEXT_HOME:
        return []
    modules, imported = _decimal_names(tree)
    out: list[tuple[str, str]] = []
    for where, node in _functions(tree):
        if isinstance(node, ast.Call):
            name = _decimal_attr(node.func, modules, imported)
            if name == "Context":
                out.append((where, "a decimal context made"))
            elif name == "localcontext" and (node.keywords or len(node.args) == 0):
                out.append((where, "a local context with settings of its own"))
            elif name == "getcontext":
                out.append((where, "the thread's context"))
        elif isinstance(node, ast.Name | ast.Attribute) and _decimal_attr(node, modules, imported) in _PREDEFINED:
            out.append((where, "a predefined context"))
    return out


def places(rel: str, tree: ast.Module) -> list[tuple[str, str]]:
    if rel == PLACE_HOME:
        return []
    out: list[tuple[str, str]] = []
    for where, node in _functions(tree):
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and node.slice.value == "lineno":
            out.append((where, '`["lineno"]`'))
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in {"get", "pop", "setdefault"}
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and node.args[0].value == "lineno"
        ):
            out.append((where, f'`.{node.func.attr}("lineno")`'))
    return out


def suffixes(rel: str, tree: ast.Module) -> list[tuple[str, str]]:
    if rel == SUFFIX_HOME:
        return []
    return [
        (where, f"the text {text!r}")
        for where, text in _texts(tree)
        if ".gpg" in text.lower() or ".asc" in text.lower() or text.lower() in {"gpg", "asc"}
    ]


def paddings(rel: str, tree: ast.Module) -> list[tuple[str, str]]:
    if rel == PADDING_HOME:
        return []
    out = [(where, "the padding flag's text") for where, text in _texts(tree) if text == "P"]
    for where, node in _functions(tree):
        name = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None
        if name == "FLAG_PADDING":
            out.append((where, "Beancount's padding flag"))
    return out


def _tree() -> Iterator[tuple[str, ast.Module]]:
    for path in sorted(SRC.rglob("*.py")):
        yield path.relative_to(SRC).as_posix(), ast.parse(path.read_text(encoding="utf-8"))


def _reviewed(
    found: dict[str, list[tuple[str, str]]], reviewed: dict[tuple[str, str], str]
) -> tuple[list[str], list[tuple[str, str]]]:
    """The sites outside the reviewed ones, and the reviewed sites no longer found (stale)."""
    seen = {(rel, where) for rel, sites in found.items() for where, _ in sites}
    unreviewed = [
        f"{rel}:{where}: {what}"
        for rel, sites in found.items()
        for where, what in sites
        if (rel, where) not in reviewed
    ]
    return unreviewed, sorted(set(reviewed) - seen)


# ---- the real tree -------------------------------------------------------------------------------------------------


def test_the_postings_rows_are_read_by_one_decoder() -> None:
    assert {"transaction_key_digest", "transaction_ordinal", "source_posting_index"} <= UNIQUE_POSTINGS_COLUMNS
    assert [v for rel, tree in _tree() for v in postings_columns(rel, tree)] == []


type Check = Callable[[str, ast.Module], list[tuple[str, str]]]


@pytest.mark.parametrize(
    ("check", "reviewed"),
    [(contexts, CONTEXTS), (places, PLACES), (suffixes, SUFFIXES), (paddings, PADDINGS)],
    ids=["context", "place", "suffix", "padding"],
)
def test_each_value_has_one_home_and_only_reviewed_sites_beside_it(
    check: Check, reviewed: dict[tuple[str, str], str]
) -> None:
    found = {rel: sites for rel, tree in _tree() if (sites := check(rel, tree))}
    unreviewed, stale = _reviewed(found, reviewed)
    assert unreviewed == []
    assert stale == []


# ---- planted violations: each must be refused (EP-29) ----------------------------------------------------------------


def _plant(source: str) -> ast.Module:
    return ast.parse(source)


@pytest.mark.parametrize(
    "source",
    [
        'SQL = "SELECT transaction_key_digest FROM postings"\n',  # a statement's text
        'def f(t):\n    return f"SELECT source_posting_index FROM {t}"\n',  # an f-string's part
        'COLS = ("transaction_ordinal", "account")\n',  # a column list
        'def g(row):\n    return row["transaction_metadata_json"]\n',  # a row read by name
    ],
)
def test_a_second_reader_of_the_postings_rows_is_refused(source: str) -> None:
    assert postings_columns("mirror/store.py", _plant(source)) != []
    assert postings_columns("kernel/booked.py", _plant(source)) == []


def test_a_docstring_naming_a_column_is_prose() -> None:
    source = (
        '"""Reads `transaction_key_digest`."""\n\ndef f():\n    """By `source_posting_index`."""\n\n'
        'X = 1\n"""The `transaction_ordinal`."""\n'
    )
    assert postings_columns("ledger/core/effect.py", _plant(source)) == []


@pytest.mark.parametrize(
    "source",
    [
        "import decimal\nC = decimal.Context(prec=200)\n",
        "import decimal as d\ndef f():\n    return d.Context()\n",
        "from decimal import Context\nC = Context(prec=5)\n",
        "from decimal import Context as Ctx\nC = Ctx()\n",
        "import decimal\ndef f():\n    with decimal.localcontext(prec=200):\n        pass\n",
        "from decimal import localcontext\ndef f():\n    with localcontext():\n        pass\n",
        "import decimal\ndef f():\n    decimal.getcontext().prec = 200\n",  # S1019 V-3
        "from decimal import getcontext\ndef f():\n    getcontext().traps[0] = 1\n",
        "import decimal\ndef f():\n    with decimal.localcontext(decimal.ExtendedContext):\n        pass\n",
        "from decimal import BasicContext\nC = BasicContext.copy()\n",
    ],
)
def test_a_second_exact_context_is_refused(source: str) -> None:
    assert contexts("ledger/core/targets.py", _plant(source)) != []
    assert contexts(CONTEXT_HOME, _plant(source)) == []


def test_a_local_context_of_the_home_passes() -> None:
    source = (
        "import decimal\nfrom ledger_engine.kernel import values\n"
        "def f():\n    with decimal.localcontext(values.EXACT):\n        pass\n"
    )
    assert contexts("ledger/precision.py", _plant(source)) == []


@pytest.mark.parametrize(
    "source",
    [
        'def f(e):\n    return int(e.meta["lineno"])\n',
        'def f(meta):\n    return meta.get("lineno")\n',
        'def f(meta):\n    return meta.get("lineno", 0)\n',
        'def f(meta):\n    return meta.pop("lineno")\n',
        'X = {"lineno": 1}["lineno"]\n',
    ],
)
def test_a_second_reader_of_the_line_is_refused(source: str) -> None:
    assert places("ledger/core/effect.py", _plant(source)) != []
    assert places(PLACE_HOME, _plant(source)) == []


def test_a_place_written_is_not_a_reader() -> None:
    source = (
        'def f(name, n):\n    return {"filename": name, "lineno": n}\n\nLOCATION = frozenset({"filename", "lineno"})\n'
    )
    assert places("ledger/precision.py", _plant(source)) == []


@pytest.mark.parametrize(
    "source",
    [
        'S = (".gpg", ".asc")\n',
        'def f(p):\n    return p.lower().endswith(".asc")\n',
        'def f(p):\n    return p.endswith((".GPG".lower(), ".gpg"))\n',
        'def f(p):\n    return f"{p}.gpg"\n',
        'def f(p):\n    return p.upper().endswith((".GPG", ".ASC"))\n',  # S1019 V-3: any letter case
        'def f(p):\n    return p.lower().rsplit(".", 1)[-1] in ("gpg", "asc")\n',  # without the dot
    ],
)
def test_a_second_definition_of_the_suffixes_is_refused(source: str) -> None:
    assert suffixes("ledger/writer.py", _plant(source)) != []
    assert suffixes(SUFFIX_HOME, _plant(source)) == []


@pytest.mark.parametrize(
    "source",
    [
        'def f(e):\n    return e.flag != "P"\n',  # the mirror's reader before S1070
        'PADDING = "P"\n',  # the contract's reader before S1070
        "from beancount.core.flags import FLAG_PADDING\ndef f(e):\n    return e.flag == FLAG_PADDING\n",
        "from beancount.core import flags\ndef f(e):\n    return e.flag == flags.FLAG_PADDING\n",
    ],
)
def test_a_second_reader_of_the_padding_is_refused(source: str) -> None:
    assert paddings("mirror/core/rows.py", _plant(source)) != []
    assert paddings(PADDING_HOME, _plant(source)) == []


def test_a_site_outside_the_reviewed_function_is_refused_and_a_gone_one_is_stale() -> None:
    found = {"ledger/precision.py": [("other", "x")]}
    unreviewed, stale = _reviewed(found, {("ledger/precision.py", "filled_in"): "r"})
    assert unreviewed == ["ledger/precision.py:other: x"]
    assert stale == [("ledger/precision.py", "filled_in")]
