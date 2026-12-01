from datetime import date

from core_10x.exec_control import UPWARD_DEPS_OFF
from core_10x.traitable import RC, RC_TRUE, RT, AnonymousTraitable, Any, T, Traitable
from py10x_kernel import BCurve, BDateCurve
from py10x_kernel import IPKind as IP_KIND  # noqa: N814


class CurveParams(Traitable):
    #DEFAULT_INTERPOLATOR = interpolate.interp1d

    #interpolator: Any   = RT()
    ip_kind: IP_KIND    = RT(IP_KIND.LINEAR)
    #assume_sorted: bool = RT(True)
    #copy: bool          = RT(False)
    fill_value: Any     = RT('extrapolate')     ## it's 'extrapolate' or a tuple (left_value, right_value) for extrapolation
    #bounds_error: bool  = RT(False)

    #def interpolator_get(self):     return self.__class__.DEFAULT_INTERPOLATOR

class Curve(AnonymousTraitable, BCurve):
    beginning_of_time: float  = T(None)

#class DateCurve(AnonymousTraitable, BDateCurve):
class DateCurve(AnonymousTraitable):
    params: CurveParams     = RT(T.STICKY)
    bcurve: BDateCurve      = RT(T.STICKY)
    dates: list             = RT()

    times: list             = T()
    values: list            = T()
    beginning_of_time: int  = T()

    def bcurve_get(self) -> BDateCurve:
        return BDateCurve()

    def times_get(self) -> list:
        return self.bcurve.times

    def values_get(self) -> list:
        return self.bcurve.values

    def times_set(self, t, times) -> RC:
        self.bcurve.set_times(times)
        self.apply_curve_params()
        return RC_TRUE

    def values_set(self, t, values) -> RC:
        self.bcurve.set_values(values)
        self.apply_curve_params()
        return RC_TRUE

    def dates_set(self, t, dates) -> RC:
        self.bcurve.set_dates(dates)
        self.apply_curve_params()
        return RC_TRUE

    def params_get(self) -> CurveParams:
        return CurveParams()

    def params_set(self, t, params: CurveParams) -> RC:
        self.raw_set_trait_value(t, params)
        self.apply_curve_params()
        return RC_TRUE

    def dates_get(self) -> list:
        return self.bcurve.dates

    def beginning_of_time_set(self, t, beginning_of_time) -> RC:
        self.bcurve.set_beginning_of_time(beginning_of_time)
        return RC_TRUE

    def beginning_of_time_get(self) -> int:
        return self.bcurve.beginning_of_time or None

    def beginning_of_time_as_date(self) -> date:
        return self.bcurve.beginning_of_time_as_date

    def start_time(self) -> date:
        return self.bcurve.start_time()

    def end_time(self) -> date:
        return self.bcurve.end_time()

    def update(self, d: date, value, reset = True):
        self.bcurve.update(d, value)
        if reset:
            self.reset()

    def reset(self):
        self.invalidate_value('dates')
        self.apply_curve_params()

    def value(self, d: date) -> float:
        return self.bcurve.value(d)

    def remove(self, d: date, reset = True):
        if self.bcurve.remove(d):
            self.invalidate_value('dates')

    def dates_values(self, min_date: date = None, max_date: date = None) -> list:
        dates   = self.dates
        values  = self.values
        return [(d, v) for d, v in zip(dates, values, strict = True) if (not min_date or d >= min_date) and (not max_date or d <= max_date)]

    def update_many(self, times, values, reset = True):
        assert len(times) == len(values), 'times and values size mismatch'
        bcurve = self.bcurve
        for i, t in enumerate(times):
            bcurve.update(t, values[i])

        if reset:
            self.reset()

    def apply_curve_params(self):
        curve = self.bcurve
        with UPWARD_DEPS_OFF():     #-- a sync, as in py_curve.update(): a getter building a curve must not depend on the params it then sets
            params  = self.params
            ip_kind = params.ip_kind
            fill    = params.fill_value

        curve.set_ip_kind(ip_kind)
        if isinstance(fill, tuple):
            curve.set_flat(fill[0], fill[1])
        else:
            curve.set_linear()

    def set_curve_params(self, **param_values) -> RC:
        params  = self.params
        rc      = params.set_values(**param_values)
        if rc:
            self.apply_curve_params()

        return rc

    def set_curve_params_to_extrapolate(self) -> RC:
        return self.set_curve_params(fill_value = 'extrapolate')

    ## extrapolate flat left (by the first value) and right (by last value)
    def set_curve_params_to_flat_extrapolate(self) -> RC:
        values = self.values
        return self.set_curve_params(fill_value = (values[0], values[-1]))

    def values_at(self, dates) -> tuple:
        return tuple(self.value(d) for d in dates)

    @classmethod
    def same_values(cls, v1, v2) -> bool:
        if v1.id() == v2.id():
            return True

        return v1.times == v2.times and v1.values == v2.values


    @classmethod
    def _to_number(cls, d) -> int:
        if isinstance(d, date):
            return date.toordinal(d)
        elif isinstance(d, int):
            return d

        raise ValueError(f'Unexpected value {d}')

    @classmethod
    def _from_number(cls, x: int) -> date:
        return date.fromordinal(x)
