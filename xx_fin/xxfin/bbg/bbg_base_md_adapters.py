from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from xxfin.md_source import MdAdapter

if TYPE_CHECKING:
    from datetime import date

    from xxfin.mkt_quotable import MktQuotable


class BbgMdAdapter(MdAdapter):
    """
    Case (a): the snapshot value is BBG's pricing source, put into the ticker, e.g. 'USOSFR5 CMPL Curncy'.
    None: BBG's default source.
    """

    SUFFIX  = None
    BBG_MKT = dict()

    @classmethod
    def bbg_mkt(cls, q: MktQuotable) -> str:
        bbg_mkt = cls.BBG_MKT.get(q.mkt_name)
        assert bbg_mkt, f'{cls}: {q.mkt_name} is not covered'
        return bbg_mkt

    @classmethod
    def ticker_root(cls, q: MktQuotable) -> str:
        """The ticker without the pricing source and the suffix, e.g. 'USOSFR5'."""
        raise NotImplementedError

    @classmethod
    def single_ticker(cls, q: MktQuotable, md_date: date, snapshot_value) -> tuple:
        source = f' {snapshot_value}' if snapshot_value else ''
        return f'{cls.ticker_root(q)}{source}{cls.SUFFIX}', None

    @classmethod
    def adjust_quote(cls, raw_value: float) -> float:
        return raw_value

    @classmethod
    def fill_single(cls, q: MktQuotable, record: dict, snapshot_value):
        q.quote = cls.adjust_quote(record['PX_LAST'])


class BbgMdAdapterIRFX(BbgMdAdapter):
    SUFFIX = ' Curncy'


class BbgMdAdapterIR(BbgMdAdapterIRFX):
    BBG_MKT = dict(
        SOFR    = 'USOSFR',
        SONIA   = 'BPSWS',
        ESTR    = 'EESWE',
        SARON   = 'SFSNT',
        TONA    = 'JYSO',
        CORRA   = 'CDSO',
    )

    @classmethod
    def adjust_quote(cls, raw_value: float) -> float:
        return float(Decimal(str(raw_value)) / 100)


class BbgMdAdapterFX(BbgMdAdapterIRFX):
    BBG_MKT = {
        'GBP/USD':  'GBPUSD',
        'EUR/USD':  'EURUSD',
        'USD/CAD':  'USDCAD',
        'USD/CHF':  'USDCHF',
        'USD/JPY':  'USDJPY',
    }
