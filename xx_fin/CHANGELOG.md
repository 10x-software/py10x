# Changelog

All notable changes to `py10x-fin-base` and `py10x-fin-base-cxx` are documented in this file. The two packages are co-released at the same version. `py10x-core` and its C++ packages have their own [changelog](../CHANGELOG.md).

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Adjusted `FinCalendar`s**: `FinCalendar(name = ..., adjusted_for = ...)` is the calendar with its `CalendarAdjustment`'s days added and removed, in `ql_calendar` too (a QuantLib copy, as QuantLib's `addHoliday()` would change every instance of the calendar, the unadjusted one's too). `adjusted_for` was ignored.
- **`KNOWN_CALENDARS.NYSE`**: QuantLib's NYSE calendar, a base for US exchanges and price reporters. CME energy, Platts US and Argus US are open on Columbus and Veterans Day, unlike `US` (the SOFR calendar).
- **AONIA and NZIONA** rate conventions (dev data): plugs for pricing, to be verified. ACT/365F, annual, Modified Following, a 2-day payment lag; spot T+1 for AONIA (AFMA), T+2 for NZIONA.

### Changed
- **`FinCalendar` dates** (breaking for dates outside them): non-working days are generated for 2020-01-01..2060-12-31 (was 1970..2070). The end is set by the longest deal, a 30Y swap (the zero curve's longest quote): one traded today ends in 2056, inside the end with a few years to spare. It moves out a year each year (30Y from 2031 ends in 2061), so `end_date` has to be pushed out as time goes on. A US calendar has about 4.7k non-working days (was 11k): off the graph, where `is_bizday` rebuilds the set from them on each call, that's the cost cut. Outside them `is_bizday` (and so every bizday step) raises instead of calling every day, weekends too, a business day; a calendar with no non-working days (`FinCalendar.none()`) still takes any date.

### Fixed
- **FX spot and forward dates** (numerical): `FXMktConventions.spot_date` counts the spot days on the new `non_usd_calendar` (the non-USD ccys' bank calendars) and rolls the result to a day good on `calendar` (USD's too); it counted them on `calendar`, so a USD-only holiday at T+1 pushed spot a day late, e.g. GBP/USD from Fri 10/10/25 is Tue 10/14 (Columbus Day counts), not 10/15. `period_end_date(start_date, tenor)` gives every FX tenor's end date: a bizday tenor as the spot, any other on `calendar` with `RDate.apply_respecting_month_end`, so forwards from a month-end spot end at month ends. `FXForwardQuotable.end_date` and `FXForwardCurve` use it. A T+2 pair's O/N forward that ends on the spot date (whenever T+1 is a USD-only holiday, about 8 days a year) gives no pillar, where `FXForwardCurve` raised; an O/N for a T+1 pair still raises, now whatever the dates.
- **`FinCalendar.none()` needs no store**: made in memory, as `Calendar.none()`.
- **SONIA conventions** (dev data): a T+0 spot and no payment lag, as GBP SONIA OIS trade; both were 2 business days.
- **€STR and SARON conventions** (dev data): ACT/360 on both legs (was ACT/365F) and a T+2 spot (was T+1).

## [0.2.1]

### Fixed
- **PyPI project page** (py10x-fin-base): the README's relative links 404'd on PyPI; the published readme now points them at GitHub `main` (rewritten at build time by `hatch-fancy-pypi-readme`).

## [0.2.0] - 2026-11-18

Changes since **0.1.2**. Pinned to py10x-core 0.4.0.

### Added
- **`FinBasket` and instrument lifecycle** (`xxfin/fin_instrument.py`, `xxfin/ccy_forward.py`): `FinBasket`, a core `Basket` of `FinInstrument`s aggregated by `FIN_AGGREGATOR.PRICE` / `PRICE_CCY`, replaces `PreBasket` as `FinInstrument.leaves`. Lifecycle API: `next_lifecycle_date(after)`, `lifecycle_transform()` (what one unit becomes as of the pricing context's `md_date`, or `XNone`) and `FinBasket.fire_lifecycle()`. A `CcyForward` becomes a `CcyUnit` on its `end_date`.
- **`IRSwapQuotable` leg schedules**: `fixed_start_dates` / `fixed_end_dates` / `fixed_pay_dates` / `fixed_dc_fractions`, `pay_date` (the last payment) and `swap_rate_calc(rate_curve, today)`. The py and C++ bootstraps read their schedules from the quotable.
- **`RateCurve` schedule helpers** (`xxfin/py_rate_curve.py`): `period_dates`, `discount_factors_by_date`, `annuity_for_dc_fractions`, `swap_float_leg_for_period_dates`, `swap_float_leg_simple_compounding`, `swap_rate_for_period_dates`; a date shared by both legs is discounted once.
- **`PricingContext.pricing_date`** (`xxfin/pricing_context.py`): the date present values are taken to, on `md_date`'s market data; it defaults to `md_date`, and an earlier date is rejected. `FinInstrument.discount_factor(d)` discounts to it with the forward factor `DF(md_date, d) / DF(md_date, pricing_date)` (a cash flow on or before it counts at 1), and `price_ccy` converts at its FX rate.
- **`SNAPSHOT.MANUAL`**: snapshot type for manual market-data overrides, e.g. of a fixing.

### Changed
- **Static market dependencies retired** (breaking): `FinInstrument.mkt_deps`, `mkt_deps_for_discounting` and `mkt_deps_for_ccy` are gone; discover dependencies at run time with `MktDeps`.
- **Swap bootstrap** (numerical): both legs roll backward from maturity with a front stub (was forward, no stub), and the floating leg is valued period by period at the market's `tenor_frequency`. The root search tries ±2% around the quote first (was `quote / 2 .. 2 * quote`). Bootstrapped curve points move accordingly.
- **`RateCurve.swap_rate_simple_compounding`** (breaking): new `swap_freq` argument after `fixed_dc_convention`.
- **`cxxfin.bootstrap_swap`** (breaking, py10x-fin-base-cxx): takes per-date node vectors and the fixed / floating leg terms in place of `t_today_last` / `last_dc_frac` / `df_spot` / `gap_*`, with no defaults. `solve_swap(zrc, quotable, mc, today)` (py and cxx) takes the quotable in place of `spot_date, swap_tenor, quote`.
- **pybind11 3.1.0** (from 2.13.6; py10x-fin-base-cxx) (breaking, binary): `cxxfin` must be built against a py10x-kernel on the same pybind11 version.

### Fixed
- **Swap floating leg with a payment delay** (py and C++ bootstraps): with a nonzero `settle_offset` the leg was valued as the no-delay `df(spot) - df(last_pay)`; each coupon is now discounted from its own pay date.
- **Cash deposits**: `IRCashDepositQuotable.pay_date` is the end date (it was shifted by the settle offset), so deposit curve points sit at maturity.
- **C++ bootstrap**: no longer fails on a curve with no points yet, and anchors the beginning of time the same way as the py bootstrap.
- **`ZeroRateCurveQL`**: deposit and OIS pillar dates now match the native bootstrap (deposit fixing days counted on the calendar that set the start date; OIS schedules generated backward without end-of-month); QuantLib's process-global evaluation date is restored afterwards.
- **Dev market data**: the 10Y USD/JPY forward quote was 100× too small.

## [0.1.2] - 2026-10-02

Changes since **0.1.1**. Pinned to py10x-core 0.3.2.

### Added
- **`ZeroRateCurveQL`** (`xxfin/ir_zero_rate_curve_ql.py`, `xxfin/ql_adapter.py`): QuantLib `PiecewiseLinearZero` bootstrap of deposits and OIS swaps, an alternative to the native bootstrap; `QL` maps xxfin day counts, roll rules, tenors, compounding and currencies to QuantLib. `ZeroRateCurve` is a `SelectableTraitableClass`, and `FinInstrument`, `FXForwardCurve` and `FXFundedDiscRateCurve` build `ZeroRateCurve.selected_class()`.
- **`aadc` extra**: `py10x-fin-base[aadc]` forwards to `py10x-core[aadc]`.

### Changed
- **`MktConventions` is a `NamedTraitable`** keyed by `mkt_name`: `IRRateMktConventions(name)` replaces `existing_instance(mkt_name=name)`, and an unknown name raises.
- **`MktDeps(graph, bound_trait, inputs_spec=None)`** (breaking): follows the new `GraphDeps` constructor; the default spec is `{MktQuotable: leaf traits}`.
- **`CcyCross`**: a cross with neither side deliverable is allowed (`is_deliverable` false, `delivery_ccy` `None`) instead of failing an assertion. `is_same_ccy_cross` / `is_dollar_cross` accept `Ccy` objects or names; `is_same_ccy_cross` asserts on a malformed cross instead of returning `False`. `Ccy.verified(name)` no longer queries the store.
- **AADC**: `aadc` is no longer a required dependency (use the `aadc` extra). `xxfin.jit_aadc` is archived under `xxfin/attic/`, superseded by `xxcommon.jit_aadc`.
- **`FXForwardQuotable.dc_fraction`** removed.

### Fixed
- **`IRSwapQuotable` schedules**: periods stepped by the swap tenor instead of the market's `tenor_frequency`, and the `incremental_dc_fractions` getter was misnamed, so it never ran.
- **O/N deposits**: `IRCashDepositQuotable.start_date` for `1B` is the market-data date, not spot.
- **`CcyCross.is_normal_cross`** passed `Ccy` objects where currency names were expected, so it did not recognize normal crosses.

## [0.1.1] - 2026-08-13

No code changes; pinned to py10x-core 0.3.1 and added PyPI classifiers.

## [0.1.0] - 2026-08-13

Initial release, pinned to py10x-core 0.3.0. Install `py10x-fin-base` only (imports `xxfin` / `cxxfin`; `py10x-fin-base-cxx` is transitive). Requires Python `>=3.11,<3.14`. See [`README.md`](README.md).
