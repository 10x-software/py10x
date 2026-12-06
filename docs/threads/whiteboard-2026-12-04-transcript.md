# Threads in core_10x: whiteboard of 2026-12-04 (transcript)

Conventions: *(italics in parentheses)* = layout on the board; `[?]` = reading unsure; `[note: …]` = meaning confirmed by AMD after the transcription.

Photo: `10x-threads.jpeg` (06:32).

---

*(top, black, three bullets)*

- core_10x may create `GRAPH_ON()`   `# - this thread only`
- as-of : for any thread that may read Traitables
- dynamic import from a diff thread during code instrumentation for AadcExec ✓

*(middle, purple; a bracket labeled "proc" joins the first two lines)*

```
BTraitableProcessor::share(name)        //
BTraitableProcessor::get_shared(name)   // static
```

```
BTP.share(name)        # current() and register by name + mutex

with BTP.get_shared(name) as graph:
    |
    |
```

*(a long vertical line under the `with` line: the body of the block)*

*(right, red, three starred lines)*

- Def cache must be per thread
- Guard to check that py has 1 thread
- 10x Thread *(underlined)*

*(Decorations, not content: a cat's face in a heart and a bear on a tree, top right; a pinned print labeled "Clumsy", bottom right.)*

---

## Follow-up of 2026-12-05 (AMD and Claude)

### What the board meant (AMD's recollection, "still messy")

What "py has 1 thread" meant exactly is not remembered (to ask IAP); the Guard was to check and throw if there is more than one thread.

- A Processor (or its cache) may not have more than one thread.
- `get_shared(name)` not only grabs a shared Processor by name: it also appends the calling thread's id to the Processor's list of threads using it.
- The Processor gets a protected member: a pointer to a mutex, null by default. `share()` creates the mutex, and every relevant Processor method locks it in its first line, blocking other threads, if any.

### The GIL issue

The lock is taken in a Processor method such as `get_trait_value` and held while the getter's Python code runs. Together with the GIL, that makes two locks taken in opposite order.

- **The GIL.** Only the thread holding it runs Python code. Python moves it to another thread (every 5 ms by default) only while the current thread runs Python code. C++ code called from Python keeps the GIL until it returns, unless it releases it explicitly: the kernel never does.
- **The Processor mutex.** A thread waiting for it sleeps until it is free.

The deadlock:

1. Thread A reads `portfolio.price`: the kernel locks the mutex and calls the Python getter. A holds both the GIL and the mutex.
2. In the getter, A's 5 ms run out and Python gives the GIL to thread B. A still holds the mutex and waits for the GIL.
3. B reads `trade.qty` and enters the kernel, which tries to lock the mutex. A holds it, so B sleeps, inside C++, keeping the GIL.
4. A cannot finish its getter without the GIL; B cannot go on without the mutex. Both wait forever.

The fix: B releases the GIL before it waits for the mutex (`py::gil_scoped_release` around the lock). A then gets the GIL back, finishes its getter and unlocks the mutex; B wakes up holding the mutex and takes the GIL back.

Rule: never wait for the mutex while holding the GIL.

### The mutex must be recursive

A getter enters the Processor's methods again in the same thread: the getter of `portfolio.price` reads `trade.qty` while the mutex is already locked. A plain mutex would block that thread on itself.

A `std::recursive_mutex` remembers its owner thread and counts its locks: the owner locking it again only raises the count, another thread blocks; each unlock lowers the count, and the mutex is free at 0. A `std::lock_guard` in each method keeps the locks and unlocks paired. In the example: `portfolio.price` locks (count 1), its getter's `trade.qty` locks again (count 2); when both return, the count is 0 and B can get in.

### Decisions of 2026-12-05 (AMD and Claude)

The facility is for every Processor, not only `GRAPH_ON`.

**The lock**

- The mutex is on the cache, not on the Processor as first recalled: a cache looks things up through its parents, so sharing a processor shares the caches above it too, and other threads may still use them (e.g. its creator, back in its default processor). It is a `std::recursive_mutex*` on the root cache of a tree, null by default; every cache reaches it through its root, set when it is built, so every cache of the tree, older or newer, has the same mutex. `share()` creates it, if the root has none yet.
- It is taken through `ProcLock`, on the mutex of the processor's cache: `try_lock()` first; if another thread owns the mutex, it waits with the GIL released.
- It is taken once, in the base class: each relevant method is public and non-virtual, takes the lock and calls a protected virtual one that the processor classes implement. A new processor class cannot forget the lock.
- The methods that take it:
  - values: `get_trait_value`, `set_trait_value`, `raw_set_trait_value`, `invalidate_trait_value` (two overloads each), `adjust_set_value`, `get_choices`, `get_style_sheet`;
  - cache: `is_valid`, `is_set` (two overloads each), `accept_existing`, `share_object`, `export_nodes`, `find_dependencies`;
  - `UpwardDepsOff` holds it from `begin_using()` to `end_using()`: its node stays on the processor's exec stack for the whole block.
- No lock: the static methods, accessors and flags, and `begin_using()` / `end_using()`, which touch only the calling thread's own stacks and run the Guard instead.
- Temporary processors (lazy load, `initialize`, `OriginScope`) and child processors write into the shared cache too: they lock the mutex of the cache they work on. While a processor is shared, its creator's work in the caches above it waits for the other threads too.

**Sharing**

- `proc.share(name)` is a member: any processor can be shared, the current one with `BTP.current().share(name)`.
- (2026-12-06) Every ExecControl function that creates a processor (`GRAPH_ON`, `GRAPH_OFF`, `DEBUG_ON`, …, `INTERACTIVE`) takes `share: str = None` and, if given, shares the new processor under that name: `GRAPH_ON(share = 'prices')`. A worker still calls `get_shared(name)`.
- `BTP.get_shared(name)` is static; it adds the calling thread's id to the processor's threads.
- The Guard, in `begin_using()` (and in `BTraitableProcessorSetValueTracker::begin_using()`): a thread may enter a processor only if it created it or got it through `get_shared()`.
- (2026-12-06) `share(name)` again by the processor that holds the name does nothing; by another processor it raises `BtpSharingError`, a subclass of `ValueError` defined in the kernel and imported from `core_10x.exec_control`.
- (2026-12-06) `BTP.unshare(name)` is static and frees the name: threads that already got the processor keep using it (their stacks hold it); a new `get_shared(name)` raises `KeyError`, and so does `unshare()` of an unknown name. The mutex stays on the root cache: the tree still locks, so it does not matter whether another thread is still inside. The registry's reference is dropped after the registry's lock is released: freeing a processor may run Python code, and so switch threads.

**The default cache and the end of a thread**

- The default cache is one per thread.
- Using an object whose origin cache belongs to another thread raises the existing "origin cache is not reachable" error, whose message now also tells to `share()` there and `get_shared()` here. No detection of the other thread: one message for both cases.
- No 10x Thread: the cleanup must work for any thread, however created. When the kernel creates a thread's default processor, it stores a capsule in a `threading.local`. When the thread ends, Python frees it in that thread with the GIL held (checked on Python 3.12.9), and its destructor frees the default processor and its cache and removes the thread's id from the shared processors it joined. For the main thread the capsule does nothing: its thread-local data is freed only at interpreter shutdown.

**The first change** is all of the above, in one kernel change. Later: as-of per thread (#181).

**Tests**: a new `core_10x/unit_tests/test_threads.py`, plus the whole suite. Getters call `time.sleep()` to force a GIL switch; `threading.Event` orders the steps; every `join()` has a timeout, so a deadlock fails the test instead of hanging it.

1. A worker that `get_shared()`s a graph sees the value the main thread computed; the getter is not called again.
2. `share()` of a taken name does nothing for the processor that holds it and raises `BtpSharingError` for another; `get_shared()` of an unknown name raises.
3. A worker entering a processor without `get_shared()` is stopped by the Guard; the creator and the `get_shared()` caller can enter.
4. Two threads compute in one shared graph at once: invalidating B's input leaves A's node valid (no false dependency), and the run ends (no deadlock).
5. Both threads read the same trait at once: the getter runs once.
6. A `UPWARD_DEPS_OFF` block open in A while B computes: no "Mismanaged UpwardDepsOff block", and the dependencies are right.
7. A lazy load through a child processor, with the in-memory DuckDB Traitable store (`ts_instance`): B gets the loaded value.
8. A value set off graph in one thread is not seen in another thread's default cache; using that thread's object raises the `share()` error.
9. When a thread ends, its default cache is freed: a trait value whose `__del__` records it is released before `join()` returns.
10. (2026-12-06) `unshare()` while a worker is inside the processor: the worker, now its only holder, keeps reading the values computed there; then `get_shared()` and `unshare()` of the name raise `KeyError`, and the name can be shared again.
