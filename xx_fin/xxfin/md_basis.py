from datetime import date

from core_10x.traitable import Traitable, T, RT
from xxfin.mkt_conventions import MktConventions


class MdBasis(Traitable):
    mkt_name: str   = T(T.ID | T.NOT_EMPTY)                        // 'Unique Market Name, e.g., SOFR'
    md_date: date   = T(T.ID | T.NOT_EMPTY)                        // 'Market Data Date'
    snapshot: str   = T(T.ID | T.NOT_EMPTY, default = 'CLOSE')     // 'an MdSnapshot name, e.g. CLOSE'

    mkt_conventions: MktConventions = RT()


    @classmethod
    def mkt_conventions_of(cls, mkt_name: str) -> MktConventions:
        """Returns the conventions of this class for the market; no instance of the class is needed."""
        mc_cls = cls.trait('mkt_conventions').data_type
        assert mc_cls and issubclass(mc_cls, MktConventions), 'mkt_conventions must be a subclass of MktConventions'
        return mc_cls(mkt_name)

    def mkt_conventions_get(self):
        return self.mkt_conventions_of(self.mkt_name)


