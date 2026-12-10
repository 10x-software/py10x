from dataclasses import dataclass

import pytest
from xxcommon.rdate import RDate
from xxfin.bbg.bbg_base_md_adapters import BbgMdAdapter
from xxfin.bbg.fx_spot_fwd_quotable_bbg import FXForwardQuotableBbgMdAdapter, FXSpotQuotableBbgMdAdapter
from xxfin.bbg.ir_cash_deposit_quotable_bbg import IRCashDepositQuotableBbgMdAdapter
from xxfin.bbg.ir_swap_quotable_bbg import IRSwapQuotableBbgMdAdapter
from xxfin.fx_spot_fwd_quotable import FXForwardQuotable, FXSpotQuotable
from xxfin.ir_cash_deposit_quotable import IRCashDepositQuotable
from xxfin.ir_swap_quotable import IRSwapQuotable


@dataclass
class FakeQuotable:
    """A stand-in for a MktQuotable: the tickers read only mkt_name and tenor."""

    mkt_name: str   = None
    tenor: RDate    = None
    quote: float    = None


def ticker(adapter, mkt_name: str, tenor: str = None, snapshot_value = None) -> str:
    q                           = FakeQuotable(mkt_name = mkt_name, tenor = RDate(tenor) if tenor else None)
    bbg_ticker, reader_value    = adapter.single_ticker(q, None, snapshot_value)
    assert reader_value is None  #-- BBG: the snapshot is in the ticker
    return bbg_ticker


@pytest.mark.parametrize(
    'quotable_cls, adapter',
    [
        (IRSwapQuotable,        IRSwapQuotableBbgMdAdapter),
        (IRCashDepositQuotable, IRCashDepositQuotableBbgMdAdapter),
        (FXSpotQuotable,        FXSpotQuotableBbgMdAdapter),
        (FXForwardQuotable,     FXForwardQuotableBbgMdAdapter),
    ],
)
def test_adapter_class(quotable_cls, adapter):
    assert BbgMdAdapter.adapter_class(quotable_cls) is adapter


#===================================================================================================================================
#   FX
#===================================================================================================================================


def test_fx_spot_ticker():
    assert ticker(FXSpotQuotableBbgMdAdapter, 'GBP/USD') == 'GBPUSD Curncy'
    assert ticker(FXSpotQuotableBbgMdAdapter, 'EUR/USD', snapshot_value = 'CMPL') == 'EURUSD CMPL Curncy'


def test_fx_spot_mkt_not_covered_raises():
    with pytest.raises(AssertionError):
        ticker(FXSpotQuotableBbgMdAdapter, 'XXX/YYY')


@pytest.mark.parametrize(
    'tenor, expected',
    [
        ('3M', 'GBPUSD3M Curncy'),
        ('1W', 'GBPUSD1W Curncy'),
        ('1B', 'GBPUSDON Curncy'),
        ('2B', 'GBPUSDSN Curncy'),
    ],
)
def test_fx_forward_ticker(tenor, expected):
    assert ticker(FXForwardQuotableBbgMdAdapter, 'GBP/USD', tenor) == expected


def test_fx_quote_is_px_last():
    q = FakeQuotable()
    FXSpotQuotableBbgMdAdapter.fill(q, {'GBPUSD Curncy': dict(PX_LAST = 1.2734)}, None)
    assert q.quote == 1.2734


#===================================================================================================================================
#   IR
#===================================================================================================================================


def test_ir_cash_deposit_overnight_is_the_fixing_index():
    assert ticker(IRCashDepositQuotableBbgMdAdapter, 'SOFR', '1B') == 'SOFRRATE Index'
    assert ticker(IRCashDepositQuotableBbgMdAdapter, 'SOFR', '1B', 'CMPL') == 'SOFRRATE Index'


def test_ir_cash_deposit_overnight_requires_count_one():
    with pytest.raises(AssertionError):
        ticker(IRCashDepositQuotableBbgMdAdapter, 'SOFR', '2B')


@pytest.mark.parametrize(
    'tenor, expected',
    [
        ('1W', 'USOSFR1Z BGN Curncy'),
        ('1M', 'USOSFRA BGN Curncy'),
        ('2M', 'USOSFRB BGN Curncy'),
        ('11M', 'USOSFRK BGN Curncy'),
        ('12M', 'USOSFR1 BGN Curncy'),
    ],
)
def test_ir_cash_deposit_term_ticker(tenor, expected):
    assert ticker(IRCashDepositQuotableBbgMdAdapter, 'SOFR', tenor) == expected


def test_ir_cash_deposit_bbg_cut():
    assert ticker(IRCashDepositQuotableBbgMdAdapter, 'SARON', '3M') == 'SFSNTC BGNL Curncy'
    assert ticker(IRCashDepositQuotableBbgMdAdapter, 'ESTR', '3M') == 'EESWEC BGN Curncy'


def test_ir_cash_deposit_snapshot_value_replaces_bgn():
    assert ticker(IRCashDepositQuotableBbgMdAdapter, 'SOFR', '3M', 'CMPL') == 'USOSFRC CMPL Curncy'


def test_ir_swap_ticker():
    assert ticker(IRSwapQuotableBbgMdAdapter, 'SOFR', '5Y') == 'USOSFR5 Curncy'


def test_ir_swap_non_year_tenor_raises():
    with pytest.raises(AssertionError):
        ticker(IRSwapQuotableBbgMdAdapter, 'SOFR', '6M')


def test_ir_quote_is_px_last_in_percent():
    q = FakeQuotable()
    IRSwapQuotableBbgMdAdapter.fill(q, {'USOSFR5 Curncy': dict(PX_LAST = 3.84)}, None)
    assert q.quote == 0.0384
