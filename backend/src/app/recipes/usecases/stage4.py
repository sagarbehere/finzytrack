"""The checker's stage 4: what a recipe names from the catalog (B-core B.3 stage 4; S2502, BC2).

Every `fn` step's function exists (`UNKNOWN_NAME`, with its near-miss among the functions that run); a dropped one is
an error naming what to use (`DROPPED`), a deprecated one a warning (`DEPRECATED`) that still has its arguments
checked; a function's `args` are read with its model (`app.recipes.catalog.args`: unknown, missing and wrong arguments
located, each unknown one with its near-miss) and its `inputs` are as many as it reads. Every generator object
(`{"$gen": …}`) of a parameter names a generator, of the kind its place takes (a value in `default`, a list in
`options`), with its arguments read by its model. Every `optionsFrom` names a source. Every link to a page takes that
page's query keys (the `transactions` page the Transactions URL's names, `dashboard` its `tab`), and only a
`transactions` link's `account` takes `{"$kind": …}` (S2502 V1; a key the page lacks is already its own issue). A
`ledger` step's spec is read with its model (`app.recipes.catalog.ledger`), and each measure and dimension it names is
the catalog's (S2522, BC12a); where it looks for a text, a whole-value token names no parameter that is a number (or a
yes/no, but for metadata), since such a token keeps its type (S2533 V6). Each type in an `sql` or `bql` step's
`columns` is one of the run's
(`app.recipes.core.frames.column_type`, S2514). A chart's first series, when it states a series type ECharts has, is
the type its `chartType` draws (B.1: "the first series may not contradict `chartType`";
`app.recipes.format.options.series_type`; S2503, BC5); later series and a first series with no `type` are not judged.
The visualizations' own keys, chart types and formats are the models' (stage 2), theme colours stage 3's
(`app.recipes.core.references`), with the catalog's names.

Like stage 3, it reads the parsed document as plain JSON and passes over what has the wrong shape (stage 2 reports it),
within the count limits (`app.recipes.core.limits`, which count what this stage reads entry by entry). Nothing is kept:
each issue goes to `add`.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from functools import partial
from typing import Final, cast, get_args

from pydantic import BaseModel

from app.recipes.catalog.args import page_query
from app.recipes.catalog.ledger import LedgerSpec
from app.recipes.catalog.registry import Catalog
from app.recipes.core.frames import TYPE_WORDS, Stated, column_type
from app.recipes.core.issues import Code, Each, Issue, Parts, Words, issue, plainly
from app.recipes.core.links import links
from app.recipes.core.nearmiss import near_miss
from app.recipes.core.plan import dimension, ledger_names
from app.recipes.core.tokens import TOKEN, inner, param_name
from app.recipes.format.options import SeriesType, series_type
from app.recipes.format.viz import ChartType
from app.recipes.usecases.shape import Reader

__all__ = ["stage4"]

type Add = Callable[[Issue], None]


def stage4(doc: Mapping[str, object], add: Add, cat: Catalog, each: Each = plainly) -> None:
    """Stage 4's issues for a parsed version 3 document (the module's docstring), each given to `add`."""
    check = _Stage4(add, cat)
    for i, param in _dicts(doc.get("params")):
        each(("params", i), partial(check.param, param, ("params", i)))
    types = _types(doc)
    for i, step in _dicts(doc.get("steps")):
        each(("steps", i), partial(check.step, step, ("steps", i), types))
    for i, widget in _dicts(doc.get("widgets")):
        each(("widgets", i), partial(check.widget, widget, ("widgets", i), types))


def _dicts(value: object) -> list[tuple[int, dict[str, object]]]:
    if not isinstance(value, list):
        return []
    return [(i, cast("dict[str, object]", v)) for i, v in enumerate(cast("list[object]", value)) if isinstance(v, dict)]


def _types(holder: Mapping[str, object]) -> dict[object, object]:
    """The stated type of each parameter of a dashboard or a card, by its name."""
    return {str(param["name"]): param.get("type") for _, param in _dicts(holder.get("params")) if "name" in param}


class _Stage4:
    def __init__(self, add: Add, cat: Catalog) -> None:
        self.add = add
        self.cat = cat
        self.reader = Reader(add)

    def widget(self, widget: dict[str, object], at: Parts, types: Mapping[object, object]) -> None:
        own = {**types, **_types(widget)}
        for i, param in _dicts(widget.get("params")):
            self.param(param, (*at, "params", i))
        for i, step in _dicts(widget.get("steps")):
            self.step(step, (*at, "steps", i), own)
        self.links(widget.get("visualization"), (*at, "visualization"))
        self.first_series(widget.get("visualization"), (*at, "visualization"))

    def step(self, step: dict[str, object], at: Parts, types: Mapping[object, object]) -> None:
        name = step.get("fn")
        if step.get("kind") == "fn" and isinstance(name, str):
            self.function(name, step, at)
        if step.get("kind") == "ledger" and isinstance(step.get("ledger"), dict):
            self.ledger(cast("dict[str, object]", step["ledger"]), (*at, "ledger"), types)
        columns = step.get("columns")
        if step.get("kind") in ("sql", "bql") and isinstance(columns, dict):
            for key, said in cast("dict[str, object]", columns).items():
                if _texts(said) and column_type(cast("Stated", said)) is None:
                    self.add(issue(Code.BAD_VALUE, (*at, "columns", key), rule=Words(TYPE_WORDS)))

    def function(self, name: str, step: dict[str, object], at: Parts) -> None:
        entry = self.cat.entry("functions", name)
        if entry is None:
            running = [e.name for e in self.cat.section("functions") if e.status != "dropped"]
            found = issue(
                Code.UNKNOWN_NAME, (*at, "fn"), suggestion=near_miss(name, running), name=name, what="function"
            )
            self.add(found)
            return
        if entry.status == "dropped":
            self.add(issue(Code.DROPPED, (*at, "fn"), name=name, instead=entry.replaced_by or ""))
            return
        if entry.status == "deprecated":
            self.add(issue(Code.DEPRECATED, (*at, "fn"), name=name, instead=entry.replaced_by or ""))
        given = step.get("args")
        args: object = {} if given is None else given  # no arguments: the required ones are missing
        if entry.model is not None and isinstance(args, dict):
            self.reader.read(entry.model, cast("dict[str, object]", args), (*at, "args"))
        inputs = step.get("inputs")
        count = len(cast("list[object]", inputs)) if isinstance(inputs, list) else 0
        wanted = len(entry.inputs)
        if count != wanted and (isinstance(inputs, list) or inputs is None):
            if inputs is None:
                self.add(issue(Code.MISSING_KEY, (*at, "inputs"), key="inputs"))
            else:
                reads = "no input; it reads the ledger" if wanted == 0 else f"{wanted} input{'s' if wanted > 1 else ''}"
                self.add(issue(Code.BAD_VALUE, (*at, "inputs"), rule=f'"{name}" reads {reads}'))

    def ledger(self, spec: dict[str, object], at: Parts, types: Mapping[object, object]) -> None:
        self.reader.read(LedgerSpec, spec, at)
        for where, text, takes_yes in _filter_texts(spec):
            name = param_name(inner(text)) if TOKEN.fullmatch(text) else None
            gives = types.get(name) if name is not None else None
            if gives == "number" or (gives == "boolean" and not takes_yes):
                rule = f"it should be text, and the parameter it names is a {gives}: a whole {{{{…}}}} keeps its type"
                self.add(issue(Code.BAD_VALUE, (*at, *where), rule=Words(rule)))
        for where, section, name in ledger_names(spec):
            if name and self.cat.entry(section, dimension(name) if section == "dimensions" else name) is None:
                known = [e.name for e in self.cat.section(section)]
                what = section.removesuffix("s")
                found = issue(Code.UNKNOWN_NAME, (*at, *where), suggestion=near_miss(name, known), name=name, what=what)
                self.add(found)

    def param(self, param: dict[str, object], at: Parts) -> None:
        for key, gives in (("default", "value"), ("options", "options")):
            gen = param.get(key)
            if isinstance(gen, dict) and isinstance(cast("dict[str, object]", gen).get("$gen"), str):
                self.generator(cast("dict[str, object]", gen), (*at, key), gives)
        source = param.get("optionsFrom")
        if isinstance(source, str) and self.cat.entry("sources", source) is None:
            names = [e.name for e in self.cat.section("sources")]
            found = issue(
                Code.UNKNOWN_NAME,
                (*at, "optionsFrom"),
                suggestion=near_miss(source, names),
                name=source,
                what="source of options",
            )
            self.add(found)

    def generator(self, gen: dict[str, object], at: Parts, gives: str) -> None:
        name = cast("str", gen["$gen"])
        entry = self.cat.entry("generators", name)
        if entry is None:
            names = [e.name for e in self.cat.section("generators")]
            found = issue(
                Code.UNKNOWN_NAME, (*at, "$gen"), suggestion=near_miss(name, names), name=name, what="generator"
            )
            self.add(found)
            return
        if entry.output != gives:
            rule = (
                f'"{name}" gives a list of options, which goes in "options"'
                if gives == "value"
                else f'"{name}" gives one value, which goes in "default"'
            )
            self.add(issue(Code.BAD_VALUE, (*at, "$gen"), rule=rule))
        if entry.model is not None:
            self.reader.read(entry.model, gen, at)

    def links(self, viz: object, at: Parts) -> None:
        for where, link in links(viz, at):
            page, query = link.get("page"), link.get("query")
            model = page_query(page) if isinstance(page, str) else None
            if model is not None and isinstance(query, dict) and "select" not in link:
                query = cast("dict[str, object]", query)
                self.reader.read(model, query, (*where, "query"))
                for key, value in query.items():
                    if _has_kind(value) and (page, key) != KIND_KEY and _takes(model, key):
                        self.add(issue(Code.BAD_VALUE, (*where, "query", key), rule=KIND_RULE))

    def first_series(self, viz: object, at: Parts) -> None:
        """A chart's first series against its `chartType` (the module's docstring)."""
        if not isinstance(viz, dict):
            return
        chart = cast("dict[str, object]", viz)
        if chart.get("type") != "chart":
            return
        chart_type, options = chart.get("chartType"), chart.get("options")
        series = cast("dict[str, object]", options).get("series") if isinstance(options, dict) else None
        first = cast("list[object]", series)[0] if isinstance(series, list) and series else None
        kind = cast("dict[str, object]", first).get("type") if isinstance(first, dict) else None
        if chart_type not in get_args(ChartType) or kind not in get_args(SeriesType):
            return
        if kind != (want := series_type(cast("str", chart_type))):
            rule = f'the first series of a "{chart_type}" chart has the type "{want}"'
            self.add(issue(Code.BAD_VALUE, (*at, "options", "series", 0, "type"), rule=rule))


KIND_KEY: Final = ("transactions", "account")
"""The one query key that takes `{"$kind": …}` (B.1 "Templates"; B-boards B.8 item 19 (a): the link builder writes the
kind's root as the Transactions URL's `account`, or `accountType` when it has several)."""
KIND_RULE: Final = '{"$kind": …} stands only for a "transactions" link\'s "account"'


def _filter_texts(spec: Mapping[str, object]) -> Iterator[tuple[Parts, str, bool]]:
    """The texts a `ledger` spec looks for, each with its place, and whether a yes or no may stand there."""
    for holder in ("where", "accounts"):
        held = spec.get(holder)
        for key, value in cast("dict[str, object]", held).items() if isinstance(held, dict) else ():
            if holder == "where" and isinstance(value, str):
                yield (holder, key), value, False
            for name, asked in (
                cast("dict[str, object]", value).items() if key == "meta" and isinstance(value, dict) else ()
            ):
                if isinstance(asked, str):
                    yield (holder, key, name), asked, True
                for i, one in enumerate(cast("list[object]", asked)) if isinstance(asked, list) else ():
                    if isinstance(one, str):
                        yield (holder, key, name, i), one, True


def _takes(model: type[BaseModel], key: str) -> bool:
    if model.model_config.get("extra") == "allow":
        return True
    return any((one.alias or name) == key for name, one in model.model_fields.items())


def _has_kind(value: object) -> bool:
    return isinstance(value, dict) and "$kind" in cast("dict[str, object]", value)


def _texts(value: object) -> bool:
    """Whether `value` is of the shape a column's type has (another shape is stage 2's to say)."""
    return isinstance(value, str) or (
        isinstance(value, list) and all(isinstance(one, str) for one in cast("list[object]", value))
    )
