# Changelog

All notable changes to `py10x-fin-base` and `py10x-fin-base-cxx` are documented in this file. The two packages are co-released at the same version. `py10x-core` and its C++ packages have their own [changelog](../CHANGELOG.md).

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **`KNOWN_CALENDARS.NYSE`**: QuantLib's NYSE calendar, a base for US exchanges and price reporters. CME energy, Platts US and Argus US are open on Columbus and Veterans Day, unlike `US` (the SOFR calendar).
- **AONIA and NZIONA** rate conventions (dev data): plugs for pricing, to be verified. ACT/365F, annual, Modified Following, a 2-day payment lag; spot T+1 for AONIA (AFMA), T+2 for NZIONA.
- **Market data sources and providers** (`xxfin/md_source.py`): `MdSource` is a market data universe: it says which provider serves which quote, by market name, then by quotable class, then a default. `MdProvider` is one physical source: a vendor's `MdAdapter` base, an embedded `MdReader` (`MdReaderRelTable` reads a relational table through a `NamedRelDbResource`) and its snapshots. `MdProvider.ingest(q, md_date, snapshot)` fills a quote from the raw records and returns the tickers with no record. `MdSnapshot` names a snapshot.
- **`BbgMdReader`** (`xxfin/bbg/bbg_md_reader.py`): an `MdReader` that asks Bloomberg itself through xbbg (the optional `bbg` extra) for a ticker's `PX_LAST` on a date; no value is a missing quote. The dev data makes a `BBG` provider with it.
- **`MdBasis.mkt_conventions_of(mkt_name)`**: the conventions of a quote or curve class for a market, without an instance.
- **Bloomberg adapters** (`xxfin/bbg/`): `BbgMdAdapter` and the adapters for IR swaps, cash deposits, FX spot and FX forwards.
- **`MdConsumer`** (`xxfin/md_source.py`): a mixin for what asks for market data, a pricing context and a curve. `id_values_for_quotable(quotable_cls, mkt_name)` and `id_values_for_synthetic(mkt_name)` return the ID values of a quote and of a curve in the consumer's setting; `md_provider_name_for(quotable_cls, mkt_name)` is the one place a source is resolved to a provider.
- **Ingesting pricing modes**: `PRICING_MODE.INGESTING` and `REFRESH`, and `PricingContext.is_ingesting()`. In an INGESTING context `MktQuotable.existing_instance()` ingests a missing quote from its provider, saves it and returns it. A quote with no raw record is missing as in plain pricing. In an `INGESTING | REFRESH` context (`PricingContext.is_refreshing()`) a stored quote is also read from its provider again, once per process (the runtime flag `MktQuotable.refreshed`), and saved: it gets a new revision only if its value changed. `REFRESH` without `INGESTING` is rejected.
- **`FinBasket.ingest_mkt_data()`**: the ingestion run. In an INGESTING context it asks each member for its price, one by one, so that every market quote in use is ingested if missing. A member that cannot be priced does not stop it. It returns two dicts of such members, each with its exception: the ones with a missing quote, and the ones where a getter failed for another reason. It connects to each relational source once (`RelDb.batch()`).
- **Overrides when ingesting**: `MktQuotable.ingest()` looks for the quote's `QuotableOverride` first. If there is one, it computes the quote and the raw record is not read; the saved quote points to it through `override_ref`. An override gets the quotes it computes from through `existing_instance()`, so a missing one is ingested and saved, by its own override if it has one. If one of them is missing, the lookup raises `MissingMktQuoteError` for that quote. With REFRESH a stored quote that has an override is computed again; if one of the quotes it needs is missing, it stays as it is.
- **`QuotableOverrideManual`** (`xxfin/mkt_quotable.py`): an override that holds a number set by a person for one quote, in the quote's own units. It takes the place of the `MANUAL` snapshot. `QuotableOverride.of(quotable_class, id_values, **trait_values)` makes an override of any class for a quote given by its class and ID values, for example straight from a `MissingMktQuoteError`.

### Changed
- **Market data identity** (breaking; stored quotes and curves must be re-created): `MdBasis` (`xxfin/md_basis.py`: `mkt_name`, `md_date`, `snapshot`) replaces `MktDataBasis` as the base of quotes and curves. A quote (`MktQuotable`) is identified by `md_provider_name`, the name of its `MdProvider`; a curve (`SyntheticMktDataWithoutMas`) by `md_source_name`, the name of its `MdSource`. Both replace `provider_name`. The `md_basis` dicts are gone: build a curve with `Cls(**consumer.id_values_for_synthetic(mkt_name))`, and ask for a quote with `QCls.existing_instance(**stub, **consumer.id_values_for_quotable(QCls, mkt_name))`.
- **`PricingContext`** (breaking): `mkt_data_provider_name` is now `md_source_name`, the name of an `MdSource`; `md_basis` is gone.
- **Snapshots** (breaking): a `snapshot` trait holds a `str`, the name of an `MdSnapshot` such as `'CLOSE'` (was a `SNAPSHOT` constant). There is no `MANUAL` snapshot, and `MdSnapshot` has no `ingested` flag: a person's number for a quote is a `QuotableOverrideManual`.
- **`PRICING_MODE`** is an `EnumBits`: modes combine, for example `MKT_RISK | INGESTING`. Stored contexts load as before.
- **`QuotableOverride`** (breaking): `id_values` is removed; use the quote's `id_trait_values()` and `morph()`. `fill`, `set_quote` and `quotes` no longer take an `adaptor`: the quotes an override computes from come through `existing_instance()`. `find` takes `reload`. It is keyed by the quote it overrides: `quotable_class` and `quotable_id` (the quote's ID) replace `mkt_name`, `md_date`, `snapshot`, `md_provider_name` and the `tenor` of `QuotableOverrideMissingTenor`. So an override class fits a quote of any class. Stored overrides must be deleted and re-created. A quote has at most one override, of whatever class: a unique index refuses a second one. `save_many` takes the class of the quote and its ID values in place of a quote, as `of` does, so no caller builds a quote that would stay in memory and be found as existing; it skips a day whose quote already has an override of any class, and with `replace` replaces it. `find` asks through the base class; `find_by_key` is new.
- **`DataCreator.create_mkt_data_with_timetag`** (breaking): `provider_name` is now `md_provider_name`, and `snapshot` a snapshot name.
- **`FinInstrument.next_lifecycle_date(from_date)`** (breaking): returns the first lifecycle date on or after `from_date`; `next_lifecycle_date(after)` returned the first one strictly after `after`. `first_lifecycle_date()` is new: the instrument's first lifecycle date, or `XNone` for an instrument observed daily (a barrier), which must return `XNone` from `date.min`. A caller that goes on after a date where nothing fired asks from the day after it.
- **A missing quote** (breaking): `MktQuotable.existing_instance()` raises `MissingMktQuoteError` (`xxfin/mkt_quotable.py`; was `ValueError`), in every pricing mode. It keeps the quote's class and ID values (`quotable_class`, `id_values`). It is a `TraitMethodError`, so it comes out of a getter as it was raised.

### Removed
- **`xxfin/mkt_data_basis.py`** (`MktDataBasis`): replaced by `MdBasis` (`xxfin/md_basis.py`).
- **`xxfin/snapshot.py`** (the `SNAPSHOT` constant): a snapshot is the name of an `MdSnapshot`.
- **The old adaptor layer** (breaking): `xxfin/mkt_adaptor.py` (`MktDataAdaptor`, `MktDataAdaptorSingleQuote`, `MktDataConnector`), the package `xxfin/bbg_adaptors/` (`BbgAdaptor` and its subclasses, `DevBbgConnector`, `LiveBbgConnector`) and the dev-data helper `bbg_dev_connector_create.py`. An `MdProvider` with the adapters in `xxfin/bbg/` and an `MdReader` replaces them; `BbgMdReader` is the live Bloomberg reader.

### Fixed
- **A `Ccy` or `CcyCross` first used inside a graph** stays usable after it. `Ccy.USD()` and `CcyCross.resolve()` keep them for the life of the process, so one made in a graph (`GRAPH_ON`, a `Scenario`) failed with "object not usable" at its next use outside. Both classes, and `Calendar` with `FinCalendar`, are now made on the global cache (`global_cache = True`), so they are usable in every thread too. One first made inside a `create_root()` is still unusable after it.
- **FX spot and forward dates** (numerical): `FXMktConventions.spot_date` counts the spot days on the new `non_usd_calendar` (the non-USD ccys' bank calendars) and rolls the result to a day good on `calendar` (USD's too); it counted them on `calendar`, so a USD-only holiday at T+1 pushed spot a day late, e.g. GBP/USD from Fri 10/10/25 is Tue 10/14 (Columbus Day counts), not 10/15. `period_end_date(start_date, tenor)` gives every FX tenor's end date: a bizday tenor as the spot, any other on `calendar` with `RDate.apply_respecting_month_end`, so forwards from a month-end spot end at month ends. `FXForwardQuotable.end_date` and `FXForwardCurve` use it. A T+2 pair's O/N forward that ends on the spot date (whenever T+1 is a USD-only holiday, about 8 days a year) gives no pillar, where `FXForwardCurve` raised; an O/N for a T+1 pair still raises, now whatever the dates.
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
