from dataclasses import dataclass

import duckdb
import pytest
from core_10x.environment_variables import EnvVars
from core_10x.traitable import NamedRelDbResource, Traitable
from xxcommon.rdate import RDate
from xxfin.bbg.bbg_base_md_adapters import BbgMdAdapter
from xxfin.bbg.ir_swap_quotable_bbg import IRSwapQuotableBbgMdAdapter
from xxfin.ir_swap_quotable import IRSwapQuotable
from xxfin.md_source import MdAdapter, MdProvider, MdReaderRelTable, MdSnapshot, MdSource
from xxfin.pricing_context import PricingContext


@dataclass
class FakeQuotable:
    mkt_name: str   = None
    tenor: RDate    = None


class ColumnPerSnapshotMdAdapter(MdAdapter):
    """Case (b): one row, a column per snapshot; fill picks the column."""

    @classmethod
    def adapter_class(cls, quotable_cls):
        return cls

    @classmethod
    def single_ticker(cls, q, md_date, snapshot_value) -> tuple:
        return 'USOSFR5 Curncy', None

    @classmethod
    def fill_single(cls, q, record, snapshot_value):
        q.quote = record[snapshot_value]


class SnapshotColumnMdAdapter(MdAdapter):
    """Case (c): a snapshot column, a row per snapshot; the value goes to the reader."""

    @classmethod
    def adapter_class(cls, quotable_cls):
        return cls

    @classmethod
    def single_ticker(cls, q, md_date, snapshot_value) -> tuple:
        return 'USOSFR5 Curncy', snapshot_value

    @classmethod
    def fill_single(cls, q, record, snapshot_value):
        q.quote = record['PX_LAST']


@pytest.fixture
def md_date():
    return PricingContext.current().md_basis['md_date']


@pytest.fixture
def md_db(tmp_path, monkeypatch, md_date):
    """A DuckDB file with one table per snapshot case, and our snapshots CLOSE, LDN_CLOSE and MANUAL (not ingested).
    It returns no Traitable: test_isolation fails a test whose fixture still holds one."""
    monkeypatch.chdir(tmp_path)  #-- a relative file name: the duckdb URI loses a Windows drive
    con = duckdb.connect('md.duckdb')
    con.execute('create table bbg (ticker varchar, date date, px_last double)')
    con.execute('insert into bbg values (?, ?, 3.84), (?, ?, 3.9)', ['USOSFR5 Curncy', md_date, 'USOSFR5 CMPL Curncy', md_date])
    con.execute('create table cols (ticker varchar, date date, px_close double, px_ldn double)')
    con.execute('insert into cols values (?, ?, 1.5, 1.4)', ['USOSFR5 Curncy', md_date])
    con.execute('create table snaps (ticker varchar, date date, snap time, px_last double)')
    con.execute("insert into snaps values (?, ?, '16:00', 2.5), (?, ?, '11:00', 2.4)", ['USOSFR5 Curncy', md_date] * 2)
    con.close()

    EnvVars.main_vault_uri = 'duckdb://localhost/test_md_source_vault'
    Traitable.vault_store.clear()
    for name, ingested in (('CLOSE', True), ('LDN_CLOSE', True), ('MANUAL', False)):
        MdSnapshot(name = name, ingested = ingested, _update = True).save()



def reader(table_name: str, **kwargs) -> MdReaderRelTable:
    resource = NamedRelDbResource(logical_name = 'test_md_source', uri = 'duckdb://md.duckdb', _update = True)
    return MdReaderRelTable(resource = resource, table_name = table_name, ticker_column = 'ticker', date_column = 'date', **kwargs)


def sofr_5y() -> IRSwapQuotable:
    return IRSwapQuotable(mkt_name = 'SOFR', tenor = RDate('5Y'), **PricingContext.current().md_basis)


#===================================================================================================================================
#   MdAdapter
#===================================================================================================================================


def test_bbg_topic_and_adapter_class():
    assert BbgMdAdapter.topic() == 'bbg'
    assert BbgMdAdapter.adapter_class(IRSwapQuotable) is IRSwapQuotableBbgMdAdapter


def test_bbg_single_ticker_puts_the_snapshot_value_into_the_ticker():
    q = FakeQuotable(mkt_name = 'SOFR', tenor = RDate('5Y'))
    assert IRSwapQuotableBbgMdAdapter.single_ticker(q, None, None) == ('USOSFR5 Curncy', None)
    assert IRSwapQuotableBbgMdAdapter.single_ticker(q, None, 'CMPL') == ('USOSFR5 CMPL Curncy', None)


def test_bbg_mkt_not_covered_raises():
    with pytest.raises(AssertionError):
        IRSwapQuotableBbgMdAdapter.single_ticker(FakeQuotable(mkt_name = 'XXX', tenor = RDate('5Y')), None, None)


#===================================================================================================================================
#   MdProvider.ingest: the three snapshot cases
#===================================================================================================================================


@pytest.mark.parametrize('snapshot, quote', [('CLOSE', 0.0384), ('LDN_CLOSE', 0.039)])
def test_ingest_a_ticker_per_snapshot(md_db, md_date, snapshot, quote):
    provider    = MdProvider(
        name            = 'Test BBG Table',
        adapter_base    = BbgMdAdapter,
        reader          = reader('bbg', column_by_field = dict(PX_LAST = 'px_last')),
        snapshots       = dict(CLOSE = None, LDN_CLOSE = 'CMPL'),
        _update         = True,
    )
    q           = sofr_5y()
    assert provider.ingest(q, md_date, snapshot) == []
    assert q.quote == quote


@pytest.mark.parametrize('snapshot, quote', [('CLOSE', 1.5), ('LDN_CLOSE', 1.4)])
def test_ingest_a_column_per_snapshot(md_db, md_date, snapshot, quote):
    provider    = MdProvider(
        name            = 'Test Columns Table',
        adapter_base    = ColumnPerSnapshotMdAdapter,
        reader          = reader('cols', column_by_field = dict(PX_CLOSE = 'px_close', PX_LDN = 'px_ldn')),
        snapshots       = dict(CLOSE = 'PX_CLOSE', LDN_CLOSE = 'PX_LDN'),
        _update         = True,
    )
    q           = sofr_5y()
    assert provider.ingest(q, md_date, snapshot) == []
    assert q.quote == quote


@pytest.mark.parametrize('snapshot, quote', [('CLOSE', 2.5), ('LDN_CLOSE', 2.4)])
def test_ingest_a_snapshot_column(md_db, md_date, snapshot, quote):
    provider    = MdProvider(
        name            = 'Test Snapshot Column Table',
        adapter_base    = SnapshotColumnMdAdapter,
        reader          = reader('snaps', snapshot_column = 'snap', column_by_field = dict(PX_LAST = 'px_last')),
        snapshots       = dict(CLOSE = '16:00', LDN_CLOSE = '11:00'),
        _update         = True,
    )
    q           = sofr_5y()
    assert provider.ingest(q, md_date, snapshot) == []
    assert q.quote == quote


#===================================================================================================================================
#   MdProvider.ingest: misses and errors
#===================================================================================================================================


def bbg_provider() -> MdProvider:
    return MdProvider(
        name            = 'Test BBG Table',
        adapter_base    = BbgMdAdapter,
        reader          = reader('bbg', column_by_field = dict(PX_LAST = 'px_last')),
        snapshots       = dict(CLOSE = None),
        _update         = True,
    )


def test_ingest_no_record_returns_the_missing_ticker_and_fills_nothing(md_db, md_date, monkeypatch):
    monkeypatch.setattr(IRSwapQuotableBbgMdAdapter, 'fill_single', classmethod(lambda cls, *args: pytest.fail('filled')))
    q = IRSwapQuotable(mkt_name = 'SONIA', tenor = RDate('5Y'), **PricingContext.current().md_basis)
    assert bbg_provider().ingest(q, md_date, 'CLOSE') == ['BPSWS5 Curncy']


def test_ingest_a_snapshot_not_ingested_reads_nothing(md_db, md_date):
    assert bbg_provider().ingest(sofr_5y(), md_date, 'MANUAL') is None


def test_ingest_a_snapshot_with_no_value_raises(md_db, md_date):
    with pytest.raises(AssertionError):
        bbg_provider().ingest(sofr_5y(), md_date, 'LDN_CLOSE')


def test_ingest_an_unknown_snapshot_raises(md_db, md_date):
    with pytest.raises(ValueError):
        bbg_provider().ingest(sofr_5y(), md_date, 'NO_SUCH_SNAPSHOT')


def test_reader_two_records_raise(md_db, md_date):
    with pytest.raises(AssertionError):
        reader('snaps').fetch('USOSFR5 Curncy', md_date)


def test_reader_snapshot_value_with_no_snapshot_column_raises(md_db, md_date):
    with pytest.raises(AssertionError):
        reader('bbg').fetch('USOSFR5 Curncy', md_date, '16:00')


#===================================================================================================================================
#   MdSource
#===================================================================================================================================


def test_provider_name_by_mkt_then_class_then_default():
    source = MdSource(
        name                = 'Test Source',
        default_provider    = 'Main',
        provider_by_class   = {IRSwapQuotable: 'Swaps'},
        provider_by_mkt     = dict(SONIA = 'London'),
        _update             = True,
    )
    assert source.provider_name(IRSwapQuotable, 'SONIA') == 'London'
    assert source.provider_name(IRSwapQuotable, 'SOFR') == 'Swaps'
    assert source.provider_name(FakeQuotable, 'SOFR') == 'Main'


def test_provider_name_by_a_base_class():
    class SubFakeQuotable(FakeQuotable):
        pass

    source = MdSource(name = 'Test Source', default_provider = 'Main', provider_by_class = {FakeQuotable: 'Fakes'}, _update = True)
    assert source.provider_name(SubFakeQuotable, 'SOFR') == 'Fakes'
