"""Reconciles the BBG adapters against the hand-curated dev fixtures.

Walks every (MktQuotablesScope, PricingContext, quotable_class, stub) combination of the source
'XX_DEV' and, for each one that already has an XX_DEV quote, fills a fresh quotable (a brand new,
never-saved instance under a random md_provider_name) through the BBG adapter's tickers()/fill(),
from a record holding the XX_DEV number in BBG's units, and asserts it exactly matches the XX_DEV
value. So every quote the dev scopes list has an adapter and a ticker, and the units round-trip.

Combinations with no XX_DEV quote are tracked and checked against the pinned EXPECTED_* sets below
rather than silently skipped.
"""

from datetime import date
from decimal import Decimal

import numpy as np
import uuid6
from core_10x.trait_filter import f
from core_10x.xnone import XNone
from xxfin.bbg.bbg_base_md_adapters import BbgMdAdapter, BbgMdAdapterIR
from xxfin.fx_spot_fwd_quotable import FXForwardQuotable, FXSpotQuotable
from xxfin.ir_cash_deposit_quotable import IRCashDepositQuotable
from xxfin.ir_swap_quotable import IRSwapQuotable
from xxfin.mkt_quotables_scope import MktQuotablesScope
from xxfin.pricing_context import PricingContext

EXPECTED_MISSING    = {
    ('SARON', date(2025, 5, 30)),
    ('SARON', date(2025, 10, 10)),
    ('ESTR', date(2025, 5, 30)),
    ('ESTR', date(2025, 10, 10)),
    ('TONA', date(2025, 5, 30)),
    ('CORRA', date(2025, 5, 30)),
    ('GBP/USD', date(2025, 5, 30)),
    ('EUR/USD', date(2025, 5, 30)),
    ('USD/CHF', date(2025, 5, 30)),
    ('USD/CAD', date(2025, 5, 30)),
    ('USD/JPY', date(2025, 5, 30)),
}
EXPECTED_EXTRAS     = {     #-- XX_DEV quotes the scopes leave out: the 9M deposits and GBP/USD 20Y (BBG has none), SONIA 15Y and 25Y
    ('2025-05-30', IRCashDepositQuotable):  2,  ## SOFR, SONIA 9M
    ('2025-10-10', IRCashDepositQuotable):  4,  ## SOFR, SONIA, TONA, CORRA 9M
    ('2025-10-10', FXForwardQuotable):      1,  ## GBP/USD 20Y
    ('2025-10-10', IRSwapQuotable):         2,  ## SONIA 15Y, 25Y
}


def bbg_px_last(adapter: type[BbgMdAdapter], quote: float) -> float:
    """Returns the number BBG holds for the quote: an IR rate is in percent there."""
    return float(Decimal(str(quote)) * 100) if issubclass(adapter, BbgMdAdapterIR) else quote


def test_bbg_adapters_reproduce_dev_data_quotes():
    pcs = PricingContext.load_many(f(md_source_name = 'XX_DEV'))
    assert len(pcs) > 1

    quotable_scopes = MktQuotablesScope.load_many()
    assert len(quotable_scopes) > 1

    found_classes       = set()
    test_provider_name  = uuid6.uuid7().hex
    for mqs in quotable_scopes:
        for pc in pcs:
            for q_cls, q_stub in mqs.quotable_class_and_stubs_generator(pc.md_date):
                found_classes.add(q_cls)
                q_id_traits = {**q_stub, **pc.id_values_for_quotable(q_cls, mqs.mkt_name), '_ignore_unknown_traits': True}   #-- FX spot has no tenor
                dev_q       = q_cls.existing_instance(**q_id_traits, _throw = False)
                if not dev_q:
                    assert (mqs.mkt_name, pc.md_date) in EXPECTED_MISSING
                    continue

                assert not np.isnan(dev_q.quote)

                test_q = q_cls(**q_id_traits | {'md_provider_name': test_provider_name})
                assert test_q.get_revision() == 0
                assert test_q.quote is XNone

                adapter = BbgMdAdapter.adapter_class(q_cls)
                records = {ticker: dict(PX_LAST = bbg_px_last(adapter, dev_q.quote)) for ticker, _ in adapter.tickers(test_q, pc.md_date, None)}
                assert len(records) == 1

                adapter.fill(test_q, records, None)
                assert test_q.quote == dev_q.quote, f'{dev_q}.quote={dev_q.quote!r}!={test_q.quote!r}'
                test_q.save().throw()

    assert found_classes == {IRSwapQuotable, IRCashDepositQuotable, FXForwardQuotable, FXSpotQuotable}

    for cls in found_classes:
        #-- FX spots have several EXPECTED_MISSING dates; floor is below IR/FX-forward totals.
        assert cls.collection().count(f(md_provider_name = test_provider_name)) > 3

        for pc in pcs:
            md_date = pc.md_date
            n       = cls.collection().count(f(md_provider_name = test_provider_name, md_date = md_date, trait_dir = cls.s_dir))
            m       = cls.collection().count(f(md_provider_name = 'XX_DEV', md_date = md_date, trait_dir = cls.s_dir))
            assert n + EXPECTED_EXTRAS.get((str(md_date), cls), 0) == m
            if m > 0:
                assert n > 0
