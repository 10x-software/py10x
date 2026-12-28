# py10x: a global cache for reference data, and `@cache` on top of it

_Plan, 2026-12-18. The code is the kernel (`cxx10x/core_10x`), `core_10x/traitable.py` and `core_10x/global_cache.py`.
It was written from reading that code; the open decisions are at the end, and in short in
[`core_10x/DEVELOPMENT_DECISIONS.md`](../core_10x/DEVELOPMENT_DECISIONS.md). Paths are from the repo root. xx-fin-domain is
the downstream finance repo; its files are named as such._

_2026-12-20: phase 0 (prep) comes first, and is built: what doesn't need the global cache. Phases 1 and 2 are not built.
Phase 1 was prototyped on the branch `claude/jolly-clarke-1ykpez` (2026-12-19, before phase 0); what that showed is marked
"from the prototype"._

## The problem

Reference objects such as `Ccy`, `CcyCross` and `Calendar` are used everywhere, and some are kept for the life of the process
by `@cache` (`Ccy.USD()`, `CcyCross._resolve()`, `Calendar.none()`). Today an object belongs to the cache it was first made in:

- **Made in a scope that does not share its parent's cache, or in a `create_root()`, it is unusable after it**, while the
  `@cache` memo still returns it. Such a scope is `GRAPH_ON()`, `GRAPH_OFF()`, `INTERACTIVE()` or a `Scenario`: "a scope
  with its own cache" below. In xx-fin-domain the delta processor, `PnlExplain` and the test fixtures each work around
  this by making the objects before they enter one.
- **`default_cache = True` only half fixes it.** It puts objects on the default cache of the current root and thread, while
  `@cache` is per process. An object memoized in one root or thread is unusable in another.
- **It only works for a whole set of classes.** `CcyCross` without `Ccy` fails, and nothing checks this. `Ccy` without
  `Calendar` failed 21 fin-base tests until the kernel fix of `e5000734` (open issue 1).

## Target

```
process global cache                      one per process, shared by all threads
 ├─ main thread's default cache ── scopes with their own cache ...
 └─ another thread's default cache ── ...

a root's own global cache                 made by create_root(), freed with it
 └─ the root's default cache ── ...
```

- A class marked `global_cache = True` has its objects made and loaded on the global cache. Every cache below it can use them.
- `create_root()` gets a fresh global cache, so a root is isolated for global objects too.
- Phase 0 (prep), before it and without it: existing issues that phase 1 would inherit, the class parameter's new name,
  and `EVAL_ONCE` getters that run in their object's origin cache.
- Phase 2: `@cache` keeps its values in the global cache, so a memoized object and its memo have the same lifetime.

## Phase 0: prep

What doesn't need the global cache, done first so that phase 1 is only the global cache. Six parts are built (0a, 0b,
0c, 0e, 0g, 0i). Each stands on its own, and none changes where an object lives. 0d is decided and not built, 0f is
proposed, and 0h is deferred. The letters name the parts; the order of work is at the end.

### 0a. Existing issues, found while prototyping phase 1

All four were in the kernel before phase 0. They show when an object's origin cache isn't the current one. That is what
`default_cache = True` does in a scope with its own cache, and what phase 1 does everywhere.

- **A load that starts outside a read or a write didn't hold the mutex of the object's origin cache** (`XCache::mutex()`).
  `reload()` of a lazy reference in a processor shared between threads: another thread read the object while it was
  loading, and got the trait's default. Now `BTraitable::lazy_load_if_needed` and `deserialize_object` hold the origin
  cache's mutex for the whole load. `lazy_load_if_needed` takes it before it reads `LOAD_REQUIRED`, which is cleared
  before the values are set: a thread that finds the flag cleared has waited for them, whatever mutex its own processor
  holds. A trait read is 1 to 2% slower for it on a Debug kernel (2026-12-20).
  - `_reload` reads the flag too, before it calls `lazy_load_if_needed`. It takes the mutex before that read: otherwise,
    while the load waits for the mutex, another thread's load clears the flag, the load returns nothing, and `reload()`
    returns `False` as for an object that is not in the store. Found in review, 2026-12-22. So a `reload()` holds the
    origin cache's mutex for its whole length, its write into the current scope included.
- **`load()` / `load_many()` of an object still to load in a cache above** put its values in the current cache and marked
  it loaded above: after the current scope the object was empty, and never loaded again. It happened to any class, when
  the scope above had a reference to the object that wasn't loaded yet, and to every `default_cache` class in a scope
  with its own cache. Now such an object is loaded where a lazy load would do it, in its origin cache. One that is already
  loaded above is refreshed in the current scope only, as before, and as `reload()` does.
  - `as_of()` and `restore()` fill an object through the same function, from a history record. That is not the stored
    state, and the caller says so (`deserialize_object(..., stored = False)`): an object still to load above is loaded
    there from the store first, and the record fills the current scope only. Found in review, 2026-12-22: without it
    the record was loaded into the cache above, as if it were the stored object.
- **`existing_instance()` of a `default_cache` class in a scope with its own cache** set the ID values of the lookup in
  that scope's cache, in a temporary entry that nothing removed: the destructor looks for it in the origin cache, and only
  for an object that got no ID. A later lookup, made at the same address, found it, and took its value for an ID trait it
  didn't give: in a loop of a lookup that finds nothing and one by name alone, 860 of 2000 missed the stored object. Now
  `BTraitable::accept_existing` runs in the origin cache, as `initialize()` does.
- **`id_trait_values()` and `morph()` in a scope with its own cache,** on an object made above it, raised "ID trait not
  yet computed": `BTraitable::id_trait_values` read each ID trait in the current cache only, where the object has no
  nodes until they are read there on the graph. It had done so since it was written (`277fa874`, 2026-10-07). Found while
  prototyping phase 1, 2026-12-19. Now it reads each one as a read does, through `BTraitProcessor::find_node`
  (0e), under the processor's mutex. The one caller in this tree is the quote override in `xx_fin/xxfin/mkt_quotable.py`.

**Not changed.** In a scope below an object's own, `evict_from_cache()` is refused and a `READ_ONLY` trait can be given a
what-if value: both are deliberate. A `default_cache` object made in a scope with its own cache lives in the default cache,
so that scope is below the object's own, as it is for any object made above it. Inside `with DEFAULT_CACHE():` both behave
as in the object's own scope.
`is_set()` is fixed in 0e.

**Found, and fixed with 0e:** an ID trait could be changed in a scope below its object's, as a what-if, and the object then
disagreed with its ID. The check asks `is_set()`, so it had that bug's cause.

**Found in review, and fixed** (2026-12-22): in a scope with its own cache, `reload()`, `load()`, `load_many()` and
`as_of()` of an object made above raised `TypeError: Trying to modify EVAL_ONCE trait` if its class stores an `EVAL_ONCE`
trait that already had its value. `reload()` did so before phase 0 too, by the code.

- An `EVAL_ONCE` value is kept in the object's origin cache, as a node that is valid and not set. A fill
  (`BTraitable::deserialize_traits`) skips such a trait if `is_valid()` says it has its value, and sets it otherwise: a set
  is accepted only until the trait is valid.
- `is_valid()` asked the current cache, then the caches above for a node that is set or invalid (0e). The `EVAL_ONCE` node
  is neither, and it is not in the current cache: below the object's scope the answer was `False`, though a read returns
  the value without computing it. So the fill set the trait, and the set was refused.
- Now the lookup is the trait processor's: `BTraitProcessor::find_node` is the one of 0e, and `EvalOnceProc::find_node`
  gives the origin cache's node, as its get, set and invalidate do. On the trait processor, not a test of the flag in
  the lookup (IAP, 2026-12-23). `as_of()` shows the object's own `EVAL_ONCE` value, not the past revision's, as it does
  in the object's own scope.
- In this tree, `VaultResourceAccessor.last_updated` is the one stored `EVAL_ONCE` trait outside `core_10x/attic`.

### 0b. `global_cache` replaces `default_cache` as the class parameter: the name only

- `class Ccy(NamedTraitable, global_cache = True)`. `s_default_cache` is `s_global_cache`, and
  `BTraitableClass::is_default_cache()` is `is_global_cache()`.
- **The meaning doesn't change yet:** such an object is still made and loaded on the default cache of the current root and
  thread. Phase 1 changes that, with no change to the classes that use the parameter.
- No alias for the old name: `default_cache = True` raises `TypeError` when the class is defined. Its users changed with
  it: `Ccy` and `CcyCross`, the tests (`test_global_cache_traitable` in `core_10x/unit_tests/test_traitable.py` and its
  copy in `cxx10x/core_10x/tests/test.py`, and `core_10x/unit_tests/test_lazy_ref_double_load.py`), and the two TODO
  comments in `xx_fin/xxfin/mkt_conventions.py` and `xxcommon/xxcalendar.py`.
- **Not renamed:** the processor's `default_cache()`, `use_default_cache` and `DEFAULT_CACHE`.

### 0c. An `EVAL_ONCE` getter runs in its object's origin cache

A general fix to `EVAL_ONCE`, not related to the global cache: it changes every `EVAL_ONCE` trait, of any class.

- **Before.** `EvalOnceProc::get_value_off_graph` kept the node in the object's origin cache, but ran the getter under the
  current processor. So the getter read the values of whichever scope read the trait first, and what it made
  or loaded was in that scope's cache: the kept value could hold an object that died with the scope.
- **Now.** Both overloads run the getter under a processor on the origin cache (`OriginCacheScope`), as a lazy load
  does, unless the current processor is on that cache already. Setting and invalidating stay refused.
- **What changes for a user.** A getter no longer sees a value set in the scope it is read in, only what the origin cache
  has. Read below the object's scope, it runs on its own exec stack: what it reads is not a dependency of the getter that
  read the trait.
- **The `EVAL_ONCE` traits.** In `core_10x/traitable.py`: `VaultUser.sec_keys`, and `VaultResourceAccessor.last_updated`,
  `user` and `resource`; their suites pass. `xx_fin`, `xxcommon`, `infra_10x` and `ui_10x` have none. xx-fin-domain is not
  checked yet.

### 0d. One function fills an object from what the store returned (not built)

Three places do it today, each in its own way: `BTraitable::lazy_load_if_needed` (through `_reload`), `_reload` for
`reload()`, and `deserialize_object` for `load()` and `load_many()`. 0a fixed two of them one by one. One function would
do the fill for all three.

- **The function is given the cache to fill, and holds that cache's `XCache::mutex()`** while it sets the revision and then
  the traits, under a processor on that cache. A caller passes the origin cache for an object still to load, and the
  current cache for a refresh.
- **Two writes go to the current cache, not to the origin cache:** `load()` / `load_many()` of an object already loaded
  above, and the extra write `reload()` makes into the current scope. So "in its origin cache, with its mutex held" is
  right only for an object still to load. As built, `deserialize_object` holds the origin cache's mutex for both. Before
  phase 1 that is the current cache's too: `mutex()` is kept at `m_root`, the top of a cache's parent chain, and the two
  caches have the same. It is another one once the origin cache can be the global cache.
- **`reload()`'s write into the current scope gets the current cache's mutex by going through the function.** As built
  (0a), `_reload` holds the origin cache's for a whole `reload()`: before phase 1 it is the same mutex.
- **The lazy path takes the mutex before it reads `LOAD_REQUIRED`, and holds it through `load_data` and the fill** (built,
  0a). With only the fill under it, another thread sees the flag cleared and reads an empty object.
- **What stays in the callers.** In `lazy_load_if_needed`: the refusal of a lazy reference to a non-storable object, the
  "not found in store" error, and keeping the debug flag. In `_reload`: the revision-only load, and the write into the
  current scope.
- **Order.** The function sets the revision before the traits. `_reload` does so today. `deserialize_object` sets the
  traits first, so only it changes.

### 0e. `is_set()` looks for a node as `get_value` does (built)

Decided by IAP and AMD, 2026-12-21: `is_set()` below an object's scope is a bug, fixed in phase 0. It looked in the current
cache only, and an imported node didn't count as set, so in a scope with its own cache it was false for an object made
above it, and for a `global_cache` object made in it.

- **As built, IAP's way** (2026-12-21):
  - `BasicNode::is_set()` ignores the imported flag. A value set in a cache above is imported into this one when it is
    read here, and is now set here too. A value computed above is not imported, and is not set here.
    `BasicNode::is_imported()` is new.
  - `BTraitableProcessor::is_set()` and `is_valid()` look up as a get does, through the trait's processor
    (`BTraitProcessor::find_node`): this cache's own node, otherwise the one it would import from the caches above
    (`find_set_or_invalid_node_in_parents`); for an `EVAL_ONCE` trait, the origin cache's. Nothing is created or imported. A value
    computed above, and not set, is not valid in a scope below: a get there computes it again.
  - `XCache::export_nodes()` skips an imported node: it is a value set above that was only read in the scope. Set
    there, it is no longer imported, and is exported.
  - A side effect of the first: the walk up the caches (`find_set_or_invalid_node_in_parents`) now stops at an imported
    node. So a scope below a scope on the graph sees a value as that scope does: a list set above that scope, read there
    and changed in place, is seen changed. It saw the value of the cache above that scope. IAP: correct.
  - `BTraitable::is_set()` and `is_valid()` load a lazy reference first, as a read does (decided by IAP, 2026-12-21). So
    an ID trait of an object not loaded yet can't be changed either: the load sets it, and the check then refuses. And
    for an object that isn't usable in the current scope they raise "not usable", as a read does, where they returned
    false.
- The narrower way, not taken: change the processor's `is_set` only, not `BasicNode::is_set()`.
- The get made the same lookup its own way: one definition for both is 0i.
- **The ID check goes with it.** `do_set_trait_value` refuses to change an ID trait that `is_set()`, and
  `deserialize_traits` skips one by the same test. So below an object's scope an ID trait can be given a what-if value
  (0a). The change of `is_set()` closes that, with no change to the two callers:
  `test_an_id_trait_cannot_be_changed_below_its_objects_scope` passes.
- An ID trait of a lazy reference that isn't loaded yet could be changed: nothing was set anywhere, so the check passed,
  and the set then loaded the object and overwrote the trait. With `is_set()` loading first it is refused.
- Checked on trial builds before it was built, 2026-12-20:
  - The three `ui_10x` tests that assert `not is_set(...)` don't depend on the current meaning. Two ask about a
    computed trait of an object made in the current scope (`test_text_edit_focus_out.py`, `test_qt_text_edit.py`).
    The third asks, in the scope the object lives in, about an edit staged in a scope below
    (`traitable_editor_track_changes_tests.py`). In none is anything set above the current cache. Their four modules,
    Rio and Qt6, pass either way, and `core_10x/unit_tests` shows nothing new.
  - The narrower way as worded answers true before a `GRAPH_ON()` scope reads the trait, and false after: that
    scope's own node is then an imported copy, which `BasicNode::is_set()` doesn't count. With an imported node passed over
    (`find_set_or_invalid_node_in_parents` from the current cache) it answers true both times.
  - With the imported flag ignored, `export_nodes` does have to skip imported nodes. As it is, a list that a staging
    scope had only read was sent up as a copy, and what was computed from it above was computed again. No test
    catches that.

### 0h. Which uses of shared processors are supported (deferred: the refused lock)

Deferred by IAP and AMD, 2026-12-22. The lock that is refused, decided on 2026-12-21, is not built for now. First, the
uses of shared processors are sorted into supported ones and unsupported ones; what to do about the unsupported ones
comes after.

- **The deadlock.** A thread that holds a cache's mutex, inside a getter or a setter, and asks for one that is not above
  that cache, while another thread holds that one and asks for the first. It happens today: two threads that each, in a
  getter of their own shared graph, enter the other's with `get_shared()` wait for each other for good (checked
  2026-12-21). With 0f there are more ways to it (0f, "The order of the locks").
- **The refused lock, as designed.** Taking a cache's mutex raises if the thread holds the mutex of a cache and asks for
  one of a cache that is not above it; taking again one it holds is allowed. The kernel keeps, per thread, the caches
  whose mutexes it holds; only shared ones pay. It raises before any wait, and every time, even when no other thread is
  in the way. A release removes its own entry, as an `UpwardDepsOff` block can end out of order.
- **The patterns,** in the terms of the code that uses shared processors. A calculation here is a getter, a setter, or
  a load, which hold the mutex of their cache while they run.
  - Supported, as far as known:
    - Several threads working in one shared graph, each entering it with `get_shared()`.
    - Moving from one shared graph to another between calculations: `get_shared()` blocks one after the other or nested
      at top level, with no getter or setter running between them.
    - A calculation in a shared graph that reads objects of the scopes above it, the global cache in phase 1 included.
  - Deadlock-prone, to document or to stop:
    - **Waiting, in a calculation, for a thread that works in the same shared graph,** e.g. a getter that hands parts of
      its work to worker threads entering its graph, and waits for them. The getter holds the graph's mutex, and the
      workers wait for it. It deadlocks every time, with no other calculation needed (checked 2026-12-22). The refused
      lock doesn't stop it: the getter holds a mutex and waits for a thread, not for a mutex.
    - **Two shared graphs that call into each other:** a calculation in one that reads from the other with
      `get_shared()`, while another thread's calculation does the reverse. It deadlocks when the two overlap (checked
      2026-12-21).
    - With 0f: **a calculation that reads from a shared graph made below its own scope,** e.g. a getter computed in a
      thread's default cache that enters a shared graph made from it while worker threads use that graph. It works today.
    - In phase 1: **reference data that reads live data while it is made or loaded,** i.e. a setter of a global object,
      its `load_data` or a deserializer, that reads from a shared graph, while a thread in that graph reads a global
      object.

### 0f. A mutex on every cache, in place of the one at `m_root` (proposed, not built)

Proposed by IAP and AMD, 2026-12-21. Today a cache and all the caches above and below it have one mutex, kept at `m_root`,
the top one: `share()` makes it, and every operation takes it (`XCache::mutex()`).

**Why: the global cache.** In phase 1 the global cache is above every cache of every thread, and it is always shared. With
the mutex kept at the top cache, every read and write in every scope of every thread would lock the global cache's
mutex, and all threads would take turns. With a mutex on every cache, an operation locks its own cache, and the global
cache only to look into it or to load into it.

1. `m_root` goes away.
2. `share()` makes a mutex on the shared cache and on every cache above it, up to the top one, where there is none yet.
3. The mutex stays a plain recursive one: not a read-write mutex, as first proposed (decided, IAP, 2026-12-21). A node
   lookup doesn't switch to Python code, so under the GIL no two lookups can run at once: a read mode would let nothing
   run together that can't already. A lookup of a node with arguments hashes and compares them, which can run a user's
   `__hash__` or `__eq__`: two such lookups then wait for each other, briefly.
4. The operations that take `ProcLock` today hold the mutex of their cache for their whole length. This may be
   over-conservative.
5. When `find_node` looks in the caches above, it takes the mutex of each of them, for the lookup only.

**What it gives.**

- Phase 1 keeps the global cache's mutex for the global cache: a thread takes it to look into the global cache, and
  holds it to load into it. No `m_root` has to stop below the global cache.
- Before that, scopes below a shared one that share nothing with each other stop taking turns: each holds its own
  cache's mutex, and takes the ones above only to look into them.

**What it takes,** from reading the kernel against it (2026-12-21):

- **The mutex stays recursive.** A getter reads other traits under the same processor, and may enter a scope below and
  look up through the cache whose mutex it holds. Waiting for it must release the GIL, as `ProcLock` does.
- **The order of the locks.** An operation holds the mutex of its cache, and takes those of the caches above for a
  lookup: always upward, one at a time. What can deadlock is a thread that holds a cache's mutex and asks for one that
  is not above that cache: by a getter that enters, with `get_shared()`, a shared processor below its own cache, beside
  it, or another thread's. Another thread that holds that one, and asks for the first, then waits for it for good.
  - It deadlocks today already, between caches with different mutexes: two threads, each in a getter of its own shared
    graph, each entering the other's with `get_shared()` (checked 2026-12-21).
  - With 0f there are more ways: a getter in a cache that enters a shared processor below it, which today has the same
    mutex, e.g. a getter in a thread's default cache that enters a shared graph made from it.
  - **Deferred (IAP and AMD, 2026-12-22).** Refusing such a lock was decided on 2026-12-21; it waits for the supported
    and unsupported uses of shared processors to be sorted (0h).
- **The mutexes above are taken for the lookup only** (decided, IAP, 2026-12-21).
  - Why: held for the whole operation, they would make the scopes below a shared one take turns again, as today. With
    the read-write mutex first proposed there was a second reason: a getter that held a read lock on a cache and then
    loaded into it would have to upgrade to a write lock, and two threads doing that wait for each other for good. A
    recursive mutex has no upgrade.
  - What it gives: a load holds the mutex of the cache it loads into for its whole length. A lookup waits for whatever
    holds that cache's mutex, a load into it or an operation in its own scope, and for nothing else.
  - What it gives up: a getter below a shared scope may see the caches above at two different moments. Today it sees one,
    as it holds their mutex for its whole length.
- **Writes above the cache an operation is on** hold the mutex there for their whole length. A lazy load, `load()` and
  `load_many()` write the origin cache, and take its mutex since 0a. An `EVAL_ONCE` value is kept in the origin cache.
  `export_nodes()` writes the parent. A constructor sets the lazy-load flags in the origin cache, with no mutex today.
- **`lazy_load_if_needed`** takes the origin cache's mutex before it reads the flag, and holds it through the load (0a):
  that stays as built, brief when there is nothing to load.
- **Cost.** One lock for each cache above that has a mutex, at every lookup. Today it is one lock for an operation.

### 0g. `is_set()` takes a trait name, and `is_trait_set()` a trait (built)

Decided by IAP, 2026-12-21. `is_set()` took a trait, and `is_valid()` a trait name, with `is_trait_valid()` for a trait.
Now the two pairs match each other, and `get_value()` / `get_trait_value()` and `invalidate_value()` /
`invalidate_trait_value()`: `is_set(name)` and `is_trait_set(trait)`, `is_valid(name)` and `is_trait_valid(trait)`.

- Kernel: `BTraitable::is_set_s(name)` and `is_set_t(trait)`, bound as `is_set` and `is_trait_set`, as `is_valid_s` and
  `is_valid_t` are. `is_set()` given a trait raises `TypeError`, and so does a name that isn't a trait.
- Breaking: every `is_set(trait)` changed. In this tree: `TraitableHeir.serialize_object` (`core_10x/traitable_heir.py`),
  and tests: `core_10x/unit_tests/test_traitable.py`, `cxx10x/core_10x/tests/test.py`,
  `ui_10x/testlib/traitable_editor_track_changes_tests.py`, `ui_10x/rio/unit_tests/test_text_edit_focus_out.py`,
  `ui_10x/qt6/unit_tests/test_qt_text_edit.py` and `xx_fin/xxfin/unit_tests/test_fin_calendar.py`. xx-fin-domain is not
  checked. `TraitableWrapper` (`ui_10x/trait_editor.py`) has its own `is_valid(trait)`, which calls `is_trait_valid()`,
  and no `is_set()`.
  `TraitableHeir` takes `is_trait_set()`; the tests take names.
- `CHANGELOG.md`, under "Changed", breaking.

### 0i. One definition of the node a read uses (built)

A follow-up to 0e (IAP, 2026-12-24). `find_node` gives the node a get would take its value from: `is_set()`,
`is_valid()` and `id_trait_values()` use it. The get made the same lookup its own way, so the two could drift apart, as
they did for `EVAL_ONCE` (0a, "Found in review, and fixed"). They had: off the graph they gave different nodes in two
places (below).

- **Decided (IAP, 2026-12-28): off the graph, a node is used only if it is set.** It is what the off-graph get did, so
  no read changes, and `find_node` follows it. On the graph a cache's own node is used whatever its state: what it
  computed is kept.
- **As built: one lookup for each kind of get, in `XCache`.** Nothing is created or imported.
  - `find_node_to_read_off_graph`: the first node that is set or invalid, from the current cache up. A node that is
    valid and not set, computed on the graph and kept, is passed over, the cache's own too. An invalid node is found:
    the value set above is not valid here, and the getter runs.
  - `find_node_to_read_on_graph`: the cache's own node, whatever its state, otherwise the first node above that is set
    or invalid. It gives the node, and whether it is the cache's own.
  - The caller hands in the cache's own node, as each has its own way to it: by the object's ID, or in the object's
    entry that `find_or_create_object_cache()` gave it. Looked up in the helper, a cached read on the graph took about
    26 instructions more on a Release kernel.
- **Who takes them.**
  - The gets. `get_value_off_graph` takes the first, after `find_or_create_object_cache()`, which checks and loads the
    object. `XCache::find_or_create_node` takes the second for a read, and `get_value_on_graph` calls that as before:
    the cache's own node is returned as it is; otherwise a node is made, and takes a copy of the value found above, if
    that node is valid.
  - The trait processor's `find_node_off_graph` and `find_node_on_graph`, beside its two gets. `EvalOnceProc` overrides
    both with the origin cache's node, as it overrides its gets.
  - `BTraitableProcessor::find_node` picks the one for its kind of get, as it picks the get: an off-graph processor the
    first, an on-graph one the second, a set-value tracker its parent's. `is_valid()`, `is_set()` and
    `id_trait_values()` ask it. So neither class tests the other's flag.
- **Where the get and `find_node` gave different nodes.** `find_node` took the cache's own node whatever its state, off
  the graph too. Off the graph nothing computed is kept, so they differed only for an off-graph get on the cache of a
  scope on the graph. Two ways lead there (probed 2026-12-26):
  1. **`get_revision()` in a scope on the graph:** `GRAPH_ON()`, `INTERACTIVE()`, a `Scenario`, a root made in one. It
     calls the off-graph get whatever the processor's mode, so that the revision is not a dependency of the getter that
     reads it. The scope has `_rev` computed when it read it as a trait (`obj._rev`) before the object had a revision: 0.
     - Nothing set above: `get_revision()` gives 0 too. The get runs the default getter for it.
     - The revision is set above afterwards, e.g. by a save in `DEFAULT_CACHE()` inside the scope: `obj._rev` gives the
       scope's 0, and `get_revision()` the revision above, so a save from the scope goes through.
     - When the scope read `_rev` after it was set above, it has a copy of it, which is set: both give the copy, also
       after the revision above has changed.
     - Nothing changes here: `find_node_off_graph` is the lookup that goes with it.
  2. **An off-graph processor on a graph cache:** `DEFAULT_CACHE()` in a root made on the graph, by `create_root()` or
     `AsOfContext` in a scope on the graph. The root's cache is its default cache, and `DEFAULT_CACHE()` is off the graph
     whatever that cache is. So are `CHANGE_MODE()`, `DEBUG_ON()` and the like inside it, and a set-value tracker.
     - A trait computed on the graph in the root, read there off the graph: the get runs the getter again, at every
       read, and sets a `STICKY` trait to what it gave. As before.
     - **`is_valid()` was true there, and is now false:** the one thing that changes.
     - Found there, and not changed: `invalidate_value()` removes the node, and what was computed from it on the graph
       stays valid. The off-graph get computes it again; a read on the graph gives the stale value.
  - **Not a way to it:**
    - `create_with_cache`, which a lazy load, a constructor, `existing_instance()`, an `EVAL_ONCE` getter and a
      `ScenarioResult` in a `Scenario` run under: its processor is on the graph when the cache is a graph cache, and only
      then.
    - `GRAPH_OFF()` below a scope on the graph: its own cache keeps nothing computed, and both lookups pass over a node
      computed above.
    - A `STICKY` trait off the graph on a cache that is not a graph cache: the get sets what it computed.
  - **In the suites,** with both lookups logged in every off-graph get (2026-12-26): they differed in one test,
    `test_save` of `xx_fin/xxfin/unit_tests/test_fin_calendar.py`, with the same value: `_rev` read, then a save, in a
    root on the graph. No test has an off-graph processor on a graph cache.
- **Not taken: the cache's own node whatever its state, off the graph too.** One lookup for both kinds of get. But in 1
  `get_revision()` gives the scope's 0, and the store refuses the save from the scope as a duplicate key; in 2 a read
  gives the value computed on the graph, the stale one too, and a `STICKY` trait is not set by it.
- **A get is the hot spot.** No test of a trait's flag was added to it: what differs by trait is the trait processor's,
  as `EvalOnceProc` does it. Timed 2026-12-28, a read from Python (`get_trait_value`), before and after:
  - **Instructions of one read** (valgrind, Release kernel): about 2,600, most of them the interpreter's and
    pybind11's. Off the graph a read takes 21 to 50 fewer: it looks up the object's entry once, not twice. On the
    graph a cached read takes 4 to 6 more, and 21 more with arguments. A first read differs by less than 100 either
    way, of 5,500 to 8,500. `is_valid()` takes 10 to 17 more, for the call through the processor.
  - **On a Debug kernel** a read is about 18,000 instructions, and the count moves by up to 1,000 from one build to the
    next with the place of pybind11's map of types in memory, so it says little. The kernel's own part of a cached read
    on the graph is about 80 more: the helper is a call there.
  - **Wall clock:** about 200 to 240 ns for a read that finds its value on a Release kernel, and about 3 µs on a Debug
    one. The same kernel timed twice is within 2%. The same source linked at another place in memory reads up to 4%
    faster or slower, so each version was timed at several, nine on Release and five on Debug, and the medians
    compared. On Release an off-graph read is 1% to 4% faster and a cached read on the graph is within 1%; all reads
    are between 5% faster and 3% slower. On Debug they are between 4% faster and 7% slower, with no direction.
  - Not taken: the off-graph get through the virtual `find_node`, 63 to 72 instructions more a read on Release.

### Tests for phase 0

- `core_10x/unit_tests/test_threads.py`: a `reload()` and a `load()` in one thread of a processor shared between threads
  hold off a read in another; a `reload()` that waited for another thread's load succeeds.
- `core_10x/unit_tests/test_lazy_ref_double_load.py`: `load()` and `load_many()` of an object still to load above, of a
  `global_cache` class, and of an object already loaded above.
- `core_10x/testlib/traitable_history_tests.py`: `as_of()` in a scope with its own cache, of an object still to load
  above.
- `core_10x/unit_tests/test_traitable_id.py`: `id_trait_values()` and `morph()` of an object made above, in each kind of
  scope with its own cache.
- `core_10x/unit_tests/test_traitable.py`: `existing_instance()` of a `global_cache` class in a scope with its own cache.
  An ID trait below its object's scope, and of an object not loaded yet (0e); `is_set()` and `is_valid()` in each kind of
  scope with its own cache, and on an object not loaded yet; a nested scope that sees its parent scope's value.
- `core_10x/unit_tests/test_export_nodes.py`: a value only read in a staging scope is not exported.
- `core_10x/unit_tests/test_find_node.py` (0i): a get runs the getter when `is_valid()` is false, and only then, in each
  kind of scope with its own cache, below the default cache, a `GRAPH_ON()` and a `GRAPH_OFF()`, for a trait that is set,
  computed, read or invalidated above; two scopes below; with arguments; off the graph on a graph cache.
  `get_revision()` passes over a revision computed on the graph.
- `core_10x/unit_tests/test_traitable.py`: `is_set()` by name and `is_trait_set()` by trait (0g).
- `core_10x/unit_tests/test_evict_from_cache.py`: a handle to an object of the scope above, made in a scope below: its
  eviction is refused. Made after that scope has read the object, it should be too: an expected failure, until open
  issue 4.
- `core_10x/unit_tests/test_eval_once.py`: a getter first read in a `GRAPH_ON()` and in a `Scenario`, on an object made
  outside and on one made inside; a getter that raises runs again.
- Not written: `EVAL_ONCE` on a global class across threads and roots. It needs phase 1.

## Phase 1: the global cache

### 1. `global_cache = True` gets its meaning

- The parameter has its name since phase 0. Its objects move from the default cache to the global cache.
- A thread still has a default cache; it's just no longer where these objects live.
- **No validation of what a global object refers to, for now** (open issue 1).

### 2. One global cache per process, above every thread's default cache

- `GlobalCache`, a subclass of `XCache`, created on first use and never freed.
- `ThreadContext::default_cache()` creates the thread's cache with the global cache as its parent. `XCache::clear()` rebuilds
  the default cache in place (test isolation): it must keep that parent.
- **Where objects go.** Three places pick the cache by the class flag, and all three change from `proc->default_cache()` to
  its parent, the global cache (item 3): the `BTraitable` constructor (`btraitable.h:86`), `BTraitableClass::instance_in_cache`, and
  `Traitable.existing_instances_by_filter`. `load()`, `load_many()` and `existing_instance()` follow the object's origin
  cache since phase 0.
- **Who may use them.** `BTraitable::origin_cache()` and the destructor accept an object whose origin is the processor's default
  cache or an ancestor of the current cache. The global cache is an ancestor of every thread's caches, so the second test
  covers it, on any thread.

**What needs care:**

- **A mutex on every cache (0f).** With the mutex kept at `m_root`, the top of a cache's parent chain, every read and write
  of every thread would lock the global cache's: phase 0 gives every cache a mutex of its own (0f).
  `ThreadContext::end_of_thread` uses the mutex to tell that a thread's default cache is shared: it then asks the
  default cache's own.
- **The global cache's mutex.** The global cache is always shared, so its mutex always exists, taken for creating, loading
  and evicting an object. The rule in `btraitable_processor.h` holds here too: never wait for a mutex while holding the GIL.
  A lazy load runs Python, so two threads can otherwise load the same object at once.
  - **A reader waits for a load on the global cache's mutex, with no mark.** A read below the global cache holds its own
    cache's mutex, or none. The prototype read `LOAD_REQUIRED` before it took the mutex, so a thread reading through a handle
    that another thread was loading found the flag cleared, didn't wait, and got a trait's default; the prototype marked
    the object while it loaded. Since phase 0 the mutex is taken before the flag is read, and that is enough: checked on
    the prototype without the mark, 2026-12-20. Two things follow for phase 1:
    - Every read of a global object takes the global cache's mutex, and every one of them waits while any global object
      loads, its store read included.
    - `lazy_load_flags()` may move an object to the cache above after the mutex was taken. The mutex held must be the
      one of the cache the object is loaded into: below the global cache they differ.
  - **The order of the mutexes: the current processor's first, then the global cache's** (IAP, 2026-12-20), or two
    threads that take them in opposite orders wait for each other. With 0f it is the order of every cache: upward.
    - A read or a write has that order already: it holds its processor's mutex, and takes the origin cache's inside.
    - What takes the origin cache's mutex with no read or write around it takes it alone today: `reload()`,
      `id_trait_values()`, `load()` and `load_many()`, and a constructor or an `existing_instance()`, which run under a
      processor on the origin cache. Each must take the current processor's mutex first. Otherwise, with the global
      cache's held, what it then touches in its own thread's caches takes theirs second.
    - Until 0f is built there is nothing to do: it is one mutex. With 0f it holds for every cache (0f, "The order of the
      locks").
    - No processor on the global cache may be entered explicitly: the mutex of its cache is the global cache's, so there
      is none to take first (pending decision 1).
    - Python code can still break the order. A setter of a global object runs with the global cache's mutex held:
      `initialize()` sets under a processor on it. If the setter enters a shared processor (`get_shared`) and reads or
      loads there, it takes that processor's mutex second. So can `load_data`, or a deserializer, during a load into the
      global cache.
    - **Deferred (IAP and AMD, 2026-12-22): such a lock fails.** Decided on 2026-12-21 for every cache (0f, "The order
      of the locks"); it waits for the supported and unsupported uses of shared processors to be sorted (0h). This case
      is one of them.
  - **A `GlobalCache` always has a mutex,** a root's too (item 4). The prototype gave a root's none, as the cache below
    it has one when it is shared. But that one is taken by a read or a write below it; making an object, and `reload()`,
    run under a processor on the global cache itself, and take its mutex.
    - It owns its mutex. `XCache::share()` allocates one that is never freed: that would leak one per `create_root()`.
    - `XCache::clear()` rebuilds the cache in place: it keeps the mutex, and doesn't allocate a second.
  - `XCache::export_nodes` refuses a cache that has no parent. A default cache gets one, so it must refuse that too.
- **Where values live.** As today: what an object is created or loaded with is on its origin cache, now shared by all threads;
  what is set or computed later is in the current cache. Two consequences:
  - A thread's default cache is now a child of the origin, not the origin itself. So a value set on a `Ccy` in the main
    thread's default cache is seen by that thread only, until the object is saved and loaded elsewhere. There is no
    scope that works on the global cache itself (pending decision 1, decided).
  - A read on the graph imports the value of the cache above by deep copy (`XCache::find_or_create_node`). Each
    `GRAPH_ON()`, `INTERACTIVE()` and `Scenario` then has its own copy of, say, a calendar's days. It is so today; measure
    it before changing anything. A read off the graph, in a thread's default cache or in a `GRAPH_OFF()`, takes the value
    of the cache above as it is.
- **`EVAL_ONCE` on a global class** is kept on the global cache, so it's computed once per process, or once per root. Since
  phase 0 its getter runs there too: it sees no what-if value of the scope that reads it.
- **No scope is the global cache,** so a global object is always used below its own scope, in a thread's default cache
  too (from the prototype). `evict_from_cache()` is refused in every scope, and a `READ_ONLY` trait can be given a
  what-if value in every scope: global objects are like constants of the process, and are not changed for every thread
  (pending decision 1 and open issue 3, decided). `is_set()` is fixed in phase 0 (0e).
- **One store per process for these classes.** An object is loaded once, from the store that is current at its first use, and
  every thread then sees it. Test isolation must clear the global cache.
- **Memory.** Global objects are never freed. Fine for reference data; not for quotes, curves or instruments.

### 3. The processor knows its global cache

- A processor's default cache has a global cache as its parent, so the current global cache is the parent of
  `proc->default_cache()`. A child processor inherits the default cache, as today, and so the global cache with it.
- It is right on any thread: a processor entered from another thread (`get_shared()`) keeps its creator's default cache.

### 4. `create_root()` makes a processor whose default cache has a fresh global cache as its parent

- Today a root's cache has no parent. It gets a new, empty `GlobalCache`, which the root owns and frees with its own cache.
- So inside a root, global objects are made fresh, and die with it. A handle kept after it raises "not usable", as for any
  object of a closed scope (the generation check in `origin_cache_is`).
- **A thread started inside a root** has its own default processor, so it uses the process global cache, not the root's. To
  work in the root, it enters the root's shared processor.
- **Tests that use `create_root()` to seed data** (`xx_fin/xxfin/conftest.py`, and `xxfin_commod/unit_tests/conftest.py` in
  xx-fin-domain: the dev data is made in a root, then read back from the store): nothing global leaks out of them any more.
  Check that nothing relied on it.

### Then, in the same phase

- **Mark the classes:** `Calendar` (so `FinCalendar`), `Ccy`, `CcyCross`, `VaultUser`. `MktConventions` separately, after its
  own test run.
- **Remove the workarounds for graphs,** in xx-fin-domain: the cross look-ups before the graph in `DeltaProcessor.results`
  (`xxfin_positions_lineage/delta_processor.py`), and `PnlExplain._prepare`'s warm-up (`xxfin_pnl_explain/pnl_explain.py`; it
  has a second reason, stale prices, so check before removing).
- **`@cache` is still the Python one, per process.** A memo filled inside a root still holds the root's object after it, as
  today. So xx-fin-domain's `Ccy.USD.clear()` in `test_delta_processor.py` and `_clear_all_caches()` in
  `pnl_explain_test_portfolio.py` stay until phase 2.
- **Test isolation:** `reset_traitable_process_state` clears the process global cache, and its "no traitable left" check still
  passes.
- **Docs:** `GETTING_STARTED.md`, `CHANGELOG.md` (breaking: the parameter's name), [`threads/`](threads).

### Tests for phase 1

- A global object made in each kind of scope with its own cache, and in another thread, is usable after each of them, and
  from the main thread.
- Inside a root, a global object is the root's own. After it, the outer one is unchanged, and a handle to the root's raises.
- Nested roots. A root entered twice. A root's shared processor entered from another thread: global objects made there are
  the root's.
- Two threads asking for the same unloaded global object get one object, loaded once: through a handle each makes, and
  through one handle made before. The prototype's test has only the first.
- Sharing a processor between two threads doesn't block a third thread that only uses global objects.
- A value set on a global object in a scope with its own cache isn't seen outside it; a stored value is seen by all threads.
- A global object that refers to a non-global one, stored and given at creation (open issue 1): what happens, in each scope.
- The fin-base, xxcommon and xx-fin-domain suites with the classes marked and the graph workarounds removed.

## Phase 2: `@cache` in C++

### 5. `GlobalCache` has two dicts for `@cache`

- `m_values`: memos whose value holds no traitable. `m_traitable_values`: memos whose value is, or holds, a traitable.
- Key: the function and its arguments, as today (`(args, kwargs items)` in call order; unhashable arguments raise).
- Both are Python dicts, changed only with the GIL held.

### 6. `@cache` moves to the kernel and uses those dicts

- The kernel exposes `cache`; `core_10x/global_cache.py` re-exports it, so the ~70 uses don't change. `singleton` and
  `standard_key` stay in Python.
- It uses the current processor's global cache (item 3).
- **Which dict:** decided from the value, not from annotations. `CcyCross._resolve` returns a tuple with two crosses in it and
  `amer_exceptions` a set of currencies, so containers have to be looked into, as `XCache::holds` does (list, tuple, set,
  dict), recursively. It is done once per memo, when the value is first computed, never on a hit.
- **A traitable of a class not marked `global_cache` can't be memoized:** `TypeError`, naming the function and the class.
- **To be kept:**
  - `keep_value = False` (the function runs once, later calls return `None`);
  - the fast paths for no arguments and one argument;
  - use under `@staticmethod`, `@classmethod` and `classproperty` (it must be a descriptor-friendly callable with `__name__`);
  - `f.clear()`, and `_clear_all_caches()` for tests.
- **`f.value` and `f.cache`** are read by `core_10x/unit_tests/test_ts_store_isolation.py` and
  `core_10x/testlib/ts_store_isolation.py`
  (`main_store.value[0]`, `store_per_class.__func__.cache.clear()`). Whether they stay, or those ~20 lines change, is settled
  while writing this.
- **Audit of `@cache` functions that return traitables.** Found so far: `Ccy.USD`, `CcyCross.amer_exceptions`,
  `CcyCross._resolve`, `Calendar.none`, `VaultUser.me`, all of classes marked in phase 1. The whole suite will find the rest,
  as they raise.

### 7. A root's global cache has its own traitable memos, and shares the rest

- Own: `m_traitable_values`. So `Ccy.USD()` inside a root memoizes the root's own `USD`, and the memo goes with the root.
- Delegated to the process global cache: `m_values`. Stores, class look-ups and names are the same in every root.
- `f.clear()` clears the function's entries in the current global cache's traitable dict, and in the shared dict.
- **Look-up.** The shared dict first: one look-up on a hit for a value with no traitable, as today. For a memo whose value
  is or holds a traitable, the shared dict has a special value that says: look in the current global cache's traitable dict.
  A miss there (a new root) computes the value in that root.
- **A memo of mixed kind is a user error.** A `@cache` function is expected to return the same value in every root; the
  per-root dict is there only so that a memoized traitable is valid in its root. A function that returns an empty list in one
  root and traitables in another gets, in every root, the kind of its first value: the empty list from the shared dict.
  Not checked.

### Then, in the same phase

- In xx-fin-domain, remove `Ccy.USD.clear()` from `test_delta_processor.py` and `_clear_all_caches()` from
  `pnl_explain_test_portfolio.py`.
- Test isolation clears both dicts.
- `CHANGELOG.md`: `@cache` rejects traitables that aren't global.

### Tests for phase 2

- A `@cache` function returning a global object, first called in a scope with its own cache and in another thread, works
  everywhere afterwards. The same for a tuple and a set holding them.
- Inside a root, the memo is the root's own, and is gone after it. A non-traitable memo made inside a root is still there after
  it, and isn't computed again.
- `@cache` returning a non-global traitable, alone or in a container, raises.
- `@cache` itself: the existing `core_10x/unit_tests/test_global_cache.py`, unchanged, against the kernel version.

## Order of work

0. Phase 0. Built: 0a, 0b, 0c, 0e, 0g and 0i. Then 0d and 0f. 0h, the supported uses of shared processors, is deferred.
   Kernel and core together.
1. Kernel: `GlobalCache`, the parent of thread default caches and of roots, and its mutex.
2. Core: `existing_instances_by_filter`, test isolation.
3. fin-base, xxcommon and core: mark the classes. xx-fin-domain: remove the graph workarounds.
4. Phase 2: `@cache` in the kernel, the audit, the remaining workarounds.

Steps 0, 1 and 4 each need a new kernel wheel. Step 0's goes with a core release: the kernel reads `s_global_cache`, which
an older core doesn't have. xx-fin-domain takes the kernel from PyPI (`py10x-kernel >=0.4.1rc6,<0.4.1rc7`
in `pyproject.toml` here), so its part of step 3 waits for that release, or uses a local kernel build.

## Decisions

**Agreed**

- The global cache is found through the processor's default cache, not a per-thread stack.
- A root gets its own global cache from the start. Phase 2 is everything that comes with moving `@cache` to C++.
- Phase 0 (prep) comes before phase 1: the existing issues found while prototyping it, the parameter's new name, and the
  `EVAL_ONCE` getter change, which is not related to the global cache (2026-12-20).
- `evict_from_cache()` and `READ_ONLY` work as designed below an object's scope (2026-12-20). The evict message says
  "the scope that made it"; "the scope it lives in" would be accurate for a `global_cache` object.
- A quote is not to be ingested inside a scenario, so that is not a use case for a `GLOBAL_CACHE()` scope (2026-12-20).
- No `GLOBAL_CACHE()` scope (IAP and AMD, 2026-12-22): global objects are like constants of the process, so changing one
  for every thread is not allowed. Pending decision 1 has the detail.
- `READ_ONLY` traits on a `global_cache` class are allowed, with no check of their own (IAP and AMD, 2026-12-22). Open
  issue 3 has the detail.
- `VaultUser` is global.
- `f.value` and `f.cache` are settled with the move of `@cache` to C++.
- A memoized value is looked into for traitables by a recursive check of containers (item 6). Not taken: a declaration
  on the function (`@cache(traitables = True)`) or its return annotation.

**Pending, now decided**

1. **A scope that works on the global cache itself** (`GLOBAL_CACHE()`, like `DEFAULT_CACHE()`): what is made, set or saved in
   it is on the global cache, whatever the current scope is.
   - Use case: editing a global object for all threads, e.g. a new holiday in a calendar.
   - Use case, from the prototype: it is the only scope a global object lives in, so the only one where it could be
     evicted, and where a `READ_ONLY` trait would be refused (open issue 3).
   - **Decided (IAP and AMD, 2026-12-22): no such scope.** Global objects are like constants of the process: changing
     one for every thread is not allowed. The global cache is only written implicitly, by the nodes of `global_cache`
     objects: what they are made or loaded with (proposed by IAP, 2026-12-20). And a scope on the global cache would take
     its mutex first and the mutexes of the caches below second, the reverse of the order above (item 2, "The order of
     the mutexes"): a deadlock. So:
     - `evict_from_cache()` is refused for a global object, in every scope.
     - A global object edited for all threads, e.g. a calendar given a new holiday, is not supported: a value set on it
       stays in the scope that sets it, as on any object.
     - A `READ_ONLY` trait needs no scope to be refused in (open issue 3).

**Open issues, to be discussed next**

1. **What may a global object refer to?**
   - The plan had a check at class definition: a kept trait (stored, `ID` / `ID_LIKE`, `EVAL_ONCE`) of a global class must be of
     a global class. Withdrawn.
   - **The rule to check instead: a reference is fine if the object it refers to is in the same scope as the value that holds
     it,** or in one above. A stored reference is loaded with its holder, in the holder's origin cache (`BTraitable` loads under
     `create_with_cache(origin_cache())`), so what it refers to is made on the global cache too, whatever its class.
   - **Explained and fixed: `Ccy` without `Calendar`** (21 fin-base tests, "set/invalidate during get"). The rule held, but
     isn't enough: it says where one reference may point, not that an object has one home.
     - Cause: the same calendar had two lazy references, one in the cache of a `GRAPH_ON()` scope (from market conventions)
       and one made later in the default cache (from the `Ccy`). Each had its own "load required" flag, so it was loaded twice, and the second
       load set a value under a running getter. It needed no class flag, root or thread, only the order of the reads.
       Detail: `docs/default_cache_ccy_investigation.md` in xx-fin-domain (untracked there, written before the fix).
     - Fix, kernel commit `e5000734`: a reference still to load moves to the cache above that came to know the object
       (`BTraitable::lazy_load_flags`), and `XCache::find_origin_cache` skips an entry still to load when a cache above has
       one. The object is loaded once, in the upper cache, in either order.
     - Shown: `core_10x/unit_tests/test_lazy_ref_double_load.py` (5 tests): one load, into the default
       cache, when only the holder is `default_cache`; an object made by ID in the scope below is the one above; `_replace`
       on it from there is refused. With `Ccy` and `CcyCross` flagged and `Calendar` not, the fin-base and xxcommon suites pass
       on a local kernel build (653 passed, 2026-12-18).
     - So a stored reference from a global object to a non-global class is no longer a reason for a class-level check.
   - **To discuss next, with a provisional decision for each:**
     - **A value given at creation or set later,** e.g. `CcyCross(base_ccy = ccy)` with a `ccy` made in a scope with its own
       cache. After the scope exits, reading the trait fails with "object not usable". Provisional: a user error, with no check. If it bites, a
       check in debug mode when a value is set: its origin cache must be the holder's or one above (for a container, each
       traitable in it, as `XCache::holds` walks them).
       `CcyCross` without `Ccy` failed on a `Ccy` that died with its scope. Not investigated; it reads like this case.
     - **An `EVAL_ONCE` getter that returns an object of the scope it runs in.** Done in phase 0 (0c): the getter runs in
       the origin cache.
   - **Still open:**
     - The fix is tested with one thread, no `create_root()`, and the default cache as the cache above. To test in phase 1,
       when the cache above is the global cache:
       - two threads, each with a reference still to load in its own default cache or in a cache below it, and one in the
         global cache: one load, into the global cache, under its mutex (item 2);
       - the same inside a root: the load goes into the root's global cache, not the process one;
       - a reference made before a root and read inside it, and the reverse.
     - The object is now loaded into the upper cache though its class isn't global, and stays there. For the global cache
       that means objects of any class reached from a global one are never freed (item 2, "Memory").
   - The class-level check stays withdrawn.
2. **`is_set()` below an object's scope.** Decided 2026-12-21: a bug, fixed in phase 0 (0e, built).
3. **`READ_ONLY` traits on a `global_cache` class.** No scope is the global cache, so in phase 1 such a trait can be given
   a what-if value in every scope, a thread's default cache too. It was proposed to refuse such a trait when the class is
   defined.
   - **Decided (IAP and AMD, 2026-12-22): allowed, with no check of its own.** The global cache is written only by a
     constructor and by a load, and `READ_ONLY` holds in both: a constructor given a value for it fails, unless the trait
     has a setter, which takes the value; a load leaves it to its getter. Below the global cache, a what-if value is
     allowed, as below any object's own scope. Changing it for every thread is not allowed: a global object is like a
     constant of the process (pending decision 1).
   - Checked on the phase 0 kernel, where a `global_cache` object lives on the default cache, 2026-12-22: given to the
     constructor, refused without a setter, and taken by the setter with one; on a load, the getter's value; in a
     `GRAPH_ON()` below, a what-if value.
   - Checked 2026-12-20: `Calendar`, `FinCalendar`, `Ccy`, `CcyCross`, `VaultUser` and `MktConventions` have no `READ_ONLY`
     trait, and no class declares one in `core_10x`, `xxcommon`, `xx_fin`, `infra_10x` or `ui_10x` outside their tests.
     xx-fin-domain is not checked.
4. **A handle made in a scope that has read an object of the scope above belongs to that scope,** not to the one the
   object lives in. `XCache::find_origin_cache` gives the nearest cache that has an entry for the object, and a read from
   a scope below makes one there. A handle made before the read belongs to the scope above. Found with a test, 2026-12-20:
   - `evict_from_cache()` on such a handle is accepted, though it is refused below an object's scope. It takes out what
     that scope knows of the object: a what-if value, and what was computed from it. The object stays above.
   - Such a handle is not usable after its scope, though the object is; a handle made before the read is.
   - Not for a `global_cache` class: its handles start from the default cache, so they are always its own.
