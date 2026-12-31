from __future__ import annotations

import pytest
from core_10x.exec_control import BTP, CACHE_ONLY, GRAPH_OFF, GRAPH_ON, INTERACTIVE
from core_10x.scenario import Scenario
from core_10x.trait_definition import RT, T
from core_10x.traitable import Traitable
from core_10x.traitable_id import ID
from core_10x.ts_store import TsStore
from core_10x.xnone import XNone


def test_eval_once_set_blocked():
    class X(Traitable):
        x: int = T(T.ID)
        v: int = T(T.EVAL_ONCE)

        def v_get(self):
            return self.x * 10

        @staticmethod
        def load_data(id):
            return {'_id': id.value, 'x': int(id.value), 'v': int(id.value) * 20, '_rev': 1}

        @classmethod
        def exists_in_store(cls, id):
            return True

    with CACHE_ONLY():
        x = X(x = 1)
        assert x.v == 10
        with pytest.raises(TypeError, match = 'Trying to modify EVAL_ONCE trait'):
            x.v = 10

    # lazy load hydrates EVAL_ONCE from store when not yet evaluated
    x2 = X(x = 2)
    assert x2.v == 40


def test_eval_once_uses_origin_cache_under_graph():
    """EVAL_ONCE stores on the object's origin cache (the GRAPH_ON child), not default_cache."""

    class X(Traitable):
        x: int  = RT(T.ID)
        v: int  = RT(T.EVAL_ONCE)
        calls   = 0

        def v_get(self):
            type(self).calls += 1
            return 10

    with GRAPH_ON():
        x = X(x = 1)
        assert x.v == 10
        assert X.calls == 1
        assert x.v == 10
        assert X.calls == 1

    with pytest.raises(RuntimeError, match = 'object not usable - origin cache is not reachable'):
        _ = x.v

    x = X(x = 1)
    assert x.v == 10
    assert X.calls == 2
    assert x.v == 10
    assert X.calls == 2


def test_eval_once_under_create_root():
    """create_root isolates from the process default cache; outer objects are not usable inside it."""

    class X(Traitable):
        x: int  = T(T.ID)
        v: int  = T(T.EVAL_ONCE)
        calls   = 0

        def v_get(self):
            type(self).calls += 1
            return 10

    with CACHE_ONLY():
        default_cache   = BTP.current().cache()
        outer           = X(x = 1)
        assert outer.v == 10
        assert X.calls == 1

        with BTP.create_root() as root:
            assert root.cache() is not default_cache
            assert root.default_cache() is root.cache()
            assert BTP.current().cache() is root.cache()
            assert BTP.current().default_cache() is not default_cache

            with pytest.raises(RuntimeError, match = 'not usable'):
                _ = outer.v

            inner = X(x = 2)
            assert inner.v == 10
            assert X.calls == 2

        # outer's EVAL_ONCE value survives create_root teardown (node on process default)
        assert outer.v == 10
        assert X.calls == 2
        with pytest.raises(TypeError, match = 'Trying to modify EVAL_ONCE trait'):
            outer.v = 99


@pytest.mark.parametrize('scope', [GRAPH_ON, Scenario], ids = ['graph', 'scenario'])
def test_eval_once_getter_runs_in_the_objects_scope(scope):
    """Not in the scope that reads the trait first: it doesn't see that scope's what-if values, and what it makes outlives it."""

    class Part(Traitable):
        name: str = RT(T.ID)

    class X(Traitable):
        x: int      = RT(T.ID)
        base: int   = RT(1)
        v: int      = RT(T.EVAL_ONCE)
        part: Part  = RT(T.EVAL_ONCE)

        def v_get(self):
            return self.base * 10

        def part_get(self):
            return Part(name = 'made by the getter')

    outer = X(x = 1)
    with scope():
        outer.base = 2
        assert outer.v == 10
        part = outer.part

        inner       = X(x = 2)  #-- made here: this scope is its own
        inner.base  = 3
        assert inner.v == 30

    assert outer.v == 10
    assert outer.part is part
    assert part.name == 'made by the getter'


def test_eval_once_getter_that_raises_runs_again():
    class X(Traitable):
        x: int  = RT(T.ID)
        v: int  = RT(T.EVAL_ONCE)
        ready   = False

        def v_get(self):
            if not type(self).ready:
                raise RuntimeError('not ready')
            return 10

    x = X(x = 1)
    with GRAPH_ON() as graph:
        with pytest.raises(Exception, match = 'not ready'):
            _ = x.v

        assert BTP.current() is graph   #-- the getter's own scope is gone
        X.ready = True
        assert x.v == 10

    assert x.v == 10


class _Kept(Traitable):
    name: str   = RT(T.ID)
    e: int      = RT(T.EVAL_ONCE)
    calls       = 0

    def e_get(self) -> int:
        type(self).calls += 1
        return 42


@pytest.mark.parametrize('scope', [GRAPH_ON, GRAPH_OFF, INTERACTIVE, Scenario], ids = ['GRAPH_ON', 'GRAPH_OFF', 'INTERACTIVE', 'Scenario'])
def test_is_valid_of_an_eval_once_trait_in_a_scope_with_its_own_cache(scope):
    """The value is kept where its object lives: in any scope, is_valid() tells whether a read would compute it."""
    obj     = _Kept(name = scope.__name__)
    calls   = _Kept.calls
    with scope():
        assert not obj.is_valid('e')
        assert obj.e == 42
        assert obj.is_valid('e') and not obj.is_set('e')

    assert obj.is_valid('e')
    with scope():
        assert obj.is_valid('e')
        assert obj.e == 42

    assert _Kept.calls == calls + 1


class _Stored(Traitable):
    name: str   = T(T.ID)
    v: int      = T()
    e: int      = T(T.EVAL_ONCE)

    def e_get(self) -> int:
        return 42


@pytest.mark.parametrize(
    'fill',
    [lambda obj: obj.reload(), lambda obj: _Stored.load(obj.id()), lambda obj: _Stored.load_many()],
    ids = ['reload', 'load', 'load_many'],
)
def test_a_fill_in_a_scope_with_its_own_cache_skips_a_valid_eval_once_trait(fill):
    """A stored EVAL_ONCE trait that has its value is not set again: the set would be refused."""
    with TsStore.instance_from_uri('duckdb://'):
        obj = _Stored(name = 'kept', v = 1, _replace = True)
        obj.save().throw()
        assert obj.e == 42
        with GRAPH_ON():
            fill(obj)
            assert obj.v == 1
            assert obj.e == 42


def test_deserialize_skips_runtime_keeps_eval_once():
    """RUNTIME is never store-backed; EVAL_ONCE still deserializes when not yet valid."""

    class X(Traitable):
        a: int = T(T.ID)
        x: int = RT()
        y: int = T(T.EVAL_ONCE)

        def y_get(self):
            return 1

        @staticmethod
        def load_data(id):
            return {'_id': id.value, 'x': int(id.value) * 10, '_rev': 1, 'a': int(id.value)}

        @classmethod
        def exists_in_store(cls, id):
            return True

    with CACHE_ONLY():
        x = X.deserialize_object(X.s_bclass, None, {'_id': '1', '_rev': '1', 'x': 1, 'a': 1})
        assert x.x is XNone
        assert x.y == 1

        x.x = 2
        x1  = X.deserialize_object(X.s_bclass, None, {'_id': '1', '_rev': '1', 'x': 99, 'a': 1})
        assert x1.x == 2
        assert x1.y == 1

        x2 = X.deserialize_object(X.s_bclass, None, {'_id': '2', '_rev': '2', 'y': 2, 'a': 2})
        assert x2.y == 2
        assert x2.x is XNone

    lazy = X(_id = ID('3'))
    assert lazy.x is XNone
