from __future__ import annotations

from datetime import date
from typing import Self

import numpy
from core_10x.exec_control import BTP, UPWARD_DEPS_OFF, BoundTrait, GraphDeps
from core_10x.rc import RC_TRUE
from core_10x.trait_filter import f
from core_10x.trait_method_error import TraitMethodError
from core_10x.traitable import RC, RT, Bundle, M, T
from xxcommon.curve import DateCurve
from xxcommon.rdate import BIZDAY_ROLL_RULE, RDate

from xxfin.md_basis import MdBasis
from xxfin.md_source import MdProvider
from xxfin.pricing_context import PricingContext


class MissingMktQuoteError(TraitMethodError):
    """
    A market quote that is not stored and, if the pricing context is INGESTING, could not be ingested.
    Derived from TraitMethodError only to come out of the getters as it is: an exception of another type is replaced there.
    """

    def __init__(self, quotable_class, id_values: dict):
        super().__init__(f'Instance does not exist: {quotable_class}({id_values})')
        self.quotable_class = quotable_class
        self.id_values      = id_values


#-- TODO: do we need ASSET_CLASS/typename?
class MktQuotable(MdBasis):
    md_provider_name: str   = T(T.ID | T.NOT_EMPTY)     // 'the name of the MdProvider it comes from'

    start_date: date        = RT()
    end_date: date          = RT()

    pay_date: date          = RT()

    #-- NOT_A_DEPENDENCY: a getter that asks for the quote reads the flag and then sets it
    #-- TODO (potential): the time of the last refresh in place of the bool; compared with the time the context began, it would let a second REFRESH run in one process read the quote again
    refreshed: bool         = RT(False, T.NOT_A_DEPENDENCY)     // 'read from its provider in this process: ingested or refreshed'

    def pay_date_get(self) -> date:
        return self.mkt_conventions.pay_date(self.end_date)

    @classmethod
    def existing_instance(cls, _throw: bool = True, **trait_values) -> Self:
        """
        Returns the stored quote. If the current pricing context is INGESTING, a missing quote is ingested from its provider and saved;
        with REFRESH a stored quote is read from its provider again, once. Raises MissingMktQuoteError if there is still no quote and _throw is True.
        """
        q  = super().existing_instance(_throw = False, **trait_values)
        pc = PricingContext.s_current_pc
        if pc and pc.is_ingesting():
            if q is None:
                q = cls.ingested_instance(**trait_values)
                if q is not None:
                    q.refreshed = True
            elif pc.is_refreshing() and not q.refreshed:
                try:
                    q.ingest()
                except MissingMktQuoteError:
                    pass    #-- a quote its override computes from is missing: the stored quote stays as it is, like one with no raw record

                q.refreshed = True

        if q is None and _throw:
            raise MissingMktQuoteError(cls, trait_values)

        return q

    @classmethod
    def ingested_instance(cls, **trait_values) -> Self:
        """Returns the quote filled and saved by ingest(); None if ingest() returns False."""
        q        = cls(**trait_values)
        ingested = False
        try:
            ingested = q.ingest()
        finally:
            if not ingested:
                q.evict_from_cache()    #-- a quote that could not be filled, by a False or by an exception, must not stay in memory: the next request would find it as existing

        return q if ingested else None

    def ingest(self) -> bool:
        """
        Fills the quote and saves it: by its provider's override for it, if there is one, otherwise from the provider's raw data.
        Returns False, with nothing changed, if the snapshot is not ingested or a ticker has no record.
        """
        #-- the getter that asked for the quote must not become a parent of its nodes: evicting the quote invalidates them (set/invalidate during get)
        with UPWARD_DEPS_OFF():
            override = QuotableOverride.find(self, reload = False)
            if override:
                override.fill(self)
            else:
                md_provider = MdProvider.existing_instance(name = self.md_provider_name)
                missing     = md_provider.ingest(self, self.md_date, self.snapshot)
                if missing is None or missing:
                    return False

            self.save().throw()
            return True

    s_leaf_trait_names = set()
    def __init_subclass__(cls, leaf_traits: tuple = None, inherit_leaf_traits = True, **kwargs):
        super().__init_subclass__(**kwargs)
        if leaf_traits is not None:
            if inherit_leaf_traits:
                cls.s_leaf_trait_names.update(leaf_traits)
            else:
                cls.s_leaf_trait_names = set(leaf_traits)

        assert cls.s_leaf_trait_names, 'leaf_traits may not be empty'
        assert all(cls.trait(name) for name in cls.s_leaf_trait_names), 'leaf_traits must be names of existing traits'


class SingleMktQuote(MktQuotable, leaf_traits = ('quote', )):
    quote: float         = T(fmt = '.6')
    override_ref: Bundle = T()  # forward ref to QuotableOverride

    def quote_verify(self, t, q):
        if numpy.isnan(q):
            return RC(False, 'quote must not be NaN')
        return RC_TRUE

class MktDeps(GraphDeps):
    def __init__(self, graph: BTP, bound_trait: BoundTrait, inputs_spec: dict[type, tuple[str, ...]] = None):
        if inputs_spec is None:
            leaf_class  = MktQuotable
            inputs_spec = {leaf_class: tuple(leaf_class.s_leaf_trait_names)}

        super().__init__(graph, bound_trait, inputs_spec)


class QuotableOverride(Bundle, MdBasis):
    s_id_override_attr = 'md_date'

    md_provider_name: str               = T(T.ID | T.NOT_EMPTY)     // 'the name of the MdProvider of the quote it overrides'
    quotable_class: type[MktQuotable]   = T(T.ID)

    @classmethod
    def save_many(cls, quotable: MktQuotable, end_date: date = None, replace = False, **kwargs) -> RC:
        quotable_class  = quotable.__class__
        calendar        = quotable.mkt_conventions.calendar
        start_date      = quotable.md_date
        end_date        = end_date or start_date
        dt_range        = (date.fromordinal(dt) for dt in range(start_date.toordinal(), end_date.toordinal()+1))
        overrides       = (
            cls.new_or_update(
                quotable_class=quotable_class,
                **quotable.id_trait_values(md_date = dt),
                **kwargs
            ) for dt in dt_range
        )
        return sum(
            (
                override.save() for override in overrides
                if calendar.is_bizday(override.md_date) and (replace or not override.get_revision())
            ),
            RC(True)
        )

    @classmethod
    def find(cls, quotable: MktQuotable, reload: bool = True):
        found = cls.load_many(
            f(
                f(
                    f(**quotable.id_trait_values()),
                    quotable.s_dir,
                ),
                quotable_class = quotable.__class__,
            ),
            reload = reload,
        )
        if found:
            assert len(found) == 1
            return found[0]
        return None

    def id_override_attr_values(self, quotable: MktQuotable) -> tuple[date, date]:
        calendar    = quotable.mkt_conventions.calendar
        value       = quotable.get_value(self.s_id_override_attr)
        return calendar.prev_bizday(value), calendar.next_bizday(value)

    def quotes(self, quotable: MktQuotable) -> list:
        quotable_class = quotable.__class__
        return [
            quotable_class.existing_instance(**quotable.id_trait_values(**{self.s_id_override_attr: value})).quote
            for value in self.id_override_attr_values(quotable) if value
        ]

    def set_quote(self, quotable: MktQuotable):
        # missing or bad value for date - take an average of the previous date and new one
        quotes          = self.quotes(quotable)
        quotable.quote  = sum(quotes)/len(quotes)

    def fill(self, quotable: MktQuotable):
        self.set_quote(quotable)
        quotable.override_ref = self


class QuotableOverrideMissingTenor(QuotableOverride):
    s_id_override_attr  = 'tenor'

    tenor: RDate        = T(T.ID)
    prev_tenor: RDate   = T()
    next_tenor: RDate   = T()

    def id_override_attr_values(self, quotable: MktQuotable) -> tuple[RDate, RDate]:
        return self.prev_tenor, self.next_tenor

    def set_quote(self, quotable: MktQuotable):
        # missing or bad value for tenor - linear interpolation between previous and next tenor
        quotes = self.quotes(quotable)
        if not self.next_tenor:
            quotable.quote = quotes[0]
            return

        to_date         = lambda tenor: tenor.apply(quotable.md_date, quotable.mkt_conventions.calendar, BIZDAY_ROLL_RULE.FOLLOWING)
        quotable.quote  = DateCurve(
            dates               = [to_date(tenor) for tenor in (self.prev_tenor, self.next_tenor)],
            values              = quotes,
            beginning_of_time   = to_date(self.prev_tenor),
        ).value(to_date(quotable.tenor))
