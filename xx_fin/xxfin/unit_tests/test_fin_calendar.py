import pytest
from core_10x.exec_control import DEBUG_ON
from infra_10x.duckdb_store import DuckDbStore
from py10x_kernel import BTraitableProcessor
from xxfin.fin_calendar import FinCalendar


def test_save():
    with BTraitableProcessor.create_root(), DuckDbStore():
        assert not FinCalendar.existing_instance(name = 'US', _throw = False)
        with pytest.raises(ValueError, match = r'.*Instance does not exist.*'):
            FinCalendar.from_str('US|')
        with BTraitableProcessor.create_root():
            cal = FinCalendar(name = 'US')
            assert cal._rev == 0
            cal.save().throw()
            assert cal._rev == 1

        # cal = FinCalendar(name='US')
        cal = FinCalendar.existing_instance(name = 'US')
        assert cal.non_working_days
        assert cal.is_set(cal.T.non_working_days.trait)

        assert cal == FinCalendar.from_str('US|')


def test_adjusted():
    ## an adjusted calendar: the unadjusted one's holidays, with the CalendarAdjustment's added and removed, in QuantLib too; the unadjusted
    ## calendar (the same QuantLib calendar) unchanged
    import QuantLib as ql
    from datetime import date
    from xxcommon.xxcalendar import CalendarAdjustment

    day_of_mourning, columbus_day, made_up = date(2025, 1, 9), date(2025, 10, 13), date(2025, 6, 18)
    with BTraitableProcessor.create_root(), DuckDbStore():
        FinCalendar(name = 'NYSE', _replace = True).save().throw()
        CalendarAdjustment(name = 'TEST', remove_days = [day_of_mourning], add_days = [made_up], _replace = True).save().throw()
        base, adjusted = FinCalendar(name = 'NYSE'), FinCalendar(name = 'NYSE', adjusted_for = 'TEST')
        assert set(adjusted.non_working_days) == set(base.non_working_days) - {day_of_mourning} | {made_up}
        assert not base.is_bizday(day_of_mourning) and adjusted.is_bizday(day_of_mourning) and base.is_bizday(columbus_day)
        assert not adjusted.is_bizday(made_up)

        qd = lambda d: ql.Date.from_date(d)
        assert adjusted.ql_calendar.isBusinessDay(qd(day_of_mourning)) and not adjusted.ql_calendar.isBusinessDay(qd(made_up))
        assert not adjusted.ql_calendar.isBusinessDay(qd(date(2025, 10, 11)))       ## a Saturday
        assert not base.ql_calendar.isBusinessDay(qd(day_of_mourning)) and base.ql_calendar.isBusinessDay(qd(made_up))
