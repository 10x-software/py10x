# Market data ingestion: plan

The design of how market data gets from a physical source (a relational table, a vendor API) into
`MktQuotable` instances, and how a `PricingContext` finds them. It was agreed by interview on
2026-12-07. No code has been written for it yet.

## The problem

`PricingContext.mkt_data_provider_name` (for example `XX_DEV`) only names a set of stored quotes. It
is used after ingestion, to find them. Nothing links that name to where the quotes come from, so the
code that fills quotes has the vendor typed in by hand: `MktDataAdaptor.adaptor(q_cls, provider_name = 'BBG')`.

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

A provider holds one adapter class, for example `BbgAdapter`. The adapter for a particular quotable
class is found from it by naming convention, with `PyClass.find_related_class`, as today. For
`CmMonthlyFutureQuotable` that is `CmMonthlyFutureQuotableBbgAdapter`.

If the adapter cannot translate a quote, an `AssertionError` is raised: the code is wrong or missing.
That covers a quotable class with no adapter class, and a market the adapter does not cover (today,
`BBG_MKT['WTI CUSHING PLATTS']` is `None`).

### MdProvider: one physical source

A provider is what a stored quote names as its origin, for example `'Abu Dhabi Main BBG Table'`.
Its traits:

- the `MdAdapter` class;
- an `MdReader`, embedded (`T.EMBEDDED`) and required;
- the snapshots it serves, `{CLOSE}` by default. A missing quote of another snapshot (for example
  `MANUAL`) is simply missing: nothing is read and nothing is reported.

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

Today `MktDataBasis.provider_name` is part of every quote's and every curve's ID. It is split by
meaning:

- `MktDataBasis` keeps `mkt_name`, `md_date` and `snapshot`.
- Quotes get `md_provider: str = T(T.ID)`, the provider's name: `MktQuotable`, and also
  `QuotableOverride` and `CmHistMktQuoteSim`, which derive from `MktDataBasis` directly.
- Curves get `md_source: MdSource = T(T.ID)`: `SyntheticMktDataWithoutMas` and everything below it.
  A curve resolves each of its input quotes through its source, because one curve's inputs may come
  from different providers (cash deposits and swaps of one SOFR curve; the base market of a spread
  curve).

A quote holds the provider's name rather than a reference, so a fixed set such as `XX_DEV` needs no
provider record (see MdProvider). A curve's `md_source` is a reference to the stored record. A probe
confirmed that py10x supports a reference in an ID trait: the ID holds the record's own ID.

## PricingContext

- `mkt_data_provider_name` becomes `md_source: MdSource`.
- `md_basis` becomes a method, `pc.md_basis(md_cls, mkt_name)`. Each class supplies its own part,
  through a class method declared in `MktDataBasis`: `MktQuotable` adds the provider it gets from the
  source, and `SyntheticMktDataWithoutMas` adds the source itself. Once a quote is created with that
  basis, its own `md_basis` behaves as today.
- `PRICING_MODE` becomes `EnumBits`, with the flags `PRICING`, `MKT_RISK`, `INGESTING` and `REFRESH`.
  For example, `MKT_RISK | INGESTING` is a risk run that ingests what it misses. Stored contexts stay
  readable, because a named constant is stored by its name.

## What `MktQuotable.existing_instance()` does in each mode

**PRICING (no ingesting).** A quote in the store is returned. A missing quote throws. The explicit
opt-out is `_throw = False`, for lookups where a miss is normal: `MANUAL` snapshot lookups, history
probes.

**INGESTING.**

- A quote in the store is returned. The raw data is not read.
- A missing quote is ingested and saved at once:
  - if the provider has an override for it, the override computes the value and the raw data is not
    read. The saved quote points to the override through `override_ref`;
  - otherwise the provider's reader fetches the rows for the adapter's symbols, and the adapter sets
    the values.
- If any of the quote's symbols has no row, the whole quote is missing: nothing is saved, the miss is
  collected (with the missing symbols), and the lookup throws as in PRICING. Whatever values positions
  one by one catches the exception, marks the position as not valued and goes on, and the collected
  misses feed the exceptions report.
- A lookup with `_throw = False` still ingests, so that probes see the raw data (for example
  `active_contracts_with_exp_dates(..., cap_to_available = True)`), but its miss is not collected.

**INGESTING | REFRESH.** For corrected raw data. Every quote asked for is read again, once per
context: the context remembers what it has refreshed. A missing quote is saved, and a stored one gets
a new revision if its value changed. Both versions are kept.

"Any kind of ingesting" is tested with the `INGESTING` bit alone.

## The ingestion process

An ingestion run calls `top_portfolio.price` in an INGESTING context. Every market quotable the
pricing uses is looked up through `existing_instance()`, so each one in use is ingested if it is
missing. What gets ingested is exactly what the portfolio needs, and the misses collected on the way
feed the exceptions report.

## Overrides, for now

- A gap-filling override is the provider's rule: a gap is a fact about one physical source, and every
  source that uses the provider gets the fix. It is keyed by the quote's ID, as today.
- When ingesting, the override comes first, as described above. That covers bad values as well as
  missing ones.
- An override gets its neighbor quotes through `existing_instance()`, like any other lookup. In an
  INGESTING context a missing neighbor is ingested and saved, and a neighbor's own override applies,
  so overrides can chain.

## Existing data and tools

- Fixed sets such as `XX_DEV` are not providers: their quotes carry the name only. `XX_TEST` becomes
  a BBG provider that reads the local `data` table.
- A backfill (for example a year of history for every market in the scopes) has no machinery of its
  own: for each date, an INGESTING context and `existing_instance()` for every quote the scopes list.
  `MktQuotableSaver` (`xxfin_testing/mkt_quotable_savers.py`) will be retired.

## Open points and TODOs

- Whether to assert that `REFRESH` is never set without `INGESTING`.
- Overrides are settled only for now and may be revisited.
- TODO (potential): a reader that takes a list of symbols. A batch would enter at
  `MdSource.ingest(quotables)`, which groups the quotes by provider and calls each provider's
  `ingest` with its group; a curve could then ingest all its missing inputs at once.
