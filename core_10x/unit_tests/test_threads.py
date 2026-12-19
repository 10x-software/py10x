"""Threads in one processor: share() / get_shared(), its lock, the Guard and the per-thread default cache (docs/threads).

At the end, the global cache, which every thread shares (docs/global_cache_plan.md).
"""
import threading
import time
from collections import Counter

import pytest

from core_10x.exec_control import BTP, GRAPH_ON, UPWARD_DEPS_OFF, BtpSharingError
from core_10x.traitable import RT, T, Traitable
from core_10x.traitable_id import ID
from core_10x.xnone import XNone

TIMEOUT = 10    #-- every join() has one: a deadlock fails the test instead of hanging it
CALLS   = Counter()


class Shared(Traitable):
    name: str       = RT(T.ID)
    x: int          = RT(1)
    doubled: int    = RT()

    def doubled_get(self) -> int:
        CALLS[self.name] += 1
        return self.x * 2


class Pair(Traitable):
    name: str   = RT(T.ID)
    a_in: int   = RT(1)
    b_in: int   = RT(10)
    a_out: int  = RT()
    b_out: int  = RT()

    def a_out_get(self) -> int:
        CALLS['a_out'] += 1
        ORDER.append('a starts')
        A_INSIDE.set()
        time.sleep(0.2)     #-- B's thread gets the GIL and tries to compute meanwhile
        ORDER.append('a ends')
        return self.a_in + 1

    def b_out_get(self) -> int:
        CALLS['b_out'] += 1
        ORDER.append('b starts')
        time.sleep(0.2)
        ORDER.append('b ends')
        return self.b_in + 1


class Slow(Traitable):
    name: str   = RT(T.ID)
    value: int  = RT()

    def value_get(self) -> int:
        CALLS[self.name] += 1
        SLOW_INSIDE.set()
        time.sleep(0.2)
        return 42


class AfterBlock(Traitable):
    name: str   = RT(T.ID)
    b_in: int   = RT(10)
    b_out: int  = RT()

    def b_out_get(self) -> int:
        CALLS[self.name] += 1
        BLOCK_ORDER.append('b starts')
        time.sleep(0.4)     #-- still inside when A closes its block, if B did not wait for it
        BLOCK_ORDER.append('b ends')
        return self.b_in + 1


class Stored(Traitable):
    name: str   = T(T.ID)
    price: int  = T()

    @classmethod
    def load_data(cls, id: ID) -> dict | None:
        CALLS[id.value] += 1
        LOAD_INSIDE.set()
        time.sleep(0.2)     #-- B's thread gets the GIL and tries to read meanwhile
        return super().load_data(id)


class StoredGlobal(Stored, global_cache = True): ...


class Global(Traitable, global_cache = True):
    name: str   = RT(T.ID)
    x: int      = RT()


class Busy(Traitable):
    name: str   = RT(T.ID)
    value: int  = RT()

    def value_get(self) -> int:
        BUSY_INSIDE.set()
        assert GLOBAL_READ.wait(TIMEOUT)    #-- keeps the graph's lock until the other thread has read its global object
        return 1


class Tracked:
    def __del__(self):
        RELEASED.set()


class Holder(Traitable):
    name: str       = RT(T.ID)
    payload: list   = RT()


A_INSIDE    = threading.Event()
ORDER       = []
SLOW_INSIDE = threading.Event()
BLOCK_OPEN  = threading.Event()
BLOCK_ORDER = []
LOAD_INSIDE = threading.Event()
RELEASED    = threading.Event()
BUSY_INSIDE = threading.Event()
GLOBAL_READ = threading.Event()


def run_in_threads(*fs) -> list:
    """Runs each f in a thread of its own, all at once; returns their results, or raises the first exception here."""
    outcomes = [{} for _ in fs]

    def run(f, outcome):
        try:
            outcome['result'] = f()
        except Exception as e:  # noqa: BLE001
            outcome['error'] = e

    threads = [threading.Thread(target = run, args = (f, outcome), daemon = True) for f, outcome in zip(fs, outcomes, strict = True)]
    for thread in threads:
        thread.start()

    for thread in threads:
        thread.join(TIMEOUT)
        assert not thread.is_alive(), 'deadlock'

    for outcome in outcomes:
        if 'error' in outcome:
            raise outcome['error']

    return [outcome['result'] for outcome in outcomes]


def run_in_thread(f):
    """Returns f's result in a new thread, or raises its exception here."""
    return run_in_threads(f)[0]


def test_a_worker_sees_the_values_computed_in_the_shared_graph():
    graph = GRAPH_ON(share = 'test_threads.sees')
    with graph:
        obj = Shared(name = 'sees')
        assert obj.doubled == 2

    def read():
        with BTP.get_shared('test_threads.sees'):
            return obj.doubled

    assert run_in_thread(read) == 2
    assert CALLS['sees'] == 1


def test_a_shared_name_is_unique_and_must_exist():
    graph = GRAPH_ON(share = 'test_threads.unique')
    graph.share('test_threads.unique')
    with pytest.raises(BtpSharingError, match = 'Another processor is already shared'):
        GRAPH_ON(share = 'test_threads.unique')

    with pytest.raises(KeyError, match = 'No processor is shared'):
        BTP.get_shared('test_threads.unknown')


def test_an_unshared_name_is_free_and_a_worker_keeps_the_processor():
    with GRAPH_ON(share = 'test_threads.unshare'):     #-- no variable: after the block, only the registry holds the processor
        obj = Shared(name = 'unshare')
        assert obj.doubled == 2

    inside      = threading.Event()
    unshared    = threading.Event()

    def keep_working():
        with BTP.get_shared('test_threads.unshare'):
            inside.set()
            assert unshared.wait(TIMEOUT)
            return obj.doubled

    def unshare():
        assert inside.wait(TIMEOUT)
        BTP.unshare('test_threads.unshare')
        unshared.set()

    assert run_in_threads(keep_working, unshare) == [2, None]
    assert CALLS['unshare'] == 1      #-- the worker read the processor's cache, not a new one

    with pytest.raises(KeyError, match = 'No processor is shared'):
        BTP.get_shared('test_threads.unshare')

    with pytest.raises(KeyError, match = 'No processor is shared'):
        BTP.unshare('test_threads.unshare')

    GRAPH_ON(share = 'test_threads.unshare')
    BTP.unshare('test_threads.unshare')


def test_only_the_creator_and_get_shared_callers_enter_a_processor():
    graph = GRAPH_ON(share = 'test_threads.guard')

    def enter_directly():
        with graph:
            pass

    def enter_shared():
        with BTP.get_shared('test_threads.guard'):
            pass

    with pytest.raises(ValueError, match = 'belongs to another thread'):
        run_in_thread(enter_directly)

    run_in_thread(enter_shared)
    enter_directly()


def test_two_threads_compute_in_one_graph_without_false_dependencies():
    graph = GRAPH_ON(share = 'test_threads.pair')
    with graph:
        pair = Pair(name = 'pair')

    def compute_a():
        with BTP.get_shared('test_threads.pair'):
            return pair.a_out

    def compute_b():
        assert A_INSIDE.wait(TIMEOUT)
        with BTP.get_shared('test_threads.pair'):
            return pair.b_out

    assert run_in_threads(compute_a, compute_b) == [2, 11]
    assert ORDER == ['a starts', 'a ends', 'b starts', 'b ends']     #-- B waited for the lock

    with graph:
        pair.b_in = 20
        assert pair.a_out == 2
        assert pair.b_out == 21
        pair.a_in = 2
        assert pair.a_out == 3

    assert CALLS['a_out'] == 2
    assert CALLS['b_out'] == 2


def test_two_threads_reading_one_trait_run_its_getter_once():
    graph = GRAPH_ON(share = 'test_threads.slow')
    with graph:
        slow = Slow(name = 'slow')

    def read_first():
        with BTP.get_shared('test_threads.slow'):
            return slow.value

    def read_second():
        assert SLOW_INSIDE.wait(TIMEOUT)
        with BTP.get_shared('test_threads.slow'):
            return slow.value

    assert run_in_threads(read_first, read_second) == [42, 42]
    assert CALLS['slow'] == 1


def test_an_upward_deps_off_block_in_one_thread_holds_off_another():
    graph = GRAPH_ON(share = 'test_threads.after')
    with graph:
        after = AfterBlock(name = 'after')

    def open_block():
        with BTP.get_shared('test_threads.after'), UPWARD_DEPS_OFF():
            BLOCK_ORDER.append('block opens')
            BLOCK_OPEN.set()
            time.sleep(0.2)
            BLOCK_ORDER.append('block closes')

    def compute():
        assert BLOCK_OPEN.wait(TIMEOUT)
        with BTP.get_shared('test_threads.after'):
            return after.b_out

    assert run_in_threads(open_block, compute) == [None, 11]
    assert BLOCK_ORDER == ['block opens', 'block closes', 'b starts', 'b ends']

    with graph:
        after.b_in = 20
        assert after.b_out == 21

    assert CALLS['after'] == 2


def test_a_lazy_load_in_one_thread_serves_another(ts_instance, request):
    name = request.node.name    #-- ts_instance runs this test once per store mode, in one process: a shared name is never freed
    with ts_instance:
        with BTP.create_root():
            Stored(name = name, price = 5, _update = True).save().throw()

        graph = GRAPH_ON(share = name)
        with graph:
            stored = Stored.existing_instance(name = name)     #-- a lazy reference: nothing is loaded yet

        CALLS[name] = 0
        LOAD_INSIDE.clear()

        def read_first():
            with BTP.get_shared(name):
                return stored.price

        def read_second():
            assert LOAD_INSIDE.wait(TIMEOUT)
            with BTP.get_shared(name):
                return stored.price

        assert run_in_threads(read_first, read_second) == [5, 5]

    assert CALLS[name] == 1


def test_a_thread_off_graph_has_its_own_default_cache():
    mine    = Shared(name = 'own')
    mine.x  = 7

    def read_its_own():
        return Shared(name = 'own').x

    def use_the_main_threads():
        return mine.x

    assert run_in_thread(read_its_own) == 1
    with pytest.raises(RuntimeError, match = 'made in another thread'):
        run_in_thread(use_the_main_threads)

    assert mine.x == 7


def test_a_threads_default_cache_is_freed_when_it_ends():
    def hold():
        Holder(name = 'held').payload = [Tracked()]
        return RELEASED.is_set()    #-- the object is gone, its value is not: the thread's default cache holds it

    assert run_in_thread(hold) is False
    assert RELEASED.is_set()


def test_a_global_object_is_usable_in_every_thread():
    mine = Global(name = 'mine', x = 7, _replace = True)
    assert run_in_thread(lambda: mine.x) == 7

    theirs = run_in_thread(lambda: Global(name = 'theirs', x = 8, _replace = True))
    assert theirs.x == 8    #-- its thread has ended, with its default cache

    mine.x = 9      #-- set after it was made: in this thread's default cache
    assert run_in_thread(lambda: mine.x) == 7
    assert mine.x == 9


def test_two_threads_load_a_global_object_once(ts_instance, request):
    name = request.node.name
    with ts_instance:
        with BTP.create_root():
            StoredGlobal(name = name, price = 5, _update = True).save().throw()

        CALLS[name] = 0
        LOAD_INSIDE.clear()

        def read_first():
            return StoredGlobal(name = name).price

        def read_second():
            assert LOAD_INSIDE.wait(TIMEOUT)
            return StoredGlobal(name = name).price     #-- not the default: it waits for the load

        assert run_in_threads(read_first, read_second) == [5, 5]

    assert CALLS[name] == 1


def test_a_shared_graph_does_not_hold_off_a_thread_that_reads_a_global_object():
    graph = GRAPH_ON(share = 'test_threads.busy')
    with graph:
        busy = Busy(name = 'busy')

    free = Global(name = 'free', x = 3, _replace = True)

    def compute():
        with BTP.get_shared('test_threads.busy'):
            return busy.value

    def read_global():
        assert BUSY_INSIDE.wait(TIMEOUT)
        value = free.x      #-- with one mutex for all that is below the global cache, it would wait for the getter: a deadlock
        GLOBAL_READ.set()
        return value

    assert run_in_threads(compute, read_global) == [1, 3]


def test_a_thread_in_a_shared_root_makes_the_roots_global_objects():
    root = BTP.create_root()
    root.share('test_threads.root')

    def make():
        with BTP.get_shared('test_threads.root'):
            return Global(name = 'in root', x = 5, _replace = True)

    made = run_in_thread(make)
    with root:
        assert made.x == 5
        assert run_in_thread(lambda: Global(name = 'in root').x) is XNone   #-- a thread started inside a root is not in it

    with pytest.raises(RuntimeError, match = 'origin cache is not reachable'):
        _ = made.x

    BTP.unshare('test_threads.root')
