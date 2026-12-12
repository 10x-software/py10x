from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from core_10x.py_class import PyClass
from core_10x.global_cache import cache
from core_10x.traitable import NamedTraitable, Traitable, T, NamedRelDbResource

if TYPE_CHECKING:
    from xxfin.mkt_quotable import MktQuotable


class MdAdapter:
    @classmethod
    @cache
    def topic(cls) -> str:
        """The vendor's part of the class name in snake case, e.g. BbgMdAdapter -> 'bbg': the package and the module suffix of its adapters."""
        return PyClass.camel_to_snake(cls.__name__.removesuffix('MdAdapter'))

    @classmethod
    def adapter_class(cls, quotable_cls: type[MktQuotable]) -> type[MdAdapter]:
        """
        Finds the adapter class for a given subclass of MktQuotable class.
        For example:
        IRSwapQuotable -> bbg.ir_swap_quotable_bbg.IRSwapQuotableBbgMdAdapter
        # PyClass.find_related_class(IRSwapQuotable, 'bbg', 'BbgMdAdapter')
        """
        adapter_cls = PyClass.find_related_class(quotable_cls, cls.topic(), cls.__name__)
        assert adapter_cls, f'{cls}: no adapter for {quotable_cls}'
        return adapter_cls

    @classmethod
    def tickers(cls, q: MktQuotable, md_date: date, snapshot_value) -> list[tuple]:
        """
        [(ticker, snapshot_value for the reader)], one per record q needs; snapshot_value is the provider's value of the snapshot.
        The vendor's format decides where the snapshot goes: into the ticker, into the column fill() picks, or to the reader (else None).
        """
        return [cls.single_ticker(q, md_date, snapshot_value)]

    @classmethod
    def single_ticker(cls, q: MktQuotable, md_date: date, snapshot_value) -> tuple:
        """(ticker, snapshot_value for the reader)"""
        raise NotImplementedError

    @classmethod
    def fill(cls, q: MktQuotable, records: dict[str, dict], snapshot_value):
        """records: ticker -> its record; snapshot_value: the provider's value of the snapshot, e.g. the column to pick."""
        assert len(records) == 1, f'{cls}: {len(records)} tickers - fill() must be overridden'
        cls.fill_single(q, next(iter(records.values())), snapshot_value)

    @classmethod
    def fill_single(cls, q: MktQuotable, record: dict, snapshot_value):
        raise NotImplementedError


class MdReader(Traitable, root_class = True, embeddable = True):
    def fetch(self, ticker: str, md_date: date, snapshot_value = None) -> dict:
        """
        The ticker's one record {vendor field -> value} on md_date; None if there is none.
        snapshot_value is in the source's own terms (anything it accepts); None if the ticker implies the snapshot or the record holds all snapshots.
        """
        raise NotImplementedError


class MdReaderRelTable(MdReader):
    resource: NamedRelDbResource    = T()
    table_name: str                 = T()
    ticker_column: str              = T()
    date_column: str                = T()
    snapshot_column: str            = T()   // 'if empty, the table has no snapshot column'
    column_by_field: dict           = T()   // "{vendor field -> column} where they differ, e.g. {'PX_LAST': 'px_last'}"

    def fetch(self, ticker: str, md_date: date, snapshot_value = None) -> dict:
        """
        The row of table_name with the ticker and md_date, and snapshot_value if given, in their columns;
        None if there is none, AssertionError if more than one.
        """
        import ibis  #-- optional, as in core_10x.rel_db

        with self.resource.resource_instance() as db:
            t           = db.query(self.table_name)
            predicates  = [t[self.ticker_column] == ticker, t[self.date_column] == md_date]
            if snapshot_value is not None:
                if not self.snapshot_column:
                    raise AssertionError(f'{self.table_name}: no snapshot column for snapshot_value = {snapshot_value}')

                column = t[self.snapshot_column]
                predicates.append(column == ibis.literal(snapshot_value).cast(column.type()))  #-- e.g. '16:00' -> time(16, 0)

            records = t.filter(*predicates).to_pyarrow().to_pylist()

        n = len(records)
        if n > 1:
            raise AssertionError(f'{self.table_name}: {n} records for {ticker} on {md_date}, snapshot_value = {snapshot_value}')

        if not n:
            return None

        record = records[0]
        for field, column in self.column_by_field.items():
            record[field] = record.pop(column)

        return record


class MdSnapshot(NamedTraitable):
    """Ours: quotes and contexts hold its name; each provider gives it a value of its own (MdProvider.snapshots)."""

    ingested: bool = T(True)    // 'False if no provider serves it, e.g. MANUAL: its quotes are simply missing when ingesting'


class MdProvider(NamedTraitable):
    """Quotes hold its name; it contains the vendor's name, e.g. BBG for Bloomberg."""

    adapter_base: type[MdAdapter]   = T(T.NOT_EMPTY)                // "the vendor's base, e.g. BbgMdAdapter"
    reader: MdReader                = T(T.EMBEDDED | T.NOT_EMPTY)   // 'how the source is reached, e.g. MdReaderRelTable'
    snapshots: dict                 = T()                           // 'known snapshots {name -> value}'

    def ingest(self, q: MktQuotable, md_date: date, snapshot: str) -> list[str]:
        """
        Fills q from the reader's records for the snapshot (an MdSnapshot's name).
        Returns the tickers with no record (nothing filled), empty if q is filled; None if the snapshot is not ingested (nothing read).
        """
        if not MdSnapshot.existing_instance(name = snapshot).ingested:
            return None

        assert snapshot in self.snapshots, f'{self.name}: no value for the snapshot {snapshot}'
        snapshot_value  = self.snapshots[snapshot]
        adapter         = self.adapter_base.adapter_class(type(q))
        records         = dict()
        missing         = []
        for ticker, reader_snapshot_value in adapter.tickers(q, md_date, snapshot_value):
            record = self.reader.fetch(ticker, md_date, reader_snapshot_value)
            if record is None:
                missing.append(ticker)
                continue

            records[ticker] = record

        if not missing:
            adapter.fill(q, records, snapshot_value)

        return missing


class MdSource(NamedTraitable):
    """
    A market data universe: which provider serves which quote.
    It holds provider names, so a fixed set such as XX_DEV needs no provider record.
    """

    default_provider: str      = T(T.NOT_EMPTY)    // 'serves every quote the dicts below do not cover'
    provider_by_class: dict    = T()               // '{MktQuotable subclass -> provider name}'
    provider_by_mkt: dict      = T()               // '{mkt_name -> provider name}'

    def provider_name(self, quotable_cls: type[MktQuotable], mkt_name: str) -> str:
        """The provider for quotable_cls on mkt_name: by mkt_name first, then by class (its bases included), then the default."""
        name = self.provider_by_mkt.get(mkt_name)
        if name:
            return name

        by_class = self.provider_by_class
        if by_class:
            for cls in quotable_cls.__mro__:
                name = by_class.get(cls)
                if name:
                    return name

        return self.default_provider


class MdConsumer:
    """
    Mixin (deliberately not a Traitable) for what asks for market data: a pricing context and a synthetic.
    Each holds md_source_name, md_date and snapshot, as ID traits or not, so the traits are declared by the class itself.
    """

    def md_provider_name_for(self, quotable_cls: type[MktQuotable], mkt_name: str) -> str:
        """Returns the name of the provider this consumer's source routes the class and market to."""
        md_source = MdSource.existing_instance(name = self.md_source_name)
        return md_source.provider_name(quotable_cls, mkt_name)

    def id_values_for_synthetic(self, mkt_name: str) -> dict:
        """Returns the ID values of the synthetic of this market in this consumer's setting, without the class's own."""
        return dict(
            mkt_name        = mkt_name,
            md_source_name  = self.md_source_name,
            md_date         = self.md_date,
            snapshot        = self.snapshot,
        )

    def id_values_for_quotable(self, quotable_cls: type[MktQuotable], mkt_name: str) -> dict:
        """Returns the ID values of the quote of this class and market in this consumer's setting, without the class's own (tenor, contract)."""
        return dict(
            mkt_name            = mkt_name,
            md_date             = self.md_date,
            snapshot            = self.snapshot,
            md_provider_name    = self.md_provider_name_for(quotable_cls, mkt_name),
        )
