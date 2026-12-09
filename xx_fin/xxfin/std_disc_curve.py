from core_10x.traitable import RT, T, Traitable

from xxfin.ccy import Ccy
from xxfin.ir_zero_rate_curve import ZeroRateCurve
from xxfin.pricing_context import SimplePricingContext


class StdDiscCurve(Traitable):
    """
    A ccy's standard discount curve in a pricing context: the selected ZeroRateCurve class's (see SelectableTraitableClass) on the
    ccy's discounting market, for the pricing context's mkt data.
    A runtime object, one per (pc, ccy): its curve is computed once (per cache layer) and shared by all the instruments discounted on
    it (FinInstrument.disc_curve_get), rather than each instrument looking up the curve class. A Scenario may set it for a ccy,
    re-pricing all of them, e.g.,
        StdDiscCurve(pc = pc, ccy = Ccy('USD')).curve = another_curve
    An instrument discounted otherwise (e.g., CcyForwardFunded, on the FX-funded curve) overrides its own disc_curve_get.
    """
    pc: SimplePricingContext    = RT(T.ID)
    ccy: Ccy                    = RT(T.ID)

    curve: ZeroRateCurve        = RT()

    def curve_get(self) -> ZeroRateCurve:
        return ZeroRateCurve.selected_class()(mkt_name = self.ccy.discounting_mkt_name, **self.pc.md_basis)
