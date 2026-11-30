"""The names an engine decision carries are the protocol's own and fit the sidecar's decision log (S0192 round 1, F1).

Each reply's `decision {table, version, inputs, output}` (engine-jobs §12) is written by the sidecar's decision log
(`sched.input`), whose `name` kind writes a value as itself only when it is lower-case letter words joined by `_`, at
most 64 (`backend/src/app/platform/observability/redaction.py`, `NAME_TEXT`, `NAME_CAP`; ARCHITECTURE §6A.3); any
other text is written as its length. So a decision names a refusal as its protocol result does (`cache_on_share`,
never the kernel's `cache-on-share`), with one mapping per op (`opening.REFUSAL`, `rebuild.REFUSAL`,
`preview.LOAD_REASONS`). The value sets are read from the engine's own types (by behaviour: what each handler passes
to `decide`), so a new member that does not fit fails here.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import get_args

import pytest

from ledger_engine.ledger import contract, create, opening, overlay, preview, rebuild, save, writer
from ledger_engine.ledger.core import recovery
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.protocol import messages as m
from ledger_engine.protocol import opening as open_op
from ledger_engine.protocol import preview as preview_op
from ledger_engine.protocol import rebuild as rebuild_op

REDACTION = Path(__file__).resolve().parents[2] / "backend/src/app/platform/observability/redaction.py"
NAME = re.compile(r"[a-z]+(?:_[a-z]+)*")
CAP = 64
DIGITS: frozenset[str] = frozenset({"name_not_utf8", "not_utf8"})
"""Protocol names with a digit, which the `name` kind refuses: the sidecar writes them as their length (engine-jobs
§12 "Limit (decision log)"; S0192 round 1, F6)."""


def _literal(annotation: object) -> tuple[str, ...]:
    return get_args(getattr(annotation, "__value__", annotation))


def _outcomes(result: type[m.Message]) -> tuple[str, ...]:
    return _literal(result.model_fields["outcome"].annotation)


DECIDED: dict[str, tuple[str, ...]] = {
    # engine.open, engine.rebuild: inputs `refusal`, `publish`; output the outcome
    "open refusal": tuple(open_op.REFUSAL.values()),
    "rebuild refusal": tuple(rebuild_op.REFUSAL.values()),
    "publish": _literal(m.Publish),
    "open outcome": _outcomes(m.OpenResult),
    "rebuild outcome": _outcomes(m.RebuildResult),
    # engine.preview: inputs `step`, `reason`, `stale`; output the outcome
    "preview step": _literal(contract.Step),
    "preview load reason": tuple(preview_op.LOAD_REASONS.values()),
    "preview text reason": tuple(r.value for r in (*se.Reason, *sd.Reason)),
    "preview own reason": ("fault", "undecidable", "unknown_mutator"),
    "preview stale": _literal(m.PreviewStale),
    "preview outcome": _outcomes(m.PreviewResult),
    # engine.save: input `reason`; output the outcome; `save_outcome`'s `record`, output `facts`
    "save refused reason": _literal(save.RefusedReason),
    "save writer reason": tuple(r.value for r in writer.Reason),
    "save outcome": _outcomes(m.SaveResult),
    "record": _literal(m.RecordSeen),
    # engine.recovery: input `cause`; output the outcome
    "recovery cause": tuple(c.value for c in recovery.Cause),
    "recovery outcome": _outcomes(m.RecoverTryResult),
    # engine.create, engine.copy: input `reason`, `create_outcome`'s `manifest`; output the outcome
    "create reason": _literal(create.Reason),
    "manifest": _literal(m.CreateOutcomeResult.model_fields["manifest"].annotation),
    "create outcome": _outcomes(m.CreateResult),
    "facts": ("facts",),
}


def test_the_shape_is_the_sidecars_name_kind() -> None:
    text = REDACTION.read_text(encoding="utf-8")
    assert f'NAME_TEXT = re.compile(r"{NAME.pattern}")' in text
    assert f"NAME_CAP = {CAP}" in text


def test_every_value_set_is_read_and_holds_members() -> None:
    assert all(DECIDED.values()), [k for k, v in DECIDED.items() if not v]
    assert sum(len(v) for v in DECIDED.values()) > 150  # non-vacuous: the sets were read


@pytest.mark.parametrize("which", sorted(DECIDED))
def test_every_name_a_decision_carries_fits_the_logs_name_kind(which: str) -> None:
    """Must not pass: a decision names a value the sidecar's log writes only as its length (a hyphen, a capital,
    a digit, over 64), other than the stated digit names."""
    misfits = {v for v in DECIDED[which] if not (NAME.fullmatch(v) and len(v) <= CAP)}
    assert misfits <= DIGITS, misfits


def test_the_digit_names_are_still_the_protocols() -> None:
    """The stated limit names only names the engine still sends (a stale entry would hide a new one)."""
    every = {v for vs in DECIDED.values() for v in vs}
    assert every >= DIGITS


def test_each_mapping_covers_its_kernel_names() -> None:
    """Every kernel refusal has its protocol name (a missing one would raise `KeyError` at the decision)."""
    assert set(open_op.REFUSAL) == set(_literal(opening.Refusal))
    assert set(rebuild_op.REFUSAL) == {x for a in _literal(rebuild.Refusal) for x in (_literal(a) or (a,))}
    assert set(preview_op.LOAD_REASONS) == set(_literal(overlay.RefusalReason))


def test_a_preview_load_refusal_is_answered_and_decided_by_its_protocol_name() -> None:
    """Must not pass: the answer's `reason` (which the decision's `reason` input is) is the kernel's hyphenated name."""
    for kernel, name in preview_op.LOAD_REASONS.items():
        out = preview_op.result_of(preview.Answer("refused", refused=contract.Refused("load", kernel, None, "d")))
        assert out.reason == name
    out = preview_op.result_of(preview.Answer("refused", refused=contract.Refused("apply", "not_utf8", None, "d")))
    assert out.reason == "not_utf8"  # a text step's reason is its own name
