"""Typed reads of the mirror for the app's own use cases (ARCHITECTURE.md §2.2, §9.1; ADR-0011, ADR-0015).

The app's SQL is fixed text over the base tables (`m_*`, `design/specs/mirror/README.md` "Three layers"), run on a
read-only connection (`files.open_mirror`); user SQL never comes here (`query.QueryRunner`). Each read opens and
closes its own connection: nothing stays resident (INV-10) and no read loads the ledger (ADR-0011). Text that came
from the ledger is `UntrustedText` (INV-09: data, never markup). A file that is not a readable mirror, or a row that
is not of its column's kind, is `MirrorUnavailable` (EP-13). So is SQLite out of its heap: SQLite's hard heap limit
is process-wide and the user queries running at the same moment share it (`query.QueryLimits`), so even `info()`,
which feeds every envelope's `ledger_version`, can come back `MirrorUnavailable("out_of_memory")`: the caller answers
"try again" and never rebuilds for it (BL-0128).

The first reads are the ones the open needs: the mirror's own facts (`info`: its `ledger_version` for the envelope,
§9.1 step 4, and whether the build was complete) and the load's errors (`ledger_errors`: the notice of
CAP-NOTIFY-SERVER, M2).

A request's reader reads the generation it pinned (`files.pin`, publish.md §7; S0087): the path it is given, for the
request's whole life.
Whether a generation is fresh (its fingerprint against the disk, its `export_version`, `engine_build` and `as_of`) is
the engine's check (`ledger_engine.mirror.publish.fresh`, publish.md §8; the sidecar never reads the ledger): the
rebuild uses it since S0087, the open since S0088 (BL-0152), and the focus check's rebuild since S0205 (BL-0215;
`workspace.version`, `GET /api/w/{ws}/ops/workspace.version`).
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final, LiteralString, TypeGuard

from app.domain import booking
from app.domain.balances import HeldAt, PostingAmount
from app.domain.investments.lots import AtCost
from app.domain.prices import PriceIndex
from app.domain.text import UntrustedText
from app.mirror import listing, past
from app.mirror.files import (
    OUT_OF_MEMORY,
    MirrorInfo,
    MirrorUnavailable,
    NotAMirrorError,
    OpenMirror,
    absolute,
    app_read_outcome,
    open_mirror,
    require_table,
)
from app.mirror.listing import (
    AccountDetail,
    AccountRow,
    Assertion,
    DirectiveList,
    Holding,
    Listed,
    Sort,
    Step,
    TxnFilter,
    TxnPage,
)
from app.mirror.prices import price_index

__all__ = ["LedgerError", "LedgerErrors", "MirrorInfo", "Reader"]

ERROR_COUNT_SQL: Final[LiteralString] = "SELECT COUNT(*) FROM m_ledger_errors"
ERRORS_SQL: Final[LiteralString] = (
    "SELECT id, source_file, line_number, message, error_type FROM m_ledger_errors ORDER BY id LIMIT ?"
)
MAX_LIMIT: Final = 2**63 - 1  # SQLite's largest integer: a larger limit cannot be bound
BOOKING_OPTION_SQL: Final[LiteralString] = "SELECT value_json FROM m_ledger_options WHERE key = 'booking_method'"
BOOKING_ENUM: Final = "Booking."
"""How the build writes Beancount's `Booking` in an option row: Python's text of the enum member, `"Booking.FIFO"`
(`ledger_engine.mirror.core.rows.json_value`; the mirror surface's `ledger_options.value_json`)."""


@dataclass(frozen=True, slots=True)
class LedgerError:
    """One error of the load (`ledger_errors`): a parser, booking, validation or plugin error. `line_number` and
    `source_file` are None when Beancount gives none. `source_file` is the path the build wrote (an include's name
    is ledger text, so it is `UntrustedText` too). The entry the error is about is not read (S1022): no caller shows
    it, and one entry with an error on each of its k postings would be read k times."""

    id: int
    source_file: UntrustedText | None
    line_number: int | None
    message: UntrustedText
    error_type: str


@dataclass(frozen=True, slots=True)
class LedgerErrors:
    """The first errors, in the load's order, and how many there are in all."""

    total: int
    errors: tuple[LedgerError, ...]


class Reader:
    """Reads one mirror file. Holds only its path."""

    __slots__ = ("_path",)

    def __init__(self, path: str) -> None:
        absolute(path)
        self._path = path

    def info(self) -> MirrorInfo | MirrorUnavailable:
        """The mirror's own facts, as checked by the open (`files.read_info`). `MirrorUnavailable("out_of_memory")`
        when SQLite's shared heap is used up at that moment (module docstring)."""
        return self._read(lambda mirror: mirror.info)

    def ledger_errors(self, limit: int) -> LedgerErrors | MirrorUnavailable:
        """The first `limit` errors of the load, in its order, with the total. A limit outside 1 to 2**63 - 1 is a
        caller error (`ValueError`)."""
        if not 0 < limit <= MAX_LIMIT:
            msg = f"limit must be between 1 and {MAX_LIMIT}, not {limit}"
            raise ValueError(msg)
        return self._read(lambda mirror: _errors(mirror.con, limit))

    def list_transactions(
        self,
        f: TxnFilter,
        sort: Sort,
        descending: bool,
        step: Step | None,
        limit: int,
        *,
        balances_of: tuple[str, bool] | None = None,
    ) -> tuple[TxnPage, int, dict[int, tuple[Holding, ...]]] | MirrorUnavailable:
        """A page of the transactions `f` selects (`listing.transactions_page`), how many it selects and, when
        `balances_of` names an account (and whether its sub-accounts count), its balance after each of the page's
        postings in it (`listing.balances_after`, S0319), read on one connection to this one file."""

        def read(m: OpenMirror) -> tuple[TxnPage, int, dict[int, tuple[Holding, ...]]]:
            page = listing.transactions_page(m.con, f, sort, descending, step, limit)
            count = listing.transaction_count(m.con, f)
            if balances_of is None:
                return page, count, {}
            postings = [p for row in page.rows for p in row.postings]
            return page, count, listing.balances_after(m.con, balances_of[0], balances_of[1], postings)

        return self._read(read)

    def posting_amounts(
        self, f: TxnFilter, account: str | None, subtree: bool
    ) -> tuple[tuple[PostingAmount, ...], tuple[PostingAmount, ...] | None, int, int] | MirrorUnavailable:
        """What `transactions.totals` sums (`listing.posting_amounts`): every posting of the selected transactions,
        those in `account` when one is given (else None), how many transactions are selected, and how many of them
        the mirror marks unbalanced."""
        return self._read(
            lambda m: (
                listing.posting_amounts(m.con, f, None, subtree=False),
                None if account is None else listing.posting_amounts(m.con, f, account, subtree=subtree),
                listing.transaction_count(m.con, f),
                listing.unbalanced_count(m.con, f),
            )
        )

    def list_accounts(
        self, step: Step | None, limit: int, text: str | None = None
    ) -> tuple[tuple[AccountRow, ...], bool, bool, dict[str, Listed]] | MirrorUnavailable:
        """A page of the declared accounts and their undeclared parents, in one name order, only those `text` finds
        when it is given (`listing.accounts_page`; S0243, S0325), with each row's currencies, last line and bank ids
        (`listing.listed`), read on one connection to this one file."""

        def read(m: OpenMirror) -> tuple[tuple[AccountRow, ...], bool, bool, dict[str, Listed]]:
            rows, before, after = listing.accounts_page(m.con, step, limit, text)
            return rows, before, after, listing.listed(m.con, rows)

        return self._read(read)

    def account_detail(
        self, name: str, steps: Mapping[DirectiveList, Step | None], limit: int
    ) -> AccountDetail | MirrorUnavailable | None:
        """Everything `accounts.get` answers about the account `name` (`listing.account_detail`; S0325), read on one
        connection to this one file; None when the ledger has no such name."""
        return self._read(lambda m: listing.account_detail(m.con, name, steps, limit))

    def balance_page(
        self, step: Step | None, limit: int, end: str, start: str | None
    ) -> listing.BalancePage | MirrorUnavailable:
        """A page of `accounts.list`'s names with the running sums `accounts.balances` computes it from, at the end of
        `end` and before `start` (`listing.balance_page`; S0324), read on one connection to this one file."""
        return self._read(lambda m: listing.balance_page(m.con, step, limit, end, start))

    def mark_page(
        self, step: Step | None, limit: int, *, account: str | None, subtree: bool, cut: str | None, end: str | None
    ) -> listing.MarkPage | MirrorUnavailable | None:
        """A page of the accounts with balance checks, with what `reconcile.status` makes their marks from
        (`listing.mark_page`; S0328), read on one connection to this one file; None when `account` names no account
        of the ledger."""
        return self._read(
            lambda m: listing.mark_page(m.con, step, limit, account=account, subtree=subtree, cut=cut, end=end)
        )

    def check_facts(self, account: str, codes: Sequence[str], date: str) -> listing.CheckFacts | MirrorUnavailable:
        """What a new balance check of `codes` on `account` dated `date` is checked against (`listing.check_facts`;
        S2000), read on one connection to this one file."""
        return self._read(lambda m: listing.check_facts(m.con, account, codes, date))

    def commodities_page(
        self, after: tuple[str, int] | None, limit: int
    ) -> tuple[tuple[tuple[str, int], ...], bool] | MirrorUnavailable:
        """A page of the ledger's commodities by code (`listing.commodities_page`; S1055), read on one connection to
        this one file."""
        return self._read(lambda m: listing.commodities_page(m.con, after, limit))

    def check_targets(
        self, account: str, date: str, digest: str
    ) -> tuple[listing.CheckTarget, ...] | MirrorUnavailable:
        """The balance checks a reference names, each with the pads Beancount paired with it (`listing.check_targets`;
        S2006)."""
        return self._read(lambda m: listing.check_targets(m.con, account, date, digest))

    def padding_of(self, account: str) -> frozenset[listing.PaddingEntry] | MirrorUnavailable:
        """Every padding entry of a pad on `account` or an account above it (`listing.padding_of`; S2006)."""
        return self._read(lambda m: listing.padding_of(m.con, account))

    def pad_count(self, account: str, date: str, source: str) -> int | MirrorUnavailable:
        """How many pads of `account` have this date and source (`listing.pad_count`; S2006 fix round 2)."""
        return self._read(lambda m: listing.pad_count(m.con, account, date, source))

    def currency_marks(self, codes: Sequence[str] | None) -> dict[str, bool] | MirrorUnavailable:
        """The mirror's `is_currency` mark of each of `codes` it has a row for (`listing.currency_marks`; S2000)."""
        return self._read(lambda m: listing.currency_marks(m.con, codes))

    def referenced(
        self, refs: Sequence[tuple[str, str]]
    ) -> dict[tuple[str, str], tuple[listing.TransactionRow, ...]] | MirrorUnavailable:
        """The transactions each `(id, content_hash)` reference names, with their metadata (`listing.referenced`;
        S1013)."""
        return self._read(lambda m: listing.referenced(m.con, refs))

    def of_targets(
        self, f: listing.TxnFilter, refs: Sequence[tuple[str, str]]
    ) -> tuple[tuple[listing.TransactionRow, bool], ...] | MirrorUnavailable:
        """Each transaction the references name, with whether `f` selects it (`listing.of_targets`; S1067)."""
        return self._read(lambda m: listing.of_targets(m.con, f, refs))

    def known_accounts(self, names: Sequence[str]) -> frozenset[str] | MirrorUnavailable:
        """Which of `names` the ledger declares, compared exactly (`listing.known_accounts`; INV-15)."""
        return self._read(lambda m: listing.known_accounts(m.con, names))

    def account_kinds(self, names: Sequence[str]) -> dict[str, str] | MirrorUnavailable:
        """The canonical kind of each of `names` the ledger has (`listing.account_kinds`; S0256)."""
        return self._read(lambda m: listing.account_kinds(m.con, names))

    def in_subtree(self, account: str, names: Sequence[str]) -> frozenset[str] | MirrorUnavailable:
        """Which of `names` are `account` or below it (`listing.in_subtree`, the transaction filter's subtree test;
        S0250)."""
        return self._read(lambda m: listing.in_subtree(m.con, account, names))

    def lot_postings(
        self, day: date, commodity: str | None = None, account: str | None = None
    ) -> tuple[AtCost, ...] | MirrorUnavailable:
        """The booked postings at cost on or before `day`, in the load's order (`listing.lot_postings`), which
        `app.domain.investments.lots.lots_of` folds into that day's lots (S3000; I-investments D1, [T5])."""
        return self._read(lambda m: listing.lot_postings(m.con, day, commodity, account))

    def holdings(
        self, day: date, choose: Callable[[listing.HoldingsFacts], Sequence[str]], commodity: str | None = None
    ) -> tuple[listing.HoldingsFacts, tuple[AtCost, ...]] | MirrorUnavailable:
        """S3001 (I-investments D2): the facts that decide which Assets accounts are investments
        (`listing.holdings_facts`) and every posting on or before `day` of the accounts `choose` picks from them
        (`listing.unit_postings`, `commodity` narrowing them), both read on one connection to one generation."""

        def read(m: OpenMirror) -> tuple[listing.HoldingsFacts, tuple[AtCost, ...]]:
            facts = listing.holdings_facts(m.con)
            return facts, listing.unit_postings(m.con, day, choose(facts), commodity)

        return self._read(read)

    def layouts(
        self, choose: Callable[[listing.HoldingsFacts], Sequence[tuple[str, str]]]
    ) -> listing.LayoutRows | MirrorUnavailable:
        """S3003 (I-investments D3): the facts of `holdings`, the exchanges among the (account, commodity)
        pairs `choose` picks from them,
        and the ledger's plugin lines, all read on one connection to one generation."""

        def read(m: OpenMirror) -> listing.LayoutRows:
            facts = listing.holdings_facts(m.con)
            return listing.LayoutRows(facts, listing.exchanges(m.con, choose(facts)), listing.plugin_lines(m.con))

        return self._read(read)

    def last_prices(self, commodity: str, day: date, limit: int) -> tuple[listing.PriceRow, ...] | MirrorUnavailable:
        """The newest `limit` price lines of `commodity` on or before `day` (`listing.last_prices`; S3001)."""
        return self._read(lambda m: listing.last_prices(m.con, commodity, day, limit))

    def passed_assertions(self, candidates: Sequence[Assertion]) -> frozenset[Assertion] | MirrorUnavailable:
        """Which of `candidates` stand in this generation and passed its load (`listing.passed_assertions`; S0239)."""
        return self._read(lambda m: listing.passed_assertions(m.con, candidates))

    def choices(self) -> listing.Choices | MirrorUnavailable:
        """What the ledger offers a dashboard's parameters and links (`listing.choices`; S2513), read on one connection
        to this one file."""
        return self._read(lambda m: listing.choices(m.con))

    def anchor_facts(self, name: str) -> listing.AnchorFacts | MirrorUnavailable | None:
        """The declared account `name` as an import's anchor check reads it (`listing.anchor_facts`; S1500)."""
        return self._read(lambda m: listing.anchor_facts(m.con, name))

    def knows_currency(self, code: str) -> bool | MirrorUnavailable:
        """Whether the ledger states the code `code`, exactly (`listing.knows_currency`; S1520)."""
        return self._read(lambda m: listing.knows_currency(m.con, code))

    def accounts_holding_ofx_id(self, account_id: str) -> tuple[str, ...] | MirrorUnavailable:
        """The declared accounts whose `ofx-bank-id` holds `account_id` (`listing.accounts_holding_ofx_id`; S1500)."""
        return self._read(lambda m: listing.accounts_holding_ofx_id(m.con, account_id))

    def last_posting_date(self, account: str) -> str | MirrorUnavailable | None:
        """The latest date of a posting on exactly `account` (`listing.last_posting_date`; A-import D3; S1500)."""
        return self._read(lambda m: listing.last_posting_date(m.con, account))

    def match_candidates(
        self, account: str, currency: str, windows: Sequence[tuple[str, str]]
    ) -> list[listing.MatchRow] | MirrorUnavailable:
        """The postings the import matcher may match on `account` within `windows` (`listing.match_candidates`;
        A-import I5; S1510)."""
        return self._read(lambda m: listing.match_candidates(m.con, account, currency, windows))

    def past_categories(
        self,
    ) -> tuple[tuple[past.TwoSided | past.Unclear, ...], tuple[past.DeclaredAccount, ...]] | MirrorUnavailable:
        """What the categorizer learns from (`past.past_transactions`; S1514) and every declared account, read on one
        connection to this one file."""
        return self._read(lambda m: (past.past_transactions(m.con), past.declared_accounts(m.con)))

    def booking_method(self) -> str | MirrorUnavailable:
        """The ledger's `option "booking_method"` as Beancount loaded it (its default, STRICT, when the ledger sets
        none): the name of one of `app.domain.booking.METHODS` (S0327). A row missing, repeated or of another form is
        not the build's (`MirrorUnavailable`), never a guessed default."""
        return self._read(lambda m: _booking_method(m.con))

    def measured_accounts(self) -> listing.MeasuredAccounts | MirrorUnavailable:
        """The ledger's accounts as the dashboards' measures read them (`listing.measured_accounts`; S2522)."""
        return self._read(lambda m: listing.measured_accounts(m.con))

    def dated_amounts(
        self,
        accounts: Sequence[str],
        start: str,
        end: str,
        only: listing.TxnFilter | None = None,
        facts: listing.Facts | None = None,
        look: Callable[[], None] | None = None,
    ) -> tuple[listing.DatedAmount, ...] | MirrorUnavailable:
        """The postings of exactly `accounts` from `start` to `end` that `only` takes, with their `facts`
        (`listing.dated_amounts`; S2522, S2533)."""
        return self._read(lambda m: listing.dated_amounts(m.con, accounts, start, end, only, facts, look))

    def dated_counts(
        self, accounts: Sequence[str], start: str, end: str, only: listing.TxnFilter | None = None
    ) -> tuple[int, int] | MirrorUnavailable:
        """How many postings `dated_amounts` gives, and of how many transactions (`listing.dated_counts`; S2522)."""
        return self._read(lambda m: listing.dated_counts(m.con, accounts, start, end, only))

    def open_meta(
        self, keys: Sequence[listing.Named]
    ) -> tuple[Mapping[str, listing.MetaValue], ...] | MirrorUnavailable:
        """What each account's own `open` says of each of `keys` (`listing.open_meta`; S2533)."""
        return self._read(lambda m: listing.open_meta(m.con, keys))

    def dated_units(
        self, accounts: Sequence[str], codes: Sequence[str], end: str, look: Callable[[], None]
    ) -> tuple[listing.DatedUnits, ...] | MirrorUnavailable:
        """The postings the holdings of `accounts` in `codes` are made of (`listing.dated_units`; S2532)."""
        return self._read(lambda m: listing.dated_units(m.con, accounts, codes, end, look))

    def prices(self, today: date, look: Callable[[], None]) -> PriceIndex | MirrorUnavailable:
        """The ledger's prices as of `today` (`app.mirror.prices.price_index`; S2532). `look`, which may raise to end
        it, is called all along."""
        try:
            return price_index(self._path, today, look=look, in_order=True)
        except MemoryError:
            return MirrorUnavailable("out_of_memory", OUT_OF_MEMORY)

    def held_over(
        self,
        accounts: Sequence[str],
        days: Sequence[str],
        each: Callable[[Mapping[tuple[str, str], HeldAt]], bool],
        look: Callable[[], None],
    ) -> MirrorUnavailable | None:
        """Gives `each` the running sums of `accounts` at the end of each of `days` (`listing.held_over`; S2522), on
        one connection to this one file."""
        return self._read(lambda m: listing.held_over(m.con, accounts, days, each, look))

    def _read[T](self, read: Callable[[OpenMirror], T]) -> T | MirrorUnavailable:
        mirror = open_mirror(self._path)
        if isinstance(mirror, MirrorUnavailable):
            return mirror
        try:
            return read(mirror)
        except NotAMirrorError as e:
            return MirrorUnavailable("not_a_mirror", str(e))
        except MemoryError:  # SQLite's NOMEM: the process-wide heap was used up (module docstring)
            return MirrorUnavailable("out_of_memory", OUT_OF_MEMORY)
        except sqlite3.Error as e:
            if (outcome := app_read_outcome(e)) is not None:
                return outcome
            raise
        finally:
            mirror.con.close()


def _text(value: object) -> TypeGuard[str]:
    return isinstance(value, str)


def _int(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def _errors(con: sqlite3.Connection, limit: int) -> LedgerErrors:
    require_table(con, "m_ledger_errors")
    (total,) = con.execute(ERROR_COUNT_SQL).fetchone()
    errors: list[LedgerError] = []
    for id_, source, line, message, error_type in con.execute(ERRORS_SQL, (limit,)):
        if not (
            _int(id_)
            and (source is None or _text(source))
            and (line is None or _int(line))
            and _text(message)
            and _text(error_type)
        ):
            msg = f"ledger_errors has a row whose values are not of their columns' kinds (id {id_!r})"
            raise NotAMirrorError(msg)
        errors.append(
            LedgerError(
                id=id_,
                source_file=None if source is None else UntrustedText(source),
                line_number=line,
                message=UntrustedText(message),
                error_type=error_type,
            )
        )
    return LedgerErrors(int(total), tuple(errors))


def _booking_method(con: sqlite3.Connection) -> str:
    require_table(con, "m_ledger_options")
    rows = con.execute(BOOKING_OPTION_SQL).fetchall()
    try:
        ((text,),) = rows
        value = json.loads(text, parse_float=Decimal) if _text(text) else None  # a number is refused below
    except ValueError:  # not one row, or not JSON (TODO(BL-0590): JSON nested too deeply raises RecursionError)
        value = None
    name = value.removeprefix(BOOKING_ENUM) if isinstance(value, str) and value.startswith(BOOKING_ENUM) else ""
    if booking.method_named(name) is None:
        msg = f"ledger_options' booking_method is not one of Beancount's methods ({len(rows)} rows)"
        raise NotAMirrorError(msg)
    return name
