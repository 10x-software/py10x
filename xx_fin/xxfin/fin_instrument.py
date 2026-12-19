from __future__ import annotations

from datetime import date, datetime

from core_10x.basket import Basket
from core_10x.named_constant import NamedCallable
from core_10x.rel_db import RelDb
from core_10x.trait_method_error import TraitMethodError
from core_10x.traitable import RT, T, Traitable
from core_10x.xnone import XNone

from xxfin.ccy_cross import Ccy, CcyCross
from xxfin.fx_forward_curve import FXForwardCurveSimple
from xxfin.fx_rate import FxRate
from xxfin.ir_rate_mkt_conventions import IRRateMktConventions
from xxfin.ir_zero_rate_curve import ZeroRateCurve
from xxfin.mkt_conventions import MktConventions
from xxfin.mkt_quotable import MissingMktQuoteError
from xxfin.pricing_context import PricingContext


class FIN_AGGREGATOR(NamedCallable):
    PRICE       = lambda value_qtys: sum(value * qty for value, qty in value_qtys)
    PRICE_CCY   = PRICE


class FinBasket(Basket):
    def base_class_get(self):
        return FinInstrument    # forward ref: FinInstrument is below

    def aggregator_class_get(self):
        return FIN_AGGREGATOR

    def fire_lifecycle(self) -> FinBasket:
        """
        Every member ready to fire today (per its own lifecycle_transform()) is replaced by its
        transform basket, scaled by its weight in self; anything not ready passes through unchanged.
        """
        fired = FinBasket(base_class = self.base_class, aggregator_class = self.aggregator_class)
        for inst, qty in self.members_qtys():
            transform = inst.lifecycle_transform()
            if transform is XNone:
                fired.add(inst, qty)
            else:
                for t_inst, t_qty in transform.members_qtys():
                    fired.add(t_inst, qty * t_qty)

        return fired

    def ingest_mkt_data(self) -> tuple:
        """
        Asks each member for its price, one by one, so that every market quote in use is ingested if missing.
        Needs an INGESTING pricing context. Returns two dicts of the members that could not be priced, each with its exception:
        the ones with a missing quote, and the ones where a getter failed for another reason.
        """
        assert PricingContext.current().is_ingesting(), 'An INGESTING pricing context is needed'

        missing_quotes = {}
        failed         = {}
        with RelDb.batch():     #-- MdReaderRelTable opens its RelDb per ticker
            for inst, _qty in self.members_qtys():
                try:
                    _ = inst.price
                except MissingMktQuoteError as e:
                    missing_quotes[inst] = e
                except TraitMethodError as e:
                    failed[inst] = e

        return missing_quotes, failed


class FinInstrument(Traitable):
    denominated: Ccy            = T()
    price: float                = RT()

    disc_curve: ZeroRateCurve   = RT()
    leaves: FinBasket           = RT()

    ## TODO: retired in favor of runtime discovery via GraphDeps/MktDeps (see mkt_deps_design_notes.md) --
    ##       kept commented for possible future use in simulation scenarios that need dependency shape
    ##       without a full price evaluation. OK to discard outright instead?
    # mkt_deps_for_discounting: dict  = RT()
    # mkt_deps: dict      = RT()  ## {quotable_class: basket of quotables}

    ## TODO: retired -- see note above
    # def mkt_deps_for_discounting_get(self) -> dict:
    #     return self.disc_curve.quotables_prior_to(self.max_date())
    #
    # def mkt_deps_for_ccy(self, ccy: Ccy) -> dict:
    #     denom = self.denominated
    #     if denom == ccy:
    #         return {}
    #
    #     pc = PricingContext.current()
    #     md_basis = pc.md_basis
    #     max_date = self.max_date()
    #     _, cross1, _, cross2 = CcyCross.resolve(base_ccy = ccy, quote_ccy = denom)
    #     fxc = FXForwardCurveSimple(mkt_name = cross1.cross, **md_basis)
    #     quotables = {k:v.copy() for k, v in fxc.quotables_prior_to(max_date).items()}
    #     # quotables = dict(fxc.quotables_prior_to(max_date))
    #     if cross2:
    #         fxc2 = FXForwardCurveSimple(mkt_name = cross2.cross, **md_basis)
    #         quotables2 = fxc2.quotables_prior_to(max_date)
    #         for q_cls, objs in quotables2.items():
    #             ex_objs = quotables.get(q_cls)
    #             if ex_objs is None:
    #                 quotables[q_cls] = objs
    #             else:
    #                 ex_objs.extend(objs)
    #
    #     return quotables
    #
    # def mkt_deps_get(self) -> dict:
    #     raise NotImplementedError    # pragma: no cover

    ## TODO: why there was "t" argument??
    # def denominated_choices(self, t) -> dict:
    def denominated_choices(self) -> dict:
        return { ccy.name: ccy for ccy in Ccy.load_many() }

    def price_ccy(self, ccy: Ccy) -> float:
        pc              = PricingContext.current()
        denom           = self.denominated
        price           = self.price
        if denom.name == ccy.name:
            return price
        cross           = CcyCross(quote_ccy = ccy, base_ccy = denom)
        fx_rate_object  = FxRate(cross_name = cross.cross)
        fx_rate         = fx_rate_object.rate(pc.pricing_date)
        return price * fx_rate

    def disc_curve_get(self) -> ZeroRateCurve:
        pc = PricingContext.current()
        return ZeroRateCurve.selected_class()(**pc.id_values_for_synthetic(self.denominated.discounting_mkt_name))

    def leaves_get(self) -> FinBasket:
        basket = FinBasket()
        basket.add(self, 1.)
        return basket

    def discount_factor(self, d: date) -> float:    ## to the pricing date
        pc = PricingContext.current()
        pd = pc.pricing_date
        if d <= pd:
            return 1.

        ## denom (USD) -> rate (SOFR) -> Disc Curve -> disc_fact(pay_date)
        zrc         = self.disc_curve
        rate_curve  = zrc.payload
        ## the curve's own anchor, normally md_date; not pc.md_date, as the payload may be another day's curve (the P&L explain
        ## sets the new day's curve payloads to the prev day's ones, i.e., pd = new on prev's curves)
        anchor      = rate_curve.beginning_of_time_as_date() or pc.md_date
        if pd == anchor:
            return rate_curve.discount_factor(d, anchor)

        ## "riding" the anchor's curve: the fwd discount factor pd -> d, i.e., DF(anchor, d) / DF(anchor, pd);
        ## not discount_factor(d, pd), which would re-apply the anchor's zero rate to d over the shorter time from pd
        assert anchor < pd, f'{zrc}: curve anchored at {anchor}, after pricing_date {pd}'
        return rate_curve.discount_factor_fwd(pd, d, anchor)

    #-- Last date of the instrument, i.e., nothing may change its price after that date
    def max_date(self) -> date:
        raise NotImplementedError    # pragma: no cover

    def next_lifecycle_date(self, from_date: date) -> date:
        """
        The first date on or after `from_date` at which this instrument's lifecycle might fire --
        a coupon, a maturity, an option expiry, a barrier observation. `XNone` if there is none.
        An instrument observed daily (a barrier) returns `from_date` itself, but `XNone` from `date.min`: it
        has no first date (see first_lifecycle_date()).
        A plain instrument has no lifecycle.
        """
        return XNone

    def first_lifecycle_date(self) -> date:
        """
        This instrument's first lifecycle date; `XNone` if it has no lifecycle, or is observed daily (a barrier).
        Not to be overridden: it's next_lifecycle_date() from the earliest date.
        """
        return self.next_lifecycle_date(date.min)

    def lifecycle_transform(self) -> FinBasket:
        """
        What one unit of this instrument becomes on today's firing -- i.e. as of PricingContext.current().md_date
        or XNone if nothing fires (a market-dependent no-op, e.g. a barrier not yet breached).
        A plain instrument has no lifecycle.
        """
        return XNone


class PerpetualFinInstrument(FinInstrument):
    def max_date(self) -> date:
        return datetime.max.date()

## TODO: should we have a special case of instruments with 1 mkt context
class FinInstrumentSingleMarket(FinInstrument):
    mkt_name: str                   = T(T.ID)
    denominated: Ccy                = RT()      #-- not storable anymore
    mkt_conventions: MktConventions = RT()

    def mkt_conventions_get(self):
        return self.__class__.s_mkt_conventions_class(self.mkt_name)

    def denominated_get(self) -> Ccy:
        return self.mkt_conventions.ccy

    s_mkt_conventions_class = None
    def __init_subclass__(cls, mkt_conventions_class = None, **kwargs):
        if mkt_conventions_class:
            cls.s_mkt_conventions_class = mkt_conventions_class

        assert cls.s_mkt_conventions_class and issubclass(cls.s_mkt_conventions_class, MktConventions), f'{cls} - mkt_conventions_class must be subclass of MktConventions'
        super().__init_subclass__(**kwargs)

