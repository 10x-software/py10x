from xxcommon.rdate import TENOR_FREQUENCY

from xxfin.bbg.bbg_base_md_adapters import BbgMdAdapterIR
from xxfin.ir_swap_quotable import IRSwapQuotable


class IRSwapQuotableBbgMdAdapter(BbgMdAdapterIR):
    @classmethod
    def ticker_root(cls, q: IRSwapQuotable) -> str:
        tenor = q.tenor
        assert tenor.freq == TENOR_FREQUENCY.YEAR
        return f'{cls.bbg_mkt(q)}{tenor.count}'
