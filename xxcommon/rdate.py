from __future__ import annotations

import functools
import math
import re
from datetime import date
from functools import partial

from core_10x.named_constant import NamedConstant, NamedConstantTable
from core_10x.nucleus import Nucleus
from dateutil.relativedelta import relativedelta as delta

from xxcommon.xxcalendar import Calendar


#=====
#   Biz Day Roll Rules
#   1. Preceding (rolls backwards): go to the prev biz day, if not already
#   2. Following (rolls forward):   go to the next biz day, if not already
#   3. Modified following:          go to the next biz day unless the next biz day is in the next month, otherwise go to 1.
#   4. Modified preceding:          go to the prev biz day unless the prev biz day is in the prev month, otherwise go to 2.
#=====
def bizday_roll_preceding(d: date, cal: Calendar) -> date:
    if cal.is_bizday(d):
        return d

    return cal.prev_bizday(d)


def bizday_roll_following(d: date, cal: Calendar) -> date:
    if cal.is_bizday(d):
        return d

    return cal.next_bizday(d)


def bizday_roll_mod_following(d: date, cal: Calendar) -> date:
    if cal.is_bizday(d):
        return d

    res = cal.next_bizday(d)
    return res if res.month == d.month else cal.prev_bizday(d)


def bizday_roll_mod_preceding(d: date, cal: Calendar) -> date:
    if cal.is_bizday(d):
        return d

    res = cal.prev_bizday(d)
    return res if res.month == d.month else cal.next_bizday(d)

class BIZDAY_ROLL_RULE(NamedConstant):
    PRECEDING       = bizday_roll_preceding
    FOLLOWING       = bizday_roll_following
    MOD_FOLLOWING   = bizday_roll_mod_following
    MOD_PRECEDING   = bizday_roll_mod_preceding
    NO_ROLL         = lambda d, cal: d

class TENOR_FREQUENCY(NamedConstant):
    BIZDAY      = ()
    CALDAY      = ()
    WEEK        = ()
    MONTH       = ()
    QUARTER     = ()
    HALF_YEAR   = ()
    YEAR        = ()
    SOM         = ()
    EOM         = ()
    #IMM_QUARTER = ()   # TODO - use later

class TENOR_PARAMS(NamedConstant):
    CHAR            = ()
    RDATE_FUNC      = ()
    CONVERSIONS     = ()
    MIN_FREQUENCY   = ()

FREQUENCY_TABLE = NamedConstantTable(TENOR_FREQUENCY, TENOR_PARAMS,
    #              CHAR         RDATE_FUNC                                  CONVERSIONS                                         MIN_FREQUENCY
    BIZDAY      = ('B',         None,                                       None,                                               None),
    CALDAY      = ('C',         lambda d, n: d + delta(days    = n),        dict(C = 1,     W = 1/7),                           TENOR_FREQUENCY.CALDAY),
    WEEK        = ('W',         lambda d, n: d + delta(weeks   = n),        dict(C = 7,     W = 1),                             TENOR_FREQUENCY.CALDAY),
    MONTH       = ('M',         lambda d, n: d + delta(months  = n),        dict(M = 1,     Q = 1/3,    S = 1/6,    Y = 1/12),  TENOR_FREQUENCY.MONTH),
    QUARTER     = ('Q',         lambda d, n: d + delta(months  = n * 3),    dict(M = 3,     Q = 1,      S = 0.5,    Y = 0.25),  TENOR_FREQUENCY.MONTH),
    HALF_YEAR   = ('S',         lambda d, n: d + delta(months  = n * 6),    dict(M = 6,     Q = 2,      S = 1,      Y = 0.5),   TENOR_FREQUENCY.MONTH),
    YEAR        = ('Y',         lambda d, n: d + delta(years   = n),        dict(M = 12,    Q = 4,      S = 2,      Y = 1),     TENOR_FREQUENCY.MONTH),

    SOM         = ('SOM',       lambda d, n: date(d.year, d.month, 1) + delta(months = n),                          None,       None),
    EOM         = ('EOM',       lambda d, n: date(d.year, d.month, 1) + delta(months = n+1) + delta(days = -1),     None,       None),

    #IMM_QUARTER = ( 'IMM',      lambda d, n: IMMQuarter.which( d ).ith( n ).last(), None,                                               None ),
)

class PROPAGATE_DATES(NamedConstant):
    BACKWARD    = ()  ## BACKWARD period propagation is more standard for G10 interest rate swaps
    FORWARD     = ()

class RDate(Nucleus):
    """
    rd = RDate('1Y')
    dt = date(2025, 1, 1)
    rd.apply(dt, Calendar.existing_instance_by_id('FB'), BIZDAY_ROLL_RULE.FOLLOWING)
    -> date(2026, 1, 1)
    """

    s_tenor_frequency_class = TENOR_FREQUENCY
    s_frequency_table       = FREQUENCY_TABLE
    def __init_subclass__(cls, tenor_frequency_class: type[TENOR_FREQUENCY] = None, frequency_table: NamedConstantTable = None):
        assert tenor_frequency_class and issubclass(tenor_frequency_class, TENOR_FREQUENCY), 'tenor_frequency_class must be a subclass of TENOR_FREQUENCY'
        assert frequency_table and isinstance(frequency_table, NamedConstantTable) and frequency_table.named_constant_class is tenor_frequency_class, f"""
        frequency_table's named_constant_class must be {tenor_frequency_class}
        """
        cls.s_tenor_frequency_class = tenor_frequency_class
        cls.s_frequency_table       = frequency_table

    # s_spot_tenors = { 'ON', 'TN', 'SN' }

    #-- RDate('3M') or RDate(TENOR_FREQUENCY.MONTH, 3)
    # def __init__(self, symbol_or_frequency = None, count: int = None):
    def __init__(self, symbol: str = None, freq: TENOR_FREQUENCY = None, count: int = None):
        cls = self.__class__
        if symbol is not None:
            match   = re.match(r'(-?\d+)([a-zA-Z]+)', symbol)
            count   = int(match.group(1))
            letter  = match.group(2)

            freq = cls.s_frequency_table.primary_key(TENOR_PARAMS.CHAR, letter.upper())
            if freq is None:
                raise AttributeError(f"Invalid tenor symbol '{symbol}'")

        else:
            assert freq is not None, 'freq must be a valid TENOR_FREQUENCY'
            if count is None:
                count = 1

        self.freq   = freq
        self.count  = count

    def symbol(self) -> str:
        return f'{self.count}{self.__class__.s_frequency_table[self.freq][TENOR_PARAMS.CHAR]}'

    #---- Nucleus methods
    def to_str(self) -> str:
        return self.symbol()

    def serialize(self, embed: bool):
        return self.symbol()

    @classmethod
    def deserialize(cls, serialized_data) -> Nucleus:
        return cls(symbol = serialized_data)

    @classmethod
    def from_str(cls, s: str) -> Nucleus:
        return cls(symbol = s)

    @classmethod
    def from_any_xstr(cls, value) -> Nucleus:
        if isinstance(value, cls):
            return cls(freq = value.freq, count = value.count)

        if isinstance(value, tuple):
            if len(value) != 2:
                raise AssertionError('tenor frequency and count are expected')
            return cls(freq = value[0], count = value[1])

        raise AssertionError('unexpected type')

    @classmethod
    def same_values(cls, value1, value2) -> bool:
        return value1.freq == value2.freq and value1.count == value2.count

    def apply(self, d: date, cal: Calendar, roll_rule: BIZDAY_ROLL_RULE) -> date:
        cls = self.__class__
        if self.freq is cls.s_tenor_frequency_class.BIZDAY:
            not_rolled = cal.advance_bizdays(d, self.count)     ## roll to bizday for '0B'
        else:
            fn          = cls.s_frequency_table[self.freq][TENOR_PARAMS.RDATE_FUNC]
            not_rolled  = fn(d, self.count)

        return roll_rule(not_rolled, cal)

    def apply_no_roll(self, d: date) -> date:
        assert self.freq != TENOR_FREQUENCY.BIZDAY, f'apply_no_roll() is not applicable for BIZDAY type RDate {self.symbol()}'
        return self.apply(d, Calendar.none(), BIZDAY_ROLL_RULE.NO_ROLL)

    def apply_respecting_month_end(self, d: date, cal: Calendar, roll_rule: BIZDAY_ROLL_RULE) -> date:
        """
        apply(), but a month-based tenor (M, Q, S, Y) from the last bizday of a month ends on the last bizday of the target month,
        e.g. '1M' from Fri 10/31/25 gives Fri 11/28/25, not 11/30 (a Sunday) rolled
        """
        cls     = self.__class__
        freqs   = cls.s_tenor_frequency_class
        if cls.s_frequency_table[self.freq][TENOR_PARAMS.MIN_FREQUENCY] is freqs.MONTH:
            last_bizday = BIZDAY_ROLL_RULE.PRECEDING
            if cls(freq = freqs.EOM, count = 0).apply(d, cal, last_bizday) == d:
                _, in_months = cls(freq = freqs.MONTH, count = 1).equate_freq(self)
                return cls(freq = freqs.EOM, count = in_months.count).apply(d, cal, last_bizday)

        return self.apply(d, cal, roll_rule)

    @classmethod
    def apply_rule(cls, d: date, cal: Calendar, roll_rule: BIZDAY_ROLL_RULE, comma_separated_rdates_str: str, roll_last_only: bool = False) -> date:
        """
        Applies the rdates left to right, rolling after each one; with roll_last_only, only the *B steps (so a '0B' still rolls) and the
        result are rolled, e.g. '-1M,24C,0B,-3B' PRECEDING from 12/1/25: 11/1/25 (a Saturday) isn't rolled back to 10/31, so 24C gives 11/25
        """
        for rdate_symbol in comma_separated_rdates_str.split(','):
            rdate   = RDate(symbol = rdate_symbol)
            rolled  = not roll_last_only or rdate.freq is TENOR_FREQUENCY.BIZDAY
            d       = rdate.apply(d, cal, roll_rule if rolled else BIZDAY_ROLL_RULE.NO_ROLL)
        return roll_rule(d, cal) if roll_last_only else d

    def conversion_freq_multiplier(self, other_freq: TENOR_FREQUENCY) -> float:
        my_freq = self.freq
        if my_freq is other_freq:
            return 1.0

        freq_table      = self.__class__.s_frequency_table
        conversion_map  = freq_table[my_freq][TENOR_PARAMS.CONVERSIONS]
        if not conversion_map:
            raise ValueError(f'{my_freq} cannot be converted into any other frequency')

        multiplier = conversion_map.get(freq_table[other_freq][TENOR_PARAMS.CHAR])
        if not multiplier:
            raise ValueError(f'cannot get a conversion multiplier from {my_freq} to {other_freq}')

        return multiplier

    def equate_freq(self, other: RDate) -> tuple:
        if self.freq is other.freq:
            return (self, other)

        mult    = self.conversion_freq_multiplier(other.freq)  #-- either int or 1/int
        mult_i  = int(mult)
        if mult_i >= 1:
            return (RDate(freq = other.freq, count = self.count * mult_i), other)

        return (self, RDate(freq = self.freq, count = other.count * int(1 / mult)))

    def _fract_count_to_RDate(self, count: float, freq: TENOR_FREQUENCY, freq_to_try: TENOR_FREQUENCY) -> RDate:
        if math.isclose(count, round(count)):
            return RDate(freq = freq, count = round(count))

        conv_to_min_freq = self.conversion_freq_multiplier(freq_to_try)
        return RDate(freq = freq_to_try, count = round(conv_to_min_freq * count))

    def multadd(self, mult: float, add, freq_to_try_for_fract_count = None) -> RDate:
        if isinstance(add, (int, float)):
            if add:
                raise ValueError(f'cannot add a non-zero number {add} to RDate {self}: the result is ambiguous')

            return self._fract_count_to_RDate(mult * self.count, self.freq, freq_to_try_for_fract_count)

        if isinstance(add, str):
            try:
                add = RDate(add)
            except Exception as e:
                raise ValueError(f'cannot convert adder {add} to RDate') from e

        if isinstance(add, RDate):
            rd1, rd2 = self.equate_freq(add)
            return self._fract_count_to_RDate(mult * rd1.count + rd2.count, rd1.freq, freq_to_try_for_fract_count)

        raise ValueError(f'cannot calc a linear combination of {mult} * {self} + {add}')

    def __mul__(self, other: float) -> RDate:
        return self.multadd(other, 0, freq_to_try_for_fract_count = self.__class__.s_frequency_table[self.freq][TENOR_PARAMS.MIN_FREQUENCY])

    def __rmul__(self, other: float) -> RDate:
        return self.multadd(other, 0, freq_to_try_for_fract_count = self.__class__.s_frequency_table[self.freq][TENOR_PARAMS.MIN_FREQUENCY])

    def __truediv__(self, other):
        if isinstance(other, (int, float)):
            return self.multadd(1 / other, 0, freq_to_try_for_fract_count = self.__class__.s_frequency_table[self.freq][TENOR_PARAMS.MIN_FREQUENCY])

        rd1, rd2 = self.equate_freq(other)
        return rd1.count / rd2.count

    def __add__(self, other) -> RDate:
        return self.multadd(1.0, other, freq_to_try_for_fract_count = self.__class__.s_frequency_table[self.freq][TENOR_PARAMS.MIN_FREQUENCY])

    @classmethod
    def add_bizdays(cls, d: date, biz_days: int, cal: Calendar, roll_rule: BIZDAY_ROLL_RULE) -> date:
        not_rolled = cal.advance_bizdays(d, biz_days)
        return roll_rule(not_rolled, cal)

    @classmethod
    def roll_to_bizday(cls, d: date, cal: Calendar, roll_rule: BIZDAY_ROLL_RULE) -> date:
        return roll_rule(d, cal)

    class RELOP(NamedConstant):
        LT = date.__lt__
        GT = date.__gt__
        EQ = date.__eq__
        NE = date.__ne__
        LE = date.__le__
        GE = date.__ge__

    @classmethod
    def relop(cls, rel_op: RELOP, rd1: RDate, rd2: RDate, d: date, cal: Calendar, roll_rule: BIZDAY_ROLL_RULE) -> bool:
        d1 = rd1.apply(d, cal, roll_rule)
        d2 = rd2.apply(d, cal, roll_rule)
        return rel_op(d1, d2)

    @classmethod
    def from_tenors(cls, tenors_str: str, delim = ',') -> list:
        tenors = tenors_str.split(delim)
        return [RDate(tenor.strip()) for tenor in tenors]

    ## the dates are generated unadjusted, each n steps from the unadjusted start (FORWARD) or end (BACKWARD), and rolled after that,
    ## so FORWARD and BACKWARD give the same schedule for a whole number of periods, unless the anchor's day of the month is cut short
    ## in some month, e.g., 6M quarterly from Aug 30: FORWARD gives Nov 30, BACKWARD from Feb 28 gives Nov 28
    def dates_schedule(self, start: date, end: date, calendar: Calendar, roll_rule: BIZDAY_ROLL_RULE, date_propagation: PROPAGATE_DATES, allow_stub = True) -> list:
        if end < start:
            raise ValueError(f'end date {end} is before start date {start}')

        if end == start:
            return [roll_rule(start, calendar)]

        if date_propagation == PROPAGATE_DATES.BACKWARD:
            begin       = end
            finish      = start
            dir         = -1
            precedes    = lambda x, y: x > y   #-- x comes before y in the direction of propagation
        else:
            begin       = start
            finish      = end
            dir         = 1
            precedes    = lambda x, y: x < y

        unadjusted  = [begin]
        num_steps   = 0
        while True:
            #-- step from begin, not from the previous date: chained month steps drift at month ends,
            #   e.g., Nov 30 -> Feb 28 -> May 28 instead of Nov 30 -> Feb 28 -> May 30
            num_steps += 1
            next_date = (self * (dir * num_steps)).apply(begin, calendar, BIZDAY_ROLL_RULE.NO_ROLL)
            if not precedes(unadjusted[-1], next_date):
                raise ValueError(f'infinite loop: next date {next_date} vs previous date {unadjusted[-1]} for date_propagation = {date_propagation.name}')
            if not precedes(next_date, finish):
                break
            unadjusted.append(next_date)

        if next_date != finish and not allow_stub:
            raise ValueError(f'the date sequence has a stub period bound by {unadjusted[-1]} and {finish}')

        unadjusted.append(finish)

        #-- a stub too short to survive the roll collapses into its neighbor
        return sorted({roll_rule(d, calendar) for d in unadjusted})

    def period_dates(self, start: date, end: date, calendar: Calendar, roll_rule: BIZDAY_ROLL_RULE, date_propagation: PROPAGATE_DATES, allow_stub = True) -> tuple:
        all_dates   = self.dates_schedule(start, end, calendar, roll_rule, date_propagation, allow_stub)
        start_dates = all_dates[:-1]
        end_dates   = all_dates[1:]

        return start_dates, end_dates, all_dates

    ## if the tenor is not an integral multiple of the frequency (e.g., 30-month annual swap: tenor = 5S, freq = YEAR)
    ## then there would be a period "shorter than the frequency" (e.g., half-year in the 30-month annual swap)
    ## call such a period a STUB. it maybe in the front (1st period) for BACKWARD propagation or in the back (last period) for FORWARD
    def period_dates_for_tenor(self, start: date, tenor: RDate, calendar: Calendar, roll_rule: BIZDAY_ROLL_RULE, date_propagation: PROPAGATE_DATES, allow_stub = True) -> tuple:
        end = tenor.apply(start, calendar, BIZDAY_ROLL_RULE.NO_ROLL)    #-- unadjusted: the schedule rolls its own dates
        return self.period_dates(start, end, calendar, roll_rule, date_propagation, allow_stub)

    @classmethod
    def bizdays_for_period(cls, start_date: date, end_date: date, calendar: Calendar) -> list:
        if end_date < start_date:
            start_date, end_date = end_date, start_date

        bizdays = []
        d       = RDate.roll_to_bizday(start_date, calendar, BIZDAY_ROLL_RULE.FOLLOWING)
        while d <= end_date:
            bizdays.append(d)
            d = RDate.add_bizdays(d, 1, calendar, BIZDAY_ROLL_RULE.NO_ROLL)

        return bizdays

    @classmethod
    def apply_bound(cls, rdate: RDate = None, cal: Calendar = None, roll_rule: BIZDAY_ROLL_RULE = None):
        kwargs = {}
        if rdate is not None:
            kwargs['rdate'] = rdate
        if cal is not None:
            kwargs['cal'] = cal
        if roll_rule is not None:
            kwargs['roll_rule'] = roll_rule
        return functools.partial(cls.apply, **kwargs)

    @classmethod
    def prior_to(cls, ordered_rdates: list, start_date: date, end_date: date, cal: Calendar, roll_rule: BIZDAY_ROLL_RULE, overstep = True) -> list:
        if start_date > end_date or not ordered_rdates:
            return []

        subset = [ (rd, d, i) for i, rd in enumerate(ordered_rdates) if (d := rd.apply(start_date, cal, roll_rule)) <= end_date ]

        if len(subset) == len(ordered_rdates):  ## last d < end_date
            return ordered_rdates

        if not subset:
            return ordered_rdates[0] if overstep else []

        if overstep and subset[-1][1] < end_date:
            i = subset[-1][2] + 1   #-- step over
            subset.append((ordered_rdates[i], None, -1))  ## (rd, _, _)

        return [rd for (rd, _, _) in subset]
