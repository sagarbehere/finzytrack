"""A visualization's own keys, as models (B-core B.1 "Visualizations", "Links", "Colours"; B.8; S2502, BC2).

Each of the six visualizations is a closed, strict model with v0.3's keys (inv 2.11-2.16) and the keys B-boards' seeds
add (B-boards B.8 items 6, 14, 18 (b), 22): kpi `links`, `noteField`, `noteTexts`; chart `emptyText`, `readoutLinks`,
`labelsWhereTheyFit` and a series link that may be a menu; pivot `tree`, `pin`, `columnFormat`, `rowTotalLink`,
`columnTotalLink` and `emptyText` (B-boards B.3's Year Summary seed). They are part of the format 3 document
(`app.recipes.format.v3.Widget`), so the generated schema states them; the catalog's `visualizations` entries carry
the same models' schemas (`app.recipes.catalog.registry`).

**Colours and options** (S2503, BC5): a colour setting is a `Colour` (B.1 "Colours", `app.recipes.format.options`), a
`{{theme.…}}` token in it checked by name in stage 3 (`app.recipes.core.references`); a chart's `options` is the
allow-list (`app.recipes.format.options`, B.6), its first series' `type` against `chartType` stage 4's, its texts
INV-09's scan's (stage 6, `app.recipes.core.scan`). A link's query keys per page are the catalog's (stage 4); its
tokens stage 3's.

**Unions** pick their branch by the value's own shape (`Discriminator`): a visualization by its `type`, a link by
whether it goes to a page or selects, a query value by whether it is text or `{"$kind": …}`, a series link by being
`null`, a menu or a link. Every branch's tag differs from every key, so an issue's place is never read through a tag
(`app.recipes.usecases.shape`).
"""

from __future__ import annotations

from typing import Annotated, Final, Literal, cast

from pydantic import BaseModel, Discriminator, Field, Tag

from app.domain.accounts import AccountKind
from app.recipes.core.limits import MAX_ENTRIES, MAX_KEYS
from app.recipes.format.apart import apart
from app.recipes.format.options import ChartOptions, Colour

__all__ = [
    "VISUALIZATIONS",
    "ChartType",
    "Format",
    "Kind",
    "Link",
    "Page",
    "Visualization",
]

Format = Literal[
    "currency",
    "percent",
    "number",
    "units",
    "compact",
    "signedCurrency",
    "date",
    "dateShort",
    "accountName",
    "accountName2",
    "monthShort",
]
"""The value formats (v0.3's ten, and `monthShort` for a pivot's month columns, B-boards B.8 item 22)."""
ChartType = Literal[
    "bar", "line", "pie", "area", "scatter", "treemap", "funnel", "gauge", "calendar", "sankey", "radar", "sunburst"
]
Page = Literal["transactions", "accounts", "dashboard"]
"""The pages a link may open (B.1 "Links"); each page's query keys are the catalog's."""
Kind = AccountKind
"""The canonical account kinds (ADR-0024; their one home in the sidecar is `app.domain.accounts`), the only names
`{"$kind": …}` takes (B-boards B.8 item 19 (a))."""

Text = Annotated[str, Field(min_length=1)]
Keys = Annotated[dict[str, str], Field(max_length=MAX_KEYS)]


class KindRef(BaseModel, extra="forbid", strict=True, frozen=True):
    """A link's account given as a kind's root: the window writes the kind's root account, or the kind (BC6d). Its
    shape is read here; that only a `transactions` link's `account` takes it is stage 4's, which knows the page's keys
    (`app.recipes.usecases.stage4`)."""

    kind: Kind = Field(alias="$kind")


def _query_value(value: object) -> str | None:
    if isinstance(value, str):
        return "text value"
    if isinstance(value, dict | KindRef) and (not isinstance(value, dict) or "$kind" in value):
        return "kind value"
    return None


QueryValue = Annotated[
    Annotated[str, Tag("text value")] | Annotated[KindRef, Tag("kind value")],
    Discriminator(
        _query_value,
        custom_error_type="query_value",
        custom_error_message='a link\'s value is text, or {"$kind": …} for an account',
    ),
]


class PageLink(BaseModel, extra="forbid", strict=True, frozen=True):
    """Opens a page with its query (`{{…}}` tokens filled from the clicked record)."""

    page: Page
    query: Annotated[dict[str, QueryValue], Field(max_length=MAX_KEYS)]


class SelectLink(BaseModel, extra="forbid", strict=True, frozen=True):
    """Sets the named parameters instead of opening a page (master-detail)."""

    select: Annotated[dict[str, str], Field(min_length=1, max_length=MAX_KEYS)]


def _link_kind(value: object) -> str | None:
    if isinstance(value, PageLink | SelectLink):
        return "page link" if isinstance(value, PageLink) else "select link"
    if not isinstance(value, dict):
        return None
    keys = cast("dict[str, object]", value)
    if ("page" in keys) == ("select" in keys):
        return None
    return "page link" if "page" in keys else "select link"


LINK_ERROR: Final = 'a link is {"page", "query"} or {"select"}, never both'
Link = Annotated[
    Annotated[PageLink, Tag("page link")] | Annotated[SelectLink, Tag("select link")],
    Discriminator(_link_kind, custom_error_type="link", custom_error_message=LINK_ERROR),
]


class MenuEntry(BaseModel, extra="forbid", strict=True, frozen=True):
    """One entry of a small menu of links."""

    label: Text
    link: Link


Menu = Annotated[list[MenuEntry], Field(max_length=MAX_ENTRIES)]


class SeriesMenu(BaseModel, extra="forbid", strict=True, frozen=True):
    """A series whose click offers a menu of links (B-boards B.8 item 6)."""

    links: Menu


def _series_link(value: object) -> str | None:
    if value is None:
        return "no link"
    if isinstance(value, SeriesMenu) or _has(value, "links"):
        return "series menu"
    return _link_kind(value)


def _has(value: object, key: str) -> bool:
    return isinstance(value, dict) and key in cast("dict[str, object]", value)


SeriesLink = Annotated[
    Annotated[None, Tag("no link")]
    | Annotated[PageLink, Tag("page link")]
    | Annotated[SelectLink, Tag("select link")]
    | Annotated[SeriesMenu, Tag("series menu")],
    Discriminator(
        _series_link,
        custom_error_type="series_link",
        custom_error_message='a series link is a link, null for none, or {"links": [{"label", "link"}]}',
    ),
]


class StatusColors(BaseModel, extra="forbid", strict=True, frozen=True):
    """The status colours of a budget bar or a pivot cell (each a colour or a theme token)."""

    under: Colour | None = None
    approaching: Colour | None = None
    exact: Colour | None = None
    over: Colour | None = None


class Kpi(BaseModel, extra="forbid", strict=True, frozen=True):
    """One figure, or one line per currency (inv 2.11; B-boards B.8 items 6, 14)."""

    type: Literal["kpi"]
    icon: str | None = None
    iconColor: Colour | None = None
    valueField: str | None = None
    format: Format | None = None
    showTrend: bool | None = None
    trendField: str | None = None
    multiCurrency: bool | None = None
    amountField: str | None = None
    currencyField: str | None = None
    colorBySign: bool | None = None
    secondaryField: str | None = None
    secondaryLabel: str | None = None
    emptyText: str | None = None
    clickLink: Link | None = None
    links: Menu | None = None
    noteField: str | None = None
    noteTexts: Keys | None = None


class Chart(BaseModel, extra="forbid", strict=True, frozen=True):
    """An ECharts chart (inv 2.12; B.1's `emptyText`; B-boards B.8 items 6, 18 (b), 22)."""

    type: Literal["chart"]
    chartType: ChartType
    options: Annotated[ChartOptions, apart(ChartOptions, entries=False)] | None = None
    clickLink: Link | None = None
    seriesClickLinks: Annotated[dict[str, SeriesLink], Field(max_length=MAX_KEYS)] | None = None
    seriesLabelFormat: Format | None = None
    yAxisLabelFormat: Format | None = None
    xAxisLabelFormat: Format | None = None
    emptyText: str | None = None
    readoutLinks: Menu | None = None
    labelsWhereTheyFit: bool | None = None


Align = Literal["left", "center", "right"]


class TableColumn(BaseModel, extra="forbid", strict=True, frozen=True):
    key: Text
    label: str
    format: Format | None = None
    align: Align | None = None
    currencyField: str | None = None
    link: Link | None = None


class Table(BaseModel, extra="forbid", strict=True, frozen=True):
    """Rows and columns (inv 2.13)."""

    type: Literal["table"]
    columns: Annotated[list[TableColumn], Field(max_length=MAX_ENTRIES)]
    emptyText: str | None = None


class Share(BaseModel, extra="forbid", strict=True, frozen=True):
    """A column of each row's share of its total or its parent, with a bar."""

    column: Text
    label: str | None = None
    base: Literal["total", "parent"] | None = None
    hidden: bool | None = None
    description: str | None = None


class TreeColumn(BaseModel, extra="forbid", strict=True, frozen=True):
    key: Text
    label: str
    format: Format | None = None
    align: Align | None = None
    currencyField: str | None = None
    aggregate: Literal["sum", "max", "min"] | None = None
    hidden: bool | None = None
    description: str | None = None
    leafOnly: bool | None = None


class TreeTable(BaseModel, extra="forbid", strict=True, frozen=True):
    """A tree of rows by a path such as an account (inv 2.14)."""

    type: Literal["tree-table"]
    pathField: Text
    separator: str | None = None
    skipLevels: Annotated[int, Field(ge=0)] | None = None
    groupBy: str | None = None
    label: str | None = None
    labelField: str | None = None
    link: Link | None = None
    expandDepth: Annotated[int, Field(ge=0)] | None = None
    foldSingleChildren: bool | None = None
    share: Share | None = None
    dimField: str | None = None
    columns: Annotated[list[TreeColumn], Field(max_length=MAX_ENTRIES)]
    emptyText: str | None = None


class PivotTree(BaseModel, extra="forbid", strict=True, frozen=True):
    """The pivot's rows as a tree (the `ledger` step's `tree` gives the rows; B-boards B.8 item 22)."""

    expandDepth: Annotated[int, Field(ge=0)] | None = None


class Pivot(BaseModel, extra="forbid", strict=True, frozen=True):
    """A pivot frame drawn as a table (inv 2.15; B-boards B.8 item 22)."""

    type: Literal["pivot"]
    rowHeader: str | None = None
    format: Format | None = None
    showRowTotals: bool | None = None
    showColumnTotals: bool | None = None
    colorByValue: bool | None = None
    warnAt: float | None = None
    colors: StatusColors | None = None
    valueLink: Link | None = None
    tree: PivotTree | None = None
    pin: Annotated[list[Literal["rowHeader", "rowTotal"]], Field(max_length=MAX_ENTRIES)] | None = None
    columnFormat: Format | None = None
    rowTotalLink: Link | None = None
    columnTotalLink: Link | None = None
    emptyText: str | None = None


class BudgetProgress(BaseModel, extra="forbid", strict=True, frozen=True):
    """One bar per budget row (inv 2.16)."""

    type: Literal["budget-progress"]
    accountField: str | None = None
    budgetField: str | None = None
    actualField: str | None = None
    remainingField: str | None = None
    pctUsedField: str | None = None
    currencyField: str | None = None
    directionField: str | None = None
    accountFormat: Format | None = None
    warnAt: float | None = None
    colors: StatusColors | None = None
    link: Link | None = None
    emptyText: str | None = None


VISUALIZATIONS: Final = (Kpi, Chart, Table, TreeTable, Pivot, BudgetProgress)
_TYPES: Final = frozenset({"kpi", "chart", "table", "tree-table", "pivot", "budget-progress"})


def _viz_type(value: object) -> str | None:
    kind = cast("dict[str, object]", value).get("type") if isinstance(value, dict) else getattr(value, "type", None)
    return f"{kind} viz" if isinstance(kind, str) and kind in _TYPES else None


VIZ_ERROR: Final = 'a visualization\'s "type" is "kpi", "chart", "table", "tree-table", "pivot" or "budget-progress"'
Visualization = Annotated[
    Annotated[Kpi, Tag("kpi viz")]
    | Annotated[Chart, Tag("chart viz")]
    | Annotated[Table, Tag("table viz")]
    | Annotated[TreeTable, Tag("tree-table viz")]
    | Annotated[Pivot, Tag("pivot viz")]
    | Annotated[BudgetProgress, Tag("budget-progress viz")],
    Discriminator(_viz_type, custom_error_type="viz_type", custom_error_message=VIZ_ERROR),
]
