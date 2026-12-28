# `core_10x` development decisions

Dated design decisions in `core_10x`: the problem, what was decided and why, and what was rejected. Newest first.
What changed for users is in [`CHANGELOG.md`](../CHANGELOG.md).

---

## 2026-12-18: A global cache for reference data (by IAP and AMD; phase 0 built, the rest planned)

**Problem.** A reference object (`Ccy`, `CcyCross`, `Calendar`) belongs to the cache it was first made in, while `@cache`
keeps it for the life of the process: made in a scope that does not share its parent's cache (`GRAPH_ON()`,
`GRAPH_OFF()`, `INTERACTIVE()`, a `Scenario`) or in a `create_root()`, it is unusable after it.
`default_cache = True` puts it on the default cache of one root and thread only. The plan, a phase of prep and two
phases, is [`docs/global_cache_plan.md`](../docs/global_cache_plan.md); its "Decisions" section has the detail of what
follows.

**Decided 2026-12-20, phase 0: prep.** What doesn't need the global cache comes first: the existing issues found while
prototyping phase 1, the parameter's new name, and the `EVAL_ONCE` getter change. As built:

- Four existing issues are fixed. A load holds the mutex of the object's origin cache (`XCache::mutex()`), taken before
  `LOAD_REQUIRED` is read. `load()` and `load_many()` load an object that is still to load in its origin cache.
  `existing_instance()` sets the ID values of its lookup in the origin cache. `id_trait_values()` and `morph()` read an
  object's ID traits as a read does, in the caches above too.
- A class parameter `global_cache = True` replaces `default_cache = True`, with no alias. In phase 0 it is the name only:
  the objects stay on the default cache.
- An `EVAL_ONCE` getter runs in its object's origin cache. This is a general fix to `EVAL_ONCE`, not related to the global
  cache: before, the getter ran under the processor that read the trait first, so its value could hold an object of that
  scope.

**Planned in phase 0, not built.** One function fills an object from what the store returned, for the lazy load,
`reload()`, `load()` and `load_many()`. It is given the cache to fill and holds that cache's `XCache::mutex()`: the
origin cache for an object still to load, the current cache for a refresh. The revision is set before the traits.

**Decided for phase 0 by IAP, 2026-12-24 and 2026-12-28, and built.** One definition of the node a read uses, for each
kind of get (the plan's 0i). Off the graph a node is used only if it is set: the first node that is set or invalid, from
the current cache up, and one computed on the graph is passed over. On the graph a cache's own node is used whatever its
state, otherwise the first node above that is set or invalid. The get and `find_node`, which `is_set()`, `is_valid()` and
`id_trait_values()` use, take the same one. No test of a trait's flag in a get, and no read changes.

- `is_valid()` follows the get where the two differed: off the graph on a graph cache (`DEFAULT_CACHE()` in a root made
  on the graph) it is false for a trait computed on the graph, as a read there computes it again.
- Rejected: the cache's own node whatever its state, off the graph too. `get_revision()` in a scope on the graph that
  had read `_rev` before the object had a revision would give that scope's 0, and a save from it would be refused.
- Open: in such a `DEFAULT_CACHE()`, `invalidate_value()` leaves what was computed from the trait on the graph valid.

**Decided for phase 0 by IAP and AMD, 2026-12-21, and built.** `is_set()` below an object's scope was a bug: it looked
in the current cache only, and an imported node didn't count as set, so in a scope with its own cache it was false for
an object made above it. It now looks up as a get does, through the trait's processor (an `EVAL_ONCE` trait in its
origin cache), and so does `is_valid()`; a value set above, imported when it is read here, counts as set, and
`export_nodes()` skips such a node. The ID check asks `is_set()`, so an ID trait can no longer be changed below its
object's scope. Both load a lazy reference first, as a read does, so an ID trait can't be changed before its object is
loaded either. A scope below one on the graph now sees a value as that scope does, changed in place there included: it
follows from the `is_set()` fix.

**Decided for phase 0 by IAP, 2026-12-21, and built.** `is_set()` takes a trait name, as `is_valid()` does, and a new
`is_trait_set()` takes a trait, as `is_trait_valid()` does. Every `is_set(trait)` changed.

**Proposed for phase 0 by IAP and AMD, 2026-12-21, not built.** A mutex on every cache, in place of the one kept at the
top cache (`m_root`), which goes away. The driver is the global cache: it is above every cache of every thread, and with
one mutex kept at the top, every read and write in every scope would lock the global cache's. `share()` makes a mutex
on the shared cache and on every cache above it. The operations that take `ProcLock` today hold their own cache's mutex,
and a lookup in the caches above takes each one's mutex for the lookup only. Scopes below a shared one also stop taking
turns.

- Decided 2026-12-21: no read-write mutex, a plain recursive one. A node lookup doesn't switch to Python code, so under
  the GIL no two lookups can run at once.
- Decided 2026-12-21: the mutexes above are taken for the lookup only. Held for the whole operation, they would make the
  scopes below a shared one take turns again. A getter below a shared scope may then see the caches above at two
  different moments.
- Deferred 2026-12-22, by IAP and AMD: refusing a lock when the thread holds the mutex of a cache and asks for one of a
  cache that is not above it, e.g. by entering another shared processor inside a getter. It deadlocks today already,
  between two threads that each enter the other's shared graph. First, the uses of shared processors are sorted into
  supported and unsupported ones (the plan's 0h).

**Decided 2026-12-22, by IAP and AMD.**

- No `GLOBAL_CACHE()` scope, to work on the global cache itself (the plan's pending decision 1). Global objects are like
  constants of the process: changing one for every thread is not allowed. The global cache is only written implicitly,
  by the nodes of `global_cache` objects, and a scope on it would take its mutex before those of the caches below, the
  reverse of the order phase 1 needs. `evict_from_cache()` is refused for them in every scope. Ingesting a quote inside
  a scenario is not a use case for it: decided, it is not to be done.
- `READ_ONLY` traits on a `global_cache` class are allowed, with no check of their own (the plan's open issue 3). The
  global cache is written only by a constructor and by a load, and `READ_ONLY` holds in both: a constructor given a
  value for it fails unless the trait has a setter, and a load leaves it to its getter. Below the global cache a what-if
  value is allowed, as below any object's own scope.

**Open, to be discussed.** The plan's open issue 4 has the detail.

- A handle made in a scope that has read an object of the scope above belongs to that scope, not to the one the object
  lives in. So `evict_from_cache()` on it is accepted, and it is not usable after its scope.

**Decided, phase 1: the global cache.**

- One global cache per process, above every thread's default cache, for the classes marked `global_cache = True`.
- The global cache is found through the processor's default cache (its parent).
- `create_root()` gets its own, fresh global cache from the start, freed with the root.
- `VaultUser` is global, with `Calendar`, `Ccy` and `CcyCross`.

**Decided, phase 2: `@cache` in C++.**

- `@cache` moves to the kernel and keeps its values in the current processor's global cache, so a memoized object and
  its memo have the same lifetime. `core_10x/global_cache.py` re-exports it: its uses don't change.
- The global cache has two dicts of memos: one for values that are or hold a traitable, one for the rest.
- Which dict is decided from the value, by a recursive check of containers, once per memo, when the value is first
  computed. Not from a declaration on the function or its return annotation.
- A traitable of a class that isn't global can't be memoized: `TypeError`.
- A root's global cache has its own traitable memos, gone with the root, and shares the rest with the process global
  cache.
- A look-up goes to the shared dict first. For a memo whose value is or holds a traitable, the shared dict has a
  special value that says: look in the current global cache's traitable dict.
- A `@cache` function is expected to return the same value in every root. The per-root dict is there only so that a
  memoized traitable is valid in its root. A function that returns an empty list in one root and traitables in another
  is a user error, not checked: the first value's kind stands for all roots.
- `f.clear()` clears the function's memos in both dicts: the current global cache's traitable dict and the shared one.

**To discuss next, with a provisional decision.** A global object lives as long as the process, so it must not hold an
object that dies with a scope. One way of doing it is left:

- **A value given to it at creation or set on it later:** `CcyCross(base_ccy = ccy)`, where `ccy` isn't global and was
  made in a scope that does not share its parent's cache. After that scope exits, reading the trait fails with "object not usable".
  Provisional: a user error, with no check. If it bites, a check in debug mode when a value is set: the value's origin
  cache must be the holder's or one above (for a container, each traitable in it).

---

## 2026-12-18: The class of an ID trait's value in the ID (by IAP and AMD)

**Problem.** A traitable's ID has one part per ID trait: what the trait's `to_id` gives for its value. For a trait of
a `Nucleus` class (a traitable, an `RDate`) that part was the value's own ID without its class, though `serialize`
records the class of a value that is an instance of a subclass of the trait's class. Two objects whose ID values
differed only by class got the same ID and were one object: e.g. one for a `CcyForward` and one for a
`CcyForwardFunded` with the same ID, in a trait declared as `FinInstrument`. For an `Any` trait the part was
`str(value)`, so `1`, `'1'` and a traitable with the ID `1` gave the same ID.

**Decided.** If two values serialize differently, their ID parts differ.

- `nucleus_trait` holds the rule, for the ID and for serialization. `value_class_id` decides when a value has its
  class: when it isn't of the trait's own class. `to_id` and `serialize` both ask it. It is there, not on
  `traitable_trait`, for that parity; no non-traitable case is known where it matters.
- `nucleus_trait.join_class_id` writes `<class id>~<ID>` and escapes `%`, `~` and `^` in the ID, for an ID part and
  for a traitable's reference (`_pack_xref`). Without the escaping, a value of the trait's own class can give a
  subclass value's part: where `of` is the only ID trait of `Neg`, `Neg(of = SubNeg(...))` has that `SubNeg`'s part
  as its own ID.
- An `Any` trait may not be an ID trait: the class fails at definition (`any_trait.check_integrity`). An `ID_LIKE`
  one is not in the ID and is allowed.

**Rejected.**

- The class in every `Any` ID part (`builtins/int~1`), with the ID that an ID trait of the value's class writes:
  written first, then dropped. No real use case exists, and one that comes up can use an `ID_LIKE` `Any` trait with
  an ID trait whose getter extracts the proper ID from it.


**Consequences.** Stored IDs change for an ID trait of a `Nucleus` class, in practice a traitable, that holds a
subclass instance or a value whose own ID has `%`, `~` or `^`. In `xxcommon`, `xx_fin` and the downstream finance
packages no stored data has the first; stored IDs were not searched for those characters. No class there declares an
`Any` ID trait. The class that goes into an ID needs a stable class id for the object to be constructed: not one
from `__main__`, a function or `runtime()`.
Tests: "The class of a value in its ID part" in [`unit_tests/test_traitable_id.py`](unit_tests/test_traitable_id.py).
