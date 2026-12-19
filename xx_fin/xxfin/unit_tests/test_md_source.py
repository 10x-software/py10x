from dataclasses import dataclass
from datetime import date

import duckdb
import ibis
import pytest
from core_10x.environment_variables import EnvVars
from core_10x.exec_control import GRAPH_ON
from core_10x.trait_method_error import TraitMethodError
from core_10x.traitable import RT, NamedRelDbResource, T, Traitable, VaultResourceAccessor
from xxcommon.rdate import RDate
from xxfin.bbg.bbg_base_md_adapters import BbgMdAdapter
from xxfin.bbg.ir_swap_quotable_bbg import IRSwapQuotableBbgMdAdapter
from xxfin.fin_instrument import FinBasket, FinInstrument
from xxfin.ir_swap_quotable import IRSwapQuotable
from xxfin.md_source import MdAdapter, MdProvider, MdReaderRelTable, MdSnapshot, MdSource
from xxfin.mkt_quotable import MissingMktQuoteError, QuotableOverride, QuotableOverrideManual, QuotableOverrideMissingTenor
from xxfin.pricing_context import PRICING_MODE, PricingContext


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
    return PricingContext.current().md_date


@pytest.fixture
def md_db(tmp_path, monkeypatch, md_date):
    """A DuckDB file with one table per snapshot case, and our snapshots CLOSE and LDN_CLOSE.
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
    for name in ('CLOSE', 'LDN_CLOSE'):
        MdSnapshot(name = name).save()



def reader(table_name: str, **kwargs) -> MdReaderRelTable:
    resource = NamedRelDbResource(logical_name = 'test_md_source', uri = 'duckdb://md.duckdb', _update = True)
    return MdReaderRelTable(resource = resource, table_name = table_name, ticker_column = 'ticker', date_column = 'date', **kwargs)


def sofr_5y() -> IRSwapQuotable:
    return IRSwapQuotable(tenor = RDate('5Y'), **PricingContext.current().id_values_for_quotable(IRSwapQuotable, 'SOFR'))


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
    q = IRSwapQuotable(tenor = RDate('5Y'), **PricingContext.current().id_values_for_quotable(IRSwapQuotable, 'SONIA'))
    assert bbg_provider().ingest(q, md_date, 'CLOSE') == ['BPSWS5 Curncy']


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


#===================================================================================================================================
#   MktQuotable.existing_instance by the pricing mode
#===================================================================================================================================


def switch_to_test_source(pricing_mode: PRICING_MODE) -> PricingContext:
    """Switches the current context, in memory, to a source served by the test provider."""
    MdSource(name = 'Test Source', default_provider = 'Test BBG Table', _update = True)
    bbg_provider()
    pc                  = PricingContext.current()
    pc.md_source_name   = 'Test Source'
    pc.pricing_mode     = pricing_mode
    return pc


def swap_5y_values(pc: PricingContext, mkt_name: str) -> dict:
    return dict(tenor = RDate('5Y'), **pc.id_values_for_quotable(IRSwapQuotable, mkt_name))


def test_pricing_modes_combine():
    pc = PricingContext.current()
    assert not pc.is_ingesting()

    for mode in (PRICING_MODE.MKT_RISK, PRICING_MODE.PRICING | PRICING_MODE.MKT_RISK):
        pc.pricing_mode = mode
        assert not pc.is_ingesting()

    for mode in (PRICING_MODE.INGESTING, PRICING_MODE.MKT_RISK | PRICING_MODE.INGESTING, PRICING_MODE.INGESTING | PRICING_MODE.REFRESH):
        pc.pricing_mode = mode
        assert pc.is_ingesting()


def test_a_combined_pricing_mode_is_stored_and_loaded(md_date):
    mode    = PRICING_MODE.MKT_RISK | PRICING_MODE.INGESTING
    pc      = PricingContext(name = 'Test Combined Mode', md_source_name = 'XX_DEV', md_date = md_date, pricing_mode = mode, _update = True)
    pc.save().throw()
    try:
        with GRAPH_ON():
            loaded = PricingContext.existing_instance(name = 'Test Combined Mode')
            assert loaded.pricing_mode == mode
            assert loaded.is_ingesting()
    finally:
        pc.delete().throw()


def test_a_missing_quote_throws_in_pricing_mode(md_db):
    pc = switch_to_test_source(PRICING_MODE.PRICING)
    with pytest.raises(MissingMktQuoteError, match = 'Instance does not exist'):
        IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SOFR'))

    assert IRSwapQuotable.existing_instance(_throw = False, **swap_5y_values(pc, 'SOFR')) is None


def test_a_missing_quote_is_ingested_and_saved_in_ingesting_mode(md_db, monkeypatch):
    pc  = switch_to_test_source(PRICING_MODE.MKT_RISK | PRICING_MODE.INGESTING)
    q   = IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SOFR'))
    try:
        assert q.quote == 0.0384
        assert q.md_provider_name == 'Test BBG Table'
        assert IRSwapQuotable.exists_in_store(q.id())

        #-- a stored quote is returned as it is: the raw data is not read again
        monkeypatch.setattr(MdProvider, 'ingest', lambda *args: pytest.fail('ingested again'))
        assert IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SOFR')).quote == 0.0384
    finally:
        q.delete().throw()


def test_a_quote_with_no_raw_record_is_missing_in_ingesting_mode(md_db):
    pc = switch_to_test_source(PRICING_MODE.INGESTING)
    with pytest.raises(MissingMktQuoteError, match = 'Instance does not exist'):
        IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SONIA'))

    #-- nothing is left in memory for the next request to find
    assert IRSwapQuotable.existing_instance(_throw = False, **swap_5y_values(pc, 'SONIA')) is None
    pc.pricing_mode = PRICING_MODE.PRICING
    assert IRSwapQuotable.existing_instance(_throw = False, **swap_5y_values(pc, 'SONIA')) is None


def stored_swap_5y(pc: PricingContext, mkt_name: str, quote: float) -> IRSwapQuotable:
    """Returns a quote saved by hand: its provider has not been asked for it."""
    q       = IRSwapQuotable(**swap_5y_values(pc, mkt_name))
    q.quote = quote
    q.save().throw()
    return q


class SwapQuoteReader(Traitable):
    mkt_name: str   = T(T.ID)
    quote: float    = RT()

    def quote_get(self) -> float:
        return IRSwapQuotable.existing_instance(**swap_5y_values(PricingContext.current(), self.mkt_name)).quote


def test_refresh_needs_ingesting():
    pc = PricingContext.current()
    with pytest.raises(Exception, match = 'REFRESH needs INGESTING'):
        pc.pricing_mode = PRICING_MODE.REFRESH

    pc.pricing_mode = PRICING_MODE.INGESTING
    assert not pc.is_refreshing()

    pc.pricing_mode = PRICING_MODE.INGESTING | PRICING_MODE.REFRESH
    assert pc.is_ingesting()
    assert pc.is_refreshing()


def test_a_stored_quote_is_read_again_once_in_refresh_mode(md_db, monkeypatch):
    pc  = switch_to_test_source(PRICING_MODE.INGESTING | PRICING_MODE.REFRESH)
    q   = stored_swap_5y(pc, 'SOFR', 0.038)
    try:
        assert IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SOFR')).quote == 0.0384
        assert q._rev == 2

        #-- both versions are kept
        history = IRSwapQuotable.history(_traitable_id = q.id_value())
        assert [(record['_traitable_rev'], record['quote']) for record in history[:2]] == [(2, 0.0384), (1, 0.038)]

        #-- once: the next request does not read the raw data
        monkeypatch.setattr(MdProvider, 'ingest', lambda *args: pytest.fail('read again'))
        assert IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SOFR')).quote == 0.0384
    finally:
        q.delete().throw()


def test_a_stored_quote_is_not_read_again_without_refresh(md_db, monkeypatch):
    pc  = switch_to_test_source(PRICING_MODE.INGESTING)
    q   = stored_swap_5y(pc, 'SOFR', 0.038)
    try:
        monkeypatch.setattr(MdProvider, 'ingest', lambda *args: pytest.fail('read again'))
        assert IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SOFR')).quote == 0.038
        assert not q.refreshed
    finally:
        q.delete().throw()


def test_an_unchanged_quote_gets_no_new_revision_in_refresh_mode(md_db):
    pc  = switch_to_test_source(PRICING_MODE.INGESTING | PRICING_MODE.REFRESH)
    q   = stored_swap_5y(pc, 'SOFR', 0.0384)
    try:
        assert IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SOFR')).quote == 0.0384
        assert q.refreshed
        assert q._rev == 1
    finally:
        q.delete().throw()


def test_a_stored_quote_with_no_raw_record_stays_in_refresh_mode(md_db, monkeypatch):
    pc  = switch_to_test_source(PRICING_MODE.INGESTING | PRICING_MODE.REFRESH)
    q   = stored_swap_5y(pc, 'SONIA', 0.05)
    try:
        assert IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SONIA')).quote == 0.05
        assert q._rev == 1

        #-- asked once: the next request does not look for the record again
        monkeypatch.setattr(MdProvider, 'ingest', lambda *args: pytest.fail('read again'))
        assert IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SONIA')).quote == 0.05
    finally:
        q.delete().throw()


def test_a_quote_just_ingested_is_not_read_again_in_refresh_mode(md_db, monkeypatch):
    pc  = switch_to_test_source(PRICING_MODE.INGESTING | PRICING_MODE.REFRESH)
    q   = IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SOFR'))
    try:
        assert q.quote == 0.0384

        monkeypatch.setattr(MdProvider, 'ingest', lambda *args: pytest.fail('read again'))
        assert IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SOFR')).quote == 0.0384
    finally:
        q.delete().throw()


def test_a_stored_quote_is_refreshed_from_inside_a_getter(md_db):
    pc = switch_to_test_source(PRICING_MODE.INGESTING | PRICING_MODE.REFRESH)
    with GRAPH_ON():
        q = stored_swap_5y(pc, 'SOFR', 0.038)
        try:
            reader = SwapQuoteReader(mkt_name = 'SOFR')
            assert reader.quote == 0.0384
            assert q._rev == 2

            #-- the kept value follows the quote
            q.quote = 0.04
            assert reader.quote == 0.04
        finally:
            q.delete().throw()


def test_a_quote_with_no_raw_record_is_missing_inside_a_getter(md_db):
    switch_to_test_source(PRICING_MODE.INGESTING)
    with GRAPH_ON():
        reader = SwapQuoteReader(mkt_name = 'SONIA')
        with pytest.raises(TraitMethodError, match = 'Instance does not exist'):
            _ = reader.quote

        #-- nothing is left in memory for the next request to find
        with pytest.raises(TraitMethodError, match = 'Instance does not exist'):
            _ = reader.quote


#===================================================================================================================================
#   FinBasket.ingest_mkt_data
#===================================================================================================================================


class SwapQuoteInstrument(FinInstrument):
    """Its price is the 5Y swap quote of its market."""

    mkt_name: str = T(T.ID)

    def price_get(self) -> float:
        return IRSwapQuotable.existing_instance(**swap_5y_values(PricingContext.current(), self.mkt_name)).quote


class BrokenInstrument(FinInstrument):
    name: str = T(T.ID)

    def price_get(self) -> float:
        return 1 / 0


def test_ingest_mkt_data_goes_on_past_a_missing_quote_and_a_failing_getter(md_db):
    pc = switch_to_test_source(PRICING_MODE.INGESTING)
    with GRAPH_ON():
        sonia   = SwapQuoteInstrument(mkt_name = 'SONIA')
        broken  = BrokenInstrument(name = 'broken')
        sofr    = SwapQuoteInstrument(mkt_name = 'SOFR')
        basket  = FinBasket.of((sonia, 1.), (broken, 1.), (sofr, 1.))

        missing_quotes, failed  = basket.ingest_mkt_data()
        q                       = IRSwapQuotable.existing_instance(_throw = False, **swap_5y_values(pc, 'SOFR'))
        try:
            assert list(missing_quotes) == [sonia]
            assert missing_quotes[sonia].quotable_class is IRSwapQuotable
            assert missing_quotes[sonia].id_values == swap_5y_values(pc, 'SONIA')

            assert list(failed) == [broken]
            assert 'ZeroDivisionError' in str(failed[broken])

            #-- the member after them was priced: its quote is ingested and saved
            assert sofr.price == 0.0384
            assert IRSwapQuotable.exists_in_store(q.id())
        finally:
            q.delete().throw()


def test_ingest_mkt_data_connects_to_the_source_once(md_db, monkeypatch):
    pc      = switch_to_test_source(PRICING_MODE.INGESTING)
    connect = ibis.connect
    uris    = []
    monkeypatch.setattr(ibis, 'connect', lambda uri: uris.append(uri) or connect(uri))
    with GRAPH_ON():
        basket = FinBasket.of(*((SwapQuoteInstrument(mkt_name = mkt_name), 1.) for mkt_name in ('SONIA', 'SOFR')))
        try:
            missing_quotes, failed = basket.ingest_mkt_data()
            assert (len(missing_quotes), len(failed)) == (1, 0)     #-- both were looked up: SONIA has no record
            assert len(uris) == 1
        finally:
            delete_stored_swaps(pc, 'SOFR', '5Y')


def test_ingest_mkt_data_looks_up_source_credentials_once(md_db, monkeypatch):
    pc          = switch_to_test_source(PRICING_MODE.INGESTING)
    retrieve_ra = VaultResourceAccessor.retrieve_ra
    uris        = []
    monkeypatch.setattr(VaultResourceAccessor, 'retrieve_ra', lambda dt, uri, **kwargs: uris.append(uri) or retrieve_ra(dt, uri, **kwargs))
    with GRAPH_ON():
        basket = FinBasket.of(*((SwapQuoteInstrument(mkt_name = mkt_name), 1.) for mkt_name in ('SONIA', 'SOFR')))
        try:
            basket.ingest_mkt_data()
            assert len(uris) == 1
        finally:
            delete_stored_swaps(pc, 'SOFR', '5Y')


def test_ingest_mkt_data_needs_an_ingesting_context(md_db):
    switch_to_test_source(PRICING_MODE.PRICING)
    with pytest.raises(AssertionError, match = 'INGESTING'):
        FinBasket.of((SwapQuoteInstrument(mkt_name = 'SOFR'), 1.)).ingest_mkt_data()


#===================================================================================================================================
#   QuotableOverride when ingesting
#===================================================================================================================================


def swap_values(pc: PricingContext, mkt_name: str, tenor: str) -> dict:
    return swap_5y_values(pc, mkt_name) | dict(tenor = RDate(tenor))


def add_bbg_records(md_date, **px_last_by_ticker_root):
    con = duckdb.connect('md.duckdb')
    for ticker_root, px_last in px_last_by_ticker_root.items():
        con.execute('insert into bbg values (?, ?, ?)', [f'{ticker_root} Curncy', md_date, px_last])

    con.close()


def stored_5y_override(pc: PricingContext, mkt_name: str) -> QuotableOverrideMissingTenor:
    """Returns a saved override: the 5Y quote is interpolated between the 4Y and the 6Y."""
    override = QuotableOverrideMissingTenor.of(
        IRSwapQuotable,
        swap_5y_values(pc, mkt_name),
        prev_tenor  = RDate('4Y'),
        next_tenor  = RDate('6Y'),
    )
    override.save().throw()
    return override


def stored_swap(pc: PricingContext, mkt_name: str, tenor: str, quote: float) -> IRSwapQuotable:
    """Returns a quote saved by hand: its provider has not been asked for it."""
    q       = IRSwapQuotable(**swap_values(pc, mkt_name, tenor))
    q.quote = quote
    q.save().throw()
    return q


def delete_stored_swaps(pc: PricingContext, mkt_name: str, *tenors):
    pc.pricing_mode = PRICING_MODE.PRICING  #-- a plain lookup: nothing is ingested on the way out
    for tenor in tenors:
        q = IRSwapQuotable.existing_instance(_throw = False, **swap_values(pc, mkt_name, tenor))
        if q is not None:
            q.delete().throw()


def test_a_missing_quote_with_an_override_is_computed_from_its_neighbors(md_db, md_date):
    pc = switch_to_test_source(PRICING_MODE.INGESTING)
    add_bbg_records(md_date, USOSFR4 = 3.8, USOSFR6 = 3.9)
    override = stored_5y_override(pc, 'SOFR')
    try:
        q = IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SOFR'))

        #-- between the 4Y and the 6Y: its own raw record (3.84) is not used
        assert q.quote == pytest.approx(0.0385, abs = 1e-6)
        assert q.override_ref.id() == override.id()
        for tenor in ('4Y', '5Y', '6Y'):
            assert IRSwapQuotable.exists_in_store(IRSwapQuotable.existing_instance(**swap_values(pc, 'SOFR', tenor)).id())
    finally:
        delete_stored_swaps(pc, 'SOFR', '4Y', '5Y', '6Y')
        override.delete().throw()


def test_a_missing_neighbor_of_an_override_is_the_quote_reported(md_db, md_date):
    pc = switch_to_test_source(PRICING_MODE.INGESTING)
    add_bbg_records(md_date, USOSFR4 = 3.8)
    override = stored_5y_override(pc, 'SOFR')
    try:
        with pytest.raises(MissingMktQuoteError) as exc_info:
            IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SOFR'))

        assert exc_info.value.id_values == swap_values(pc, 'SOFR', '6Y')

        #-- the 5Y is not left in memory for the next request to find
        pc.pricing_mode = PRICING_MODE.PRICING
        assert IRSwapQuotable.existing_instance(_throw = False, **swap_5y_values(pc, 'SOFR')) is None
    finally:
        delete_stored_swaps(pc, 'SOFR', '4Y')
        override.delete().throw()


def test_a_stored_overridden_quote_follows_its_neighbor_in_refresh_mode(md_db, md_date):
    pc = switch_to_test_source(PRICING_MODE.INGESTING | PRICING_MODE.REFRESH)
    add_bbg_records(md_date, USOSFR4 = 3.8, USOSFR6 = 3.9)
    override = stored_5y_override(pc, 'SOFR')
    q4       = stored_swap(pc, 'SOFR', '4Y', 0.037)     #-- its raw record says 0.038
    q6       = stored_swap(pc, 'SOFR', '6Y', 0.039)
    q5       = stored_swap(pc, 'SOFR', '5Y', 0.038)
    try:
        assert IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SOFR')).quote == pytest.approx(0.0385, abs = 1e-6)
        assert (q4.quote, q4._rev) == (0.038, 2)
        assert (q6.quote, q6._rev) == (0.039, 1)
        assert q5._rev == 2
        assert q5.override_ref.id() == override.id()
    finally:
        delete_stored_swaps(pc, 'SOFR', '4Y', '5Y', '6Y')
        override.delete().throw()


def test_a_stored_overridden_quote_stays_when_a_neighbor_is_missing_in_refresh_mode(md_db):
    pc       = switch_to_test_source(PRICING_MODE.INGESTING | PRICING_MODE.REFRESH)
    override = stored_5y_override(pc, 'SOFR')
    q5       = stored_swap(pc, 'SOFR', '5Y', 0.038)
    try:
        assert IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SOFR')).quote == 0.038
        assert q5._rev == 1
        assert q5.refreshed
    finally:
        delete_stored_swaps(pc, 'SOFR', '5Y')
        override.delete().throw()


def test_a_missing_quote_gets_the_number_of_its_manual_override(md_db):
    pc = switch_to_test_source(PRICING_MODE.INGESTING)
    with pytest.raises(MissingMktQuoteError) as exc_info:
        IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SONIA'))

    #-- straight from the report: the error names the quote
    e        = exc_info.value
    override = QuotableOverrideManual.of(e.quotable_class, e.id_values, quote = 0.045)
    override.save().throw()
    try:
        q = IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SONIA'))
        assert q.quote == 0.045
        assert q.override_ref.id() == override.id()
        assert IRSwapQuotable.exists_in_store(q.id())
    finally:
        delete_stored_swaps(pc, 'SONIA', '5Y')
        override.delete().throw()


def test_a_stored_quote_gets_the_number_of_its_manual_override_in_refresh_mode(md_db):
    pc       = switch_to_test_source(PRICING_MODE.INGESTING)
    q5       = stored_swap(pc, 'SOFR', '5Y', 0.0384)
    override = QuotableOverrideManual.of(IRSwapQuotable, q5.id_trait_values(), quote = 0.0348)
    override.save().throw()
    try:
        #-- INGESTING alone does not fill a stored quote again
        assert IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SOFR')).quote == 0.0384

        pc.pricing_mode = PRICING_MODE.INGESTING | PRICING_MODE.REFRESH
        assert IRSwapQuotable.existing_instance(**swap_5y_values(pc, 'SOFR')).quote == 0.0348
        assert q5._rev == 2
        assert q5.override_ref.id() == override.id()
    finally:
        delete_stored_swaps(pc, 'SOFR', '5Y')
        override.delete().throw()


def test_a_quote_has_one_override(md_db):
    pc       = switch_to_test_source(PRICING_MODE.PRICING)
    override = stored_5y_override(pc, 'SOFR')
    try:
        manual = QuotableOverrideManual.of(IRSwapQuotable, swap_5y_values(pc, 'SOFR'), quote = 0.0348)
        assert not manual.save()
        assert QuotableOverride.find_by_key(IRSwapQuotable, override.quotable_id).id() == override.id()
    finally:
        override.delete().throw()


def test_the_date_average_override_fits_a_quote_with_a_tenor(md_db, md_date):
    pc        = switch_to_test_source(PRICING_MODE.INGESTING)
    values    = swap_5y_values(pc, 'SOFR')
    override  = QuotableOverride.of(IRSwapQuotable, values)
    neighbors = []
    override.save().throw()
    try:
        #-- each lookup reports the next missing neighbor: the 5Y of the previous business day, then of the next one
        for px_last in (3.8, 3.9):
            with pytest.raises(MissingMktQuoteError) as exc_info:
                IRSwapQuotable.existing_instance(**values)

            neighbors.append(exc_info.value.id_values)
            add_bbg_records(neighbors[-1]['md_date'], USOSFR5 = px_last)

        assert neighbors[0]['md_date'] < md_date < neighbors[1]['md_date']

        q = IRSwapQuotable.existing_instance(**values)
        assert q.quote == pytest.approx(0.0385, abs = 1e-9)
        assert q.override_ref.id() == override.id()
    finally:
        pc.pricing_mode = PRICING_MODE.PRICING  #-- a plain lookup: nothing is ingested on the way out
        for id_values in (values, *neighbors):
            stored = IRSwapQuotable.existing_instance(_throw = False, **id_values)
            if stored is not None:
                stored.delete().throw()

        override.delete().throw()


def test_save_many_skips_a_quote_that_has_an_override_and_replaces_it_when_asked(md_db):
    pc       = switch_to_test_source(PRICING_MODE.PRICING)
    values   = swap_5y_values(pc, 'SOFR')
    tenors   = dict(prev_tenor = RDate('4Y'), next_tenor = RDate('6Y'))
    manual   = QuotableOverrideManual.of(IRSwapQuotable, values, quote = 0.0348)
    swap_id  = QuotableOverride.quotable_id_of(IRSwapQuotable, values)
    manual.save().throw()
    try:
        QuotableOverrideMissingTenor.save_many(IRSwapQuotable, values, **tenors).throw()
        assert QuotableOverride.find_by_key(IRSwapQuotable, swap_id).id() == manual.id()

        QuotableOverrideMissingTenor.save_many(IRSwapQuotable, values, replace = True, **tenors).throw()
        found = QuotableOverride.find_by_key(IRSwapQuotable, swap_id)
        assert isinstance(found, QuotableOverrideMissingTenor)
        assert (found.prev_tenor, found.next_tenor) == (RDate('4Y'), RDate('6Y'))
    finally:
        found = QuotableOverride.find_by_key(IRSwapQuotable, swap_id)
        if found is not None:
            found.delete().throw()


def test_save_many_saves_an_override_for_each_business_day_and_leaves_no_quote_in_memory(md_db):
    pc       = switch_to_test_source(PRICING_MODE.PRICING)
    values   = swap_5y_values(pc, 'SOFR')
    friday   = values['md_date']
    assert friday.isoweekday() == 5
    weekend  = [date.fromordinal(friday.toordinal() + n) for n in (1, 2)]
    swap_ids = [QuotableOverride.quotable_id_of(IRSwapQuotable, values | dict(md_date = dt)) for dt in (friday, *weekend)]
    try:
        QuotableOverrideManual.save_many(IRSwapQuotable, values, end_date = weekend[-1], quote = 0.0348).throw()
        found = [QuotableOverride.find_by_key(IRSwapQuotable, swap_id) for swap_id in swap_ids]
        assert found[0].quote == 0.0348
        assert found[1:] == [None, None]

        #-- a quote left in memory would be found as existing and never ingested
        assert IRSwapQuotable.existing_instance(_throw = False, **values) is None
    finally:
        for swap_id in swap_ids:
            found = QuotableOverride.find_by_key(IRSwapQuotable, swap_id)
            if found is not None:
                found.delete().throw()


def test_of_leaves_no_quote_in_memory(md_db):
    pc     = switch_to_test_source(PRICING_MODE.PRICING)
    values = swap_5y_values(pc, 'SOFR')
    QuotableOverrideManual.of(IRSwapQuotable, values, quote = 0.0348)
    assert IRSwapQuotable.existing_instance(_throw = False, **values) is None


def test_the_number_of_a_manual_override_can_be_changed(md_db):
    pc     = switch_to_test_source(PRICING_MODE.PRICING)
    values = swap_5y_values(pc, 'SOFR')
    QuotableOverrideManual.of(IRSwapQuotable, values, quote = 0.0348).save().throw()
    override = QuotableOverrideManual.of(IRSwapQuotable, values, quote = 0.035)
    try:
        #-- the unique index must not take a new revision of the same override for a second override
        override.save().throw()
        assert (override.quote, override._rev) == (0.035, 2)
    finally:
        override.delete().throw()
