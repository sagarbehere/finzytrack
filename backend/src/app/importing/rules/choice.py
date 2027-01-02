"""Which rule reads a file (A-import Flow 1 step 2, IC1; B.2 `import.parse_file`'s `RULE_NONE_FITS` and
`RULE_SEVERAL_FIT`; S1509, BL-1500). Pure: the rule files already read (`app.importing.rules.store`), the file's own
name, and a way to read a rule's header lines from the file.

- **The rule the caller names** (`wanted`, a rule's `name`): that rule (`Chosen`); no file names it (`NamedUnknown`);
  it is not valid, or two files give that name (`NamedInvalid`, the key and why).
- **Otherwise, the rule that fits**: among the valid rules, those whose `match` fits; when a name two files give fits
  (a sync program's conflict copy), that name's refusal (`NamedInvalid`, key `name`: remove one copy), never "no rule
  fits" (S1509 verifier F9); else among the usable rules (valid, their name given by one file), those whose `match`
  fits the file (`app.importing.rules.model`, "Which files a rule fits"): its `file_name` patterns on the file's name
  (in any case), its `header` texts in one of its header lines (read by that rule: its encoding, separator and sheet;
  a rule that cannot read them, its encoding wrong or its sheet missing, does not fit). One fits: `Chosen`. None:
  `NoneFits`. Several: `SeveralFit` with their names, sorted: never a guess between two (owner's design, Flow 1:
  "2 rules fit this file. Choose one."). A rule with no `match` fits nothing by itself.

Cost: a rule's header lines are read only for a rule whose name patterns fit (or that states none), through the
caller's `HeaderLines` (`app.importing.statement_files.Headers`: read once per CSV encoding, or per sheet and
separator, and shared, at most 64 lines of 1,024 characters; the caller's stop check before each rule).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase

from app.importing.rules.model import RuleInvalid, RuleRead, TabularRule, folded_line
from app.importing.rules.store import DUPLICATE, RuleFile, Unusable

__all__ = ["Chosen", "HeaderLines", "NamedInvalid", "NamedUnknown", "NoneFits", "SeveralFit", "choose", "fits", "named"]

type HeaderLines = Callable[[TabularRule], Sequence[str] | None]
"""The rule's header lines of the file (its first `skip_lines_start`, at most 64: a CSV line as the file has it, a
sheet's row written with the rule's separator, its typed cells in neutral formats), or None when the rule cannot read
them."""


@dataclass(frozen=True, slots=True)
class Chosen:
    rule: TabularRule


@dataclass(frozen=True, slots=True)
class NoneFits:
    pass


@dataclass(frozen=True, slots=True)
class SeveralFit:
    rules: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class NamedUnknown:
    rule: str


@dataclass(frozen=True, slots=True)
class NamedInvalid:
    rule: str
    key: str
    why: str


type Choice = Chosen | NoneFits | SeveralFit | NamedUnknown | NamedInvalid


def fits(rule: TabularRule, name: str, header_lines: HeaderLines) -> bool:
    """Whether `rule`'s `match` fits the file named `name` (the module docstring)."""
    match = rule.match
    if match is None:
        return False
    folded = name.casefold()
    if match.file_names and not any(fnmatchcase(folded, pattern) for pattern in match.file_names):
        return False
    if not match.headers:
        return True
    lines = header_lines(rule)
    if lines is None:
        return False
    folded_lines = [folded_line(line) for line in lines]
    return any(text in line for text in match.headers for line in folded_lines)


def choose(files: Sequence[RuleFile], *, name: str, header_lines: HeaderLines, wanted: str | None) -> Choice:
    """The rule that reads the file (the module docstring)."""
    if wanted is not None:
        return _named(files, wanted)
    fitting = [f for f in files if isinstance(f.read, RuleRead) and fits(f.read.rule, name, header_lines)]
    twice = sorted({f.name for f in fitting if f.duplicate and f.name is not None})
    if twice:  # a name two files give fits: the truth, never "no rule fits" (S1509 verifier F9)
        return NamedInvalid(twice[0], "name", DUPLICATE)
    names = sorted(f.read.rule.name for f in fitting if isinstance(f.read, RuleRead))
    if not names:
        return NoneFits()
    if len(names) > 1:
        return SeveralFit(tuple(names))
    return next(Chosen(f.read.rule) for f in fitting if isinstance(f.read, RuleRead))


def named(files: Sequence[RuleFile], wanted: str) -> RuleFile | NamedUnknown | NamedInvalid:
    """The one file that gives the rule name `wanted`, whether or not its rule can be used."""
    found = [f for f in files if f.name == wanted]
    if not found:
        return NamedUnknown(wanted)
    if len(found) > 1:
        return NamedInvalid(wanted, "name", DUPLICATE)
    return found[0]


def _named(files: Sequence[RuleFile], wanted: str) -> Choice:
    file = named(files, wanted)
    if not isinstance(file, RuleFile):
        return file
    read = file.read
    match read:
        case RuleRead():
            return Chosen(read.rule)
        case RuleInvalid():
            return NamedInvalid(wanted, read.key, read.why)
        case Unusable():
            return NamedInvalid(wanted, "name", read.message)
