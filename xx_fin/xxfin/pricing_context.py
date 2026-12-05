from __future__ import annotations

from datetime import date

from core_10x.named_constant import Enum
from core_10x.rc import RC
from core_10x.traitable import RT, T, Traitable

from xxfin.snapshot import SNAPSHOT
from xxfin.xxfin_env_vars import XXFinEnvVars


class PRICING_MODE(Enum):
    PRICING     = ()
    MKT_RISK    = ()

class SimplePricingContext(Traitable):
    """
    Trivial pricing context - it's not recommended for a real portfolio (more complex and realistic PC would use at least its own
    Cache Layer).
    """
    pricing_mode: PRICING_MODE  = T(PRICING_MODE.PRICING)

    mkt_data_provider_name: str = T(T.NOT_EMPTY)       // 'Mkt Data Provider Name, e.g., BBG'
    md_date: date               = T(T.NOT_EMPTY)       // 'Mkt Data Date'
    snapshot: SNAPSHOT          = T(SNAPSHOT.CLOSE)    // 'Mkt Data Date time snapshot, most often symbolic'
    pricing_date: date          = RT()                 // 'the date present values are taken to; md_date by default (not part of md_basis: the mkt data is the same)'
    fixings_date: date          = RT()                 // 'fixings are actual up to this date (incl.), projected from the fwd curves in effect after it; md_date by default'

    md_basis: dict              = RT()  #-- TODO: EVAL_ONCE | READ_ONLY ?

    def pricing_date_get(self) -> date:
        return self.md_date

    def pricing_date_set(self, trait, d: date) -> RC:
        if d < self.md_date:
            return RC(False, f'pricing_date {d} must not be before md_date {self.md_date}')
        return self.raw_set_trait_value(trait, d)

    ## The fixings cutoff, separate from md_date for the P&L explain: e.g., pricing on the new day's mkt (md_date = pd = new) with
    ## the prev day's fixings knowledge (fixings_date = prev), so the fixings in (prev, new] are projected, not actual.
    ## It may be before md_date (then the projection is off the md_date curves, which the explain sets to the prev day's), not after pd
    def fixings_date_get(self) -> date:
        return self.md_date

    def fixings_date_set(self, trait, d: date) -> RC:
        if d > self.pricing_date:
            return RC(False, f'fixings_date {d} must not be after pricing_date {self.pricing_date}')
        return self.raw_set_trait_value(trait, d)

    def md_basis_get(self) -> dict:
        return dict(
            provider_name   = self.mkt_data_provider_name,
            md_date         = self.md_date,
            snapshot        = self.snapshot,
        )

    s_current_pc = None
    @classmethod
    def current(cls) -> SimplePricingContext:
        pc = cls.s_current_pc
        assert pc, 'Current pricing context not set'
        return pc

    def end_using(self):
        assert self is PricingContext.s_current_pc, f'Using a different pricing context = {self.s_current_pc} != {self}'
        self.__class__.s_current_pc = None

    def begin_using(self):
        assert not PricingContext.s_current_pc, f'Already within a pricing context = {self.s_current_pc}'
        self.__class__.s_current_pc = self

    def __enter__(self):
        self.begin_using()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.end_using()

class PricingContext(SimplePricingContext):
    name: str   = T(T.ID)

    @classmethod
    def current(cls) -> PricingContext:
        pc = cls.s_current_pc
        if not pc:
            pc_name = XXFinEnvVars.default_pricing_context_name
            if not pc_name:
                raise AssertionError('No pricing context is set')

            pc = PricingContext.existing_instance(name = pc_name)
            pc.begin_using()

        return pc
