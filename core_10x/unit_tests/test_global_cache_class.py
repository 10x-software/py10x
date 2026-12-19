"""Classes with `global_cache = True`: their objects are made and loaded on the global cache, above every scope.

Threads are in `test_threads.py`, and one object referenced from two caches in `test_lazy_ref_double_load.py`.
The plan is docs/global_cache_plan.md.
"""

import pytest
from core_10x.exec_control import BTP, GRAPH_ON
from core_10x.scenario import Scenario
from core_10x.trait_filter import f
from core_10x.traitable import RT, T, Traitable
from core_10x.ts_store import TsStore
from core_10x.xnone import XNone


class Global(Traitable, global_cache = True):
    name: str   = RT(T.ID)
    v: int      = RT()


class Local(Traitable):
    name: str   = RT(T.ID)
    v: int      = RT()


class Holder(Traitable, global_cache = True):
    name: str       = RT(T.ID)
    local: Local    = RT()


class StoredLocal(Traitable):
    name: str   = T(T.ID)
    v: int      = T()


class StoredGlobal(Traitable, global_cache = True):
    name: str           = T(T.ID)
    v: int              = T()
    local: StoredLocal  = T()


@pytest.fixture
def stored():
    """In a store: a StoredGlobal 'stored' that refers to a StoredLocal, both saved from a root, so neither is in memory."""
    with TsStore.instance_from_uri('duckdb://'):
        with BTP.create_root():
            local = StoredLocal(name = 'stored', v = 7, _replace = True)
            StoredGlobal(name = 'stored', v = 5, local = local, _replace = True).save().throw()

        yield 'stored'


@pytest.mark.parametrize('scope', [GRAPH_ON, Scenario], ids = ['graph', 'scenario'])
def test_an_object_made_inside_a_scope_is_usable_after_it(scope):
    with scope():
        made    = Global(name = 'made', v = 1, _replace = True)
        local   = Local(name = 'made', v = 1, _replace = True)

    assert made.v == 1
    assert Global(name = 'made').v == 1
    with pytest.raises(RuntimeError, match = 'origin cache is not reachable'):
        _ = local.v


def test_a_value_set_inside_a_scope_stays_in_it():
    obj = Global(name = 'set', v = 1, _replace = True)
    with GRAPH_ON():
        obj.v = 2
        assert obj.v == 2

    assert obj.v == 1


def test_off_graph_too_a_global_object_is_below_its_own_scope():
    """No scope is the global cache: the default cache is below it, as a graph is below the default cache."""
    obj = Global(name = 'below', v = 1, _replace = True)
    assert not obj.is_set(Global.trait('v'))    #-- what was set in this scope: v was set where the object was made
    obj.v = 2
    assert obj.is_set(Global.trait('v'))
    with pytest.raises(ValueError, match = 'only in the scope that made it'):
        obj.evict_from_cache()


def test_a_root_has_global_objects_of_its_own():
    outer           = Global(name = 'root', v = 1, _replace = True)
    process_cache   = BTP.current().global_cache()
    with BTP.create_root() as root:
        assert root.global_cache() is not process_cache
        with pytest.raises(RuntimeError, match = 'origin cache is not reachable'):
            _ = outer.v

        assert Global(name = 'root').v is XNone     #-- the root's own object: it knows nothing of the outer one
        inner = Global(name = 'root', v = 2, _replace = True)
        with GRAPH_ON():
            assert inner.v == 2

    assert outer.v == 1
    assert Global(name = 'root').v == 1
    with pytest.raises(RuntimeError, match = 'origin cache is not reachable'):
        _ = inner.v


def test_nested_roots_and_a_root_entered_twice():
    root = BTP.create_root()
    with root:
        Global(name = 'nested', v = 1, _replace = True)
        with BTP.create_root():
            assert Global(name = 'nested').v is XNone
            Global(name = 'nested', v = 2, _replace = True)

        assert Global(name = 'nested').v == 1

    assert Global(name = 'nested').v is XNone
    with root:
        assert Global(name = 'nested').v == 1


def test_an_object_loaded_inside_a_graph_is_usable_after_it(stored):
    with GRAPH_ON():
        loaded = StoredGlobal(name = stored)
        assert loaded.v == 5

    assert loaded.v == 5
    assert loaded._rev == 1


@pytest.mark.parametrize(
    'find',
    [
        lambda: StoredGlobal.existing_instance(name = 'stored'),
        lambda: StoredGlobal.load_many()[0],
        lambda: StoredGlobal.load(StoredGlobal(name = 'stored').id()),
        lambda: StoredGlobal.existing_instances_by_filter(f(v = 5))[0],
    ],
    ids = ['existing_instance', 'load_many', 'load', 'existing_instances_by_filter'],
)
def test_an_object_found_inside_a_graph_is_usable_after_it(stored, find):
    with GRAPH_ON():
        found = find()
        assert found.v == 5

    assert found.v == 5
    assert StoredGlobal(name = stored).v == 5


def test_a_stored_reference_is_loaded_into_its_holders_cache(stored):
    """Open issue 1 of the plan: what a global object refers to is loaded with it, so it is on the global cache too."""
    with GRAPH_ON():
        holder = StoredGlobal(name = stored)
        assert holder.local.v == 7

    assert holder.local.v == 7


def test_an_object_of_a_graph_given_to_a_global_one_ends_with_the_graph():
    """Open issue 1 of the plan: a user error, with no check."""
    with GRAPH_ON():
        holder = Holder(name = 'given', local = Local(name = 'given', v = 1, _replace = True), _replace = True)
        assert holder.local.v == 1

    with pytest.raises(RuntimeError, match = 'origin cache is not reachable'):
        _ = holder.local.v

