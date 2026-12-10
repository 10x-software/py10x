from xxcommon.rdate import TENOR_FREQUENCY

from xxfin.bbg.bbg_base_md_adapters import BbgMdAdapterIR
from xxfin.ir_cash_deposit_quotable import IRCashDepositQuotable


class IRCashDepositQuotableBbgMdAdapter(BbgMdAdapterIR):
    """
    Overnight: BBG's fixing index, one value a day, so no pricing source.
    A term: BBG's generic source BGN (BGNL for SARON) unless the snapshot gives one.
    """

    BBG_INDEX   = dict(
        SOFR    = 'SOFRRATE Index',
        SONIA   = 'SONIO/N Index',
        ESTR    = 'ESTRON Index',
        SARON   = 'SARON Index',
        TONA    = 'MUTKCALM Index',
        CORRA   = 'CAONREPO Index',
    )
    BBG_CUT     = dict(SARON = 'L')

    @classmethod
    def ticker_root(cls, q: IRCashDepositQuotable) -> str:
        tenor = q.tenor
        if tenor.freq == TENOR_FREQUENCY.WEEK:
            assert tenor.count == 1, tenor
            return f'{cls.bbg_mkt(q)}1Z'

        assert tenor.freq == TENOR_FREQUENCY.MONTH and 1 <= tenor.count <= 12, tenor
        bbg_tenor = chr(ord('A') + tenor.count - 1) if tenor.count < 12 else '1'
        return f'{cls.bbg_mkt(q)}{bbg_tenor}'

    @classmethod
    def single_ticker(cls, q: IRCashDepositQuotable, md_date, snapshot_value) -> tuple:
        tenor = q.tenor
        if tenor.freq == TENOR_FREQUENCY.BIZDAY:
            assert tenor.count == 1, tenor
            index = cls.BBG_INDEX.get(q.mkt_name)
            assert index, f'{cls}: {q.mkt_name} is not covered'
            return index, None

        cut = cls.BBG_CUT.get(q.mkt_name, '')
        return super().single_ticker(q, md_date, snapshot_value or f'BGN{cut}')
