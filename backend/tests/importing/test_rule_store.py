"""The RuleStore's read half (`app.importing.rules.store`; A-import B.2 "Rules", I11's read half pulled into I4b part 2;
ADR-0017, ADR-0027; S1509, BL-1500): the workspace's `.finzytrack/rules/*.yaml` and `*.yml` read afresh, each file a
rule, an invalid rule with its key, or an unusable file with a reason that quotes nothing of it.

Spec: only regular files directly in the folder (no sub-folder, no link, no other extension); YAML read by the safe
loader (one mapping, no key twice, no object tags; a loader failure of any kind is "not valid YAML", never the
loader's own text); two files with one name are both unusable by it; a missing folder holds no rules."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml.constructor import SafeConstructor

from app.importing.rules.model import RuleInvalid, RuleRead
from app.importing.rules.store import RuleFile, Unusable, read_rules
from tests.windows_pending import NO_FIFO

pytestmark = pytest.mark.cap("CAP-IMP-RULES-TABULAR")

MARK = "ZQXMARK"
RULE = "name: {name}\ncolumns: {{date: 1, amount: 2}}\ncolumn_count: 2\n"


def rules_dir(ws: Path) -> Path:
    folder = ws / ".finzytrack" / "rules"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def put(ws: Path, file: str, text: str | bytes) -> Path:
    path = rules_dir(ws) / file
    path.write_bytes(text.encode() if isinstance(text, str) else text)
    return path


def one(ws: Path) -> RuleFile:
    files = read_rules(ws)
    assert len(files) == 1, files
    return files[0]


def unusable(ws: Path) -> Unusable:
    read = one(ws).read
    assert isinstance(read, Unusable), read
    assert MARK not in read.message
    return read


def test_the_rules_are_read_in_file_name_order_yaml_and_yml(tmp_path: Path) -> None:
    put(tmp_path, "b.yml", RULE.format(name="Bee"))
    put(tmp_path, "A.YAML", RULE.format(name="Ay"))
    files = read_rules(tmp_path)
    assert [(f.file, f.name) for f in files] == [("A.YAML", "Ay"), ("b.yml", "Bee")]
    assert all(isinstance(f.read, RuleRead) for f in files)


def test_a_missing_rules_folder_holds_no_rules(tmp_path: Path) -> None:
    assert read_rules(tmp_path) == ()


def test_a_sub_folder_and_other_files_are_not_read(tmp_path: Path) -> None:
    put(tmp_path, "notes.txt", RULE.format(name="Text"))
    email = rules_dir(tmp_path) / "email"
    email.mkdir()
    (email / "alerts.yaml").write_text(RULE.format(name="Email"))
    (rules_dir(tmp_path) / "folder.yaml").mkdir()
    assert read_rules(tmp_path) == ()


@pytest.mark.skipif(sys.platform == "win32", reason="links need a privilege on Windows")
def test_a_link_is_not_read_even_to_a_rule_file(tmp_path: Path) -> None:
    outside = tmp_path / "outside.yaml"
    outside.write_text(RULE.format(name=MARK))
    os.symlink(outside, rules_dir(tmp_path) / "linked.yaml")
    assert read_rules(tmp_path) == ()


def test_a_fifo_is_not_read(tmp_path: Path) -> None:
    if sys.platform == "win32":
        pytest.skip(NO_FIFO)
    os.mkfifo(rules_dir(tmp_path) / "pipe.yaml")
    assert read_rules(tmp_path) == ()  # listed as no regular file: never opened, so nothing waits


def test_an_invalid_rule_is_listed_with_its_key(tmp_path: Path) -> None:
    put(tmp_path, "bad.yaml", "name: Bad\ncolumns: {amount: 2}\n")
    f = one(tmp_path)
    assert f.name == "Bad"
    assert isinstance(f.read, RuleInvalid)
    assert f.read.key == "columns.date"


@pytest.mark.parametrize(
    ("text", "why"),
    [
        (f"name: x\ncolumns: [{MARK}\n", "not_yaml"),  # a syntax error: the loader's message quotes the line
        (f"name: {MARK}\nname: again\n", "not_yaml"),  # a key twice
        (f"name: !!python/object/apply:os.system ['{MARK}']\n", "not_yaml"),  # an object tag
        # nesting deep enough to exhaust the loader's recursion
        pytest.param("a: " + "[" * 20000 + "\n", "not_yaml", id="20000-nested-lists-not_yaml"),
        (f"- {MARK}\n", "not_one_rule"),  # a list, not a mapping
        (f"name: a\n---\nname: {MARK}\n", "not_one_rule"),  # two documents
        ("? [1]\n: x\n", "not_one_rule"),  # a key that is not text
        (b"name: \xff\xfe" + MARK.encode() + b"\n", "not_yaml"),  # bytes that are not UTF-8
        ("", "not_one_rule"),  # empty
    ],
)
def test_a_file_that_is_no_rule_is_unusable_quoting_nothing_of_it(tmp_path: Path, text: str | bytes, why: str) -> None:
    put(tmp_path, "x.yaml", text)
    assert unusable(tmp_path).why == why


def test_a_not_yaml_reason_names_the_line_only(tmp_path: Path) -> None:
    put(tmp_path, "x.yaml", f"name: a\nname: {MARK}\n")
    assert unusable(tmp_path).message == "This rule file is not valid YAML (line 2)."


@pytest.mark.parametrize(
    ("line", "at"),
    [
        ("a: &MARK 1", 3),
        ("a: &MARK {k: 1}\nb: *MARK", 3),
        ("a: *MARK", 3),  # one that names nothing
        ("a: {<<: {MARK: 1}}", 3),
        ("<<: {MARK: 1}", 3),
        ("a: 1\nb: {c: [&MARK x]}", 4),
    ],
)
def test_a_rule_that_reuses_values_is_unusable_and_says_so(tmp_path: Path, line: str, at: int) -> None:
    put(tmp_path, "x.yaml", "name: A\ncolumns: {date: 1, amount: 2}\n" + line.replace("MARK", MARK) + "\n")
    found = unusable(tmp_path)
    assert (found.why, found.message) == (
        "shares_values",
        "This rule file reuses values with YAML's &name, *name or <<, which Finzytrack does not read: write each value "
        f"out (line {at}).",
    )


def test_texts_that_only_look_like_it_are_texts(tmp_path: Path) -> None:
    put(tmp_path, "x.yaml", "name: 'R&D *new* <<'\ncolumns: {date: 1, amount: 2}\n'<<': 1\n# &a *a\n")
    assert isinstance(one(tmp_path).read, RuleRead)


def test_nested_merges_are_refused_before_anything_is_built(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """V-1: 682 bytes of merges of merges took 21 s. Must not pass: one mapping built from such a file."""
    built: list[object] = []
    real: Any = vars(SafeConstructor)["flatten_mapping"]

    def counted(self: Any, node: Any) -> Any:
        built.append(node)
        return real(self, node)

    monkeypatch.setattr(SafeConstructor, "flatten_mapping", counted)
    merges = "".join(f"a{i}: &a{i} {{<<: [*a{i - 1}, *a{i - 1}]}}\n" for i in range(1, 5))
    put(tmp_path, "x.yaml", "name: A\ncolumns: {date: 1, amount: 2}\na0: &a0 {k: 1}\n" + merges)
    assert unusable(tmp_path).why == "shares_values"
    assert built == []
    put(tmp_path, "x.yaml", "name: A\ncolumns: {date: 1, amount: 2}\n")
    assert isinstance(one(tmp_path).read, RuleRead)
    assert built != []  # the count sees a file that is built


def test_two_files_with_one_name_are_both_unusable(tmp_path: Path) -> None:
    put(tmp_path, "one.yaml", RULE.format(name="Bank"))
    put(tmp_path, "two.yaml", RULE.format(name="Bank"))
    put(tmp_path, "three.yaml", RULE.format(name="Other"))
    files = read_rules(tmp_path)
    assert [(f.file, f.duplicate) for f in files] == [("one.yaml", True), ("three.yaml", False), ("two.yaml", True)]
    assert all(isinstance(f.read, RuleRead) for f in files)  # each kept, so the choice can say which name (F9)


@pytest.mark.skipif(sys.platform == "win32" or getattr(os, "geteuid", lambda: 0)() == 0, reason="file modes")
def test_a_file_that_cannot_be_opened_is_unusable(tmp_path: Path) -> None:
    path = put(tmp_path, "locked.yaml", RULE.format(name="Locked"))
    path.chmod(0)
    try:
        assert unusable(tmp_path).why == "unreadable"
    finally:
        path.chmod(0o600)


def test_a_fifo_put_in_place_after_the_listing_is_not_read(tmp_path: Path) -> None:
    """The file is read only when its open handle is a regular file (the listing's look can be raced)."""
    from app.importing.rules import store

    if sys.platform == "win32":
        pytest.skip(NO_FIFO)
    fifo = rules_dir(tmp_path) / "pipe.yaml"
    os.mkfifo(fifo)
    assert store._bytes(fifo) is None  # pyright: ignore[reportPrivateUsage]


@pytest.mark.skipif(sys.platform == "win32", reason="links need a privilege on Windows")
def test_a_link_put_in_place_after_the_listing_is_not_read(tmp_path: Path) -> None:
    """The open follows no final link (`O_NOFOLLOW`), so a link swapped in after the listing's look is not read."""
    from app.importing.rules import store

    outside = tmp_path / "outside.yaml"
    outside.write_text(RULE.format(name=MARK))
    link = rules_dir(tmp_path) / "linked.yaml"
    os.symlink(outside, link)
    assert store._bytes(link) is None  # pyright: ignore[reportPrivateUsage]


def test_a_rule_file_over_64_kib_is_unusable_quoting_nothing(tmp_path: Path) -> None:
    """S1509 RT-4: the loader costs about 4 s a megabyte on every call; a rule is a few hundred bytes."""
    put(tmp_path, "big.yaml", RULE.format(name="Big") + "# " + MARK * ((64 * 1024) // len(MARK)) + "\n")
    assert unusable(tmp_path).why == "too_large"


def test_a_rule_file_of_exactly_64_kib_reads(tmp_path: Path) -> None:
    text = RULE.format(name="Edge")
    put(tmp_path, "edge.yaml", text + "#" * (64 * 1024 - len(text) - 1) + "\n")
    assert isinstance(one(tmp_path).read, RuleRead)


@pytest.mark.parametrize("encoding", ["undefined", '"\\0"', '"\\ud800"'])
def test_a_rule_whose_encoding_python_refuses_is_invalid_never_raised(tmp_path: Path, encoding: str) -> None:
    """S1509 RT-1: one such 60-byte file made every tabular import answer INTERNAL."""
    put(tmp_path, "enc.yaml", RULE.format(name="Enc") + f"encoding: {encoding}\n")
    f = one(tmp_path)
    assert isinstance(f.read, RuleInvalid)
    assert f.read.key == "encoding"
