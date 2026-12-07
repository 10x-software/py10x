from __future__ import annotations

from datetime import date, timedelta

import pytest

from xxcommon.rdate import (
    BIZDAY_ROLL_RULE,
    PROPAGATE_DATES,
    TENOR_FREQUENCY,
    RDate,
)


class _WeekendCalendar:
    name = 'weekends'

    def is_bizday(self, d):
        return d.weekday() < 5

    def next_bizday(self, d):
        d += timedelta(days = 1)
        while not self.is_bizday(d):
            d += timedelta(days = 1)
        return d

    def prev_bizday(self, d):
        d -= timedelta(days = 1)
        while not self.is_bizday(d):
            d -= timedelta(days = 1)
        return d

    def advance_bizdays(self, d, n):
        for _ in range(abs(n)):
            d = self.next_bizday(d) if n > 0 else self.prev_bizday(d)
        return d


class TestRDate:
    """Unit tests for RDate class."""

    def test_init_with_symbol(self):
        """Test RDate constructor with symbol strings."""
        # Test basic symbols
        rd = RDate('3M')
        assert rd.freq == TENOR_FREQUENCY.MONTH
        assert rd.count == 3

        rd = RDate('1Y')
        assert rd.freq == TENOR_FREQUENCY.YEAR
        assert rd.count == 1

        rd = RDate('6Q')
        assert rd.freq == TENOR_FREQUENCY.QUARTER
        assert rd.count == 6

        rd = RDate('2W')
        assert rd.freq == TENOR_FREQUENCY.WEEK
        assert rd.count == 2

        rd = RDate('5C')
        assert rd.freq == TENOR_FREQUENCY.CALDAY
        assert rd.count == 5

        # Test negative values
        rd = RDate('-2M')
        assert rd.freq == TENOR_FREQUENCY.MONTH
        assert rd.count == -2

    def test_init_with_freq_and_count(self):
        """Test RDate constructor with frequency and count parameters."""
        rd = RDate(freq = TENOR_FREQUENCY.MONTH, count = 3)
        assert rd.freq == TENOR_FREQUENCY.MONTH
        assert rd.count == 3

        # Test default count
        rd = RDate(freq = TENOR_FREQUENCY.YEAR)
        assert rd.freq == TENOR_FREQUENCY.YEAR
        assert rd.count == 1

    def test_init_invalid_symbol(self):
        """Test RDate constructor with invalid symbol raises AttributeError."""
        with pytest.raises(AttributeError, match = "Invalid tenor symbol '3X'"):
            RDate('3X')

    def test_init_missing_freq(self):
        """Test RDate constructor without freq parameter raises AssertionError."""
        with pytest.raises(AssertionError, match = 'freq must be a valid TENOR_FREQUENCY'):
            RDate(count = 3)

    def test_symbol(self):
        """Test symbol property returns correct string representation."""
        rd = RDate('3M')
        assert rd.symbol() == '3M'

        rd = RDate('1Y')
        assert rd.symbol() == '1Y'

        rd = RDate('-2Q')
        assert rd.symbol() == '-2Q'

    def test_to_str(self):
        """Test to_str method returns symbol."""
        rd = RDate('5C')
        assert rd.to_str() == '5C'

    def test_serialize_deserialize(self):
        """Test serialization and deserialization."""
        rd          = RDate('3M')
        serialized  = rd.serialize(embed = True)
        assert serialized == '3M'

        deserialized = RDate.deserialize(serialized)
        assert deserialized.freq == rd.freq
        assert deserialized.count == rd.count

    def test_from_str(self):
        """Test from_str class method."""
        rd = RDate.from_str('2Y')
        assert rd.freq == TENOR_FREQUENCY.YEAR
        assert rd.count == 2

    def test_from_any_xstr(self):
        """Test from_any_xstr class method."""
        # Test with RDate instance
        rd1 = RDate('3M')
        rd2 = RDate.from_any_xstr(rd1)
        assert rd2.freq == rd1.freq
        assert rd2.count == rd1.count

        # Test with tuple
        rd3 = RDate.from_any_xstr((TENOR_FREQUENCY.YEAR, 5))
        assert rd3.freq == TENOR_FREQUENCY.YEAR
        assert rd3.count == 5

        # Test invalid type
        with pytest.raises(AssertionError, match = 'unexpected type'):
            RDate.from_any_xstr('invalid')

    def test_same_values(self):
        """Test same_values class method."""
        rd1 = RDate('3M')
        rd2 = RDate('3M')
        rd3 = RDate('6M')

        assert RDate.same_values(rd1, rd2) is True
        assert RDate.same_values(rd1, rd3) is False

    def test_hashable(self):
        assert hash(RDate('3M')) == hash(RDate('3M'))
        assert len({RDate('3M'), RDate('3M'), RDate('6M')}) == 2
        assert RDate('3M') != TENOR_FREQUENCY.MONTH

    def test_apply_basic(self):
        """Test apply method with basic calendar operations."""
        rd          = RDate('3M')
        start_date  = date(2023, 1, 15)

        # Create a mock calendar that treats all days as business days
        class MockCalendar:
            def is_bizday(self, d):
                return True

            def next_bizday(self, d):
                return d

            def prev_bizday(self, d):
                return d

            def advance_bizdays(self, d, count):
                from datetime import timedelta

                return d + timedelta(days = count)

        cal = MockCalendar()

        # Test with NO_ROLL rule
        result      = rd.apply(start_date, cal, BIZDAY_ROLL_RULE.NO_ROLL)
        expected    = date(2023, 4, 15)  # 3 months later
        assert result == expected

    def test_apply_bizday(self):
        """Test apply method with business day frequency."""
        rd = RDate(freq = TENOR_FREQUENCY.BIZDAY, count = 5)

        class MockCalendar:
            def is_bizday(self, d):
                return True

            def next_bizday(self, d):
                return d

            def prev_bizday(self, d):
                return d

            def advance_bizdays(self, d, count):
                from datetime import timedelta

                return d + timedelta(days = count)

        cal = MockCalendar()

        start_date  = date(2023, 1, 15)
        result      = rd.apply(start_date, cal, BIZDAY_ROLL_RULE.NO_ROLL)
        expected    = date(2023, 1, 20)  # 5 business days later
        assert result == expected

    def test_apply_no_roll(self):
        start_date  = date(2023, 1, 12)
        cases       = (
            ('2C',   date(2023, 1, 14)),
            ('1M',   date(2023, 2, 12)),
            ('2Y',   date(2025, 1, 12)),
            ('1SOM', date(2023, 2, 1)),
            ('2EOM', date(2023, 3, 31)),
        )
        for rd, exp_d in cases:
            assert RDate(rd).apply_no_roll(start_date) == exp_d, f'calculated date {RDate(rd).apply_no_roll(start_date)} != expected date {exp_d}'

        # with pytest.raises(AssertionError, match='apply_no_roll() is not applicable for BIZDAY type RDate 1B'):
        with pytest.raises(AssertionError):
            RDate('1B').apply_no_roll(start_date)

    def test_apply_rule(self):
        """Test apply_rule class method."""
        start_date = date(2023, 1, 15)

        class MockCalendar:
            def is_bizday(self, d):
                return True

            def next_bizday(self, d):
                return d

            def prev_bizday(self, d):
                return d

            def advance_bizdays(self, d, count):
                from datetime import timedelta

                return d + timedelta(days = count)

        cal = MockCalendar()

        # Apply multiple tenors: 3M then 1Y
        result      = RDate.apply_rule(start_date, cal, BIZDAY_ROLL_RULE.NO_ROLL, '3M,1Y')
        expected    = date(2024, 4, 15)  # 3M from Jan 15 = Apr 15, then 1Y = Apr 15 2024
        assert result == expected

    def test_apply_rule_roll_last_only(self):
        cal         = _WeekendCalendar()
        preceding   = BIZDAY_ROLL_RULE.PRECEDING
        wti_expiry  = '-1M,24C,0B,-3B'      ## 3 bizdays prior to the 25th of the prior month, or to the last bizday preceding it if it isn't one
        z25         = date(2025, 12, 1)     ## -1M: 11/1/25, a Saturday
        assert RDate.apply_rule(z25, cal, preceding, wti_expiry)                        == date(2025, 11, 19)  ## 11/1 rolled back to 10/31: 24C gives 11/24
        assert RDate.apply_rule(z25, cal, preceding, wti_expiry, roll_last_only = True) == date(2025, 11, 20)  ## 11/25 - 3B

        x26 = date(2026, 11, 1)             ## 10/25/26 is a Sunday
        assert RDate.apply_rule(x26, cal, preceding, wti_expiry,    roll_last_only = True) == date(2026, 10, 20)  ## the '0B' still rolls: 10/23 - 3B
        assert RDate.apply_rule(x26, cal, preceding, '-1M,24C,-3B', roll_last_only = True) == date(2026, 10, 21)  ## without it, 10/23 is the 1st of the 3B

        x25 = date(2025, 11, 1)             ## -1M,24C: 10/25/25, a Saturday
        assert RDate.apply_rule(x25, cal, preceding,                '-1M,24C', roll_last_only = True) == date(2025, 10, 24)  ## the result is rolled
        assert RDate.apply_rule(x25, cal, BIZDAY_ROLL_RULE.NO_ROLL, '-1M,24C', roll_last_only = True) == date(2025, 10, 25)

    def test_apply_respecting_month_end(self):
        cal         = _WeekendCalendar()
        following   = BIZDAY_ROLL_RULE.FOLLOWING
        oct31       = date(2025, 10, 31)    ## a Friday, the last bizday of October

        def respecting_month_end(symbol, d):
            return RDate(symbol).apply_respecting_month_end(d, cal, following)

        assert RDate('1M').apply(oct31, cal, following)       == date(2025, 12, 1)    ## 11/30 is a Sunday
        assert respecting_month_end('1M', oct31)              == date(2025, 11, 28)   ## the last bizday of November
        assert respecting_month_end('-1M', oct31)             == date(2025, 9, 30)
        assert respecting_month_end('1Q', oct31)              == date(2026, 1, 30)
        assert respecting_month_end('1Y', oct31)              == date(2026, 10, 30)
        assert respecting_month_end('1M', date(2026, 2, 27))  == date(2026, 3, 31)    ## the last bizday, not the last day (2/28 is a Saturday)

        assert respecting_month_end('1M', date(2025, 10, 30)) == date(2025, 12, 1)    ## not a month end: as apply()
        assert respecting_month_end('1W', oct31)              == date(2025, 11, 7)    ## not month-based: as apply()
        assert respecting_month_end('2B', oct31)              == date(2025, 11, 4)

    def test_conversion_freq_multiplier(self):
        """Test conversion_freq_multiplier method."""
        # Same frequency
        rd1 = RDate('3M')
        rd2 = RDate('6M')
        assert rd1.conversion_freq_multiplier(rd2.freq) == 1.0

        # Different frequencies
        rd_year     = RDate('1Y')
        rd_month    = RDate('12M')
        assert rd_year.conversion_freq_multiplier(rd_month.freq) == 12

        rd_quarter = RDate('1Q')
        assert rd_year.conversion_freq_multiplier(rd_quarter.freq) == 4

        # Invalid conversions
        rd_bizday = RDate(freq = TENOR_FREQUENCY.BIZDAY, count = 1)
        with pytest.raises(ValueError, match = 'cannot get a conversion multiplier'):
            rd_year.conversion_freq_multiplier(rd_bizday.freq)

    def test_equate_freq(self):
        """Test equate_freq method."""
        # Same frequency
        rd1         = RDate('3M')
        rd2         = RDate('6M')
        eq1, eq2    = rd1.equate_freq(rd2)
        assert eq1.freq == eq2.freq == TENOR_FREQUENCY.MONTH
        assert eq1.count == 3
        assert eq2.count == 6

        # Different frequencies - convert to common frequency
        rd_year     = RDate('1Y')
        rd_month    = RDate('12M')
        eq1, eq2    = rd_year.equate_freq(rd_month)
        assert eq1.freq == eq2.freq == TENOR_FREQUENCY.MONTH
        assert eq1.count == 12  # 1Y = 12M
        assert eq2.count == 12

    def test_multadd(self):
        """Test multadd method."""
        rd = RDate('6M')

        # Multiply by scalar
        result = rd.multadd(2.0, 0)
        assert result.freq == TENOR_FREQUENCY.MONTH
        assert result.count == 12

        # Add another RDate
        rd2     = RDate('3M')
        result  = rd.multadd(1.0, rd2)
        assert result.freq == TENOR_FREQUENCY.MONTH
        assert result.count == 9

        # Invalid addition
        with pytest.raises(ValueError, match = 'cannot add a non-zero number'):
            rd.multadd(1.0, 5)

        # Invalid type
        with pytest.raises(ValueError, match = 'cannot calc a linear combination'):
            rd.multadd(1.0, [])

    def test_mathematical_operations(self):
        """Test mathematical operations (__mul__, __rmul__, __truediv__, __add__)."""
        rd = RDate('6M')

        # Multiplication
        result = rd * 2
        assert result.freq == TENOR_FREQUENCY.MONTH
        assert result.count == 12

        result = 3 * rd
        assert result.freq == TENOR_FREQUENCY.MONTH
        assert result.count == 18

        # Division by scalar
        result = rd / 2
        assert result.freq == TENOR_FREQUENCY.MONTH
        assert result.count == 3

        # Division by another RDate
        rd2     = RDate('3M')
        result  = rd / rd2
        assert result == 2.0

        # Addition
        result = rd + rd2
        assert result.freq == TENOR_FREQUENCY.MONTH
        assert result.count == 9

    def test_from_tenors(self):
        """Test from_tenors class method."""
        tenors = RDate.from_tenors('3M,1Y,6Q')
        assert len(tenors) == 3
        assert tenors[0].symbol() == '3M'
        assert tenors[1].symbol() == '1Y'
        assert tenors[2].symbol() == '6Q'

        # Test with custom delimiter
        tenors = RDate.from_tenors('3M;1Y;6Q', delim = ';')
        assert len(tenors) == 3

    def test_add_bizdays(self):
        """Test add_bizdays class method."""
        start_date = date(2023, 1, 15)

        class MockCalendar:
            def is_bizday(self, d):
                return True

            def next_bizday(self, d):
                return d

            def prev_bizday(self, d):
                return d

            def advance_bizdays(self, d, count):
                from datetime import timedelta

                return d + timedelta(days = count)

        cal = MockCalendar()

        result      = RDate.add_bizdays(start_date, 5, cal, BIZDAY_ROLL_RULE.NO_ROLL)
        expected    = date(2023, 1, 20)
        assert result == expected

    def test_roll_to_bizday(self):
        """Test roll_to_bizday class method."""
        test_date = date(2023, 1, 15)

        class MockCalendar:
            def is_bizday(self, d):
                return True

            def next_bizday(self, d):
                return d

            def prev_bizday(self, d):
                return d

        cal = MockCalendar()

        result = RDate.roll_to_bizday(test_date, cal, BIZDAY_ROLL_RULE.NO_ROLL)
        assert result == test_date  # NO_ROLL returns the date as-is

    def test_relop(self):
        """Test relop class method."""
        rd1         = RDate('3M')
        rd2         = RDate('6M')
        test_date   = date(2023, 1, 15)

        class MockCalendar:
            def is_bizday(self, d):
                return True

            def next_bizday(self, d):
                return d

            def prev_bizday(self, d):
                return d

        cal = MockCalendar()

        # Test less than
        result = RDate.relop(RDate.RELOP.LT, rd1, rd2, test_date, cal, BIZDAY_ROLL_RULE.NO_ROLL)
        # 3M from Jan 15 = Apr 15, 6M from Jan 15 = Jul 15, so Apr 15 < Jul 15
        assert result is True

        # Test equal
        rd3     = RDate('3M')
        result  = RDate.relop(RDate.RELOP.EQ, rd1, rd3, test_date, cal, BIZDAY_ROLL_RULE.NO_ROLL)
        assert result is True

    def test_dates_schedule_forward(self):
        """Test dates_schedule method with forward propagation."""
        rd          = RDate('3M')
        start_date  = date(2023, 1, 15)
        end_date    = date(2023, 7, 15)

        class MockCalendar:
            def is_bizday(self, d):
                return True

            def next_bizday(self, d):
                return d

            def prev_bizday(self, d):
                return d

        cal = MockCalendar()

        dates = rd.dates_schedule(start_date, end_date, cal, BIZDAY_ROLL_RULE.NO_ROLL, PROPAGATE_DATES.FORWARD, allow_stub = True)

        # Should generate dates: Jan 15, Apr 15, Jul 15
        expected = [date(2023, 1, 15), date(2023, 4, 15), date(2023, 7, 15)]
        assert dates == expected

    def test_dates_schedule_backward(self):
        """Test dates_schedule method with backward propagation."""
        rd          = RDate('3M')
        start_date  = date(2023, 1, 15)
        end_date    = date(2023, 7, 15)

        class MockCalendar:
            def is_bizday(self, d):
                return True

            def next_bizday(self, d):
                return d

            def prev_bizday(self, d):
                return d

        cal = MockCalendar()

        dates = rd.dates_schedule(start_date, end_date, cal, BIZDAY_ROLL_RULE.NO_ROLL, PROPAGATE_DATES.BACKWARD, allow_stub = True)

        # Should generate dates: Jul 15, Apr 15, Jan 15 (backward from end)
        expected = [date(2023, 1, 15), date(2023, 4, 15), date(2023, 7, 15)]
        assert dates == expected

    def test_dates_schedule_month_end_no_drift(self):
        """Each date is n steps from the start (end), not chained from the previous date, so month ends don't drift."""
        rd = RDate('3M')

        class MockCalendar:
            def is_bizday(self, d):
                return True

            def next_bizday(self, d):
                return d

            def prev_bizday(self, d):
                return d

        cal = MockCalendar()

        # Forward: chained steps would give Nov 30 -> Feb 29 -> May 29 -> Aug 29 -> Nov 29
        dates = rd.dates_schedule(date(2023, 11, 30), date(2024, 11, 30), cal, BIZDAY_ROLL_RULE.NO_ROLL, PROPAGATE_DATES.FORWARD, allow_stub = False)
        assert dates == [date(2023, 11, 30), date(2024, 2, 29), date(2024, 5, 30), date(2024, 8, 30), date(2024, 11, 30)]

        # Backward: chained steps would give Aug 31 -> May 31 -> Feb 29 -> Nov 29 -> Aug 29
        dates = rd.dates_schedule(date(2023, 8, 31), date(2024, 8, 31), cal, BIZDAY_ROLL_RULE.NO_ROLL, PROPAGATE_DATES.BACKWARD, allow_stub = False)
        assert dates == [date(2023, 8, 31), date(2023, 11, 30), date(2024, 2, 29), date(2024, 5, 31), date(2024, 8, 31)]

    def test_dates_schedule_rolls_after_stepping(self):
        """Dates step from the unadjusted anchor and are rolled after, so FORWARD == BACKWARD for a whole number of periods."""
        rd          = RDate('1Y')
        cal         = _WeekendCalendar()
        start       = date(2025, 10, 13)  # Mon; the unadjusted 5Y end 2030-10-13 is a Sun, rolled to Mon 2030-10-14
        expected    = [date(2025, 10, 13), date(2026, 10, 13), date(2027, 10, 13), date(2028, 10, 13), date(2029, 10, 15), date(2030, 10, 14)]
        for prop in (PROPAGATE_DATES.FORWARD, PROPAGATE_DATES.BACKWARD):
            _, _, all_dates = rd.period_dates_for_tenor(start, RDate('5Y'), cal, BIZDAY_ROLL_RULE.MOD_FOLLOWING, prop, allow_stub = False)
            # stepping BACKWARD from the rolled end (Mon 2030-10-14) would give Mon 2028-10-16 instead of Fri 2028-10-13
            assert all_dates == expected, prop.name

    def test_dates_schedule_stub(self):
        """A tenor that isn't a whole number of periods has a front stub BACKWARD, a back stub FORWARD, and fails w/o stubs."""
        rd          = RDate('1Y')
        cal         = _WeekendCalendar()
        start       = date(2025, 10, 13)
        tenor       = RDate('18M')
        roll_rule   = BIZDAY_ROLL_RULE.MOD_FOLLOWING

        _, _, all_dates = rd.period_dates_for_tenor(start, tenor, cal, roll_rule, PROPAGATE_DATES.BACKWARD)
        assert all_dates == [date(2025, 10, 13), date(2026, 4, 13), date(2027, 4, 13)]

        _, _, all_dates = rd.period_dates_for_tenor(start, tenor, cal, roll_rule, PROPAGATE_DATES.FORWARD)
        assert all_dates == [date(2025, 10, 13), date(2026, 10, 13), date(2027, 4, 13)]

        for prop in (PROPAGATE_DATES.FORWARD, PROPAGATE_DATES.BACKWARD):
            with pytest.raises(ValueError, match = 'stub'):
                rd.period_dates_for_tenor(start, tenor, cal, roll_rule, prop, allow_stub = False)

    def test_dates_schedule_cut_short_anchor(self):
        """FORWARD and BACKWARD differ when the anchor's day of the month is cut short, e.g., the end date is Feb 28."""
        rd      = RDate('3M')
        cal     = _WeekendCalendar()
        start   = date(2024, 8, 30)
        end     = date(2025, 2, 28)  # 6M from Aug 30

        assert rd.dates_schedule(start, end, cal, BIZDAY_ROLL_RULE.NO_ROLL, PROPAGATE_DATES.FORWARD, allow_stub = False) == [
            start,
            date(2024, 11, 30),
            end,
        ]
        assert rd.dates_schedule(start, end, cal, BIZDAY_ROLL_RULE.NO_ROLL, PROPAGATE_DATES.BACKWARD) == [start, date(2024, 11, 28), end]
        with pytest.raises(ValueError, match = 'stub'):
            rd.dates_schedule(start, end, cal, BIZDAY_ROLL_RULE.NO_ROLL, PROPAGATE_DATES.BACKWARD, allow_stub = False)

    def test_dates_schedule_empty_period(self):
        rd  = RDate('1Y')
        cal = _WeekendCalendar()
        d   = date(2025, 10, 13)
        for prop in (PROPAGATE_DATES.FORWARD, PROPAGATE_DATES.BACKWARD):
            assert rd.dates_schedule(d, d, cal, BIZDAY_ROLL_RULE.MOD_FOLLOWING, prop, allow_stub = False) == [d]

        with pytest.raises(ValueError, match = 'before start date'):
            rd.dates_schedule(d, d - timedelta(days = 1), cal, BIZDAY_ROLL_RULE.MOD_FOLLOWING, PROPAGATE_DATES.FORWARD)

    def test_period_dates(self):
        """Test period_dates method."""
        rd          = RDate('3M')
        start_date  = date(2023, 1, 15)
        end_date    = date(2023, 7, 15)

        class MockCalendar:
            def is_bizday(self, d):
                return True

            def next_bizday(self, d):
                return d

            def prev_bizday(self, d):
                return d

        cal = MockCalendar()

        start_dates, end_dates, all_dates = rd.period_dates(
            start_date, end_date, cal, BIZDAY_ROLL_RULE.NO_ROLL, PROPAGATE_DATES.FORWARD, allow_stub = True
        )

        expected_all    = [date(2023, 1, 15), date(2023, 4, 15), date(2023, 7, 15)]
        expected_starts = [date(2023, 1, 15), date(2023, 4, 15)]
        expected_ends   = [date(2023, 4, 15), date(2023, 7, 15)]

        assert all_dates == expected_all
        assert start_dates == expected_starts
        assert end_dates == expected_ends

    def test_period_dates_for_tenor(self):
        """Test period_dates_for_tenor method."""
        rd          = RDate('3M')  # frequency
        tenor       = RDate('9M')  # total tenor
        start_date  = date(2023, 1, 15)

        class MockCalendar:
            def is_bizday(self, d):
                return True

            def next_bizday(self, d):
                return d

            def prev_bizday(self, d):
                return d

        cal = MockCalendar()

        start_dates, end_dates, all_dates = rd.period_dates_for_tenor(
            start_date, tenor, cal, BIZDAY_ROLL_RULE.NO_ROLL, PROPAGATE_DATES.FORWARD, allow_stub = True
        )

        # Start at Jan 15, end at Oct 15 (9M later), with 3M periods
        expected_all    = [date(2023, 1, 15), date(2023, 4, 15), date(2023, 7, 15), date(2023, 10, 15)]
        expected_starts = [date(2023, 1, 15), date(2023, 4, 15), date(2023, 7, 15)]
        expected_ends   = [date(2023, 4, 15), date(2023, 7, 15), date(2023, 10, 15)]

        assert all_dates == expected_all
        assert start_dates == expected_starts
        assert end_dates == expected_ends
