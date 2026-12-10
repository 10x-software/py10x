from __future__ import annotations

from datetime import date

from core_10x.traitable import RC, RT, M, T, Traitable

from xxfin.mkt_conventions import MktConventions


class MktDataBasis(Traitable):
    md_source_name: str     = RT(T.ID_LIKE)         // 'an MdSource name: an input to md_origin_name, never stored'
    md_origin_name: str     = T(T.ID | T.NOT_EMPTY) // 'where the data comes from: a provider name for a quote, a source name for a curve'
    mkt_name: str           = T(T.ID | T.NOT_EMPTY) // 'Unique Market Name, e.g., SOFR'
    md_date: date           = T(T.ID | T.NOT_EMPTY) // 'Mkt Data Date'
    snapshot: str           = T(T.ID | T.NOT_EMPTY, default = 'CLOSE') // 'an MdSnapshot name, e.g. CLOSE'

    md_basis: dict                  = RT()

    mkt_conventions: MktConventions = RT()

    def mkt_conventions_get(self):
        mc_cls = self.T.mkt_conventions.data_type
        assert mc_cls and issubclass(mc_cls, MktConventions), 'mkt_conventions must be a subclass of MktConventions'
        return mc_cls(self.mkt_name)

    def md_basis_get(self) -> dict:
        return dict(
            mkt_name        = self.mkt_name,
            md_date         = self.md_date,
            md_source_name  = self.md_basis_source_name(),
            snapshot        = self.snapshot
        )

    def md_basis_source_name(self) -> str:
        """The source this object hands on to what it builds."""
        raise NotImplementedError(f'{self.__class__}: hands on no source')

