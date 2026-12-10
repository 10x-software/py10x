from xxcommon.rdate import TENOR_FREQUENCY

from xxfin.bbg.bbg_base_md_adapters import BbgMdAdapterFX
from xxfin.fx_spot_fwd_quotable import FXForwardQuotable, FXSpotQuotable


class FXSpotQuotableBbgMdAdapter(BbgMdAdapterFX):
    @classmethod
    def ticker_root(cls, q: FXSpotQuotable) -> str:
        return cls.bbg_mkt(q)


class FXForwardQuotableBbgMdAdapter(BbgMdAdapterFX):
    BBG_BIZDAY_TENOR = {1: 'ON', 2: 'SN'}   #-- TODO: SN only if 2B is the spot offset, RDate.same_values(tenor, mkt_conventions.spot_offset)

    @classmethod
    def ticker_root(cls, q: FXForwardQuotable) -> str:
        tenor       = q.tenor
        bbg_tenor   = cls.BBG_BIZDAY_TENOR.get(tenor.count) if tenor.freq == TENOR_FREQUENCY.BIZDAY else None
        return f'{cls.bbg_mkt(q)}{bbg_tenor or tenor}'
