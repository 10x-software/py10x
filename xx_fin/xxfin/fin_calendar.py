from collections.abc import Callable
from datetime import date

import QuantLib as ql
from core_10x.named_constant import NamedCallable
from core_10x.trait_definition import T
from xxcommon.xxcalendar import Calendar


# note: keys are Bloomberg codes
class KNOWN_CALENDAR(NamedCallable, data_type = Callable):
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
    ql_calendar_name: KNOWN_CALENDAR = T()

    ql_calendar: ql.Calendar
    start_date: date    = date(1970, 1, 1)
    end_date: date      = date(2070, 1, 1)

    def ql_calendar_name_get(self):
        return KNOWN_CALENDAR.from_str(self.name)

    def ql_calendar_get(self):
        return self.ql_calendar_name.value()

    def non_working_days_get(self):
        if self.adjusted_for:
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


