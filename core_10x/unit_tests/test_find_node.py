"""The node a read uses has one definition for each kind of get (docs/global_cache_plan.md, 0i): is_valid() and is_set()
ask about it without reading, and a get takes its value from it. These tests fail if the two come apart."""

from __future__ import annotations

import collections
import contextlib

import pytest
from core_10x.exec_control import BTP, CACHE_ONLY, CHANGE_MODE, DEFAULT_CACHE, GRAPH_OFF, GRAPH_ON, INTERACTIVE
from core_10x.scenario import Scenario
from core_10x.trait_definition import RT, T
from core_10x.traitable import Traitable

GETTER_VALUE = -1


class _Read(Traitable):
    name: str   = RT(T.ID)
    v: int      = RT()
    w: int      = RT()
    runs        = collections.Counter()     #-- getter runs, by trait name

    def v_get(self) -> int:
        _Read.runs['v'] += 1
        return GETTER_VALUE

    def w_get(self, n: int) -> int:
        _Read.runs['w'] += 1
        return GETTER_VALUE * n


def _read(obj: _Read) -> int:
    """A get of v in the current scope, checked against what is_valid() and is_set() said of its node before it."""
    valid, is_set   = obj.is_valid('v'), obj.is_set('v')
    runs            = _Read.runs['v']
    value           = obj.v
    getter_ran      = _Read.runs['v'] > runs

    assert getter_ran != valid, 'a get runs the getter when is_valid() is false, and only then'
    assert valid or not is_set
    if getter_ran:
        assert value == GETTER_VALUE
    return value


def _nothing(obj: _Read): ...


def _set(obj: _Read):
    obj.v = 1


def _read_only(obj: _Read):     #-- on the graph the computed value is kept, and is not for the scopes below
    _ = obj.v


def _set_and_read(obj: _Read):
    obj.v   = 1
    _       = obj.v


def _set_and_invalidated(obj: _Read):
    obj.v = 1
    obj.invalidate_value('v')


_SCOPES = [GRAPH_ON, GRAPH_OFF, INTERACTIVE, Scenario]
_STATES = [_nothing, _set, _read_only, _set_and_read, _set_and_invalidated]


def _name(arg) -> str:
    return arg.__name__.strip('_') if arg else 'default cache'


@pytest.mark.parametrize('state', _STATES, ids = _name)
@pytest.mark.parametrize('scope', _SCOPES, ids = _name)
@pytest.mark.parametrize('above', [None, GRAPH_ON, GRAPH_OFF], ids = _name)
def test_a_get_reads_the_node_is_valid_and_is_set_ask_about(above, scope, state):
    obj = _Read(name = f'{_name(above)}/{_name(scope)}/{_name(state)}', _replace = True)
    with above() if above else contextlib.nullcontext():
        state(obj)
        was_set = obj.is_set('v')
        with scope():
            assert obj.is_set('v') == was_set                           #-- a value set above is set here, read or not
            assert _read(obj) == (1 if was_set else GETTER_VALUE)       #-- the node above, or the getter
            assert obj.is_set('v') == was_set
            _read(obj)                                                  #-- this scope's own node, if the read made one

            obj.v = 2
            assert obj.is_set('v') and _read(obj) == 2

            obj.invalidate_value('v')
            assert not obj.is_set('v') and _read(obj) == GETTER_VALUE   #-- not valid here, whatever is above
            _read(obj)

        assert obj.is_set('v') == was_set


@pytest.mark.parametrize('scope', _SCOPES, ids = _name)
def test_a_get_two_scopes_below_reads_the_node_of_the_scope_between(scope):
    obj = _Read(name = f'between/{_name(scope)}', v = 1, _replace = True)
    with GRAPH_ON():
        with scope():
            assert _read(obj) == 1      #-- not read in the scope between: the one above it

        assert _read(obj) == 1
        obj.invalidate_value('v')
        with scope():
            assert not obj.is_set('v') and _read(obj) == GETTER_VALUE       #-- invalid in the scope between, set above it


@pytest.mark.parametrize('scope', _SCOPES, ids = _name)
def test_a_get_with_arguments_reads_the_node_set_above(scope):
    obj = _Read(name = f'args/{_name(scope)}', _replace = True)
    obj.set_value_with_args('w', 5, 1)
    _Read.runs['w'] = 0
    with scope():
        assert obj.w(1) == 5 and obj.w(1) == 5      #-- set above, for these arguments
        assert obj.w(2) == GETTER_VALUE * 2
        assert _Read.runs['w'] == 1

        obj.invalidate_value_with_args('w', 1)
        assert obj.w(1) == GETTER_VALUE         #-- invalid here, still set above

    assert obj.w(1) == 5


def test_off_the_graph_a_node_computed_on_the_graph_is_not_used():
    """Off the graph a node is used only if it is set. An off-graph processor meets a computed one on a graph cache."""
    with GRAPH_ON(), BTP.create_root():     #-- a root made on the graph: its default cache is a graph cache
        obj = _Read(name = 'root on the graph', _replace = True)
        assert _read(obj) == GETTER_VALUE and obj.is_valid('v')     #-- computed on the graph, and kept

        with DEFAULT_CACHE():               #-- off the graph, on that cache
            assert not obj.is_valid('v')
            _read(obj)
            with CHANGE_MODE(debug = 1):
                assert not obj.is_valid('v')
                _read(obj)

        runs = _Read.runs['v']
        assert obj.is_valid('v') and _read(obj) == GETTER_VALUE     #-- on the graph it is still there
        assert _Read.runs['v'] == runs


class _Stored(Traitable):
    name: str   = T(T.ID)
    v: int      = T()


def test_get_revision_does_not_use_a_revision_computed_on_the_graph():
    """get_revision() is an off-graph read in every scope: what a scope on the graph computed for _rev, before the object
    had a revision, is passed over."""
    with BTP.create_root(), CACHE_ONLY():
        obj = _Stored(name = 'rev', v = 1, _replace = True)
        with GRAPH_ON():
            assert obj._rev == 0 and not obj.is_set('_rev')     #-- computed here, and kept
            assert obj.get_revision() == 0

            with DEFAULT_CACHE():
                obj.set_revision(5)         #-- as a save above the scope gives it one

            assert obj._rev == 0            #-- on the graph: the scope's own node
            assert obj.get_revision() == 5  #-- off the graph: the one set above
