# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

`py10x-fin-base` / `py10x-fin-base-cxx` version independently and have their own changelog: [`xx_fin/CHANGELOG.md`](xx_fin/CHANGELOG.md).

## [Unreleased]

### Added
- **`EventProcessor.run(poll_seconds = 1.)`** (`xxcommon`) processes events as they come, sleeping when none are pending. It ends when something raises.
- **`Basket.pruned(tol)`**: a new basket with the same settings and bucketizers, without the members whose `abs(qty)` is at most `tol`, nor the buckets left empty. A `BucketDict` keeps a member whose quantities add up to zero, and aggregation evaluates it.
- **`RelDb.batch()`**: inside `with RelDb.batch():` each `RelDb` connects at its first `with` block and stays connected until the batch ends, so many short reads, named resources included, connect once per database.
- **`obj.evict_from_cache()`** (py10x-kernel + core), a low-level call: the scope that made an object takes it out of memory, which is then as if the object had never been constructed there. It is no longer found by `existing_instance()` (a stored object is loaded again at the next request, unsaved changes are lost), values computed from it are invalidated, and the handle becomes unusable. The kernel does not track handles: another handle to the same object, used afterwards, makes an empty object appear under its ID, so the caller must hold the only one. It raises `ValueError` from an inner scope or on an object with no ID yet.
- **Threads in one graph** (py10x-kernel + core): a processor can be shared between threads. Create it with `share`, e.g. `GRAPH_ON(share = 'prices')` (every execution-control function that creates a processor takes it), or share the current one with `BTP.current().share(name)`; another thread enters it with `with BTP.get_shared('prices'):`. Threads in a shared graph take turns: each read or write locks the graph, and a getter keeps the lock while it runs, so a value is computed once. Only the processor's creator and the threads that got it with `get_shared()` may enter it; any other thread raises `ValueError`. Sharing a processor again under its name does nothing; a name held by another processor raises `BtpSharingError`, a `ValueError` (in `core_10x.exec_control`). `BTP.unshare(name)` frees the name; threads that already got the processor keep using it. See [GETTING_STARTED.md](GETTING_STARTED.md#scopes-in-threads-generators-and-async-code).
- **`RDate.apply_respecting_month_end(d, cal, roll_rule)`** (`xxcommon`): `apply()`, except that a month-based tenor (M, Q, S, Y) from the last bizday of a month ends on the last bizday of the target month, e.g. `'1M'` from Fri 10/31/25 gives Fri 11/28/25 (`apply()` rolls 11/30, a Sunday, to 12/1).
- **`RDate.apply_rule(..., roll_last_only = True)`** (`xxcommon`): rolls only the `*B` steps (so a `'0B'` still rolls to a bizday) and the result, not every step, so a rule can follow a contract's wording, e.g. WTI's expiry, 3 business days prior to the 25th of the prior month or to the last business day preceding it, as `'-1M,24C,0B,-3B'` from the 1st of the contract month, rolled `PRECEDING`: rolling each step would roll a non-business 1st of the prior month back into the month before and so move the 25th.

### Fixed
- **Nested `with` blocks on a `RelDb`** of the same URI share the outermost block's connection, so wrapping many short reads in one `with` connects once. The inner block replaced the connection and closed it on exit, so the next query in the outer block raised `RuntimeError`.
- **`NamedResource.resource_instance()` in a getter on the graph** raised `RuntimeError: set/invalidate during get` when the vault had credentials for exactly that URI, or when the getter called it twice.
- **A table created by another process** (infra, `IbisStore`) is found by one that had already looked for it: its reads kept returning nothing until a restart. A table dropped and recreated by another process is also read correctly.
- **Saving to Postgres after another process changed a column's type** (infra, `PostgresStore`), or recreated the table with another type, no longer raises `cached plan must not change result type`.
- **An event saved exactly at a pass's watermark** is processed by `EventProcessor` (`xxcommon`) in that pass. It was left out of that pass and of the next one, so it was never processed, and nothing showed it.
- **`EventProcessor.advance()`** (`xxcommon`) raises if the store refuses to save the processor, e.g. when the same processor also runs elsewhere. The result of the save was ignored, so its watermarks weren't stored and nothing showed it.
- **A reference to a non-storable traitable with ID traits**, e.g. a `CcyForward` in a stored position, could be saved but not loaded or searched by: its ID values were run together, `xxfin/ccy_forward/CcyForward~USD20270114`. With a number among them the save failed. They are now stored as a JSON list, `xxfin/ccy_forward/CcyForward~~["USD","20270114"]`. A reference saved by 0.3.0 - 0.4.1 still can't be loaded: save the object again. One saved before 0.3.0, and one inside a list, loads as before.
- **A list or tuple whose items are all `None`, and a dict whose values or keys are all `None`**, could be saved but not loaded: reading raised `OSError: Unknown class builtins.NoneType`, and so did `NoneType` itself stored as a value. The class is written by its name, and `builtins` has no `NoneType`; it is now found in `types`. Records saved before load too.
- **A getter that raises when it is evaluated again on the graph** (py10x-kernel): the values it depended on before, and did not get this time, no longer keep it as a dependent. They did, so the process could end with an access violation when the graph was closed, and a later change of such a value recomputed the trait.
- **Collection editor app** (ui): setting the store URI or the class raised a `TypeError`. Its two setters passed the trait object to `raw_set_value()`, which takes a trait name; they now call `raw_set_trait_value()` and return its `RC`.
- **Collection editor app's class picker** (ui): clicking a package closed the picker with the package in the class field. Such a click no longer selects (on Rio it still opens the package), via the new `Ui.choice(leaves_only = True)`. On Rio, picking a class also crashed the session's UI update: the class field was handed the class, not its name.
- **`CollectionEditor.set_pane(num_panes, widget)`** (ui) adds a pane, as intended; it did nothing. Any other index out of range raises `IndexError` instead of being ignored.
- **Splitters on Rio** (ui): adding a pane to a splitter already shown failed an assertion, and adding or replacing a pane reset a split the user had dragged. A stretch factor for an index with no pane is ignored, as on Qt; it raised `IndexError`.
- **Bundle IDs** (py10x-kernel; breaking for such data): a `Bundle` class's endogenous ID starts with its serialized class id (`_cls`), e.g. `Dog|rex`. Members share the bundle's collection, so `Dog(name = 'rex')` and `Cat(name = 'rex')` got the same ID and the second save overwrote the first. Stored bundle objects with endogenous IDs get new IDs. A `members_known=False` bundle class now needs a stable class id (not in `__main__`) to be constructed, not only to be saved.
- **A `Bundle` member whose `custom_collection` differs from its bundle base's** raises `RuntimeError` when the class is defined. Members share the base's collection, but such a member was accepted: one that turned it off saved its objects to the base's default collection, where loading them through the base raised `TypeError`.
- **Endogenous IDs** (py10x-kernel; breaking for such data): in an ID of more than one part, each part is escaped (`\` → `\\`, `|` → `\|`) before joining with `|`. Distinct values could join to the same ID, e.g. `('a|', 'b')` and `('a', '|b')` both gave `a|||b`. Stored objects with such an ID whose values contain `|` or `\` get new IDs; all other IDs are unchanged.
- **An ID trait that holds an instance of a subclass of its class** (breaking for such data): its part of the ID starts with the value's class id, as a traitable's stored reference does, e.g. `pkg/legs/FundedLeg~x`. The class is part of the value's identity, but two objects whose ID values differed only by that class, e.g. the prices of a `Leg` and of a `FundedLeg` with the same name, got the same ID and shared their values. It holds for every trait that takes subclass values of a `Nucleus` class: traitables, `RDate` and other such classes, not named constants, callables or flags. `%`, `~` and `^` in the value's ID are escaped as in a reference (`%25`, `%7E`, `%5E`), so a value of the trait's own class can't give the ID part of a subclass value. Stored objects get new IDs if such an ID trait of theirs holds a subclass instance, or a value whose own ID has `%`, `~` or `^`; other IDs are unchanged. A subclass value's class now needs a stable class id (not in `__main__` or a function, so not a `runtime()` class either) for the object to be constructed, not only to be saved.
- **An `Any` trait may no longer be an ID trait** (breaking): a class that declares one fails at definition with `<Class>.<trait> - a trait of any type may NOT be an ID trait`. Its part of the ID was the value's text alone, so `1`, `'1'` and a traitable with the ID `1` gave the same ID, though they are stored as different values. Declare the trait with the class of its values. An `ID_LIKE` trait is not in the ID and may still be `Any`.
- **Debug mode no longer reloads references** (py10x-kernel): loading an object in debug mode loaded again each object it referenced that was made in debug mode, even one already loaded. Values set on it but not saved were lost, even with `reload=False`, and a chain where each object refers twice to the next took 2ⁿ−1 reads. Such references now load only if they aren't loaded yet. Debug mode also no longer applies once it is turned off: an object made in debug mode and read later loads its references only when they are read, and doesn't check the types of the values it loads.
- **A `date` ID trait** (breaking for such data) is always written into the ID as `%Y%m%d`. It followed the display format, so once `EnvVars.date_format` was read (ISO unless set), the same date gave a different ID and stored objects were no longer found. Objects saved with a date ID in another format get new IDs; display still follows `EnvVars.date_format`.
- **A `float` ID trait** (breaking for such data) gives equal numbers one ID: an `int` is written as a float (`1` as `1.0`), and every zero, `-0.0` included, as `0`. `1` and `1.0`, or `0.0` and `-0.0`, gave different IDs, so an object saved with one wasn't found with the other. Stored objects get new IDs if their float ID part was a nonzero `int`, `0.0` or `-0.0`; other IDs are unchanged.
- **Runaway recursion** (py10x-kernel) through a trait's methods, e.g. two getters that read each other, raises `RecursionError`; it could overflow the stack and end the process.
- **A list or dict that contains itself** (py10x-kernel) raises `RecursionError` when serialized or deserialized; it ended the process.
- **An unhashable getter argument on the graph** (py10x-kernel), e.g. `x.n([1, 2])`, raises `TypeError`; it ended the process.
- **Changing `_collection_name`** of a shared object raises `RuntimeError`, and so does setting it on a class without a custom collection. A renamed shared object could no longer be found under either name.
- **Multi-line text fields** (`Ui.text`, `Ui.text4list`): on Qt, edits were never written back; they are now, when the field loses focus. On both backends, losing focus unedited no longer sets the trait: it did on Rio, so a computed value stopped following its inputs.
- **Event handlers of Qt widgets**: an override of `mouse_press_event` or `focus_out_event` was never called on Qt. On Rio, a right click on an editable line edit raised.
- **An adjusted calendar** (`Calendar(name = ..., adjusted_for = ...)`) no longer changes the calendar it adjusts. On the graph, reading its days applied the adjustment to the base calendar's cached days, so the base calendar's `is_bizday` and every later adjustment of it gave wrong answers.
- **Combined calendars** (`Calendar.AND` / `intersection`, `Calendar.OR` / `union`): once an intersection's running result was empty, the next calendar's days were added to it, so the intersection of three disjoint calendars, or of a calendar with an empty one, could have days. A combination of combinations, such as the intersection of two unions, gave wrong days.
- **A C++ `DateCurve` built in a getter on the graph** (`xxcommon`, `use_cxx_curve`) raised `RuntimeError: set/invalidate during get` when its params were set after an `update()`, as `set_curve_params_to_flat_extrapolate()` does; e.g. `ZeroRateCurveQL.payload` with C++ curves. Syncing the curve to its params made the getter depend on them; it no longer does, as with the Python curve.
- **`Nucleus` values of different classes** (breaking) are no longer equal, and a `Nucleus` hashes on its class and `to_id()`, so one with no `__hash__` of its own, e.g. `RDate`, is now hashable: usable in a set, as a dict key or as a getter argument on the graph. The base `__eq__` passed any `Nucleus` to `same_values`, so `RDate('1Y')` equaled the same tenor of an `RDate` subclass, and comparing it with a traitable or a named constant raised `AttributeError`. `!=` agrees with `==`. A subclass's `same_values(a, b)` must imply `a.to_id() == b.to_id()`.
- **Traitables of different classes with the same ID** (breaking) are no longer equal and hash differently, as the kernel already treated them; e.g. `A(name='x') == B(name='x')` was `True`, so a set or dict key, or a cached getter's argument, took one for the other.
- **`EnumBits` and `NONE`**: a saved flags value with no bits set, serialized as `NONE`, raised `TypeError` (unknown bit) on load, and so did entering `NONE` as a flags value. Declaring a `NONE` member on an `EnumBits` class raises `ValueError`; it was accepted and made `NONE` two different values.
- **Named constants of unrelated classes with the same name** (breaking) are no longer equal and hash differently: `Color.RED == Signal.RED` was `True`. A member is identified by its name and the class that first declared it (`NamedConstant.defined_in()`), so a subclass's copy still equals the base's: `StatusEx.ACTIVE == Status.ACTIVE`. `!=` now agrees with `==`: it was `True` for equal constants that are distinct objects, e.g. a subclass's copy or two `EnumBits` combinations `X|Y`. Comparing with a non-constant gives `False` instead of raising `AttributeError`.
- **Store-side traits (`T.TS_TIME`, `T.TS_USER`) are no longer a change by themselves**: saving an object that hasn't changed writes nothing, even by another user, so its revision and stored values stay and no history entry is added. When something else changes, every store-side trait is set afresh. On DuckDB and Postgres a fresh time stamp counted as a change, so every save of an object with a `T.TS_TIME` trait bumped the revision and wrote a history entry; on Mongo the revision stayed but the stamp was still rewritten. On every store, another user's save of an unchanged object with a `T.TS_USER` trait was a change.
- **Store filters on DuckDB** (infra): a filter on a list item, a whole list, a dict or an `Any` trait never matched a value with non-ASCII text, some control characters (e.g. `\x1f`) or a float that Python writes with an exponent (e.g. `1e-07`), such as `f(tags = 'é')`. DuckDB compares JSON as text, and the filter's value was not written the way DuckDB writes the stored one (`"é"` vs `"é"`).
- **`is_set()` and `is_valid()` in a scope that does not share its parent's cache**, e.g. `GRAPH_ON()` or a `Scenario` (py10x-kernel), were `False` for a value set in an outer scope, and `is_set()` stayed `False` on the graph once the scope had read it. They now tell whether the value a read there returns was set, there or in an outer scope, and whether a read there would compute it. As a read does, they load an object that isn't loaded yet, and raise `RuntimeError` for an object that isn't usable in the current scope, where they returned `False`.
- **`reload()`, `load()` and `load_many()` in a scope that does not share its parent's cache**, e.g. `GRAPH_ON()` or a `Scenario` (py10x-kernel), raised `TypeError` "Trying to modify EVAL_ONCE trait" for an object made in an outer scope whose class stores an `EVAL_ONCE` trait that already had its value. `is_valid()` said `False` for such a trait there, though a read returned its value.
- **An ID trait can't be changed in a scope below its object's, or before its object is loaded** (py10x-kernel): setting an ID or ID_LIKE trait raises `ValueError` in a scope that does not share its parent's cache, for an object made above it, and on an object not loaded yet, e.g. one made from its ID. In the first case it was taken as a what-if value; in the second the load set the stored value, and the set then overwrote it. Either way the object then disagreed with its ID.
- **`load()` and `load_many()` in a scope that does not share its parent's cache**, e.g. `GRAPH_ON()` or a `Scenario` (py10x-kernel), left an object empty once that scope was left, and it was not loaded again. It happened to an object that the scope above already had a reference to but had not loaded, e.g. one from `existing_instance()`, and to every object of a class with `default_cache = True`. `as_of()` and `restore()` there left such an object empty too: the scope above now gets the stored object, and the current scope the past revision.
- **`id_trait_values()` and `morph()` in a scope that does not share its parent's cache**, e.g. `GRAPH_ON()` or a `Scenario` (py10x-kernel), raised `ValueError` "ID trait not yet computed" for an object made in an outer scope, unless its ID traits had been read there on the graph. They now read them as a read does.
- **`existing_instance()` of a class with `default_cache = True`, in a scope that does not share its parent's cache** (py10x-kernel) could miss a stored object when it was not given every ID trait, e.g. one that has a getter: it took the value an earlier lookup had given for that trait.
- **`reload()`, `load()` and `load_many()` in a processor shared between threads** (py10x-kernel): another thread could read the object while it was being loaded, and got a trait's default in place of its stored value.
- **An object whose load failed midway is no longer saved over the stored one** (py10x-kernel): if a value failed to load, e.g. its deserializer raised, at the first read of an object not yet loaded or in `reload()`, the object was left with the stored revision and only the values loaded before the error, and `save()` wrote it over the stored object. The revision is now set after the values, as `load()` did. Such an object keeps the revision it had, and `save()` refuses it: as a duplicate if it was not loaded before, as a revision conflict if the stored object has changed since. While the values are loaded, a setter or a `deserialize_traits` override sees the old revision.
- **`id_trait_values()` and `morph()` on a lazy reference** (py10x-kernel): on an object not yet loaded, one from `existing_instance()` or made from an ID alone, both raised `ValueError` "ID trait not yet computed" until some trait was read. Such an object is now loaded first, as for any other read; an object built from its ID values is not.

### Changed
- **`is_set()` takes a trait name** (breaking; py10x-kernel + core), as `is_valid()` does, and the new `is_trait_set()` takes a trait, as `is_trait_valid()` does. `is_set()` given a trait raises `TypeError`, and so does a name that isn't a trait.
- **A nested scope sees a value as its parent scope does** (py10x-kernel): a list or a dict set in an outer scope, read in a `GRAPH_ON()` or a `Scenario` and changed in place there, is seen changed in a scope inside it. That scope saw the value of the outer scope. It follows from the `is_set()` fix: a value set in an outer scope now counts as set in a scope that has read it. A value computed in an outer scope does not.
- **`global_cache = True` replaces `default_cache = True`** (breaking; py10x-kernel + core): the class option has a new name and does what it did. There is no alias: `default_cache = True` raises `TypeError` when the class is defined.
- **An `EVAL_ONCE` getter runs in its object's own scope** (py10x-kernel), not in the scope that first reads the trait. This way the `EVAL_ONCE` value does not depend on the scope where it was first evaluated.
- **`NamedResource` remembers its vault lookup** in the new runtime trait `ra`, `None` if the vault has no credentials for the URI, so `resource_instance()` no longer reads the vault on every call in that case. Credentials added later are seen by a new process.
- **`pin_current_ts_stores()`** (testlib) ends with the reset and restore test isolation does after each test, now also `reset_to_pinned_ts_stores()` for a fixture that seeds already-pinned stores: the first test after a pin starts as clean as the rest. A fixture's setup left `@cache` memos (e.g. `Ccy.USD()` made in a `create_root`, unusable after it: "origin cache is not reachable") and cached Traitables to that test alone; an assignment the fixture makes and doesn't pin (an `EnvVars` value not passed to the pin) is now gone for the first test too, as it already was for every later one.
- **`T.READONLY` is now `T.READ_ONLY`, and the kernel enforces it** (breaking; py10x-kernel + core): a `T.READ_ONLY` trait never holds a set value in the scope its object lives in, and is never loaded. Its value comes from its getter or its default; it is still written on save, so a store can search by it. The check is in the raw set, where every set ends: `set_value()` and `raw_set_value()` return a failed `RC`; an assignment raises, and so does a constructor, `new_or_replace` or `new_or_update` given a value for it. A setter of such a trait is still called and can set other traits, its inputs, but cannot store the trait itself. In a scope below the object's own, a nested `GRAPH_ON()` or a `Scenario`, it can be given a what-if value, which is gone when that scope is left; `save()` adds no check for it. The flag used to mean only "not editable in a form", while code could set the trait: say that with the UI flag, `Ui(flags = Ui.READ_ONLY)`. A `T.READ_ONLY` trait with no setter is still shown read-only in a form. The old name is gone, so such a use fails when the class is defined rather than silently getting the stricter meaning.
- **Trait access is faster** (py10x-kernel): node lookup avoids Python round trips in `TID::is_valid()` and `TID::operator==`.
- **Unknown trait names** (breaking; py10x-kernel + core): every method that takes trait values as keywords raises `TypeError` on a name that is not a trait: the constructor, `new_or_replace`, `new_or_update`, `existing_instance` and `set_values`, and so does converting a dict to a traitable. They skipped it, so a misspelled name went unnoticed. `morph` and `id_trait_values` also raise on a name that is not an ID trait. All of them take `_ignore_unknown_traits=True` to skip such names.
- **A `bool` ID trait** (breaking for such data) is written into the ID as `1` for `True` and `0` for `False`; it was the reverse. Stored objects with a `bool` ID trait get new IDs.
- **Trait names** (breaking): a trait with the name of an inherited attribute that is not a trait, e.g. `history`, `save` or `xid`, raises `TypeError` when the class is defined; the trait silently replaced the attribute. So does a plain attribute or method that replaces an inherited trait, which was silently ignored.
- **Each thread has its own default cache** (breaking; py10x-kernel): the default cache was one for the process, used by every thread with no lock. A new thread now starts with a default cache of its own, freed when the thread ends. An object made off graph in one thread and used in another raises `origin cache is not reachable`; to work on the same objects from several threads, share a processor (see Added).
- **Store reads** (infra, `IbisStore`): a collection's ibis table is looked up once and cached with its column map, not on every `find` and each of its filter terms: each lookup was a catalog query (6,170 of them, 21 s of a 153 s profiled run of xx-fin-domain's P&L explain). It is forgotten with the column map (create, drop, rollback) and after an ADD COLUMN.
- **Reads from Postgres** (infra, `PostgresStore`) take one round trip outside `store.transaction()`, and three inside it (down from six). Loading by ID no longer builds its query with ibis: 0.35 ms instead of 3.2 ms on a local server.
- **A storable class may have a RUNTIME ID_LIKE trait** (py10x-kernel + core), e.g. `source: str = RT(T.ID_LIKE)` read by the getter of a stored ID trait: it is not in the ID, so the object doesn't need it to be stored. It raised `RuntimeError` ("is a RUNTIME ID trait") when the class was defined; a RUNTIME ID trait still does. Such a trait is never stored, so a loaded object has no value for it unless its getter gives one; `id_trait_values` and `morph` leave out an ID_LIKE trait with no value, where they raised `ValueError` ("ID trait not yet computed").
- **`SelectableTraitableClass.selected_class()`** is cached: the selection is looked up once per class and process. To switch it within the same process, call `SelectableTraitableClass.selected_class.clear()`, which clears every class.

## [0.4.1] - 2026-11-18

### Fixed
- **PyPI project page**: the README's relative links and screenshot 404'd on PyPI; the published readme now points them at GitHub `main` (rewritten at build time by `hatch-fancy-pypi-readme`).

## [0.4.0] - 2026-11-18

Changes since **0.3.0** (2026-08-12). Coordinated with **py10x-kernel** and **py10x-infra** at the same 0.4.0 line. Downstream **py10x-fin-base** / **py10x-fin-base-cxx** 0.2.0 ship alongside and require this release; see [`xx_fin/CHANGELOG.md`](xx_fin/CHANGELOG.md).

### Added
- **`NOT` trait filter** (`core_10x/trait_filter.py`): `f(age=NOT(GT(5)))` negates a field operator (Mongo `$nor`; matches missing / null fields on every backend). `NOT(f(...))`, `NOT(AND(...))`, `NOT(OR(...))` are rewritten via De Morgan.
- **`NamedTraitable` `name_trait`**: a subclass may rename the identity trait, e.g. `class MktConventions(NamedTraitable, name_trait='mkt_name')`; the trait must be declared with `T(T.ID)`. The inherited `name` is then inaccessible on that subclass (`AttributeError`).
- **`T.NOT_A_DEPENDENCY`** (py10x-kernel + core): a trait whose value no other trait's getter depends on, for internal bookkeeping such as `Basket.bucketizers` / `the_bucket` / `all_buckets`.
- **Introspection**: `Trait.describe()`, `Traitable.describe_class()` and `NamedConstant.describe_class()` / `EnumBits.describe_class()` return plain JSON-compatible dicts (name, class id, doc, traits with flags / defaults / owning base, constant members and labels).
- **`BTraitable.morph(**id_overrides)` / `id_trait_values(**id_overrides)`** (py10x-kernel): build a sibling instance whose ID traits differ only in the overridden ones.
- **`Basket.of(*(obj, qty), **kwargs)`**; **`RDate.apply_no_roll(d)`**.
- **`exc_to_rc`** also works as a decorator, `@exc_to_rc(message=...)`; `show_exception_info=False` reports the exception text as the error.
- **`Logger` subclass hooks**: `s_log_message_class`, `log_store()` and `collection_name(app_name, started_at, pid)`; the child process uses the subclass's overrides too.
- **`default_cache` class option**: `class X(Traitable, default_cache=True)` creates and loads instances on the processor's default cache.
- **`SelectableTraitableClass`** (`core_10x/selectable_traitable_class.py`): mixin whose `selected_class()` returns the implementation registered in `SelectableTraitableRecord`, so call sites need not change.
- **`SaveIfChanged`** is now a class: `parent=` processor, `auto_save=False` for a reusable tracker with explicit `save()` / `reload()`, and `update(other)` / `clear()` to merge in another tracker's objects or start over.
- **`GraphDeps.read(cls, obj_id, trait)`** reads an existing graph node.
- **`ScenarioResult`** (`core_10x/scenario.py`; py10x-kernel + core): the base class for what an app takes out of a `Scenario`. Inside a Scenario, a `ScenarioResult` created outside is read and written in its own scope, so there is one copy of it: what is set on it inside, or changed in place, is there after the exit. Under any other inner scope it is scoped like any object.
- **Vault**: `OidcSecret` / `NamedOidc` resource for OIDC client secrets; functional accounts (`xx-functional-account-init`); new CLIs `xx-vault-setup-roles` and `xx-user-save-credentials`; suspended users. The master password key is now salted scrypt (existing records still load) and is stored only in OS-native keyrings or the functional-account keyring. See `docs/VAULT_SECURITY_DESIGN.md`.
- **Docker image**: each release publishes the functional-account runtime image (`docker/Dockerfile`, linux/amd64 and linux/arm64) as `ghcr.io/10x-software/py10x-core:<version>`; `:latest` / `:prod` follow final releases and `:pre` release candidates.
- **Linux aarch64 wheels** for py10x-kernel and py10x-infra.
- **sdists** for py10x-kernel and py10x-infra: where no wheel matches, pip builds a Release wheel from source. This needs a C++20 compiler, `git` and network access; see [INSTALLATION.md](INSTALLATION.md#optional-building-native-dependencies-from-source).
- **MongoDB URI**: `directConnection` and short parameter aliases.
- **UI** (`ui_10x/`): table view on both Qt and Rio; dialog `on_open` callback; optional `parent` for trait edit dialogs and the date picker; traitable editor tracks changes across editors and sizes widgets to content; choices may be selected by label or value.

### Changed
- **An embedded object has one holder** (breaking; py10x-kernel + core): it is stored in one place, a stored trait of one holder or one container in it. Setting it on a stored trait of a second holder raises `ValueError` at the assignment; release it first (`holder.part = XNone`) to move it. A container is checked whenever its holder is serialized: the same embedded object twice in one holder, or in two holders, raises there, and taking it out of a container is the release. A runtime trait is not a holder. `_holder` is a reserved trait name on every embeddable class.
- **`save()` inside a `Scenario`** (breaking) returns a failed `RC` for any object that is not a `ScenarioResult`, so a what-if value cannot reach the store. A bare `GRAPH_ON()` and the other inner scopes are not affected.
- **`ExecControl`** (`core_10x/exec_control.py`): the execution-control functions are now static methods of one class (`ExecControl.graph_on()`, ...); `GRAPH_ON`, `GRAPH_OFF`, `DEBUG_ON` and the other ALL_CAPS names remain as aliases.
- **`TraitableCli.main`** now calls `verify()` before `run()`.
- **Vault** (breaking): `xx-user-init` / `VaultUtils.user_init` require the vault login to equal the OS user name, and `user_init` takes `new_machine: bool = False` instead of a `mode` string. Only vault admins may save resource credentials for another user.
- **`GraphDeps(gp, bound_trait, inputs_spec)`** (breaking): takes a `{cls: (trait_name, ...)}` dict instead of `target_class, *trait_names`.
- **`Traitable.collection(_coll_name, create_if_needed=False)`** (breaking): replaces `_ensure_indices`.
- **Trait filters** (breaking): `AND` / `OR` / `f` are rejected as field values (Mongo has no field-level `$and` / `$or`); combine whole filters, e.g. `OR(f(x=1), f(x=2))`, or use `x=IN([...])`.
- **Unshared `ID`** (breaking): `hash()` raises `TypeError` while its value is unset, and it compares equal only to itself.
- **`OsUser`** (py10x-kernel): on Linux / macOS the user name comes from `getpwuid(geteuid())`, no longer from `$USER` / `$LOGNAME`.
- **Construction**: non-ID trait values passed to a constructor are set in keyword order, so setters that read other traits see a predictable state.
- **`RDate.dates_schedule`**: the rolled start / end may fall outside `[start, end]` instead of raising, and `end < start` raises. Rolled dates that coincide are merged.
- **List-trait filters**: a scalar matches an item of a list / set trait (`f(tags='x')`, `IN`, `NIN`, `NE`) and a list or tuple matches the whole value, in memory and on every store. The stored class id is never treated as an item. Any other trait compares the whole value, so a list held by an `Any` trait does not match on its items. `GT` / `GE` / `LT` / `LE` / `BETWEEN` with a scalar never look inside an array of a list, set or `Any` trait. `XNone` means unset; `None` matches a `None` item of a list or set trait, and on any other trait is left to its serializer.
- **UI**: the traitable editor verifies edits before committing them; when a choice label equals another choice's value, the label wins; an unhashable choice raises instead of showing an empty picker.
- **pytest plugin** (`dev_10x.pytest_plugin`, loaded automatically wherever py10x-core is installed): every pytest session runs with `XX_MAIN_VAULT_URI` / `XX_VAULT_URI` unset, so a vault URI from the shell does not route test stores through the vault; tests that need a vault set their own.
- **Repository layout**: the C++ packages `py10x-kernel` / `py10x-infra` moved into this repo under `cxx10x/` (from the former `cxx10x` repo, with history and tags) and publish from `.github/workflows/cxx10x_wheels.yml`. Contributors no longer need a `../cxx10x` checkout. The `py10x-core` sdist now ships only core's own packages (it previously included `xx_fin/`).
- **Development environment** (`dev_10x/`): plain `uv sync` / `uv run` give the full dev environment, with py10x-kernel / py10x-infra / py10x-fin-base editable from this tree; on a fresh clone, run `./xx-build init` first. Build modes (`./xx-build set-mode dev|dev-release|ci-release`) replace the `uv-sync` profiles; `uv-run` is removed and `uv-sync` only prints its replacements. C++ build dirs moved from `.venv` to `build/`, and the sanitizer switch is now `XX_CXX_SANITIZERS`. `uv.lock` is committed and `constraints.txt` is generated from it. See [`dev_10x/README.md`](dev_10x/README.md).
- **pybind11 3.1.0** (from 2.13.6; py10x-kernel / py10x-infra / py10x-fin-base-cxx) (breaking, binary): the pybind11 internals ABI changed, so every extension that uses py10x-kernel types across modules must be rebuilt against the new kernel; ships as a coordinated kernel/infra version bump. Generated stubs now hint numeric arguments as `SupportsInt | SupportsIndex` / `SupportsFloat | SupportsIndex` and sequence arguments as `collections.abc.Sequence[...]`.
- **Dependencies**: `rio-ui` 0.12.4; `sqlglot` capped below 30.16 (newer emits invalid Postgres SQL). New extras: `postgres` (`psycopg[binary]`, which bundles libpq); `aadc` (2.22.2+; older versions replay stale `int` / `bool` inputs), moved from a `py10x-fin-base` dependency, which `py10x-fin-base[aadc]` forwards to; `examples` (`yfinance` for `ui_10x/examples/price_simulator.py`).
- **Documentation**: new `LINEAGE.md` and `docs/VAULT_SECURITY_DESIGN.md`; a marimo getting-started notebook (`docs/notebooks/getting_started.py`); `GETTING_STARTED.md` sections on renaming or moving a storable class, `TraitableHeir`, taking results out of a Scenario, scopes in threads, generators and async code, embedded objects and class introspection, and examples of trait descriptions (`// '...'`), getters with parameters, trait flags (`EVAL_ONCE`, `NOT_EMPTY`, `HASH`, `NOT_A_DEPENDENCY`, `READONLY`, `HIDDEN`), `post_verify`, `fmt` / `*_to_str`, UI hints, `morph`, `NamedTraitable` and `Cls.runtime()`. `ROADMAP.md` is replaced by `TODO.md`.

### Fixed
- **A set has one stored form and one ID** (py10x-kernel + core): the items of a `set` were stored, and written into an ID, in iteration order, which for strings follows the hash seed and so differs from one process to the next. The same set saved by another process counted as a change (a new revision), and a `set` ID trait gave another identity. A set now gets one order, `Nucleus.ordered_set()`: by value where all items are of one type with a total order (`bool`, `int`, `float`, `str`, `bytes`, `date`, `datetime`), otherwise by class id and the text of the stored form. `set_trait` uses it for `serialize` and `to_id`; a set inside another value (an `Any` trait, a list, a dict) is stored as a typed record in that order and is no longer pickled; records pickled before are still read. **Note:** the sort is an overhead on every serialization of a set, about +3% for 5 items, +18% for 1,000 and +45% for 100,000 (Debug build). An object saved before gets its set rewritten in the new order by its next save.
- **A Scenario owns the containers it takes from the outer scope** (py10x-kernel + core): an inner scope imported a `list`, `set` or `dict` set in an outer scope as the very same object, so changing it in place inside a `Scenario` changed the outer scope's value and left its dependents stale. The import now takes a deep copy through the new `Trait.deep_copy(value)`, which the list, set and dict trait classes override; Traitables inside are shared. `Trait.shallow_copy(value)` is the one-level form.
- **`SaveIfChanged`** (py10x-kernel + core):
  - objects constructed inside the block are saved: new ones, and existing ones built with `_replace` / `_update`. Only assignments after construction were tracked.
  - an object dropped inside the block is still saved; the tracker kept only a raw pointer to it, which could crash the interpreter.
  - a trait of an embedded object set inside the block made the save fail (no class filter) or was lost without an error (with one). The holder is saved now, never the embedded object itself.
  - a `with` block that raises no longer leaves the tracker installed.
- **Saving an embeddable Traitable by itself** fails with the real reason, `'embeddable' traitable may not have a collection`, instead of an unrelated `TypeError`.
- **Trait filters**: a top-level `OR()` (match nothing), alone or nested, failed on every store; an `OR` with a match-all arm such as `f()` narrowed the Mongo query instead of matching everything.
- **`existing_instances_by_filter`**: no longer returns an object whose stored copy matches but whose in-memory values no longer do.
- **`NamedTraitable(_name)`** (breaking) looks up an existing instance and raises for an unknown name instead of creating it; create one through the name trait, e.g. `Cls(name='x')`.
- **`TraitableHeir.serialize_object`** no longer raises `KeyError` when the class has an unset `RT` heir trait (one with neither getter nor default).
- **A string default on a Traitable-typed trait**, e.g. `employer: Company = T('Acme')`, failed on first read with `AttributeError: ... 'instance_by_id'`; it is now the existing instance with that ID (`ValueError` if there is none).
- **`obj['trait'] = value`** raises like `obj.trait = value` when the setter rejects the value; the failed `RC` was discarded and the value silently left unset.
- **`EnvVars`**: assigning a variable runs its `*_apply` hook.
- **Resources**: URI round-trip of non-string parameters.
- **Postgres**: saving as a non-owner (e.g. a vault user) no longer fails on index creation.
- **`PostgresStore` without a system libpq** failed to import, e.g. on Windows even with PostgreSQL installed unless its `bin` is on `PATH`; install the new `postgres` extra.
- **UI**: Qt multi-choice unselection, Rio multi-choice, text-edit widget type, trait UI-hint `params` lost on adjustment; a value invalidated in an editor now reaches the edited object when the edit is committed. A Rio signal declared on a class was shared by all its instances; it is now per instance, as on Qt, and may be emitted from another thread.
- **`PackageRefactoring`**: the records module is imported relative to its package (it was never found, so moved-class records were ignored); saved records are valid Python; removing a record deletes the right keys.
- **`RDate.dates_schedule`**: each date is `n` periods from the unadjusted anchor, so month ends no longer drift, e.g. Nov 30 → Feb 28 → May 28 instead of May 30.
- **py10x-kernel**: `xid()` on a temporary no longer leaves a dangling `TID` (interpreter crash at exit); exporting nodes from the root processor raises instead of crashing.
- **Execution-control blocks no longer crash when their object is dropped** (py10x-kernel): `begin_using()` and `__enter__` now keep the processor alive until its `end_using()` / `__exit__`. `GRAPH_ON().begin_using()` without keeping the object, or asyncio tasks whose `with GRAPH_ON():` blocks interleave, freed a processor still on the thread's stack and crashed the interpreter; interleaved blocks now raise `Mismanaged XControl block`.
- **An anonymous `Scenario()` can be entered again**: it starts a fresh, empty scope, as documented; it raised `AttributeError`.
- **Nested `AsOfContext`s**: after an inner context exited, the outer one read current data for the classes the inner one covered; exit now restores the enclosing context's as-of reads. A bundle base whose first member is defined inside a context, e.g. by a lazy import, now reads as of that time there; it read current data.
- **Entering an `AsOfContext` that is already active** raises `RuntimeError`. It left the outer block's processor on the thread's stack, so the code after the block kept running in its isolated cache.

### Experimental / internal-only
- **`xxcommon.jit_aadc`** (`AadcExec`, `core_10x/callable_instrumentation.py`): AADC kernel recording / replay, moved from `xx_fin`; instruments nothing unless opted in. The kernel side is `BTrait.set_use_instrumented_getters()` / `set_f_get_instrumented()`.
- **`XX_USE_CXX_CURVE`**: `DateCurve` applies curve params set through `params` or a `params_get` override, not only through `set_curve_params()`.

## [0.3.0] - 2026-08-12

Changes since **0.2.2** (2026-05-18). Coordinated with **py10x-kernel** and **py10x-infra** at the same 0.3.0 line. Downstream **py10x-fin-base** / **py10x-fin-base-cxx** version independently (latest published line is `0.1.0rc*`, not 0.3.0). Items marked *(experimental)* are present in the codebase but not part of the supported public API yet.

### Added
- **Python 3.13**: `requires-python` is now `>=3.11,<3.14`; classifiers and the CI matrix cover 3.11, 3.12, and 3.13.
- **`py10x-fin-base` / `py10x-fin-base-cxx`** (`xx_fin/`): first promote **downstream** of `py10x-core`. Consumers install **`py10x-fin-base` only** (imports `xxfin` / `cxxfin`; cxx is transitive). Core does **not** depend on fin-base. Requires Python `>=3.11,<3.14`. CI asserts `xxfin` is absent before the core suite, then `uv-sync --with-downstream` and runs `xx_fin/` tests. See [`xx_fin/README.md`](xx_fin/README.md).
- **`T.NOT_EMBEDDABLE`** (py10x-kernel `btrait.h` / `py10x_kernel.cpp`; `core_10x/traitable.py` `traitable_trait` only): ref-only flag on scalar traitable traits. Rejects embeddable `data_type` at class definition and embeddable values at serialize time. Mutually exclusive with `T.EMBEDDED`.
- **Traitable store-side trait flags `TS_TIME` / `TS_USER` / `TS`** (py10x-kernel `btrait.h` / `btraitable.cpp` / `py10x_kernel.cpp`; `core_10x/traitable.py`, `core_10x/trait.py`): exclusive store-populated kinds (`TS_TIME`, `TS_USER`) with `TS = TS_TIME|TS_USER` as the any-store-side mask — omitted from the client `serialize_traits` blob, marked by default `Traitable.post_serialize` via `TsStore.add_ts` → `_ts_fields`, applied in collection `save`/`save_new`, and loaded on deserialize/reload. Exact kind checks use `(flags & TS) == TS_TIME` / `TS_USER`. `TS_TIME` requires `datetime`; `TS_USER` requires `str`; traits must be storable. `Traitable.runtime()` clears `TS`. `EventBase._at` / `_who` use `T(T.TS_TIME)` / `T(T.TS_USER)`.
- **Hydrate store-side traits after `save()` without reload** (`core_10x/traitable.py`, `core_10x/ts_store.py`, Mongo/Ibis collections): `post_serialize` records intent via `TsStore.add_ts` → `_ts_fields`; `save` / `save_new` apply server stamps and return `{_rev, ...stamped fields}`; client applies only keys present in the result. Replaces materializing `add_when` / `add_who`.
- **`Traitable.from_id(_id)`** and **`load` / `load_many(..., reload=True)`**: construct a traitable from an existing `ID`; `reload=False` reuses a cached instance instead of re-deserializing from the store (default remains reload).
- **Release engineering and CI** (`dev_10x/`, `.github/`): coordinated releases across py10x-core and both C++ siblings — `xx-promote` cuts rc/final releases onto tool-owned `pre`/`prod` branches with `==`-pinned siblings, yanks tags, and reports publish state, using isolated publish-trigger tags and an idempotent planner with `resync` recovery. `uv-sync` / `uv-run` drive dependency-source profiles; `constraints.txt` + `xx-constraints` freeze the third-party graph. Reusable composite actions, a Windows CI matrix, a nightly ASan lane, and a pre-publish test gate. Live-store tests get their own database per session, with `xx-test-db-clean` for strays. Operational detail and agent guardrails: [`dev_10x/README.md`](dev_10x/README.md).
- **Storage and Ibis querying** (`infra_10x/ibis_store.py`, `duckdb_store.py`, `postgres_store.py`): shared `IbisStore` / `IbisCollection` — hybrid SQL columns plus a JSON blob, with trait-aware filter pushdown via `trait_filter.ibis()`; `DuckDbStore` in-process; **`PostgresStore`** (`TS_STORE_TYPE.POSTGRESQL`) with JSONB `_data`, `ON CONFLICT` upsert, long-name table hashing (PG 63-byte limit) recorded as a table comment, and **server-side** `TS_USER` from SQL `current_user`. Filters now match MongoDB on every backend, including structure-valued (`dict` / `list`) and `None`-in-`IN`/`NIN` cases. `collection_names` is catalog-backed, so a store-wide `copy_to` sees collections written by an earlier process; blob-only collections copy rather than abort. `Traitable.delete_collection(..., drop_history=True)` also drops the `#history` companion. CI provisions Postgres and the shared infra suites run Mongo + Postgres.
- **Traitable and trait framework** (`core_10x/traitable.py`, `core_10x/trait.py`, `core_10x/named_constant.py`; py10x-kernel `btraitable.cpp`, `btrait_processor.cpp`): `cxx_mixins` let subclasses declare extra pybind mixin classes — trait getters resolve from mixins before Python methods; `Trait.pybind_signature` parses pybind11 docstring signatures when `inspect.signature` cannot. **`post_serialize` / `deserialize_traits` (py10x-core + py10x-kernel):** `post_serialize` hook on save for store-side fields (see `TS` / `TS_TIME` / `TS_USER` above); `TraitableHistory` overrides `deserialize_traits` to split history vs event fields; kernel `deserialize_traits` skips valid `EVAL_ONCE` on reload and no longer throws when invalidating unset `EVAL_ONCE` traits. `NamedConstant.__init_subclass__(symbols_from=…)` populates `s_dir` from another class's UPPERCASE attributes. `_collection_name` read path served by C++ (`BTraitable.collection_name`) with Python `_collection_name_set` setter. `ID.__hash__` includes `collection_name`. RT-only traitables: `_collection_name` is not a trait and instance access raises `AttributeError`. `keep_history` / `immutable` on a runtime base propagate to concrete subclasses; history class resolved via `traitable.s_history_class`. **Declarative collection indexes**: `s_indices = [Index(name, spec, **kwargs), ...]` on `Traitable` (and subclasses); `spec` can be a field name or list of `(field, direction)` tuples; indexes ensured only on first write via new `@cache(keep_value=False)` support; `EventBase` and `TraitableHistory` now declare their standard indexes (`_at_idx`, `idx_by_traitable_id_time`) declaratively (instead of imperative `create_index`); indexes inherited from base classes; see `GETTING_STARTED.md`; new `test_global_cache.py`.
- **`TraitableCli` and `exc_to_rc`** (`core_10x/traitable_cli.py`, `core_10x/rc.py`): CLI options use `--option value` (dashes → underscores) with `--option` / `--no-option` boolean shortcuts; `CONVERT_VALUES_ON` enabled automatically during argument parsing. `exc_to_rc` wraps void callables for CLI commands — returns `RC_TRUE` on success or `RC(False, message)` on failure (omitted `message` captures the active exception).
- **Curve backends** (`xxcommon/py_curve.py`, `xxcommon/cxx_curve.py`, `xxcommon/curve.py`, `xxcommon/roman_number.py`): Python implementation extracted to `py_curve.py`; facade re-exports `Curve`, `DateCurve`, `IP_KIND`, `CurveParams` and keeps `TwoFuncInterpolator`; `roman_number` moved from `core_10x` to `xxcommon`.
- **Rio browser test helpers** (`ui_10x/rio/browser_helpers.py`): condition-based `wait_for_*` helpers and `ui_settle()` for stable Playwright/Rio widget tests on slow CI runners; collection-editor timeouts widened to match.
- **Test precondition guards (`XX_TEST_STRICT`)** (`core_10x/testlib/strict.py`, `core_10x/environment_variables.py`, `.github/`): `need(ok, reason)` skips tests when a provisioning precondition is unmet — Mongo unreachable, no git/uv, cxx10x siblings not checked out, store lacks transactions — and **fails** instead when `XX_TEST_STRICT=1` (fully-provisioned Linux CI, publish gate, constraints refresh). Documentation code-block tests (`test_documentation.py`) skip on Mongo `OSError` locally; dev_10x tooling-guard tests skip when py10x/cxx10x source trees are absent (wheel-only installs). Windows CI leaves strict off (standalone Mongo by design).
- **`Event` / `EventProcessor`** (`xxcommon/event.py`, `xxcommon/event_processor.py`): timestamped event traitables (`EventBase`-derived, store-side `_at`/`_who`) with `_at`-ordered query helpers (`between`, `penultimate`) and a processor base class that validates `<ClassName>_process` handlers at class-definition time, loads pending events by per-class watermark (one watermark query per store server), and advances/persists watermarks on `process_pending_events()`. See [`xxcommon/README.md`](xxcommon/README.md).

### Changed
- **Import rename `xx_common` → `xxcommon`** (breaking): the package directory and import root are now `xxcommon` (still shipped in the `py10x-core` wheel). Update imports, e.g. `from xxcommon.rdate import RDate`, `from xxcommon.curve import DateCurve`, `from xxcommon.xxcalendar import Calendar`. There is no compatibility shim for `xx_common`.
- **`Traitable.__init__` is keyword-only** (breaking): `Cls(_id)` / positional `_collection_name` no longer work. Use `Cls(_id=_id)` or **`Cls.from_id(_id)`**. Trait values were already kwargs.
- **`Traitable.save(save_references=…)`**: default now also saves never-persisted storable references (`BSaveRefs.NEW_ONLY`). Use `BSaveRefs.ALL` (or `True`) for a full graph save, `BSaveRefs.NONE` (or `False`) for the root only.
- **Embedding policy** (`core_10x/traitable.py`, `core_10x/concrete_traits.py`): default wire form is value-driven via `s_embeddable` (body vs compact ID ref), including when the declared type is a wide base such as `Traitable`. **`T.EMBEDDED`** still means a closed embed tree (`embed=True` through nested serialize — nested non-embeddable traitables fail). **`T.NOT_EMBEDDABLE`** opts a traitable trait into refs only. Replaces the short-lived hard rule that forbade embeddable values on every non-embeddable declared type.
- **Test store migration**: removed `core_10x/testlib/test_store.py`; `testdb://` / `TS_STORE_TYPE.TESTDB` replaced by `duckdb://` / `TS_STORE_TYPE.DUCKDB`. Mongo `$set` / `$currentDate` semantics removed from core (`TsStoreMongoLike`); server-side TS stamping is now applied in `MongoCollection.save` / `save_new` from the `_ts_fields` side channel (see `TsStore.add_ts`); `datetime_trait` and `bytes_trait` deserialize ISO/base64 strings from JSON blob storage.
- **UI choices**: `get_choices` / collection-editor / Rio dialog accept traitable choice values so display text can come from the object rather than a bare string.
- **Dependencies and packaging**: new published runtime deps `ibis-framework[postgres]`, `polars`, `adbc-driver-manager`, `uuid6`, `psutil`; Dependabot bumps (`rio-ui` 0.12.2, widened `playwright` and `cryptography` ranges); optional `[project.optional-dependencies] jit` group for JIT tooling (not part of the default install).
- **`GETTING_STARTED.md`**: clarified `GraphDeps` `target_class`, `perturb`, and `perturb_value` usage.
- **Documentation**: consolidated release-engineering design into `dev_10x/README.md` (operational reference) and `dev_10x/DESIGN.md` (rationale/Stage 2 roadmap); deduplicated install/test guidance across README, INSTALLATION, CONTRIBUTING, GETTING_STARTED, and AGENTS; README documentation map.

### Fixed
- **Curves**: `Curve.value` with `beginning_of_time` — times strictly before the cutoff now return `NaN` (guard condition was previously inverted).
- **Storage / Ibis**: `TraitableHistory.traitable_get` handles a missing `_collection_name` when stripping the `#history` suffix; empty `IN`/`NIN` filters; `save_new` revision when TS fields are stamped in the same round-trip; history of self-referencing objects.
- **Platform / build**: Linux C++ extension modules — kernel symbols promoted to the global namespace; restricted-network / cloud builds no longer require network once dependencies are cached; `uv-sync` locates the venv interpreter correctly on Windows; `TraitableCli` subcommand default help renders correctly.

### Experimental / internal-only
- **`XX_USE_CXX_CURVE` / `cxx_curve`** (`xxcommon/cxx_curve.py`, `xxcommon/xxcommon_env_vars.py`): optional `BCurve`/`BDateCurve` alongside pure-Python `py_curve.py`; selected at import time via `XX_USE_CXX_CURVE` (default `False`).
- **JIT compilers** (`core_10x/jit/`): Numba/Cython getter optimization and related manual tests remain **internal R&D only** — installed via the optional `jit` extra, not documented in user-facing guides, and not covered by the default CI extra set.

## [0.2.2] - 2026-05-18

No code changes; release tag aligned with updated changelog formatting.

## [0.2.1] - 2026-05-18

### Fixed
- **Windows CI and post-install tests**: fixes for failures on Windows runners and after a fresh `uv-sync` install.

## [0.2.0] - 2026-05-17

### Added
- **`EventBase`** (`core_10x/traitable.py`): base class for event-like traitables with store-side `_at` (`T.TS_TIME`) and `_who` (`T.TS_USER`) traits populated on `save()`. `TraitableHistory` inherits from `EventBase`; `keep_history` is not required on `TraitableHistory` subclasses (it is inherited). Custom event collections can extend `EventBase` for the same store-side field behavior.
- **Forward references to sibling `Traitable` classes**: bare string annotations (e.g. `peer: "Peer" = T()`) are now resolved lazily — when the referenced class is defined later in the same module or in a sibling module, the placeholder is patched automatically. Composite forms (`list["Peer"]`, `Optional["Peer"]`, etc.) still require the name to be defined earlier; only bare identifiers can be deferred.
- **`NamedResource` bundle** (`core_10x/traitable.py`): a `Bundle` that associates a logical name with a resource URI and retrieves the live resource instance (with vault credentials when available). `NamedTsStore` is a built-in subclass mapping a name to a `TsStore` URI; used by the per-class store resolution mechanism.
- **Vault and credential management** (`core_10x/traitable.py`, `core_10x/vault_utils.py`, `core_10x/sec_keys.py`): `Traitable.store_from_uri(uri)` and `Traitable.vault_store()` now resolve credentials from the vault automatically — RSA-2048 encrypted per-user resource accessors (`VaultResourceAccessor`) are decrypted on-the-fly using the master password from the OS keyring, so no plaintext passwords appear in code or environment variables. Documented in `GETTING_STARTED.md` and `docs/USER_ONBOARDING_AUTH.md`.
- **User onboarding CLI tools** (`core_10x/apps/`): three new entry points registered in `pyproject.toml`: `xx-user-init` (self-registration), `xx-user-status` (health check for all registered resource accessors), and `xx-admin-save-user-credentials` (encrypt and store a resource password for a named user using only their public key).
- **URL support for test store** (`core_10x/testlib/test_store.py`): `TestStore` can now be initialized from a URI string, matching the interface of production stores.
- **`RC` supports `sum()` builtin** (`core_10x/rc.py`): `__radd__` now handles `other == 0` so `sum([rc1, rc2, rc3])` aggregates a list of `RC` results without needing an explicit starting value.
- **Environment variables** (`core_10x/environment_variables.py`):
  - **`AssertVar` removed, replaced by `EnvVars.var.<name>`** — the attribute returns a `Var` wrapper with `.value`, `.attr_name`, boolean truthiness, and `.check(predicate=None, err='is not defined')` that raises **`ValueError`** (previously `AssertionError` from `EnvVars.assert_var.<name>`) on missing or predicate-failing values. New helpers `EnvVars.create_var_name(env_name, attr_name)` and `EnvVars.var_name(var_or_name)` compute the `XX_`-prefixed env var name from a `Var` or attribute name.
  - **New env vars**: `XX_GRAPH_ON` (enter `GRAPH_ON()` at process start), `XX_LOG_TS_STORE_URI` (Traitable Store URI for `LOG` persistence — stdout-only when unset), `XX_USE_TS_STORE_TRANSACTIONS` (wrap multi-save operations in TsStore transactions; used by `Traitable._transaction_ctx`, `SaveIfChanged`, history saves, and `save(save_references=True)`).
  - **Value coercion hardened**: the `bool`, `int`, and `float` converters now wrap `ast.literal_eval` in the declared type, so e.g. `XX_USE_TS_STORE_TRANSACTIONS='1'` yields `True` (a `bool`) rather than `1` (an `int`). Empty or unparseable strings raise `TypeError` for numeric/boolean variables. Covered by `core_10x/unit_tests/test_environment_variables.py::test_env_vars_converts_bool_true`.
  - **`vault_uri` default**: `XX_VAULT_URI` resolves via `vault_uri_get` to `XX_MAIN_VAULT_URI` when unset.
  - **Documentation**: new `## Configuration` section in `GETTING_STARTED.md` describes the `EnvVars` facility (declaration, supported types, `*_get` / `*_apply` hooks, `Var.check()` idiom, required-variable patterns) and lists every built-in `XX_*` variable with type, default, and purpose; pre-existing scattered references (`XX_MAIN_TS_STORE_URI`, `XX_USE_TS_STORE_TRANSACTIONS`, `XX_LOG_TS_STORE_URI`) now link to it.
- **`SaveIfChanged` context manager** (`core_10x/ts_store.py`): auto-saves any `Traitable` whose trait values are assigned inside the `with` block. The yielded tracker exposes `tracked_objects()`. An optional sequence of `Traitable` classes restricts which tracked objects are saved via an `isinstance` check (so subclasses of any listed class are saved as well; non-storable classes raise `RuntimeError`). When `EnvVars.use_ts_store_transactions` is enabled (`XX_USE_TS_STORE_TRANSACTIONS=1`), one transaction per distinct store is opened so that a failing `save()` rolls back all saves in the block atomically. Docs added to `GETTING_STARTED.md`; store-agnostic tests in `core_10x/testlib/ts_store_transaction_tests.py::TestSaveIfChanged` (exercised by `core_10x/unit_tests/test_ts_store.py` and `infra_10x/unit_tests/test_ts_stores.py`).
- **`GraphDeps`** (`core_10x/exec_control.py`): runtime dependency introspection under `GRAPH_ON`. Given a bound trait (`instance.T.trait_name`) as the root node, a target `Traitable` class, and zero-or-more trait names, `GraphDeps` queries the live graph cache to find which instances of that class (and which of their traits) are successors of the root node. `deps()` iterates discovered dependencies as `(cls, obj, trait, value)` tuples; `perturb()` / `perturb_value()` overwrite a cached graph node directly, enabling perturbation-style sensitivity calculations. `Cls.T.trait_name.trait` (or equivalently `Cls.T('trait_name')`) obtains a raw `Trait` for use with `perturb()`; in the typical loop pattern the trait comes directly from `deps()` so no separate lookup is needed. Designed to be subclassed: domain-specific wrappers encode a default `target_class` and read default trait names from a class-level `s_leaf_trait_names` set, so call-sites need only pass the root `BoundTrait`. Docs added to `GETTING_STARTED.md`; tests in `core_10x/unit_tests/test_graph_deps.py`.
- **`_update` constructor parameter and `new_or_update` class method** (`core_10x/traitable.py`, `cxx10x/core_10x/btraitable.cpp`): `_update=True` (and the `Cls.new_or_update(**kwargs)` convenience wrapper) allows non-ID traits to be set during traitable construction while **preserving** all existing non-ID trait values that are not explicitly provided. This is the partial-update counterpart to `_replace=True` / `new_or_replace`, which resets unspecified non-ID traits to `XNone`.
- **Basket / Bucket facility** (`core_10x/basket.py`): composable containers for `Traitable` objects with optional multi-level bucketing (`Bucketizer`: `by_class`, `by_feature`, `by_range`, `by_breakpoints`), trait lifting via `aggregator_class`, incremental `add_bucketizer`, and the `Basketable` mixin for recursive `contents()` into a target `Basket`. `reset_members_on_set_bucketizers` trait (default `True`) controls whether assigning `basket.bucketizers` clears existing members (`True`, the safe default) or re-sorts them into the new bucket scheme (`False`).
- **NamedCallable** (`core_10x/named_constant.py`): subclass of `NamedConstant` for named functions — each member wraps a callable, callable by name (`Aggregator.SUM(items)`); `NamedCallable.just_func(f)` wraps an anonymous callable.
- **`ClassTrait`** (`core_10x/trait.py`): a `NamedCallable` subclass that wraps a single `Trait` of a `Traitable` class as a named, serializable callable — `ClassTrait(instance)` returns the trait value, equivalent to `lambda obj: obj.trait_name` but with identity, a `.cls` reference, and round-trip serialization to `[class_id, trait_name]`. Returned by `Cls.T.trait_name` (class-level `.T` accessor); used wherever a `NamedCallable` feature-extractor is expected (e.g. `Bucketizer.by_feature`, aggregators, pipeline slots). Distinct from `Cls.T('trait_name')`, which returns the raw `Trait` object (a `BTrait`). Docs added to `GETTING_STARTED.md`; tests in `core_10x/unit_tests/test_traitable.py`.
- **`NamedConstantValue` / `NamedConstantTable`** (`core_10x/named_constant.py`): map named constants to associated values (`NamedConstantValue`) or to rows of values keyed by a second constant class (`NamedConstantTable`); `NamedConstantTable.extend(subclass, ...)` adds rows from a subclass without mutating the original table. `NamedConstant.item(symbol_name)` looks up a constant by string name.
- **`core_10x/rel_db.py`**: relational-style DB helpers and tests.
- **`core_10x/scenario.py`** — `Scenario`: a named scope in which trait values (set and computed) are cached and isolated from other scenarios; computed traits are dependency-tracked within the scope.  Named scenarios are singletons — `Scenario('name')` from anywhere in the codebase always returns the same instance and resumes the same cached scope.  Anonymous `Scenario()` creates a fresh scope each time, discarded on exit.  Nested scenarios inherit set values from their parent.  Docs and tests added.
- **`core_10x/logger.py`**: logging helpers including **PerfTimer**.
- **`core_10x/xinf.py`**: extended infinity helpers for range/bucket specs; public API is **`XInf`** and **`-XInf`** (negative infinity).
- **`xxcommon` package**: calendar, business-day **rdate**, and **curve** moved out of `core_10x` (see *Changed* / migration).
- **`infra_10x/testlib/`**: shared Mongo collection helpers for tests.
- **GitHub Actions**: CI workflows start a single-node **MongoDB replica set** via `supercharge/mongodb-github-action` and install the **Playwright Chromium** browser as an explicit step with the runtime venv's pinned Playwright (both matching the `cxx10x` workflows, so the browser revision no longer depends on the `pyproject` build hook or build caching); CI workflow and dependabot updates.
- **`ROADMAP.md`**, **`AGENTS.md`**: project/agent guidance updates.

### Changed
- **`Self` return types on `Traitable` methods** (`core_10x/traitable.py`): constructor-like and fluent methods now declare `-> Self` where applicable, giving IDEs accurate type information without losing subclass specificity.
- **Canonical resource URI with default port** (`core_10x/resource.py`): resource URIs are now normalized to include an explicit default port, giving a single canonical form across connection scenarios.
- **`T.EMBEDDED` is now optional**: traits that hold an embeddable `Traitable` type no longer need to be explicitly marked `T.EMBEDDED` — serialization detects and embeds them automatically. Traits that *are* marked `T.EMBEDDED` enforce that every stored value is a fully embedded object; traits *without* the flag accept both fully and partially embedded values.
- **`T.STICKY`** (alias `BTraitFlags.OFFGRAPH_SET`): when a getter computes a value while the object is in off-graph mode the result is automatically written back to the trait slot, so subsequent reads return the cached value without re-running the getter. This is the right flag for mutable container traits (such as bucket lists) that need to hold state across calls without participating in the dependency graph.
- **`Traitable` value-access methods** (py10x-kernel + py10x-core): overloaded `get_value` / `set_value` / `raw_set_value` / `invalidate_value` / `is_valid` replaced by statically dispatched pairs — name-based variants keep their original names; `Trait`-object variants are renamed with a `_trait_` infix (e.g. `get_trait_value`, `set_trait_value`). `*_with_args` suffixed variants replace the `*args` overloads. See *Breaking Changes* for the full mapping.
- **`core_10x/ts_store.py`**, **`core_10x/ts_union.py`**, **`core_10x/resource.py`**, **`core_10x/nucleus.py`**: store/resource refactoring and transaction support.
- **UI** (`ui_10x`): `traitable_editor`, `table_view` / `table_header_view`, `utils`, `concrete_trait_widgets`, Qt tables, macOS commit filter, Rio line-edit test tweak; new/updated examples (**`price_simulator`**, **`guess_word`** refresh).


### Fixed
- **`IN` filter operator** (`core_10x/trait_filter.py`): `IN(values)` now also accepts a `set`, in addition to `list` and `tuple`, as the values argument.
- **`trait_filter.py` inner-filter class leak**: `traitable_class` set on an outer filter was incorrectly overriding the `traitable_class` of any nested inner filter; each filter sub-expression now retains its own class context.
- **Bundle / history interaction** (`core_10x/traitable.py`): history records for bundle members are now written to each member's class-specific collection rather than the shared bundle base collection; fixes a crash when a history-keeping member was saved through a bundle.
- **`Traitable.is_bundle`** corrected to return `True` only for bundle base classes and bundle members, not for unrelated traitables that happened to share collection names.
- **Storage helper sharing bug** (`core_10x/traitable.py`): subclasses were written to the wrong collection when a superclass's storage helper was read or written first; each class now keeps its own helper instance.
- **MongoDB utils for non-standard ports** (`infra_10x/mongodb_utils.py`, `infra_10x/mongodb_admin.py`): connection strings with explicit non-default ports are now parsed and forwarded correctly.
- **Admin vault workflow** (`core_10x/apps/admin_save_user_credentials.py`): the admin flow no longer attempts to decrypt a user's private key (it does not have access to it); a Resource Accessor for the vault host is now auto-saved so that other databases on the same host become accessible without additional setup steps.
- **`curve.value` float coercion** (`xxcommon/curve.py`): `curve.value` now always returns a `float`; previously it could return an `int` or `numpy` scalar in edge cases.

## [0.1.14] - 2026-02-14

### Added
- **Open source release:** Repository opened for public access; `py10x-core` and documentation are available under the MIT License.

### Changed
- **README:** Overhauled for clarity and first-time visitors: value proposition, Hello World with shared-identity example, "When to use" and "How is this different" sections, and full GitHub links throughout. Removed redundant licensing/architecture block; LICENSE and NOTICE remain the source of truth.

## [0.1.13] - 2026-02-13

### Fixed
- **Windows tests**: Fixes and skips for tests that were failing on Windows (traitable history tests, infra mongo history, UI Rio internals).
- **History**: Fix history bug in traitable/store logic; traitable history tests made more robust.

### Changed
- **Licensing:** **py10x-kernel** and **py10x-infra** are now open source (MIT). README, NOTICE, and `docs/OPEN_SOURCE_IP_CHECKLIST.md` updated accordingly; the full platform (py10x-core + py10x-kernel + py10x-infra) is fully open source.

## [0.1.12] - 2026-02-12

### Changed
- **Package rename:** This package is now **py10x-core**. Updated throughout: `pyproject.toml`, README, NOTICE, docs, and code references.

## [0.1.11] - 2026-02-11

### Added
- **uv-sync installable command**: `uv_sync` available as an installable CLI command when using dev_10x.

### Changed
- **C++ package rename**: The native C++ dependency is now **py10x-kernel**. Updated throughout: `pyproject.toml`, README, NOTICE, docs, and code references; license URL now `py10x_kernel`.
- **dev_10x.uv_sync**: Reduced verbosity; avoids unnecessary rebuilds; re-exec on Windows for correct environment; improved behavior when locating `pyproject.toml` (checks current directory).
- **dev_10x.uv_sync**: Fixed info message for user profile.
- **Documentation**: README updates and merged redundant sections.

## [0.1.10] - 2026-02-09

### Added
- **Dynamic versioning**: Version read from `dev_10x.version`; `core_10x`, `infra_10x`, and `ui_10x` expose `__version__` with fallback when `dev_10x` is not installed.
- **dev_10x.uv_sync**: Profile-based `uv sync` helper (e.g. `user`, `domain-dev`, `py10x-dev`, `py10x-core-dev`) that injects `[tool.uv.sources]` for `py10x-core`, `py10x-kernel`, and `py10x-infra` from git or local paths.
- **Version tests**: `core_10x/unit_tests/test_version.py` and `infra_10x/unit_tests/test_version.py` assert package versions are set (no `0.0.0` or `unknown`).

### Changed
- **Documentation links**: Git and doc references updated from `10X-LLC` to `10x-software`; GETTING_STARTED, INSTALLATION, README, and CONTRIBUTING use full GitHub URLs where appropriate.
- **C++ dependency constraints**: Relaxed from exact (`==0.1.9`) to `>=0.1.9,<0.2.0` to allow minor non-breaking releases.
- **Build**: `pyproject.toml` uses `dynamic = ["version"]` and version-file; dev dependencies include `tomlkit` and `licensecheck`; package list includes `dev_10x`.

## [0.1.9] - 2026-02-08

### Added
- **Verifiers documentation**: GETTING_STARTED.md section “Verifiers (Validation on verify() and save())” describing `*_verify` methods, that they run only on `verify()` or `save()` (not on assignment), and examples.
- **Verifier tests**: `test_verify_success`, `test_verify_fails_when_verifier_returns_error`, `test_verify_not_called_on_set`, and `test_serialize_runtime_endogenous_reference` in `core_10x/unit_tests/test_traitable.py`.

### Changed
- **Trait**: `Trait` now uses a custom metaclass and `__slots__`; default `fmt` uses `t_def.fmt or trait.s_fmt`; `s_ui_hint` and `s_fmt` moved to class-level defaults.
- **pyproject**: Version set to 0.1.9; dependency pins for py10x c++ packages.

## [0.1.8] - 2026-02-06

### Added
- **Traitable.verify()**: Implemented using `BTraitable.verify_value(trait)`; checks `NOT_EMPTY` and per-trait `f_verify`; error header via `RC.prepend_error_header()`.
- **TsStore.populate()**: New method for server-side population of params (e.g. `_who`, `_at`) in serialized data; subclasses may override.

### Changed
- **Attic**: Unused code moved to `core_10x/attic/` (backbone, vault, data_domain, entity, package_manifest).
- Package and documentation refer to the pip-installable package as **py10x-core** (hyphen); repo path remains **py10x**.
- README: early-preview disclaimer; licensing/attribution and authors sections updated.
- CHANGELOG: version order (newest first), 0.1.7 and 0.1.8 entries.

## [0.1.7] - 2026-02-05

### Changed
- README image URL for PyPI compatibility
- OS compatibility classifiers (Windows, Linux, MacOS)

## [0.1.6] - 2026-02-05

### Changed
- OS compatibility tagging
- Inclusion of NOTICE

## [0.1.5] - 2026-02-05

### Changed
- README image URL for PyPI compatibility
- Development status classifier set to Beta
- CI: uv cache keyed by pyproject.toml; optional uv lock --upgrade step removed

## [0.1.4] - 2026-02-04

### Added
- **Traitable lifecycle**: `__post_init__` hook for subclass customization; overriding `__init__` is no longer allowed (use `__post_init__` instead)
- **Traitable updates**: `_replace` constructor parameter and `new_or_replace()` for updating non-ID traits of an existing entity by ID
- **AsOf context**: Time-travel queries for traitables that keep history; generalized to subclasses and all history-keeping traitable classes; graceful handling for classes that do not keep history
- **Per-class store association**: Different store (e.g. TsStore) per traitable class via ts-class association; `use_ts_store_per_class` and related configuration
- **TsStore / TsCollection**: Abstract store API; `TsStore` resource type, `TsUnion`; `store_class()` registration; `TsDuplicateKeyError`; collection `copy_to`
- **Backbone and vault**: `core_10x.backbone` (backbone_store, vault, namespace, bound_data_domain) and `core_10x.vault` (vault, vault_user, vault_traitable, sec_keys) for credentials and lightweight backbone
- **TraitableHeir**: Traitable that delegates trait values from a grantor traitable (`_grantor`); heir getters and serialization that omit unset grantor traits
- **Environment variables**: `core_10x.environment_variables` with typed env vars, classproperty getters, optional `*_apply` hooks, and `AssertVar` for required vars
- **Rdate**: Business-day roll rules (preceding, following, modified preceding/following) and calendar-aware date utilities in `xxcommon.rdate`
- **NamedConstant**: `core_10x.named_constant` with `NamedConstant`, `NamedConstantTable`, and `cls.item(symbol_name)` lookup
- **Testlib**: Shared test utilities in `core_10x.testlib` (test_store, traitable_history_tests, ts_tests)
- **Trait modification**: Unset trait default in trait modification; support `None` as `flags_to_set` (clearer than `BFlags(0)`)
- **UI**: TraitableView omits hints with `widget_type` NONE; `collection_editor_app` in `ui_10x.apps`
- **AGENTS.md**: Meta-guide for AI agents and tools working in the repo (canonical docs, tooling, traitable invariants, test layout)

### Changed
- **Package and branding**: C++ packages renamed to `py10x_kernel` and `py10x_infra` (from core_10x_i / infra_10x_i); email domain updates
- **Python**: Requires Python 3.11+ (up to <3.13) per pyproject.toml
- **Rio UI**: Upgraded to Rio 0.12
- **Dependencies**: Version bumps for numpy, cryptography, pymongo, etc.; keyring and requests added where needed
- **Lint/format**: Ruff rules relaxed and applied consistently

### Fixed
- `existing_instance_by_id(_throw=False)` for runtime objects when instance does not exist (with C++ update)
- AsOf context exception handling when AsOf threw on enter (invalid BCP left on stack)
- Revision handling for immutable entities
- Rejection of unstable class names containing `__main__` or `<locals>`
- Filter serialization
- Runtime anonymous traitable traits no longer required to be embedded
- Runtime endogenous serialization and related checks (tests)
- Improved C++ exception traces

## [0.1.3] - (pre-release development)

No separate changelog; see Version History below.

## [0.1.2] - 2024-12-19

### Added
- Initial pre-release
- Core data modeling with `Traitable` framework
- Trait-based traitable definitions with type safety
- Object identification system (endogenous/exogenous traitables)
- Serialization and deserialization framework
- Storage integration with MongoDB store
- Cross-platform UI components focused on traitable editing (Rio and Qt6 backends)
- MongoDB integration via `infra_10x`
- Built-in Caching system for trait values and entity state
- Manual resource management using context managers
- Comprehensive test suite

### Core Features
- **Traitable Framework**: Traitable modeling with traits, validation, and persistence
- **Object Identification**: Endogenous traitables (with ID traits) share trait values globally by ID, exogenous traitables get auto-generated UUIDs
- **Dependency Graph**: Automatic computation of trait values and dependency tracking
- **Seamless UI Framework**: Cross-platform components with automatic framework selection
- **Storage Integration**: MongoDB store with revision tracking and flexible data persistence
- **Infrastructure**: Manual resource management (enterprise resource management planned for future release)

### UI Components
- Focused on traitable editing and management
- CollectionEditor for traitable collections
- TraitableEditor for individual traitable editing
- LineEdit, TextEdit, PushButton, Label
- Layout components (VBoxLayout, HBoxLayout, FormLayout)
- Dialog, MessageBox, GroupBox
- ListWidget, TreeWidget, CalendarWidget
- ScrollArea, Splitter, Spacer
- RadioButton, CheckBox, Separator

### Infrastructure
- Storage integration with MongoDB store
- Collection operations (CRUD, querying, indexing)
- Revision-based conflict resolution
- Manual resource management using context managers

### Dependencies
- Python 3.11+ support
- Core dependencies: numpy, python-dateutil, cryptography
- C++ implementation: our core and infra packages
- UI backends: Rio UI, PyQt6
- Infrastructure: pymongo
- Development: pytest, ruff, playwright

---

## Version History

- **Unreleased**: (none yet)
- **0.3.0**: Python 3.13; py10x-fin-base downstream; PostgresStore/Ibis/DuckDB; TS_TIME/TS_USER; T.NOT_EMBEDDABLE; xx-promote/constraints/uv-sync; Event/EventProcessor; keyword-only Traitable.__init__ + from_id; xxcommon rename; testdb→duckdb; experimental JIT/cxx curve
- **0.2.2**: Changelog-only release tag (no code delta from 0.2.1)
- **0.2.1**: Windows CI and post-install test fixes
- **0.2.0**: EventBase; forward refs for sibling Traitables; NamedResource bundle; user status util + onboarding guide; RC.sum(); Self return types; canonical resource URI; filter fixes (IN set, inner-class leak); bundle/history fix; is_bundle fix; storage sharing fix; MongoDB non-standard port fix; admin vault workflow fix; curve.value float fix; Basket/Bucket; NamedCallable/ClassTrait; NamedConstantValue/Table; rel_db, scenario, logger; xxcommon split; infra/mongo and UI updates; test run from installed package; CI Mongo action
- **0.1.14**: Open source release; README overhaul (value prop, Hello World, when to use, full GitHub links)
- **0.1.13**: Windows test fixes; history bug fix and more robust traitable history tests; pyproject fix; docs updated
- **0.1.12**: This package rename to `py10x-universe` → `py10x-core`; docs updated
- **0.1.11**: C++ package rename `py10x-core` → `py10x-kernel`; `uv-sync` installable command; uv_sync verbosity/rebuilds/Windows/doc fixes
- **0.1.10**: Dynamic versioning (dev_10x), dev_10x.uv_sync, version tests; doc links to 10x-software; C++ deps relaxed to >=0.1.9,<0.2.0
- **0.1.9**: Verifiers docs and tests; Trait metaclass/slots and fmt handling; pyproject 0.1.9
- **0.1.8**: Traitable.verify(), TsStore.populate(), RC.prepend_error_header; attic move; entity_filter removed; naming (`py10x-universe`, `py10x-core`, `py10x-infra`); README disclaimer
- **0.1.7**: OS classifiers, README image URL
- **0.1.6**: NOTICE, OS tagging, README image
- **0.1.5**: Beta classifier, CI cache
- **0.1.4**: Pre-release; AsOf, per-class stores, backbone/vault, TraitableHeir, env vars, rdate, testlib, lifecycle and trait-modification improvements
- **0.1.3**: Pre-release development version
- **0.1.2**: Pre-release development version
- **0.1.1**: Pre-release development version
- **0.1.0**: Initial development version

## Migration Guide

### From Development Versions

No migration from previous versions is necessary - package versions will automatically be updated when installing.

### Breaking Changes

- **0.3.0**: **Import rename:** `xx_common` → `xxcommon` (no shim). **Test store URI:** `testdb://` → `duckdb://`; `TS_STORE_TYPE.TESTDB` → `TS_STORE_TYPE.DUCKDB`. **`Traitable.__init__` is keyword-only:** use `Cls.from_id(_id)` or `Cls(_id=_id)` instead of `Cls(_id)`. **`Traitable.save`:** default `save_references` is `BSaveRefs.NEW_ONLY` (was root-only). **`TraitableCli` option syntax:** `option=value` → `--option value` (booleans: `--flag` / `--no-flag`). **`ID.__hash__`:** now includes `collection_name` — IDs with the same value in different collections are no longer equal in sets/dicts. **RT-only traitables:** `_collection_name` is not a trait; instance access raises `AttributeError` (was `XNone`). **`T.NOT_EMBEDDABLE`** added (ref-only traitable traits); **`T.EMBEDDED`** retained for closed embed trees.
- **0.2.0**: Imports for **calendar / rdate / curve** moved from `core_10x` to the **`xxcommon`** package (e.g. `xxcommon.rdate`, `xxcommon.curve`, `xxcommon.xxcalendar`). Update any `from core_10x.…` references accordingly. **`core_10x.xinf`**: prefer **`-XInf`** for negative infinity in your code; **`MInf`** is internal to that module (`from core_10x.xinf import *` only exports **`XInf`**).
- **0.2.0 (py10x-kernel)**: The overloaded `get_value` / `set_value` / `raw_set_value` / `invalidate_value` / `is_valid` methods on `Traitable` — which previously accepted either a trait name (`str`) or a `Trait` object as their first argument — have been replaced by four statically-dispatched variants each:

  | Old (overloaded) | New — name-based | New — Trait-based |
  |---|---|---|
  | `get_value(name)` | `get_value(name)` | `get_trait_value(trait)` |
  | `get_value(name, *args)` | `get_value_with_args(name, *args)` | `get_trait_value_with_args(trait, *args)` |
  | `set_value(name, v)` | `set_value(name, v)` | `set_trait_value(trait, v)` |
  | `set_value(name, v, *args)` | `set_value_with_args(name, v, *args)` | `set_trait_value_with_args(trait, v, *args)` |
  | `raw_set_value(name, v)` | `raw_set_value(name, v)` | `raw_set_trait_value(trait, v)` |
  | `raw_set_value(name, v, *args)` | `raw_set_value_with_args(name, v, *args)` | `raw_set_trait_value_with_args(trait, v, *args)` |
  | `invalidate_value(name)` | `invalidate_value(name)` | `invalidate_trait_value(trait)` |
  | `invalidate_value(name, *args)` | `invalidate_value_with_args(name, *args)` | `invalidate_trait_value_with_args(trait, *args)` |
  | `is_valid(name)` | `is_valid(name)` | `is_trait_valid(trait)` |

  The name-based variants keep their original names; only the `Trait`-object variants are renamed. **`py10x-core` has been updated throughout** — this only affects code that called these methods directly (e.g. custom getters/setters, extensions) using a `Trait` object as the first argument.
- **0.1.12**: This package renamed: use **py10x-core** instead of `py10x-universe` in dependencies, CI, or local installs.
- **0.1.11**: C++ dependency renamed: use **py10x-kernel** instead of `py10x-core` in dependencies, CI, or local installs.
- **0.1.4**: Subclasses of `Traitable` must not override `__init__`; use `__post_init__` for customization. Python 3.10 no longer supported (3.11+ required). C++ packages are now `py10x-core` and `py10x-infra` (rename from core_10x_i / infra_10x_i if you referenced them directly).
- **0.1.2 and earlier**: Initial pre-release; no breaking changes from previous versions.


## Acknowledgments

- UI components based on Rio and Qt6 frameworks, focused on traitable editing and management
