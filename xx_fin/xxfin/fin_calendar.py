from collections.abc import Callable
from datetime import date

import QuantLib as ql
from core_10x.global_cache import cache
from core_10x.named_constant import NamedConstant
from core_10x.trait_definition import T
from xxcommon.xxcalendar import Calendar


# note: keys are bloomberg codes
class KNOWN_CALENDARS(NamedConstant, data_type = Callable):
    US      = lambda: ql.UnitedStates(ql.UnitedStates.SOFR)
    FD      = lambda: ql.UnitedStates(ql.UnitedStates.FederalReserve)
    GB      = ql.UnitedKingdom
    EUTA    = ql.TARGET
    SZ      = ql.Switzerland    ## changed from SW to bbg code
    JP      = ql.Japan
    AU      = ql.Australia
    NZ      = ql.NewZealand
    CA      = ql.Canada
    NYSE    = lambda: ql.UnitedStates(ql.UnitedStates.NYSE)     ## not a bbg code: the NYSE holidays, a base for US exchanges and price reporters
                                                                ## (CME energy, Platts US, Argus US: unlike US, open on Columbus and Veterans Day)

class FinCalendar(Calendar):
    ql_calendar_name: KNOWN_CALENDARS = T()

    ql_calendar: ql.Calendar
    start_date: date    = date(1970, 1, 1)
    end_date: date      = date(2070, 1, 1)

    @classmethod
    @cache
    def none(cls):
        return FinCalendar(_replace = True, name = '__none__', non_working_days = [])


    def ql_calendar_name_get(self):
        return KNOWN_CALENDARS.from_str(self.name)

    def ql_calendar_get(self):
        cal = self.ql_calendar_name.value()
        if not self.adjusted_for:
            return cal

        ## adjusted (e.g. FinCalendar(name = 'NYSE', adjusted_for = 'NYMEX')): a copy with the adjusted holidays, as QuantLib's addHoliday()
        ## and removeHoliday() would change every instance of the calendar, the unadjusted one's too
        res = ql.BespokeCalendar(f'{self.name}|{self.adjusted_for}')
        for weekday in (ql.Monday, ql.Tuesday, ql.Wednesday, ql.Thursday, ql.Friday, ql.Saturday, ql.Sunday):
            if cal.isWeekend(weekday):
                res.addWeekend(weekday)
        for d in self.non_working_days:
            qd = ql.Date.from_date(d)
            if not res.isWeekend(qd.weekday()):
                res.addHoliday(qd)
        return res

    def non_working_days_get(self):
        if self.adjusted_for:   ## the unadjusted calendar's days, with its CalendarAdjustment's days added and removed (Calendar's)
            return super().non_working_days_get()

        try:
            cal = self.ql_calendar
        except Exception:
            return super().non_working_days_get()

        def _gen():
            d   = ql.Date.from_date(self.start_date)
            ed  = ql.Date.from_date(self.end_date)
            while d <= ed:
                if not cal.isBusinessDay(d):
                    yield d.to_date()
                d += 1

        return list(_gen())


