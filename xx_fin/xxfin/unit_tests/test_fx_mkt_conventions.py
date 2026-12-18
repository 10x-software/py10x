from datetime import date

import pytest
from xxcommon.rdate import RDate
from xxfin.ccy import Ccy
from xxfin.fx_mkt_conventions import FXMktConventions

OCT10_25 = date(2025, 10, 10)   ## a Friday; Mon 10/13 is Columbus Day, a USD holiday


def test_non_usd_calendar():
    assert FXMktConventions('GBP/USD').non_usd_calendar is Ccy(name = 'GBP').bank_calendar
    assert FXMktConventions('USD/JPY').non_usd_calendar is Ccy(name = 'JPY').bank_calendar


@pytest.mark.parametrize('cross', ['GBP/USD', 'EUR/USD', 'AUD/USD', 'NZD/USD', 'USD/CHF', 'USD/JPY'])
def test_spot_counts_on_the_non_usd_calendar(cross):
    mc      = FXMktConventions(cross)
    spot    = date(2025, 10, 15) if cross == 'USD/JPY' else date(2025, 10, 14)     ## Mon 10/13 counts, a bizday of the non-USD ccy (not in Japan: Sports Day)
    assert mc.spot_offset.apply(OCT10_25, mc.calendar, mc.roll_rule) == date(2025, 10, 15)    ## counted on the union: Monday skipped
    assert mc.spot_date(OCT10_25) == spot


def test_spot_rolls_on_all_calendars():
    #-- T+1 (CAD): 10/13/25 is also Canadian Thanksgiving
    assert FXMktConventions('USD/CAD').spot_date(OCT10_25) == date(2025, 10, 14)
    #-- the spot date must be good on all: after the USD holiday comes one of the other ccy's, so rolling on USD alone isn't enough
    assert FXMktConventions('NZD/USD').spot_date(date(2025, 6, 17)) == date(2025, 6, 23)     ## Thu 6/19 Juneteenth, Fri 6/20 Matariki
    assert FXMktConventions('USD/JPY').spot_date(date(2029, 11, 20)) == date(2029, 11, 26)   ## Thu 11/22 Thanksgiving, Fri 11/23 Labor Thanksgiving Day


def test_period_end_date():
    mc = FXMktConventions('GBP/USD')
    #-- a bizday tenor counts as the spot does: from Fri 11/7/25, Tue 11/11 (Veterans Day) is a GBP bizday
    assert mc.period_end_date(date(2025, 11, 7), RDate('3B')) == date(2025, 11, 12)
    #-- month-based tenors from the last bizday of a month end on the last bizday of the target month
    oct31 = date(2025, 10, 31)
    assert mc.period_end_date(oct31, RDate('1M')) == date(2025, 11, 28)
    assert mc.period_end_date(oct31, RDate('3M')) == date(2026, 1, 30)
    assert mc.period_end_date(date(2025, 10, 30), RDate('1M')) == date(2025, 12, 1)   ## not a month end: 11/30 (a Sunday) rolled
    assert mc.period_end_date(oct31, RDate('1W')) == date(2025, 11, 7)
