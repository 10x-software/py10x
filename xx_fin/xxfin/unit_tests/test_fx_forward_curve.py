import pytest
from core_10x.trait_method_error import TraitMethodError

# from xxcommon.py_curve import IP_KIND, Curve, DateCurve
from xxcommon.rdate import RDate, date
from xxfin.fx_forward_curve import FXForwardCurve, FXForwardCurveSimple
from xxfin.fx_forward_curve_mas import FxForwardCurveMas
from xxfin.fx_mkt_conventions import FXMktConventions
from xxfin.fx_spot_fwd_quotable import FXForwardQuotable, FXSpotQuotable
from xxfin.pricing_context import PricingContext


def quotes(crosses, pc):
    md_date = pc.md_date

    fxmas = FxForwardCurveMas.s_data_per_market

    quotes = {}
    for cross in crosses:
        mc          = FXMktConventions(cross)
        spot_date   = mc.spot_date(md_date)

        dates       = []
        rates       = []
        spot_rate   = FXSpotQuotable(**pc.id_values_for_quotable(FXSpotQuotable, cross)).quote
        dates.append(spot_date)
        rates.append(spot_rate)

        rdates = [RDate(r.strip()) for r in fxmas[cross][FXForwardQuotable].split(',')]
        for rd in rdates:
            d = mc.period_end_date(md_date if rd.symbol() == '1B' else spot_date, rd)
            if d == spot_date:      ## the O/N when T+1 is spot: no pillar
                continue
            dates.append(d)
            pts = FXForwardQuotable(tenor = rd, **pc.id_values_for_quotable(FXForwardQuotable, cross)).quote
            rates.append(spot_rate + pts)       ## forward quotes are points: outright - spot
        # rdates.insert(0, 'spot')

        quotes[cross] = (dates, rates)

    return quotes


class TestFxForwardCurve:
    def setup_method(self):
        #-- moved here from module level: PricingContext.current() must not run at collection
        # time, since pytest imports test modules before the conftest fixture that sets up the
        # store has had a chance to run.
        self.pc                         = PricingContext.current()
        self.crosses                    = [ 'USD/CAD', 'GBP/USD', 'EUR/USD', 'USD/CHF']
        self.some_dates                 = [
            date(2028, 1, 1),
            date(2029, 1, 1),
            date(2039, 1, 1),
            date(2049, 1, 1),
        ]
        self.quotes                     = quotes(self.crosses, self.pc)
        self.fx_simple_curve_objects    = {cross: FXForwardCurveSimple(**self.pc.id_values_for_synthetic(cross)) for cross in self.crosses}

    def test_FxForwardCurveSimple(self):
        for cross, (dates, rates) in self.quotes.items():
            fxc_object  = self.fx_simple_curve_objects[cross]
            fxc         = fxc_object.payload
            for d, r in zip(dates, rates, strict = True):
                calc = fxc.value(d)
                assert r == pytest.approx(calc)

    @pytest.mark.parametrize('built_before_bump', [False, True])
    def test_FxForwardCurveSimple_spot_bump_moves_forwards(self, built_before_bump):
        ## forwards are quoted as points (outright - spot), so a spot bump (as the risk engine does it, on graph) shifts the whole curve
        bump = 0.01
        for cross, (dates, rates) in self.quotes.items():
            fxc_object  = self.fx_simple_curve_objects[cross]
            spot        = FXSpotQuotable(**self.pc.id_values_for_quotable(FXSpotQuotable, cross))
            if built_before_bump:
                _ = fxc_object.payload
            spot.quote  = rates[0] + bump
            fxc         = fxc_object.payload
            for d, r in zip(dates, rates, strict = True):
                assert fxc.value(d) == pytest.approx(r + bump)

    def test_FxForwardCurveSimple_spot_and_fwd_non_flat_curve(self):
        for cross in self.crosses:
            fxc_object = self.fx_simple_curve_objects[cross]
            spot_rate  = self.quotes[cross][1][0]

            fxc = fxc_object.payload
            for d in self.some_dates:
                assert fxc.value(d) != pytest.approx(spot_rate)

    def test_FxForwardCurveSimple_spot_only_flat_curve(self):
        for cross in self.crosses:
            fxc_object  = self.fx_simple_curve_objects[cross]
            spot_rate   = self.quotes[cross][1][0]

            fxc_object.mkt_assembly_object.quotable_stubs_by_class.pop(FXForwardQuotable)
            fxc = fxc_object.payload
            ## TODO: what replaces CurveParams in cxx?
            # assert fxc.params == CurveParams(ip_kind = IP_KIND.ZERO)

            for d in self.some_dates:
                assert fxc.value(d) == pytest.approx(spot_rate)

    def test_FxForwardCurveSimple_missing_spot(self):
        cross       = 'USD/CAD'
        fxc_object  = self.fx_simple_curve_objects[cross]
        fxc_object.mkt_assembly_object.quotable_stubs_by_class.pop(FXSpotQuotable)
        with pytest.raises(TraitMethodError, match = 'Spot FX rate quote must be present to build an FX forward curve for USD/CAD'):
            _ = fxc_object.payload

    def test_forward_quotable_dates(self):
        #-- the O/N from md_date, the rest from spot (Tue 10/14: Mon 10/13, Columbus Day, counts for GBP/USD), as the curve's pillars
        on, one_week = (FXForwardQuotable(tenor = RDate(t), **self.pc.id_values_for_quotable(FXForwardQuotable, 'GBP/USD')) for t in ('1B', '1W'))
        assert (on.start_date, on.end_date) == (date(2025, 10, 10), date(2025, 10, 14))
        assert (one_week.start_date, one_week.end_date) == (date(2025, 10, 14), date(2025, 10, 21))

    def test_FxForwardCurveSimple_spot_ON_T1(self):
        cross                   = 'USD/CAD'
        fxc_object              = self.fx_simple_curve_objects[cross]
        mao                     = fxc_object.mkt_assembly_object.quotable_stubs_by_class
        mao[FXForwardQuotable]  = '1B, ' + mao[FXForwardQuotable]

        with pytest.raises(TraitMethodError, match = r'USD/CAD >>> 1B <<< forward specification: a T\+1 pair has no O/N'):
            _ = fxc_object.payload

    def test_FxForwardCurveSimple_spot_ON_dropped(self):
        #-- a T+2 pair's O/N ends on spot when T+1 is a USD-only holiday, as GBP/USD's on 10/10/25 (Columbus Day): no pillar
        cross       = 'GBP/USD'
        fxc_object  = self.fx_simple_curve_objects[cross]
        assert '1B' in fxc_object.mkt_assembly_object.quotable_stubs_by_class[FXForwardQuotable]

        spot_date   = FXMktConventions(cross).spot_date(self.pc.md_date)
        forwards    = fxc_object.quotables_by_class[FXForwardQuotable]
        assert spot_date not in forwards and all(q.tenor.symbol() != '1B' for q in forwards.values())
        assert fxc_object.payload.value(spot_date) == pytest.approx(self.quotes[cross][1][0])

    @pytest.mark.usefixtures('cxx_or_py_fx_forward_curve')
    def test_FxForwardCurve(self):
        for cross, (dates, rates) in self.quotes.items():
            fxc_object  = FXForwardCurve(**self.pc.id_values_for_synthetic(cross))
            fxc         = fxc_object.payload
            for d, r in zip(dates, rates, strict = True):
                calc = fxc.value(d)
                assert r == pytest.approx(calc)
