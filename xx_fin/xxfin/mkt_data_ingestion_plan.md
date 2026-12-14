# Market data ingestion: plan

The design of how market data gets from a physical source (a relational table, a vendor API) into
`MktQuotable` instances, and how a `PricingContext` finds them. It was agreed by interview on
2026-12-07 and revised on 2026-12-12 and 2026-12-13. The last section says what is applied.

## The problem

`PricingContext.mkt_data_provider_name` (for example `XX_DEV`) only named a set of stored quotes. It
was used after ingestion, to find them. Nothing linked that name to where the quotes come from, so
the code that filled quotes had the vendor typed in by hand:
`MktDataAdaptor.adaptor(q_cls, provider_name = 'BBG')`.

## The parts

### MdAdapter: one per vendor format

An adapter only translates. It reads nothing.

- **Quote to symbols:** it maps a quote to a list of the vendor's symbols. A single-value quote gives
  a list of one: SOFR 5Y gives `['USOSFR5 Curncy']`. A quote with several values gives several: an
  FX vol smile for EUR/USD 1M gives the ATM, risk reversal and butterfly tickers.
- **Rows to values:** from the rows the reader returns, it picks the values and sets the quote's leaf
  traits. It knows the vendor's format, so it picks the column too. For example, `px_settle` for
  futures, and `px_last` divided by 100 for rates.
- It must not assume that a quote has a single `quote` value. Vol quotables and vol surfaces will
  come.

A provider holds one adapter class, for example `BbgMdAdapter`. The adapter for a particular quotable
class is found from it by naming convention, with `PyClass.find_related_class`, as today. For
`IRSwapQuotable` that is `IRSwapQuotableBbgMdAdapter` in `xxfin/bbg/ir_swap_quotable_bbg.py`.

If the adapter cannot translate a quote, an `AssertionError` is raised: the code is wrong or missing.
That covers a quotable class with no adapter class, and a market the adapter does not cover (today,
`BBG_MKT['WTI CUSHING PLATTS']` is `None`).

### MdProvider: one physical source

A provider is what a stored quote names as its origin, for example `'Abu Dhabi Main BBG Table'`.
Its traits:

- the `MdAdapter` class;
- an `MdReader`, embedded (`T.EMBEDDED`) and required;
- its snapshots, a dict from our snapshot name to the provider's own value for it: a ticker part
  (`LDN_CLOSE` to `'CMPL'`), a column, or a time such as `'16:00'`.

Every snapshot is served by a provider. Ingesting a quote of a snapshot its provider has no value for
fails loudly, as it does for a fixed data set such as `XX_DEV`. There is no `MANUAL` snapshot: a
person's number for one quote is an override.

A fixed data set, such as `XX_DEV` whose quotes were made by hand, is not a provider. Its quotes carry
the name `'XX_DEV'`, but no provider has that name, so ingesting them throws: the provider lookup
finds nothing.

### MdReader: how a source is reached

A reader is `embeddable = True` (so it has no ID traits) and knows nothing about the meaning of the
columns.

- `MdReaderRelTable` connects through the `Resource` facility and fetches the rows for a symbol and a
  date. The same class serves every vendor whose data sits in a relational table.
- Several sources for one provider are handled by a composite reader that is itself a reader. For
  example, `MdReaderByDate` holds a list of `(from_date, reader)` pairs: history from a table, recent
  days from a live API. The provider still has exactly one reader.
- A reader fetches one symbol per call for now.

### MdSource: a market data universe

A source says which provider serves which quote. It holds:

- a default provider;
- two dict traits: providers by market name, and providers by quotable class.

The lookup order for a quote is: its market name, then its quotable class, then the default.

Example, a source called 'Abu Dhabi': default 'Main BBG Table'; for the class
`CmMonthlyFutureQuotable`, 'ICE Table'; for the market `'BRT ICE'`, 'Platts Table'. A
`CmMonthlyFutureQuotable` on `'BRT ICE'` is served by 'Platts Table'.

## How market data is identified

`MdBasis` (`xxfin/md_basis.py`) is the base of quotes and curves. Its ID traits are `mkt_name`,
`md_date` and `snapshot`, the name of an `MdSnapshot` (`CLOSE` by default).

- A quote adds `md_provider_name`, the name of the `MdProvider` it comes from: `MktQuotable`. A quote
  never knows a source.
- A curve adds `md_source_name`, the name of its `MdSource`: `SyntheticMktDataWithoutMas` and
  everything below it. A curve resolves each of its input quotes through its source, because one
  curve's inputs may come from different providers (cash deposits and swaps of one SOFR curve; the
  base market of a spread curve).

Both hold names, not references, so a fixed set such as `XX_DEV` needs no provider record (see
MdProvider).

## PricingContext and other consumers

A context holds `md_source_name`, `md_date` and `snapshot`. It is not an `MdBasis`: it has no market,
and its `md_date` is changed on a live context (P&L explain).

Whatever asks for market data mixes in `MdConsumer` (`xxfin/md_source.py`): a pricing context and a
curve. It gives the ID values of what is asked for, in the consumer's own setting:

- `id_values_for_quotable(quotable_cls, mkt_name)`: `mkt_name`, `md_date`, `snapshot` and
  `md_provider_name`. A quote is asked for with
  `QCls.existing_instance(**stub, **consumer.id_values_for_quotable(QCls, mkt_name))`. The same
  values filter `load_many` when many quotes are loaded in one query.
- `id_values_for_synthetic(mkt_name)`: `mkt_name`, `md_source_name`, `md_date` and `snapshot`. A
  curve is built with `Cls(**consumer.id_values_for_synthetic(mkt_name))`.
- `md_provider_name_for(quotable_cls, mkt_name)`: the one place where a source is resolved to a
  provider. A quote of another date or snapshot is asked for with its values spelled out and
  `md_provider_name = consumer.md_provider_name_for(QCls, mkt_name)`.

`PRICING_MODE` is an `EnumBits`, with the flags `PRICING`, `MKT_RISK`, `INGESTING` and `REFRESH`. For
example, `MKT_RISK | INGESTING` is a risk run that ingests what it misses. Stored contexts stay
readable, because a named constant is stored by its name.

## What `MktQuotable.existing_instance()` does in each mode

The mode is the current pricing context's. With no current context a lookup behaves as in PRICING.

A lookup that throws raises `MissingMktQuoteError`, which keeps the quote's class and ID values. It
is derived from `TraitMethodError` for one reason: py10x replaces any other exception raised inside
a getter by a `TraitMethodError` that keeps only its text, and this one comes out as it was raised.

**PRICING (no ingesting).** A quote in the store is returned. A missing quote throws. The explicit
opt-out is `_throw = False`, for lookups where a miss is normal, such as history probes.

**INGESTING.**

- A quote in the store is returned. The raw data is not read.
- A missing quote is ingested and saved at once:
  - if the provider has an override for it, the override computes the value and the raw data is not
    read. The saved quote points to the override through `override_ref`;
  - otherwise the provider's reader fetches the rows for the adapter's symbols, and the adapter sets
    the values.
- If any of the quote's symbols has no row, the whole quote is missing: nothing is saved, and the
  lookup throws as in PRICING.
- If a quote that an override computes from is missing, the lookup throws for that quote, not for
  the overridden one: it is the quote whose raw data has to be found.
- A lookup with `_throw = False` still ingests, so that probes see the raw data (for example
  `active_contracts_with_exp_dates(..., cap_to_available = True)`); on a miss it returns None.

**INGESTING | REFRESH.** For corrected raw data. Every quote asked for is read again, once per
process: the quote itself remembers it (the runtime flag `MktQuotable.refreshed`), so every context
gets the corrected value and none reads it twice. A missing quote is saved, and a stored one gets a
new revision if its value changed. Both versions are kept. A stored quote with no raw record stays
as it is. A stored quote with an override is computed again from the quotes the override uses, each
of them refreshed first; if one of them is missing, it stays as it is too. `REFRESH` without
`INGESTING` is rejected when the mode is set.

"Any kind of ingesting" is tested with the `INGESTING` bit alone.

## The ingestion process

An ingestion run calls `portfolio.ingest_mkt_data()` (a `FinBasket`) in an INGESTING context. It
asks each member for its price, one by one. Every market quotable the pricing uses is looked up
through `existing_instance()`, so each one in use is ingested if it is missing. What gets ingested
is exactly what the portfolio needs.

A member that cannot be priced does not stop the run. The method returns two dicts of such members,
each with its exception: the ones with a missing quote (`MissingMktQuoteError`), and the ones where
a getter failed for another reason. They feed the exceptions report.

## Overrides, for now

- A gap-filling override is the provider's rule: a gap is a fact about one physical source, and every
  source that uses the provider gets the fix. It is keyed by the quote's ID, as today.
- When ingesting, the override comes first, as described above. That covers bad values as well as
  missing ones.
- An override gets its neighbor quotes through `existing_instance()`, like any other lookup. In an
  INGESTING context a missing neighbor is ingested and saved, and a neighbor's own override applies,
  so overrides can chain.
- The quotes an override computes from are ingested and saved even if no instrument uses them.
- An override is keyed by the quote it overrides: the quote's class and ID. Its own class says only
  what it does: the average of the previous and next business day (`QuotableOverride`), an
  interpolation between two tenors (`QuotableOverrideMissingTenor`), or a number set by a person
  (`QuotableOverrideManual`). Every class fits a quote of any class.
- A quote has at most one override. A unique index on the key holds that, so the store says exactly
  what applies.
- A person's number is in the quote's own units. A correction made after the quote was ingested takes
  effect with a REFRESH run.
- `QuotableOverride.of(quotable_class, id_values, ...)` makes an override for a quote that is not
  stored, for example from the missing-quotes report. The quote it builds to get the ID does not stay
  in memory.

## Existing data and tools

- Fixed sets such as `XX_DEV` are not providers: their quotes carry the name only. `XX_TEST` becomes
  a BBG provider that reads the local `data` table.
- A backfill (for example a year of history for every market in the scopes) has no machinery of its
  own: for each date, an INGESTING context and `existing_instance()` for every quote the scopes list.
  `MktQuotableSaver` (`xxfin_testing/mkt_quotable_savers.py`) will be retired.
- The old adaptor layer is still in py10x: `xxfin/mkt_adaptor.py`, `xxfin/bbg_adaptors/`,
  `dev_data_helpers/bbg_dev_connector_create.py`, and the tests `test_bbg_adaptors.py` and
  `test_bbg_adaptor_reconciliation.py`. xx-fin-domain still stands on it: the BBG ticker rule of the
  commodity future (`xxfin_commod/bbg_adaptors/`), the table connector
  (`xxfin_testing/table_bbg_connector.py`, `bbg_connector_bootstrap.py`), and `MktQuotableSaver`
  with `dev_data_helpers/test_mkt_data_create.py`. The order: first xx-fin-domain moves off it
  (`XX_TEST` as a BBG provider, the commodity ticker rule as an `MdAdapter`, `MktQuotableSaver` and
  the table connector retired), then py10x deletes the whole layer in one change.

## Open points and TODOs

- A second REFRESH run in one process reads nothing again. The flag could become the time of the
  last refresh, compared with the time the context began.
- A value computed before a REFRESH run and computed again in it: when the refresh sets the quote the
  value used before, py10x raises "set/invalidate during get". A REFRESH run in a new process is not
  affected.
- Overrides are settled only for now and may be revisited.
- TODO (potential): a reader that takes a list of symbols. A batch would enter at
  `MdSource.ingest(quotables)`, which groups the quotes by provider and calls each provider's
  `ingest` with its group; a curve could then ingest all its missing inputs at once.
- Ingesting inside a `Scenario`: py10x refuses a save there, and P&L explain prices inside Scenarios.
- A getter stops at its first missing quote. So a member reports one missing quote per run, and the
  quotes it would have asked for after that one are not ingested in that run.
- Two overrides that need each other (the 5Y computed from the 4Y, and the 4Y from the 5Y): while
  one quote is being ingested it is in memory with no value, and the other's override finds it as
  existing. It shows up as a failed getter, not as a clear message.
- Looking for an override is one more store query per ingested quote.
- xx-fin-domain sees py10x's Python at once (an editable install), so its two callers of
  `override.fill(q, adaptor)` are broken now: `MktQuotableSaver` and
  `dev_data_helpers/test_mkt_data_create.py`. Both are only on the path of the hand-run
  `xxfin_testing/dev_data_helpers/RUN_ME.py`. Dropping the argument is not enough: `fill` gets the
  neighbor quotes through `existing_instance()`, so they must be stored or ingested first. Both go
  away when `MktQuotableSaver` is retired.
- Overrides stored with the old key must be deleted before a new one is saved. They have no
  `quotable_id`, and the unique index probably cannot be built over them (not run).
- py10x gives an ID only from an object, so `QuotableOverride.quotable_id_of` builds the quote in a
  scope of its own. It takes the ID values before the scope: inside an inner scope,
  `id_trait_values()` and `morph()` of an object made outside raise "ID trait not yet computed". That
  may be a kernel bug; it is not written up.

## What is applied (2026-12-14)

- Applied: the parts (`xxfin/md_source.py`, `xxfin/bbg/`), how market data is identified, the
  consumers, the PRICING, INGESTING and REFRESH modes, the ingestion run
  (`FinBasket.ingest_mkt_data()`, `MissingMktQuoteError`), the override first when ingesting, the
  override keyed by its quote, and `QuotableOverrideManual` in place of the `MANUAL` snapshot.
  A quote that cannot be filled is removed from memory (`evict_from_cache()`), so the next lookup
  does not find it as existing. A refresh fills the stored quote in the current scope.
  `xxfin/mkt_data_basis.py` (`MktDataBasis`) and `xxfin/snapshot.py` (the `SNAPSHOT` constant) are
  removed.
- Not yet applied: `XX_TEST` as a BBG provider, retiring `MktQuotableSaver`, and after them the
  removal of the old adaptor layer.
