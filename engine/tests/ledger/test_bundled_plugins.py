"""Which of Beancount's own plugins check that an account holds one commodity, or that every account is used (S3003;
I-investments [RR-T15]; owner, 2026-12-30, BL-3006: "Yes (recommended): it avoids suggesting something your own checks
would reject").

`investments.layouts` reads a ledger's `plugin` lines and says which of the two checks each runs
(`app.investments.layouts.CHECKS`). That a bundle runs them is a fact of Beancount's source, so it is pinned here
against the installed Beancount: a release that adds one of them to another plugin, or takes one out of `pedantic`,
fails this test, and `CHECKS` changes with it.
"""

from __future__ import annotations

import importlib
import pkgutil

import beancount.plugins
import pytest

pytestmark = pytest.mark.cap("CAP-INV-BRING-IN")

READ = {"validate_one_commodity": "one_commodity", "validate_unused_accounts": "no_unused"}


def test_the_plugins_that_run_the_two_checks() -> None:
    runs: dict[str, set[str]] = {}
    modules = [m.name for m in pkgutil.iter_modules(beancount.plugins.__path__) if not m.name.endswith("_test")]
    assert {"auto", "pedantic", "onecommodity", "nounused"} <= set(modules)
    for name in modules:
        module = importlib.import_module(f"beancount.plugins.{name}")
        # as the loader takes them: a function, or the name of one in the module (`combine_plugins` gives functions)
        names = {p if isinstance(p, str) else p.__name__ for p in getattr(module, "__plugins__", ())}
        if found := {READ[n] for n in names if n in READ}:
            runs[f"beancount.plugins.{name}"] = found
    assert runs == {
        "beancount.plugins.onecommodity": {"one_commodity"},
        "beancount.plugins.nounused": {"no_unused"},
        "beancount.plugins.pedantic": {"one_commodity", "no_unused"},
    }
