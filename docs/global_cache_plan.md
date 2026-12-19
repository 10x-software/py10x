# py10x: a global cache for reference data, and `@cache` on top of it

_Plan, 2026-12-18. Nothing here is built. The code is the kernel (`cxx10x/core_10x`), `core_10x/traitable.py` and
`core_10x/global_cache.py`. It was written from reading that code; the open decisions are at the end, and in short in
[`core_10x/DEVELOPMENT_DECISIONS.md`](../core_10x/DEVELOPMENT_DECISIONS.md). Paths are from the repo root. xx-fin-domain is
the downstream finance repo; its files are named as such. 2026-12-19: the `EVAL_ONCE` change is out of phase 1, as
phase 1.5._

## The problem

Reference objects such as `Ccy`, `CcyCross` and `Calendar` are used everywhere, and some are kept for the life of the process
by `@cache` (`Ccy.USD()`, `CcyCross._resolve()`, `Calendar.none()`). Today an object belongs to the cache it was first made in:

- **Made inside a graph or a `create_root()`, it is unusable after it**, while the `@cache` memo still returns it. In
  xx-fin-domain the delta processor, `PnlExplain` and the test fixtures each work around this by making the objects before
  they open a graph.
- **`default_cache = True` only half fixes it.** It puts objects on the default cache of the current root and thread, while
  `@cache` is per process. An object memoized in one root or thread is unusable in another.
- **It only works for a whole set of classes.** `CcyCross` without `Ccy` fails, and nothing checks this. `Ccy` without
  `Calendar` failed 21 fin-base tests until the kernel fix of `e5000734` (open issue 1).

## Target

```
process global cache                      one per process, shared by all threads
 ├─ main thread's default cache ── graphs, scenarios ...
 └─ another thread's default cache ── ...

a root's own global cache                 made by create_root(), freed with it
 └─ the root's default cache ── ...
```

- A class marked `global_cache = True` has its objects made and loaded on the global cache. Every cache below it can use them.
- `create_root()` gets a fresh global cache, so a root is isolated for global objects too.
- Phase 1.5, not related to the global cache: an `EVAL_ONCE` getter runs in its object's origin cache.
- Phase 2: `@cache` keeps its values in the global cache, so a memoized object and its memo have the same lifetime.

## Phase 1: the global cache

### 1. `global_cache` replaces `default_cache` as the class parameter

- `class Ccy(NamedTraitable, global_cache = True)`. `s_default_cache` becomes `s_global_cache`, and
  `BTraitableClass::is_default_cache()` becomes `is_global_cache()`.
- No alias for the old name. Its users change with it: `Ccy` and `CcyCross` (`default_cache = True` since 2026-12-19), the
  tests (`test_default_cache_traitable` in `core_10x/unit_tests/test_traitable.py` and its copy in
  `cxx10x/core_10x/tests/test.py`, and `core_10x/unit_tests/test_lazy_ref_double_load.py`), and the two TODO comments in
  `xx_fin/xxfin/mkt_conventions.py` and `xxcommon/xxcalendar.py`.
- **Not renamed:** the processor's `default_cache()`, `use_default_cache` and `DEFAULT_CACHE`. A thread still has a default
  cache; it's just no longer where these objects live.
- **No validation of what a global object refers to, for now** (open issue 1).

### 2. One global cache per process, above every thread's default cache

- `GlobalCache`, a subclass of `XCache`, created on first use and never freed.
- `ThreadContext::default_cache()` creates the thread's cache with the global cache as its parent. `XCache::clear()` rebuilds
  the default cache in place (test isolation): it must keep that parent.
- **Where objects go.** Three places pick the cache by the class flag, and all three change from `proc->default_cache()` to
  its parent, the global cache (item 3): the `BTraitable` constructor (`btraitable.h:86`), `BTraitableClass::instance_in_cache`, and
  `Traitable.existing_instances_by_filter`.
- **Who may use them.** `BTraitable::origin_cache()` and the destructor accept an object whose origin is the processor's default
  cache or an ancestor of the current cache. The global cache is an ancestor of every thread's caches, so the second test
  covers it, on any thread.

**What needs care:**

- **The tree root.** `XCache::m_root` is the top of the tree, and `share()` puts the tree's mutex there. With the global cache
  on top of everything, every cache would have the same root, and sharing one graph would lock all threads. `m_root` must stop
  below the global cache: a cache whose parent is a `GlobalCache` is its own root. `ThreadContext::end_of_thread` relies on
  the same mutex to tell a shared tree.
- **Its own lock.** The global cache is always shared, so it needs a mutex of its own, taken for creating, loading and
  evicting an object. The rule in `btraitable_processor.h` holds here too: never wait for a mutex while holding the GIL.
  A lazy load runs Python, so two threads can otherwise load the same object at once.
- **Where values live.** As today: what an object is created or loaded with is on its origin cache, now shared by all threads;
  what is set or computed later is in the current cache. Two consequences:
  - A thread's default cache is now a child of the origin, not the origin itself. So a value set on a `Ccy` off-graph in the
    main thread is seen by that thread only, until the object is saved and loaded elsewhere. A scope that works on the
    global cache itself is pending decision 1, and not needed here.
  - A child cache imports a parent's value by deep copy (`XCache::find_or_create_node`). Each thread and graph then has its own
    copy of, say, a calendar's days. Graphs do this today; measure it before changing anything.
- **`EVAL_ONCE` on a global class** is kept on the global cache, so it's computed once per process, in whatever graph reads it
  first. A value read from a bumped quote would stick. Phase 1 leaves it so; phase 1.5 removes it, for every class.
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

- A global object made inside a graph, a scenario and another thread is usable after each of them, and from the main thread.
- Inside a root, a global object is the root's own. After it, the outer one is unchanged, and a handle to the root's raises.
- Nested roots. A root entered twice. A root's shared processor entered from another thread: global objects made there are
  the root's.
- Two threads asking for the same unloaded global object get one object, loaded once.
- Sharing a graph between two threads doesn't block a third thread that only uses global objects.
- A value set on a global object inside a graph isn't seen outside it; a stored value is seen by all threads.
- A global object that refers to a non-global one, stored and given at creation (open issue 1): what happens, in each scope.
- The fin-base, xxcommon and xx-fin-domain suites with the classes marked and the graph workarounds removed.

## Phase 1.5: an `EVAL_ONCE` getter runs in its object's origin cache

A general fix to `EVAL_ONCE`, not related to the global cache: it changes every `EVAL_ONCE` trait, of any class. So it is
not part of phase 1, and has its own tests, `CHANGELOG.md` entry and kernel wheel. It comes right after phase 1 because it
removes the caveat phase 1 leaves ("`EVAL_ONCE` on a global class", item 2). Nothing in phase 2 depends on it.

- **Today.** `EvalOnceProc::get_value_off_graph` keeps the node in the object's origin cache, but runs the getter under the
  current processor. So the getter reads the values of whichever graph or scenario reads the trait first, and what it
  makes or loads is in that scope's cache: the kept value may hold an object that dies with the scope.
- **The change.** Both overloads run the getter under a processor on the origin cache
  (`create_with_cache(origin_cache(), flags)`), as a lazy load does. Setting and invalidating stay refused.
- **For a global class** the getter then runs on the global cache: once per process, or once per root, and it sees no
  graph's or scenario's values.
- **What changes for the others.** A getter no longer sees a value set in the scope it is read in, only what the origin
  cache has. It also runs on its own exec stack: what it reads is no longer recorded as a dependency of the getter that
  read the trait (today it is, needlessly: the value never changes).
- **To check first: every `EVAL_ONCE` trait.** In `core_10x/traitable.py`: `VaultUser.sec_keys`, and
  `VaultResourceAccessor.last_updated`, `user` and `resource`. `xx_fin`, `xxcommon`, `infra_10x` and `ui_10x` have none.
  xx-fin-domain is not checked yet.

### Tests for phase 1.5

- An `EVAL_ONCE` getter first read inside a graph and inside a scenario, on an object made outside: it sees the outer
  values, not the ones set in the scope, and what it returns is usable after the scope.
- The same on an object made in the graph: the graph is its origin cache, so the values it sees don't change.
- On a global class: first read in a graph, a scenario and another thread, the getter runs once, and the value is the same
  everywhere. Inside a root, once more.
- A getter that raises leaves the trait unset: the next read runs it again.
- The existing `core_10x/unit_tests/test_eval_once.py`, unchanged.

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

- A `@cache` function returning a global object, first called inside a graph, a scenario and another thread, works everywhere
  afterwards. The same for a tuple and a set holding them.
- Inside a root, the memo is the root's own, and is gone after it. A non-traitable memo made inside a root is still there after
  it, and isn't computed again.
- `@cache` returning a non-global traitable, alone or in a container, raises.
- `@cache` itself: the existing `core_10x/unit_tests/test_global_cache.py`, unchanged, against the kernel version.

## Order of work

1. Kernel: `GlobalCache`, the parent of thread default caches and of roots, `m_root`, the lock, the class flag's new name.
2. Core: the parameter, `existing_instances_by_filter`, test isolation.
3. fin-base, xxcommon and core: mark the classes. xx-fin-domain: remove the graph workarounds.
4. Phase 1.5: the check of every `EVAL_ONCE` trait, then `EvalOnceProc` in the kernel.
5. Phase 2: `@cache` in the kernel, the audit, the remaining workarounds.

Steps 1, 4 and 5 each need a new kernel wheel. xx-fin-domain takes the kernel from PyPI (`py10x-kernel >=0.4.1rc6,<0.4.1rc7`
in `pyproject.toml` here), so its part of step 3 waits for that release, or uses a local kernel build.

## Decisions

**Agreed**

- The global cache is found through the processor's default cache, not a per-thread stack.
- A root gets its own global cache from the start. Phase 2 is everything that comes with moving `@cache` to C++.
- The `EVAL_ONCE` getter change is not part of phase 1: it is phase 1.5, on its own (2026-12-19).
- `VaultUser` is global.
- `f.value` and `f.cache` are settled with the move of `@cache` to C++.
- A memoized value is looked into for traitables by a recursive check of containers (item 6). Not taken: a declaration
  on the function (`@cache(traitables = True)`) or its return annotation.

**Pending, not needed for this plan**

1. **A scope that works on the global cache itself** (`GLOBAL_CACHE()`, like `DEFAULT_CACHE()`): what is made, set or saved in
   it is on the global cache, whatever the current scope is.
   - Use case: **ingesting a quotable inside a scenario.** A quote that is missing is ingested and saved when pricing asks for
     it, which may be inside a scenario. It should outlive the scenario, and be the same object for everyone. Today it is made
     in the scenario's cache, and `save()` is refused there ("only a ScenarioResult may be saved inside a Scenario").
   - Use case: editing a global object for all threads, e.g. a new holiday in a calendar.

**Open issue, to be discussed next**

1. **What may a global object refer to?**
   - The plan had a check at class definition: a kept trait (stored, `ID` / `ID_LIKE`, `EVAL_ONCE`) of a global class must be of
     a global class. Withdrawn.
   - **The rule to check instead: a reference is fine if the object it refers to is in the same scope as the value that holds
     it,** or in one above. A stored reference is loaded with its holder, in the holder's origin cache (`BTraitable` loads under
     `create_with_cache(origin_cache())`), so what it refers to is made on the global cache too, whatever its class.
   - **Explained and fixed: `Ccy` without `Calendar`** (21 fin-base tests, "set/invalidate during get"). The rule held, but
     isn't enough: it says where one reference may point, not that an object has one home.
     - Cause: the same calendar had two lazy references, one in the graph (from market conventions) and one made later in
       the default cache (from the `Ccy`). Each had its own "load required" flag, so it was loaded twice, and the second
       load set a value under a running getter. It needed no class flag, root or thread, only the order of the reads.
       Detail: `docs/default_cache_ccy_investigation.md` in xx-fin-domain (untracked there, written before the fix).
     - Fix, kernel commit `e5000734`: a reference still to load moves to the cache above that came to know the object
       (`BTraitable::lazy_load_flags`), and `XCache::find_origin_cache` skips an entry still to load when a cache above has
       one. The object is loaded once, in the upper cache, in either order.
     - Shown: `core_10x/unit_tests/test_lazy_ref_double_load.py` (5 tests): one load, into the default
       cache, when only the holder is `default_cache`; an object made by ID in the graph is the one above; `_replace` on it
       from the graph is refused. With `Ccy` and `CcyCross` flagged and `Calendar` not, the fin-base and xxcommon suites pass
       on a local kernel build (653 passed, 2026-12-18).
     - So a stored reference from a global object to a non-global class is no longer a reason for a class-level check.
   - **To discuss next, with a provisional decision for each:**
     - **A value given at creation or set later,** e.g. `CcyCross(base_ccy = ccy)` with a `ccy` made in an ON_GRAPH scope. After the
       scope exits, reading the trait fails with "object not usable". Provisional: a user error, with no check. If it bites, a
       check in debug mode when a value is set: its origin cache must be the holder's or one above (for a container, each
       traitable in it, as `XCache::holds` walks them).
       `CcyCross` without `Ccy` failed on a `Ccy` that died with its graph. Not investigated; it reads like this case.
     - **An `EVAL_ONCE` getter that returns an object of the graph it runs in.** Provisional: run the getter in the origin
       cache. It is a general fix to `EVAL_ONCE`, not related to the global cache, so it is its own phase: see phase 1.5.
       Until then it behaves as today, on a global class as on any other.
   - **Still open:**
     - The fix is tested with one thread, no `create_root()`, and the default cache as the cache above. To test in phase 1,
       when the cache above is the global cache:
       - two threads, each with a reference still to load in its own default cache or graph, and one in the global cache:
         one load, into the global cache, under its lock (item 2);
       - the same inside a root: the load goes into the root's global cache, not the process one;
       - a reference made before a root and read inside it, and the reverse.
     - The object is now loaded into the upper cache though its class isn't global, and stays there. For the global cache
       that means objects of any class reached from a global one are never freed (item 2, "Memory").
   - The class-level check stays withdrawn.
