from __future__ import annotations

import collections
import contextlib
import re
import sys
from collections import Counter
from datetime import date, datetime, timezone, UTC
from typing import TYPE_CHECKING, Any

import numpy as np
import pytest
import uuid6
from core_10x import trait_definition
from core_10x.code_samples.person import Person
from core_10x.exec_control import BTP, CACHE_ONLY, CONVERT_VALUES_OFF, CONVERT_VALUES_ON, DEBUG_OFF, DEBUG_ON, GRAPH_OFF, GRAPH_ON, INTERACTIVE
from core_10x.named_constant import NamedCallable
from core_10x.package_refactoring import PackageRefactoring
from core_10x.py_class import PyClass
from core_10x.rc import RC, RC_TRUE
from core_10x.scenario import Scenario
from core_10x.trait import ClassTrait, Trait
from core_10x.trait_definition import RT, M, T, TraitDefinition, TraitModification
from core_10x.trait_method_error import TraitMethodError
from core_10x.traitable import THIS_CLASS, AnonymousTraitable, EventBase, Index, NamedTraitable, Traitable, TraitableFwdRef, TraitAccessor
from core_10x.traitable_id import ID
from core_10x.xnone import XNone
from infra_10x.duckdb_store import DuckDbStore
from py10x_kernel import BSaveRefs
from typing import Self

if TYPE_CHECKING:
    from collections.abc import Generator


class SubTraitable(Traitable):
    trait1: int = RT(T.ID)
    trait2: str = RT()

    x           = '123'  #-- not in slots


class SubTraitable2(SubTraitable):
    trait1          = M(flags = (None, T.ID))  # removes ID flag
    trait2: int     = M()
    trait3: float   = T() // 'trait definition comment'
    trait4: int     = RT(0)


class SubTraitable3(SubTraitable):
    trait2: list[str] = M() // 'trait modification comment'


def test_subclass_traits():
    expected_traits = {'trait1', 'trait2'}
    assert {t.name for t in SubTraitable.traits(flags_off = T.RESERVED)} == expected_traits


def test_subclass2_traits():
    expected_traits = ['trait1', 'trait2', 'trait3', 'trait4']
    assert [t.name for t in SubTraitable2.traits(flags_off = T.RESERVED)] == expected_traits
    assert SubTraitable.trait('trait2').data_type is str
    assert SubTraitable2.trait('trait2').data_type is int
    assert SubTraitable3.trait('trait2').data_type is list
    assert SubTraitable2.trait('trait4').default_value() == 0
    assert SubTraitable2.trait('trait2').ui_hint.tip == 'Trait2'
    assert SubTraitable2.trait('trait3').ui_hint.tip == 'trait definition comment'
    assert SubTraitable3.trait('trait2').ui_hint.tip == 'trait modification comment'


def test_is_storable():
    assert not SubTraitable.is_storable()
    assert SubTraitable2.is_storable()

    with pytest.raises(RuntimeError, match = 'No Traitable Store is specified: neither explicitly, nor via environment variable XX_MAIN_TS_STORE_URI'):
        SubTraitable2().save().throw()

    assert 'is not storable' in SubTraitable(trait1 = uuid6.uuid7().int).save().error()


def test_trait_update():
    with CACHE_ONLY():
        instance = SubTraitable(trait1 = 10, trait2 = 'hello', _replace = True)
        assert instance.trait2 == 'hello'

        assert instance == SubTraitable.update(trait1 = 10, trait2 = 'world')
        assert instance.trait2 == 'world'

        assert instance == SubTraitable.update(trait1 = 10, trait2 = None)  # setting to None
        assert instance.trait2 is None


def test_instance_slots():
    assert Traitable.__slots__ == ()
    assert SubTraitable.__slots__ == ()
    instance = SubTraitable(trait1 = 10)
    assert not hasattr(instance, '__dict__')
    with pytest.raises(AttributeError):
        instance.non_existent_attr = 'value'


def test_post_init_called():
    calls = []

    class X(Traitable):
        x: int = RT()

        def __post_init__(self):
            calls.append(self)

    x = X(x = 1)
    assert calls == [x]
    calls.clear()


def test_overriding_init_disallowed():
    with pytest.raises(
        TypeError,
        match = r'Overriding __init__ is not allowed in DisallowedInit\. Use __post_init__ instead\.',
    ):

        class DisallowedInit(Traitable):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)


def test_init_with_id():
    with GRAPH_ON():  # isolate lazy reference so it does not affect other tests
        pid = ID('John|Smith')
        p   = Person.from_id(pid)
        assert p.id() == pid


def test_init_with_trait_values():
    with CACHE_ONLY():
        p = Person(first_name = 'John', last_name = 'Smith')
    assert p.first_name == 'John'
    assert p.last_name == 'Smith'


def test_set_values():
    with CACHE_ONLY():
        p = Person(first_name = 'John', last_name = 'Smith')
    rc = p.set_values(age = 19, weight_lbs = 200.)
    assert rc
    assert p.age == 19
    assert p.weight_lbs == 200.


class UnknownTraitNamesEndogenous(Traitable):
    name: str = RT(T.ID)
    age: int  = RT()


class UnknownTraitNamesStorable(Traitable):
    name: str = T(T.ID)
    age: int  = T()


class UnknownTraitNamesExogenous(Traitable):
    age: int = RT()


@pytest.mark.parametrize(
    'create',
    [
        lambda **kw: UnknownTraitNamesEndogenous(name = 'a', **kw),
        lambda **kw: UnknownTraitNamesEndogenous(name = 'a', _replace = True, **kw),
        lambda **kw: UnknownTraitNamesEndogenous(name = 'a', _update = True, **kw),
        lambda **kw: UnknownTraitNamesEndogenous.new_or_replace(name = 'a', **kw),
        lambda **kw: UnknownTraitNamesEndogenous.new_or_update(name = 'a', **kw),
        lambda **kw: UnknownTraitNamesEndogenous.existing_instance(name = 'a', **kw),
        lambda **kw: UnknownTraitNamesStorable.existing_instance(name = 'a', **kw),
        lambda **kw: UnknownTraitNamesExogenous(**kw),
    ],
    ids = ['init', 'replace', 'update', 'new_or_replace', 'new_or_update', 'existing_runtime', 'existing_storable', 'exogenous'],
)
def test_constructors_unknown_trait_names(create):
    with CACHE_ONLY():
        UnknownTraitNamesStorable(name = 'a')  #-- for existing_instance to find

        with pytest.raises(TypeError, match = r'UnknownTraitNames\w+\.agee - unknown trait'):
            create(agee = 1)

        assert create(agee = 1, _ignore_unknown_traits = True).age is XNone


def test_set_values_unknown_trait_names():
    x = UnknownTraitNamesExogenous()
    with pytest.raises(TypeError, match = r'UnknownTraitNamesExogenous\.agee - unknown trait'):
        x.set_values(age = 3, agee = 1)
    assert x.age == 3   #-- set before the unknown name was reached

    assert x.set_values(agee = 1, age = 2, _ignore_unknown_traits = True)
    assert x.age == 2


def test_item_access_raises_like_attribute():
    class X(Traitable):
        age: int

        def age_set(self, trait, value: int) -> RC:
            if value < 0:
                return RC(False, 'age must be >= 0')
            return self.raw_set_trait_value(trait, value)

    x           = X()
    x['age']    = 5
    assert x['age'] == x.age == 5

    with pytest.raises(RuntimeError, match = 'age must be >= 0'):
        x['age'] = -1
    assert x.age == 5


def test_set_values_stops_at_first_error():
    class X(Traitable):
        before: int
        age: int
        after: int

        def age_set(self, trait, value: int) -> RC:
            if value < 0:
                return RC(False, 'age must be >= 0')
            return self.raw_set_trait_value(trait, value)

    x  = X()
    rc = x.set_values(before = 1, age = -1, after = 2)
    assert 'age must be >= 0' in rc.error()
    assert x.before == 1
    assert x.after is XNone


def test_traitable_trait_default_by_id():
    class Company(Traitable):
        name: str = T(T.ID)
        city: str = T()

    class Employee(Traitable):
        name: str           = T(T.ID)
        employer: Company   = T('Acme')
        former: Company     = T('Nobody')

    with CACHE_ONLY():
        acme    = Company(name = 'Acme', city = 'NYC', _replace = True)
        e       = Employee(name = 'e1')
        assert e.employer == acme
        assert e.employer.city == 'NYC'

        with pytest.raises(TraitMethodError, match = 'Instance does not exist'):
            _ = e.former


def test_dynamic_traits():
    class X(Traitable):
        s_own_trait_definitions = {'x': RT(data_type = int, default = 10)}

    x = X()
    assert x.T.x.data_type is int
    assert x.x == 10

    class Y(X):
        y: int = RT(20)

    y = Y()
    assert y.T.x.data_type is int
    assert y.x == 10

    assert y.T.y.data_type is int
    assert y.y == 20


def test_subclass_does_not_inherit_parent_storage_helper(ts_instance, monkeypatch):
    """Regression: each Traitable subclass must own its `s_storage_helper`.

    Class-attribute lookup on `s_storage_helper_cached` walks the MRO, so if
    a parent class has its helper cached and the child does not have its own
    slot, the child silently inherits the parent's helper - and routes saves
    and history to the parent's collection.  `Traitable.__init_subclass__`
    is expected to give every subclass its own
    `s_storage_helper_cached = None` slot to prevent that leak.
    """
    monkeypatch.setattr('core_10x.package_refactoring.PackageRefactoring.default_class_id', lambda cls, *args, **kwargs: PyClass.name(cls))

    class _ParentT(Traitable):
        pid: str = T(T.ID)

    class _ChildT(_ParentT):
        extra: int = T()

    assert _ParentT.s_storage_helper_cached is None
    assert _ChildT.s_storage_helper_cached is None

    # Unique ids so the parametrized store instances don't share cached
    # traitable instances (which would carry a stale revision across params).
    pid             = f'p-{uuid6.uuid7().hex}'
    cid             = f'c-{uuid6.uuid7().hex}'
    store           = ts_instance
    store.username  = 'test_user'
    store.begin_using()
    try:
        _ParentT(pid = pid, _replace = True).save().throw()

        assert _ParentT.s_storage_helper_cached is not None
        assert _ChildT.s_storage_helper.traitable_class is _ChildT
        assert _ChildT.s_storage_helper is not _ParentT.s_storage_helper

        c = _ChildT(pid = cid, extra = 42, _replace = True)
        c.save().throw()

        parent_coll = _ParentT.collection()
        child_coll  = _ChildT.collection()
        assert parent_coll is not child_coll
        assert {d['_id'] for d in parent_coll.find()} == {pid}
        assert {d['_id'] for d in child_coll.find()} == {cid}
    finally:
        for cn in store.collection_names():
            store.delete_collection(cn)
        store.end_using()


def test_collection_name_rt():
    class X(Traitable):
        x: int

    assert not X.is_storable()
    assert X.trait('_collection_name') is None

    with pytest.raises(AttributeError, match = "'X' object has no attribute '_collection_name'"):
        _ = X(x = 1)._collection_name


def test_custom_collection():
    class X(Traitable, custom_collection = True):
        x: int = T(T.ID)
        v: int = T()

        @classmethod
        def load_data(cls, id: ID) -> dict | None:
            return None

    assert X.is_storable()
    assert X.trait('_collection_name')

    X(x = 1, v = 10, _collection_name = 'collA', _replace = True)
    x = X.from_id(ID('1', collection_name = 'collA'))
    assert x._collection_name == 'collA'
    assert x.x == 1 and x.v == 10

    y = X(x = 1, v = 20, _collection_name = 'collB', _replace = True)
    assert y._collection_name == 'collB'
    assert y.x == 1 and y.v == 20

    assert x.v == 10


def test_custom_collection_set():
    class X(Traitable, custom_collection = True):
        x: int = T(T.ID)
        v: int = T()

        @classmethod
        def load_data(cls, id: ID) -> dict | None:
            return None

    with INTERACTIVE():
        x                   = X(_collection_name = 'collA')    #-- not shared until share()
        x._collection_name  = 'collB'
        x.x                 = 1
        x.v                 = 10
        assert x.share(False)
        assert x._collection_name == 'collB'
        assert x.id() == ID('1', 'collB')
        assert X(x = 1, _collection_name = 'collB').v == 10

        with pytest.raises(RuntimeError, match = r"X\._collection_name - cannot change the collection name of a shared object from 'collB' to 'collC'"):
            x._collection_name = 'collC'
        x._collection_name = 'collB'
        assert x.id() == ID('1', 'collB')
        assert X(x = 1, _collection_name = 'collB').v == 10


def test_collection_name_set_without_custom_collection():
    class X(Traitable):
        x: int = T(T.ID)

    with CACHE_ONLY():
        x = X(x = 1)
        with pytest.raises(RuntimeError, match = 'X has no custom collection: _collection_name may not be set'):
            x._collection_name = 'collB'
        x._collection_name = None
        assert not x._collection_name and not x.id().collection_name
        assert x.xid()._equals(X(x = 1).xid())


def test_declarative_indices():
    """Test the new s_indices declarative syntax, inheritance, and caching behavior."""

    # A plain class with no history and explicit indices (including kwargs)
    class WithIdx(Traitable, keep_history = False):
        code: str   = T(T.ID)
        val: int    = T()  # simple annotation to avoid forward-ref lint noise in test

        s_indices   = [
            Index('idx_code', 'code'),
            Index('idx_val_desc', 'val', some_kw = True),  # exercises **kwargs passthrough
        ]

    assert len(WithIdx.s_indices) == 2
    names = [i.name for i in WithIdx.s_indices]
    assert names == ['idx_code', 'idx_val_desc']
    assert WithIdx.s_indices[1].kwargs == {'some_kw': True}

    # Inheritance: subclass should see base indices + own (merged, own wins on collision)
    class SubIdx(WithIdx):
        other: int  = T()

        s_indices   = [
            Index('idx_other', 'other'),
            Index('idx_code', 'code', unique = True),  # override by name
        ]

    sub_names = {i.name: i for i in SubIdx.s_indices}
    assert set(sub_names) == {'idx_code', 'idx_val_desc', 'idx_other'}
    assert sub_names['idx_code'].kwargs == {'unique': True}  # own wins
    assert sub_names['idx_val_desc'].spec == 'val'  # inherited

    # EventBase should have its _at index (via declarative)
    from core_10x.traitable import EventBase

    assert any(ix.name == '_at_idx' for ix in EventBase.s_indices)

    # TraitableHistory (and a concrete history class) should have the compound index
    class KeepsHistory(Traitable):
        k: int = T(T.ID)

    hist_cls = KeepsHistory.s_history_class
    assert hist_cls is not None
    hist_names = [ix.name for ix in hist_cls.s_indices]
    assert 'idx_by_traitable_id_time' in hist_names
    # Because EventBase is in the MRO for history (via TraitableHistory -> EventBase), the _at_idx is also present
    assert '_at_idx' in hist_names

    # Also check a concrete Event subclass (from xxcommon) inherits it
    class XXEvent(EventBase):
        n: int = T(0)

    assert any(ix.name == '_at_idx' for ix in XXEvent.s_indices)

    #--- Exercise _ensure_indices + caching (triggered from save path, but we invoke directly here
    #     to keep the test isolated from full storage helper requirements for inline classes).
    create_calls = []

    class IdxTraitable(Traitable, keep_history = False):
        val: str    = T(T.ID)
        s_indices   = [Index('idx_val', 'val')]

    # Provide a fake helper whose collection() returns something with create_index
    class FakeColl:
        def create_index(self, name, spec, **kw):
            create_calls.append((name, spec, kw))
            return name

    class FakeStorableHelper:
        def collection(self, _coll_name = None, create_if_needed = False):
            return FakeColl()

    # Temporarily install so that _ensure_indices hits our capture
    orig = IdxTraitable.s_storage_helper
    try:
        IdxTraitable.s_storage_helper = FakeStorableHelper()
        # Direct (first) ensure should create
        IdxTraitable._ensure_indices()
        assert len(create_calls) == 1
        assert create_calls[0][0] == 'idx_val'

        # Cached: second ensure does nothing
        IdxTraitable._ensure_indices()
        assert len(create_calls) == 1
    finally:
        IdxTraitable.s_storage_helper = orig

    # Also confirm that calling collection() / load paths do not auto-ensure (no side effect)
    # (we already rely on _ensure only being called from save path)
    # Clear to be sure for a fresh class
    create_calls.clear()

    class Another(Traitable, keep_history = False):
        v: int      = T(T.ID)
        s_indices   = [Index('i1', 'v')]

    orig2 = Another.s_storage_helper
    try:
        Another.s_storage_helper    = FakeStorableHelper()
        _                           = Another.collection()  # read path -- should not call ensure
        assert create_calls == []
        Another.collection(create_if_needed = True)
        assert len(create_calls) == 1
        Another.collection(create_if_needed = True)  # cached indexes
        assert len(create_calls) == 1
    finally:
        Another.s_storage_helper = orig2


@pytest.mark.parametrize('on_graph', [0, 1])
@pytest.mark.parametrize('debug', [0, 1])
@pytest.mark.parametrize('convert_values', [0, 1])
@pytest.mark.parametrize('use_parent_cache', [True, False])
@pytest.mark.parametrize('use_default_cache', [True, False])
@pytest.mark.parametrize('use_existing_instance_by_id', [True, False])
@pytest.mark.parametrize('self_ref', [True, False])
@pytest.mark.parametrize('nested', [True, False])
def test_traitable_ref_load(on_graph, debug, convert_values, use_parent_cache, use_default_cache, use_existing_instance_by_id, self_ref, nested):
    load_calls = collections.Counter()

    class X(Traitable):
        i: int          = T(T.ID)
        x: THIS_CLASS   = T()
        y: int          = T()

        @classmethod
        def exists_in_store(cls, id: ID) -> bool:
            return id.value == '1'

        @classmethod
        def load_data(cls, id: ID) -> dict | None:
            v = id.value
            load_calls[v] += 1
            i = int(v)
            return {'_id': v, 'i': i, '_rev': 1, 'y': 1} | ({'x': {'_id': str(i + int(not self_ref))}} if i < 3 else {})

    with BTP.create(on_graph, convert_values, debug, use_parent_cache, use_default_cache):
        x = X.existing_instance_by_id(ID('1')) if use_existing_instance_by_id else X.existing_instance(i = 1)
        assert x
        x1 = X(i = 3, x = x, y = 2, _replace = True)
        assert x1.x is x
        assert x1.y == 2  # still 2 as lazy-load occurs before setting parameters passed
        assert load_calls == {'3': 1}  # lazy-load since no db access in constructor
        load_calls.clear()

        assert x.i == 1
        expected    = lambda n: {str(i): 1 for i in range(1, n + 1)}
        all_loads   = expected(1 + int(not self_ref))  # never 3: it's already loaded
        with BTP.create(-1, -1, -1, use_parent_cache = False, use_default_cache = False) if nested else contextlib.nullcontext():
            assert load_calls == (all_loads if debug else expected(1))  # debug mode loads references right away
            assert x.x
            assert not self_ref or x == x.x
            assert load_calls == (all_loads if debug else expected(1))
            assert x.x.i == 1 + int(not self_ref)
            assert load_calls == all_loads
            assert x.x.x == (x if self_ref else x1)  # found existing instance
            assert x1.x is x  # no reload

    # TODO: change_flags; as_of context
    # TODO: nodes with args...


def _ref_class(load_calls, missing = ()) -> type[Traitable]:
    class X(Traitable):
        i: int          = T(T.ID)
        x: THIS_CLASS   = T()
        y: int          = T()

        @classmethod
        def exists_in_store(cls, id: ID) -> bool:
            return id.value not in missing

        @classmethod
        def load_data(cls, id: ID) -> dict | None:
            load_calls[id.value] += 1
            if id.value in missing:
                return None
            return {'_id': id.value, 'i': int(id.value), '_rev': 1, 'y': 1} | ({'x': {'_id': '2'}} if id.value == '1' else {})

    return X


@pytest.mark.parametrize('nested', [False, True])
def test_debug_load_keeps_loaded_reference(nested):
    load_calls  = collections.Counter()
    x_class     = _ref_class(load_calls)
    with BTP.create(-1, -1, 1, use_parent_cache = False, use_default_cache = False):
        x2      = x_class.existing_instance_by_id(ID('2'))
        x2.y    = 5  #-- loads 2, then changes it without saving
        with BTP.create(-1, -1, -1, use_parent_cache = False, use_default_cache = False) if nested else contextlib.nullcontext():
            x1 = x_class.existing_instance_by_id(ID('1'))
            assert x1.y == 1
            assert x1.x == x2
            assert x2.y == 5
        assert load_calls == {'1': 1, '2': 1}


@pytest.mark.parametrize('own_cache', [False, True])
def test_debug_load_skips_earlier_reference(own_cache):
    load_calls  = collections.Counter()
    x_class     = _ref_class(load_calls)
    with BTP.create(-1, -1, 0, use_parent_cache = False, use_default_cache = False):
        x2 = x_class.existing_instance_by_id(ID('2'))  #-- made with debug off, not loaded
        with BTP.create(-1, -1, 1, use_parent_cache = not own_cache, use_default_cache = False):
            x1 = x_class.existing_instance_by_id(ID('1'))
            assert x1.x == x2
            assert load_calls == {'1': 1}  #-- 2 lives in the outer cache, so it loads there only when read
        assert x2.y == 1
        assert load_calls == {'1': 1, '2': 1}


@pytest.mark.parametrize('created_in_debug', [0, 1])
@pytest.mark.parametrize('loaded_in_debug', [0, 1])
def test_debug_load_needs_both_modes(created_in_debug, loaded_in_debug):
    load_calls  = collections.Counter()
    x_class     = _ref_class(load_calls, missing = {'2'})
    with BTP.create(-1, -1, -1, use_parent_cache = False, use_default_cache = False):
        with BTP.create(-1, -1, created_in_debug, use_parent_cache = True, use_default_cache = False):
            x1 = x_class.existing_instance_by_id(ID('1'))
        with BTP.create(-1, -1, loaded_in_debug, use_parent_cache = True, use_default_cache = False):
            if created_in_debug and loaded_in_debug:
                with pytest.raises(TraitMethodError, match = 'reference not found in store'):
                    _ = x1.y  #-- 1 refers to 2, which is not in the store
            else:
                assert x1.y == 1
        assert load_calls == ({'1': 1, '2': 1} if created_in_debug and loaded_in_debug else {'1': 1})


def test_global_cache_traitable():
    """global_cache=True: an object is made on the default cache, with what it is created with; a value set afterwards stays in the scope that sets it."""

    class G(Traitable, global_cache = True):
        x: int = RT(T.ID)
        v: int = RT()

    class L(Traitable):
        x: int = RT(T.ID)
        v: int = RT()

    assert G.s_global_cache
    assert G.s_bclass.is_global_cache()
    assert not L.s_global_cache

    class G2(G):
        pass

    assert G2.s_global_cache

    G(x = 1, v = 10, _replace = True)
    L(x = 1, v = 10, _replace = True)

    default_cache = BTP.current().cache()
    assert BTP.current().default_cache() is default_cache

    with BTP.create(-1, -1, -1, use_parent_cache = False, use_default_cache = False):
        assert BTP.current().cache() is not default_cache
        assert BTP.current().default_cache() is default_cache

        assert G(x = 1).v == 10
        G(x = 1).v = 11
        G(x = 2, v = 20, _replace = True)
        L(x = 2, v = 20, _replace = True)

    assert G(x = 1).v == 10
    assert G(x = 2).v == 20
    assert L(x = 2).v is XNone

    with BTP.create_root() as root:
        assert root.cache() is not default_cache
        assert root.default_cache() is root.cache()

        G(x = 1, v = 99, _replace = True)
        assert G(x = 1).v == 99
        L(x = 3, v = 30, _replace = True)

        with BTP.create(-1, -1, -1, use_parent_cache = False, use_default_cache = False):
            assert BTP.current().default_cache() is root.default_cache()
            assert G(x = 1).v == 99
            G(x = 1).v = 100
            L(x = 4, v = 40, _replace = True)

        assert G(x = 1).v == 99
        assert L(x = 4).v is XNone

    assert G(x = 1).v == 10
    assert L(x = 3).v is XNone


def test_existing_instance_of_a_global_cache_class_leaves_nothing_in_the_current_scope():
    """The ID values of a lookup are set in the cache the object is looked for in. Left in the current one, those of a lookup
    that found nothing were taken by a later one, made at the same address, for an ID trait it did not give."""

    class G(Traitable, global_cache = True):
        name: str   = T(T.ID)
        kind: str   = T(T.ID)
        v: int      = T()

        def kind_get(self) -> str:
            return 'usual'

        @classmethod
        def exists_in_store(cls, id):
            return id.value == 'two|usual'

        @classmethod
        def load_data(cls, id):
            return dict(_id = id.value, _rev = 1, name = 'two', kind = 'usual', v = 5)

    with GRAPH_ON():
        for _ in range(200):    #-- the address is taken again about every other time
            assert G.existing_instance(name = 'two', kind = 'unusual', _throw = False) is None
            assert G.existing_instance(name = 'two').v == 5


def test_trait_methods():
    class A(Traitable):
        s_default_trait_factory = T
        t: int

        @classmethod
        def exists_in_store(cls, id):
            return False

        @classmethod
        def load_data(cls, id):
            return None

    class B(A):
        def t_get(self):
            return 1

        @classmethod
        def t_serialize(cls, trait, value):
            return value + 1

    class C(B):
        t: str = M()

        def t_get(self):
            return 2

        @classmethod
        def t_serialize(cls, trait, value):
            return value + 2

    class D(C):
        t: date = M()

    for t, dt in zip([A, B, C, D], [int, int, str, date], strict = True):
        assert t.trait('t').data_type is dt

    for t, v in zip([A, B, C, D], [XNone, 1, 2, 2], strict = True):
        assert t().t is v
        assert t().serialize_object()['t'] == (v * 2 or None)


def test_serialize_rt_object():
    class X(Traitable):
        x: int = RT(T.ID)
        y: int = RT(T.ID)

    assert not X.existing_instance_by_id(ID('1|2'), _throw = False)  # not found, can't find by id
    x = X.existing_instance(x = 1, y = 2)  # creates new instance by id traits
    assert x == X.existing_instance_by_id(ID('1|2'))
    assert x == X(x = 1, y = 2)

    s = x.serialize(False)
    assert s == {'_id': [1, 2]}

    assert X.deserialize(s) == x


def test_trait_modification_inheritance_with_flags():
    """Test complex trait modification inheritance with M() overriding flags and getters."""

    class X(Traitable):
        x: int = RT(T.ID)
        v: int = RT(T.ID)

        def v_get(self):
            return self.x + 1

    class Y(X):
        # M() removes ID flag; getter from X is inherited
        v: int = M(flags = (None, T.ID), default = 3)

    class Z(Y):
        # M() changes data type; value is provided by v_get defined here
        v: float = M(default = XNone)

        def v_get(self):
            return float(self.x + 3)

    x = X(x = 1)
    y = Y(x = 1)
    z = Z(x = 1)

    # X: v is computed via v_get
    assert x.v == 2  # x + 1

    # Y: v uses default
    assert y.v == 3

    # Z: v uses its own v_get and returns float
    assert z.v == 4.0  # x + 3, as float

    # Verify trait definitions
    assert X.trait('v').flags_on(T.ID)
    assert not Y.trait('v').flags_on(T.ID)  # ID flag removed
    assert Z.trait('v').data_type is float

    assert X.trait('v').default is XNone
    assert Y.trait('v').default == 3
    assert Z.trait('v').default is XNone


def test_anonymous_traitable(monkeypatch):
    monkeypatch.setattr('core_10x.package_refactoring.PackageRefactoring.default_class_id', lambda cls, *args, **kwargs: PyClass.name(cls))

    class X(AnonymousTraitable):
        a: int = T()

    class Y(Traitable):
        y: int                  = T(T.ID)
        x: AnonymousTraitable   = T()

        @classmethod
        def exists_in_store(cls, id):
            return False

        @classmethod
        def load_data(cls, id):
            return None

    class Z(Y):
        x: AnonymousTraitable = M(T.EMBEDDED)

    with pytest.raises(RuntimeError, match = r"T1.x - class <class 'core_10x.traitable.Traitable'> must be declared 'embeddable'"):

        class _T1(Traitable):
            x: Traitable = T(T.EMBEDDED)

    with pytest.raises(RuntimeError, match = r'T2.x - may NOT be NOT_EMBEDDABLE: class .* is embeddable'):

        class _T2(Traitable):
            x: AnonymousTraitable = T(T.NOT_EMBEDDABLE)

    class _T3(Traitable):
        x: Traitable = T(T.NOT_EMBEDDABLE)

        @classmethod
        def exists_in_store(cls, id):
            return False

        @classmethod
        def load_data(cls, id):
            return None

    x = X(a = 1)
    assert x.serialize(True) == {'a': 1}

    y = Y(y = 0, x = x, _replace = True)
    s = y.serialize_object()
    assert s['x'] == {'_obj': {'a': 1}, '_type': '_nx', '_cls': 'test_traitable.test_anonymous_traitable.<locals>.X'}

    z = Z(y = 1, x = X(a = 1), _replace = True)  # its own X: an embedded object has one holder
    s = z.serialize_object()
    assert s['x'] == {'_obj': {'a': 1}, '_type': '_nx', '_cls': 'test_traitable.test_anonymous_traitable.<locals>.X'}

    z = Z(y = 2, x = Y(y = 3), _replace = True)
    with pytest.raises(TraitMethodError, match = r"test_anonymous_traitable.<locals>.Y/3 - embedded instance must be 'embeddable'"):
        z.serialize_object()

    # Wide Traitable trait may hold an embeddable value as a body (value-driven).
    class Wide(Traitable):
        w: int              = T(T.ID)
        embedded: Traitable = T()

        @classmethod
        def exists_in_store(cls, id):
            return False

        @classmethod
        def load_data(cls, id):
            return None

    wide = Wide(w = 1, embedded = X(a = 1), _replace = True)
    assert wide.serialize_object()['embedded'] == {
        '_obj': {'a': 1},
        '_type': '_nx',
        '_cls': 'test_traitable.test_anonymous_traitable.<locals>.X',
    }

    # NOT_EMBEDDABLE rejects embeddable values at serialize time.
    ref_only = _T3(x = Y(y = 9), _replace = True)
    assert isinstance(ref_only.serialize_object()['x'], str)
    with pytest.raises(TraitMethodError, match = r'NOT_EMBEDDABLE trait cannot hold embeddable'):
        _T3(x = X(a = 1), _replace = True).serialize_object()


class TestSerializeEmbedded:
    class Y(Traitable, embeddable = True):
        y: int = T()
        a: int = T()

    class Z(Traitable):
        z: int = T(T.ID)
        a: int = T()

    class X1(Traitable):
        x: int                  = T(T.ID)
        a: AnonymousTraitable   = T(T.EMBEDDED)
        b: list[Traitable]      = T()

    class X2(X1):
        b: list[Traitable] = M(T.EMBEDDED)

    @pytest.mark.parametrize('cls', [X1, X2])
    def test_serialize_embedded(self, cls):
        Y, Z = self.Y, self.Z  # noqa: N806
        with CACHE_ONLY():
            x = cls(
                x           = 1,
                a           = Y(y = 1, a = 1, _replace = True),
                b           = [
                    Y(y = 2, a = 2, _replace = True),
                    Z(z = 3, a = 4, _replace = True),
                ],
                _replace    = True,
            )
            try:
                serialized = x.serialize_object()
                assert serialized == {
                    '_id': '1',
                    '_rev': 0,
                    'x': 1,
                    'a': {'_type': '_nx', '_cls': 'test_traitable/TestSerializeEmbedded/Y', '_obj': {'y': 1, 'a': 1}},
                    'b': [
                        None,
                        {'_type': '_nx', '_cls': 'test_traitable/TestSerializeEmbedded/Y', '_obj': {'y': 2, 'a': 2}},
                        {'_type': '_nx', '_cls': 'test_traitable/TestSerializeEmbedded/Z', '_obj': {'_id': '3'}},
                    ],
                }
                z = cls.deserialize(serialized).b[1]
                assert isinstance(z, Z)
                assert z.a == 4
            except TraitMethodError as e:
                if cls is self.X2:
                    assert "embedded instance must be 'embeddable'" in str(e)
                else:
                    raise


def test_own_trait_defs():
    cnt = Counter()

    def assert_and_cont(what, obj, arg, trait = None):
        assert isinstance(obj, Traitable)
        if trait:
            assert isinstance(trait, Trait)
            assert trait.data_type is int
            assert trait.flags_on(T.RUNTIME | T.EXPENSIVE)
        cnt[what] += arg

    class X(Traitable):
        def x_get(self, arg) -> int:
            assert_and_cont('get', self, arg)
            return 1

        def x_set(self, trait, value, arg) -> RC:
            assert_and_cont('set', self, arg, trait)
            return self.raw_set_trait_value_with_args(trait, value + 1, arg)

        @classmethod
        def own_trait_definitions(cls) -> Generator[tuple[str, trait_definition.TraitDefinition]]:
            yield 'x', TraitDefinition(T.RUNTIME | T.EXPENSIVE, data_type = int)

    t = X.trait('x')
    assert cnt == {}
    x = X()
    assert x.x(1) == 1
    assert cnt == {'get': 1}

    x.set_trait_value_with_args(t, 2, 1)
    assert x.x(1) == 3
    assert cnt == {'get': 1, 'set': 1}


def test_trait_get_default_override():
    class X(Traitable):
        x: int = RT(default = 1)

    assert X().x == 1

    with pytest.raises(
        RuntimeError,
        match = r'Ambiguous definition for x_get on <class \'test_traitable.test_trait_get_default_override.<locals>.Y\'> - both x.default and <class \'test_traitable.test_trait_get_default_override.<locals>.Y\'>.x_get are defined.',
    ):

        class Y(X):
            x: int = RT(default = 2)

            def x_get(self):
                return 2

    class Z(X):
        def x_get(self):
            return 3

    class T(Z):
        def x_get(self):
            return 4

    class S(T):
        x: int = RT(default = 5)

    class R(S):
        x: int = RT(default = XNone)

    with pytest.raises(
        RuntimeError,
        match = r'Ambiguous definition for x_get on <class \'test_traitable.test_trait_get_default_override.<locals>.P\'> - both x.default and <class \'test_traitable.test_trait_get_default_override.<locals>.P\'>.x_get are defined.',
    ):

        class P(S):
            x: int = M()

            def x_get(self):
                return 6

    assert Z().x == 3
    assert T().x == 4
    assert S().x == 5
    assert R().x == 4


def test_create_and_share():
    class X(Traitable):
        x: int = RT(T.ID)
        y: int = RT(T.ID)
        z: int = RT()
        t: int = RT(T.ID_LIKE)

        def y_get(self):
            return self.t

    #   with pytest.raises(TypeError, match=re.escape('test_create_and_share.<locals>.X expects at least one ID trait value')):
    with pytest.raises(TypeError, match = re.escape("test_create_and_share.<locals>.X.x (<class 'int'>) - invalid value ''")):
        X()

    with pytest.raises(TypeError, match = re.escape("test_create_and_share.<locals>.X.y (<class 'int'>) - invalid value ''")):
        X(x = 1)

    X(x = 1, y = 1, z = 1, _replace = True)

    with pytest.raises(ValueError, match = re.escape('test_create_and_share.<locals>.X.z - non-ID trait value cannot be set during initialization')):
        X(x = 1, y = 1, z = 2)

    with pytest.raises(ValueError, match = re.escape('test_create_and_share.<locals>.X.z - non-ID trait value cannot be set during initialization')):
        X(x = 1, y = 1, z = 1)

    with pytest.raises(ValueError, match = re.escape('test_create_and_share.<locals>.X.z - non-ID trait value cannot be set during initialization')):
        X(x = 1, t = 1, z = 1)

    assert X(x = 1, t = 1).z == 1
    assert X(x = 1, y = 1).z == 1

    with INTERACTIVE():
        x = X()  # empty object allowed - OK!
        z = X(x = 1, y = 1)
        assert z.z == 1  # found from parent

        x.x = 1
        x.y = 1
        assert not x.share(False)
        assert x.z is XNone


def test_serialize(monkeypatch):
    monkeypatch.setattr('core_10x.package_refactoring.PackageRefactoring.default_class_id', lambda cls, *args, **kwargs: PyClass.name(cls))
    save_calls          = Counter()
    history_save_calls  = Counter()
    load_calls          = Counter()
    serialized          = {}

    class X(Traitable):
        x: int  = T(T.ID)
        y: Self = T()
        z: int  = T()

        @classmethod
        def exists_in_store(cls, id: ID) -> bool:
            return id.value in serialized or int(id.value) > 3

        @classmethod
        def load_data(cls, id: ID) -> dict | None:
            load_calls[id.value] += 1
            return serialized.get(id.value)

        @classmethod
        def store(cls):
            from core_10x.ts_store import TS_FIELDS_TAG, TsStore

            class Store:
                add_ts = TsStore.add_ts

                def auth_user(self):
                    return 'test_user'

                def transaction(self):
                    return contextlib.nullcontext()

                def collection(self, collection_name, trait_dir = None, *, create_if_needed = False):
                    class Collection:
                        def create_index(self, name, trait_name):
                            return name

                        def save(self, serialized_data):
                            data        = dict(serialized_data)
                            ts_fields   = dict(data.pop(TS_FIELDS_TAG, None) or {})
                            id_value    = data['_id']
                            if not collection_name.endswith('#history'):
                                save_calls[id_value] += 1
                            else:
                                history_save_calls[id_value] += 1
                            serialized[id_value]    = data
                            out                     = {'_rev': 1}
                            for name in ts_fields:
                                out[name] = 'test_user' if name == '_who' else datetime.now(UTC).replace(tzinfo = None)
                            return out

                        save_new = save

                    return Collection()

            return Store()

        def z_get(self) -> int:
            return self.y._rev if self.y and self.y._rev else 0

    class Y(X): ...

    x = X(x = 0)
    assert not serialized
    x.save().throw()
    assert not load_calls
    assert dict(save_calls) == {'0': 1}
    assert dict(history_save_calls) == {next(iter(history_save_calls)): 1}
    assert serialized['0']['z'] == 0
    save_calls.clear()
    load_calls.clear()

    # Default BSaveRefs.NEW_ONLY cascades to never-saved refs (_rev == 0).
    x = X(x = 1, y = X(x = 2, y = X(x = 1), _replace = True), _replace = True)
    x.save()
    assert save_calls == {'1': 1, '2': 1}
    assert load_calls == {str(i): 1 for i in range(1, 3)}
    assert x.get_revision() == 1 and x.y.get_revision() == 1
    save_calls.clear()
    load_calls.clear()

    # NEW_ONLY again: children already have _rev > 0 — root only.
    x.save()
    assert save_calls == {'1': 1}
    assert load_calls == {}
    save_calls.clear()

    # ALL re-saves the whole graph (legacy True).
    x.save(save_references = True)
    assert save_calls == {'1': 1, '2': 1}
    assert load_calls == {}
    save_calls.clear()

    # NONE saves root only even when the child is still new.
    x2 = X(x = 7, y = X(x = 8, _replace = True), _replace = True)
    x2.save(save_references = False)
    assert save_calls == {'7': 1}
    save_calls.clear()
    load_calls.clear()

    X(x = 3, y = Y(_id = ID('4')), z = 0, _replace = True).save(save_references = True)
    assert load_calls == {'3': 1}
    assert save_calls == {'3': 1}  # save of a lazy load is noop

    assert X(x = 3).y.__class__ is Y
    with pytest.raises(
        RuntimeError,
        match = r"Failed in <class 'test_traitable.test_serialize.<locals>.X'>.z.z_get\n    object = 5;\noriginal exception = RuntimeError: test_serialize.<locals>.X/6: object reference not found in store",
    ):
        X(x = 5, y = X(_id = ID('6')), _replace = True).save(save_references = True).throw()


def test_reference_serialization_roundtrip(monkeypatch):
    """Test that references are correctly serialized and can be loaded back in a round-trip."""
    monkeypatch.setattr('core_10x.package_refactoring.PackageRefactoring.default_class_id', lambda cls, *args, **kwargs: PyClass.name(cls))
    serialized = {}

    class Person(Traitable):
        first_name: str = T(T.ID)
        last_name: str  = T(T.ID)
        spouse: Self    = T()

        @classmethod
        def exists_in_store(cls, id: ID) -> bool:
            return id.value in serialized

        @classmethod
        def load_data(cls, id: ID) -> dict | None:
            return serialized.get(id.value)

        @classmethod
        def store(cls):
            class Store:
                def auth_user(self):
                    return 'test_user'

                def transaction(self):
                    return contextlib.nullcontext()

                def collection(self, collection_name, trait_dir = None, *, create_if_needed = False):
                    class Collection:
                        def create_index(self, name, trait_name):
                            return name

                        def save(self, serialized_data):
                            id_value                = serialized_data['_id']
                            serialized[id_value]    = serialized_data
                            return {'_rev': 1}

                        save_new = save

                    return Collection()

            return Store()

    # Create both people
    p2 = Person(first_name = 'Tatiana', last_name = 'Pevzner', _replace = True)
    p1 = Person(first_name = 'Ilya', last_name = 'Pevzner', spouse = p2, _replace = True)

    # Manually serialize both with references (simulating save_references=True behavior)
    serialized['Tatiana|Pevzner']   = p2.serialize_object()
    serialized['Ilya|Pevzner']      = p1.serialize_object()
    assert serialized['Ilya|Pevzner']['spouse'] == 'Tatiana|Pevzner'

    # Reload and verify references are preserved
    loaded_p1 = Person.load(ID('Ilya|Pevzner'))
    assert loaded_p1.first_name == 'Ilya'
    assert loaded_p1.spouse is not None
    assert loaded_p1.spouse.first_name == 'Tatiana'
    assert loaded_p1.spouse.last_name == 'Pevzner'
    assert type(loaded_p1.spouse) is Person


def test_id_trait_set():
    class X(Traitable):
        x: int = RT(T.ID)
        y: int = RT(T.ID_LIKE)

    with INTERACTIVE():
        x   = X()
        x.x = 1
        x.y = 1
        assert x.x == 1
        x.x = 2
        assert x.x == 2

        x.share(False)
        with pytest.raises(ValueError, match = r"test_id_trait_set.<locals>.X.x \(<class 'int'>\) - cannot change ID trait value from '2' to '3'"):
            x.x = 3

        with pytest.raises(ValueError, match = r"test_id_trait_set.<locals>.X.x \(<class 'int'>\) - cannot change ID trait value from '2' to '2'"):
            x.x = 2
        assert x.x == 2

        with pytest.raises(ValueError, match = r"test_id_trait_set.<locals>.X.y \(<class 'int'>\) - cannot change ID_LIKE trait value from '1' to '4'"):
            x.y = 4

        with pytest.raises(ValueError, match = r"test_id_trait_set.<locals>.X.y \(<class 'int'>\) - cannot change ID_LIKE trait value from '1' to '1'"):
            x.y = 1

        assert x.y == 1

    x = X(x = 1)
    with pytest.raises(ValueError, match = r"test_id_trait_set.<locals>.X.x \(<class 'int'>\) - cannot change ID trait value from '1' to '2'"):
        x.x = 2

    with pytest.raises(ValueError, match = r"test_id_trait_set.<locals>.X.x \(<class 'int'>\) - cannot change ID trait value from '1' to '1'"):
        x.x = 1
    assert x.x == 1


def test_an_id_trait_cannot_be_changed_below_its_objects_scope():
    class X(Traitable):
        x: int = RT(T.ID)
        v: int = RT()

    x = X(x = 1)
    with GRAPH_ON():
        with pytest.raises(ValueError, match = "cannot change ID trait value from '1' to '2'"):
            x.x = 2

        x.v = 5     #-- any other trait: a what-if
        assert x.x == 1


class _SetBelow(Traitable):
    name: str       = RT(T.ID)
    v: int          = RT()
    items: list     = RT()
    computed: int   = RT()

    def computed_get(self) -> int:
        return 7


class _SetBelowGlobal(_SetBelow, global_cache = True): ...


@pytest.mark.parametrize('scope', [GRAPH_ON, GRAPH_OFF, INTERACTIVE, Scenario], ids = ['GRAPH_ON', 'GRAPH_OFF', 'INTERACTIVE', 'Scenario'])
def test_is_set_and_is_valid_in_a_scope_with_its_own_cache_see_what_a_get_would(scope):
    obj = _SetBelow(name = 'a', v = 1, _replace = True)
    with GRAPH_ON():
        assert obj.computed == 7        #-- computed above the scope: a get there computes it again
        with scope():
            assert obj.is_set('v') and obj.is_valid('v')        #-- set above
            assert obj.v == 1
            assert obj.is_set('v') and obj.is_valid('v')        #-- and read here: on the graph, an imported copy
            assert not obj.is_set('items') and not obj.is_valid('items')
            assert not obj.is_set('computed') and not obj.is_valid('computed')

            obj.invalidate_value('v')                       #-- invalid here, still set above
            assert not obj.is_set('v') and not obj.is_valid('v')

            made = _SetBelowGlobal(name = 'b', v = 1, _replace = True)
            assert made.is_set('v') and made.is_valid('v')      #-- made here, on the default cache above


class _Lazy(Traitable):
    x: int      = T(T.ID)
    v: int      = T()
    loads       = 0

    @classmethod
    def load_data(cls, id):
        cls.loads += 1
        return {'_id': id.value, 'x': int(id.value), 'v': 5, '_rev': 1}

    @classmethod
    def exists_in_store(cls, id):
        return True


def test_is_set_and_is_valid_load_a_lazy_reference_first():
    lazy = _Lazy(_id = ID('1'))
    assert _Lazy.loads == 0
    assert lazy.is_trait_set(_Lazy.trait('v'))
    assert lazy.is_valid('v')
    assert _Lazy.loads == 1


def test_is_set_takes_a_trait_name_and_is_trait_set_a_trait():
    obj = _SetBelow(name = 'by name', v = 1, _replace = True)
    assert obj.is_set('v') and obj.is_trait_set(_SetBelow.trait('v'))
    assert not obj.is_set('items') and not obj.is_trait_set(_SetBelow.trait('items'))
    with pytest.raises(TypeError, match = 'Unknown trait'):
        obj.is_set('nope')
    with pytest.raises(TypeError):
        obj.is_set(_SetBelow.trait('v'))


def test_an_id_trait_of_a_lazy_reference_cannot_be_changed():
    lazy = _Lazy(_id = ID('2'))
    with pytest.raises(ValueError, match = "cannot change ID trait value from '2' to '3'"):
        lazy.x = 3

    assert lazy.x == 2
    assert lazy.v == 5


def test_a_nested_scope_sees_its_parent_scopes_value():
    """A value set above and read in a scope on the graph is a copy of the one above: changed in place there, it is that
    scope's own, and a scope below sees it as it is there."""
    obj = _SetBelow(name = 'c', items = [1, 2], _replace = True)
    with GRAPH_ON():
        obj.items.append(3)
        with GRAPH_ON():
            assert obj.items == [1, 2, 3]
        with GRAPH_OFF():
            assert obj.items == [1, 2, 3]

    assert obj.items == [1, 2]


def test_reload():
    rev = 0

    class X(Traitable):
        x: int = T(T.ID)

        @classmethod
        def load_data(cls, id: ID) -> dict | None:
            nonlocal rev
            rev += 1
            data = {'_id': id.value, 'x': int(id.value), '_rev': rev}
            return data

    # reload of lazy ref
    x = X.from_id(ID('1'))
    x.reload()
    assert x._rev == 1

    x.reload()
    assert x._rev == 2

    x = X.from_id(ID('2'))
    with GRAPH_ON():
        x.reload()
        assert x._rev == 3
        assert rev == 3
    assert x._rev == 3
    assert rev == 3

    x = X.from_id(ID('3'))
    with GRAPH_ON():
        y = X.from_id(ID('3'))
        assert y._rev == 4
    assert x._rev == 4


def test_load_reload_flag(monkeypatch):
    """reload=False keeps in-memory trait values; reload=True (default) refreshes from store."""
    monkeypatch.setattr('core_10x.package_refactoring.PackageRefactoring.default_class_id', lambda cls, *args, **kwargs: PyClass.name(cls))
    store: dict[str, dict]      = {}
    load_data_calls: list[str]  = []

    class X(Traitable):
        x: int = T(T.ID)
        y: int = T()

        @classmethod
        def exists_in_store(cls, id: ID) -> bool:
            return id.value in store

        @classmethod
        def load_data(cls, id: ID) -> dict | None:
            load_data_calls.append(id.value)
            return store.get(id.value)

        @classmethod
        def store(cls):
            class Store:
                def auth_user(self):
                    return 'test_user'

                def transaction(self):
                    return contextlib.nullcontext()

                def collection(self, collection_name, trait_dir = None, *, create_if_needed = False):
                    class Collection:
                        s_id_tag = '_id'

                        def create_index(self, name, trait_name):
                            return name

                        def find(self, query, _at_most = 0, _order = None):
                            return list(store.values())

                        def save(self, serialized_data):
                            id_value        = serialized_data['_id']
                            store[id_value] = serialized_data
                            return {'_rev': serialized_data.get('_rev', 0) + 1}

                        save_new = save

                    return Collection()

            return Store()

    x           = X(x = 1, y = 10, _replace = True)
    store['1']  = {'_id': '1', 'x': 1, 'y': 10, '_rev': 1}
    # Touch traits so any constructor-time lazy rev load finishes before we measure calls.
    assert x.y == 10
    x.y         = 99
    store['1']  = {'_id': '1', 'x': 1, 'y': 20, '_rev': 2}

    load_data_calls.clear()
    loaded = X.load(ID('1'), reload = False)
    assert loaded == x
    assert loaded.y == 99
    assert x.y == 99
    assert load_data_calls == ['1']  # still reads store; skips deserialize into cache

    loaded = X.load(ID('1'))
    assert loaded == x
    assert loaded.y == 20
    assert x.y == 20
    assert load_data_calls == ['1', '1']

    x.y         = 99
    store['1']  = {'_id': '1', 'x': 1, 'y': 30, '_rev': 3}
    store['2']  = {'_id': '2', 'x': 2, 'y': 40, '_rev': 1}
    load_data_calls.clear()

    many = X.load_many(reload = False)
    assert {o.x for o in many} == {1, 2}
    by_x = {o.x: o for o in many}
    assert by_x[1] == x
    assert by_x[1].y == 99
    assert x.y == 99
    assert by_x[2].y == 40

    many = X.load_many()
    by_x = {o.x: o for o in many}
    assert by_x[1].y == 30
    assert x.y == 30
    assert by_x[2].y == 40


def test_separation():
    class X(Traitable):
        x: int = RT(T.ID)
        y: int = RT()

    with GRAPH_ON() as g1:
        x1 = X(x = 1, y = 1, _replace = True)

    with GRAPH_ON() as g2:
        x2 = X(x = 1, y = 2, _replace = True)

    assert X(x = 1).y is XNone

    with g1:
        assert X(x = 1).y == 1
        with pytest.raises(RuntimeError, match = r'X/1: object not usable - origin cache is not reachable'):
            x2.get_value('y')

    with g2:
        assert X(x = 1).y == 2
        with pytest.raises(RuntimeError, match = r'X/1: object not usable - origin cache is not reachable'):
            x1.get_value('y')

    with pytest.raises(RuntimeError, match = r'X/1: object not usable - origin cache is not reachable'):
        x1.get_value('y')

    with pytest.raises(RuntimeError, match = r'X/1: object not usable - origin cache is not reachable'):
        x2.get_value('y')


def test_id_like_with_replace_and_non_id_update():
    class Cross(Traitable):
        cross: str      = RT(T.ID)  # e.g., GBP/USD or CHF/JPY
        base_ccy: str   = RT(T.ID_LIKE)  # Base (left) currency
        quote_ccy: str  = RT(T.ID_LIKE)  # Quote (right) currency
        value: str      = RT()
        value2: str     = RT()

        def cross_get(self) -> str:
            return f'{self.base_ccy}/{self.quote_ccy}'

    c1 = Cross(base_ccy = 'A', quote_ccy = 'B', value = '123', value2 = '456', _replace = True)
    assert c1.cross == 'A/B'
    assert c1.id().value == 'A/B'
    assert c1.value == '123'
    assert c1.value2 == '456'

    c2 = Cross(base_ccy = 'A', quote_ccy = 'B')
    assert c2.cross == 'A/B'
    assert c2.id().value == 'A/B'
    assert c2.value == '123'
    assert c2.value2 == '456'

    c3 = Cross(base_ccy = 'A', quote_ccy = 'B', value = '234', _replace = True)
    assert c2.cross == 'A/B'
    assert c2.id().value == 'A/B'
    assert c2.value == '234'
    assert c2.value2 is XNone

    assert c1 == c2 == c3  # all objects with the same ID are equal

    with pytest.raises(
        ValueError,
        match = re.escape('test_id_like_with_replace_and_non_id_update.<locals>.Cross.value - non-ID trait value cannot be set during initialization'),
    ):
        Cross(base_ccy = 'A', quote_ccy = 'B', value = '234')


def test_update_param_updates_only_specified_traits():
    """_update=True sets only the specified non-ID traits; unspecified traits retain their values."""

    class Item(Traitable):
        key: str    = RT(T.ID)
        alpha: str  = RT()
        beta: str   = RT()
        gamma: str  = RT()

    # Establish initial state via _replace
    i1 = Item(key = 'x', alpha = 'a', beta = 'b', gamma = 'g', _replace = True)
    assert i1.alpha == 'a'
    assert i1.beta == 'b'
    assert i1.gamma == 'g'

    # _update touches only 'alpha'; 'beta' and 'gamma' must be preserved
    i2 = Item(key = 'x', alpha = 'A', _update = True)
    assert i2.alpha == 'A'
    assert i2.beta == 'b'
    assert i2.gamma == 'g'

    # All instances with the same ID share values
    assert i1 == i2
    assert i1.alpha == 'A'


def test_update_vs_replace_semantics():
    """_replace resets all unspecified non-ID traits to XNone; _update preserves them."""

    class Record(Traitable):
        name: str   = RT(T.ID)
        field1: str = RT()
        field2: str = RT()

    # Set both non-ID traits
    r = Record(name = 'rec', field1 = 'f1', field2 = 'f2', _replace = True)
    assert r.field1 == 'f1'
    assert r.field2 == 'f2'

    # _update: only field1 changes; field2 is preserved
    Record(name = 'rec', field1 = 'f1-new', _update = True)
    assert r.field1 == 'f1-new'
    assert r.field2 == 'f2'

    # _replace: field1 changes; field2 is reset to XNone
    Record(name = 'rec', field1 = 'f1-replaced', _replace = True)
    assert r.field1 == 'f1-replaced'
    assert r.field2 is XNone


def test_new_or_update_classmethod():
    """new_or_update is a convenience wrapper for _update=True."""

    class Widget(Traitable):
        widget_id: str  = RT(T.ID)
        color: str      = RT()
        size: int       = RT()

    # Create with both non-ID traits
    w = Widget(widget_id = 'w1', color = 'red', size = 10, _replace = True)
    assert w.color == 'red'
    assert w.size == 10

    # new_or_update changes only 'color'
    w2 = Widget.new_or_update(widget_id = 'w1', color = 'blue')
    assert w2.color == 'blue'
    assert w2.size == 10  # preserved

    assert w == w2  # same ID, same shared state

    # new_or_update on a fresh ID creates a new entity
    w3 = Widget.new_or_update(widget_id = 'w2', color = 'green', size = 5)
    assert w3.color == 'green'
    assert w3.size == 5


def test_update_and_replace_together_raises():
    """Providing both _replace=True and _update=True is a programmer error and must raise."""

    class Thing(Traitable):
        key: str = RT(T.ID)
        val: str = RT()

    with pytest.raises(AssertionError, match = '_replace and _update cannot both be True'):
        Thing(key = 'k', val = 'v', _replace = True, _update = True)


def test_new_or_update_without_existing_creates_new():
    """new_or_update on a brand-new ID behaves like a normal first-time creation."""

    class Tag(Traitable):
        label: str      = RT(T.ID)
        priority: int   = RT()

    t = Tag.new_or_update(label = 'urgent', priority = 1)
    assert t.label == 'urgent'
    assert t.priority == 1


class TestExistingInstance:
    class TestablePerson(Person):
        @classmethod
        def exists_in_store(cls, id: ID) -> bool:
            return id.value == 'Ariella|Pevzner'

        @classmethod
        def load_data(cls, id: ID) -> dict | None:
            return {'_id': id.value, '_rev': 1} if id.value == 'Ariella|Pevzner' else None

    class RuntimePerson(Person):
        @classmethod
        def own_trait_definitions(cls) -> Generator[tuple[str, TraitDefinition]]:
            for trait_name, trait in Person.s_dir.items():
                if not trait.flags_on(T.RUNTIME | T.RESERVED):
                    yield trait_name, TraitModification(flags = T.RUNTIME).apply(trait.t_def)

    def test_existing_instance_api_variants(self):
        assert not self.RuntimePerson.is_storable()

        if 1:
            id_traits   = [
                {'last_name': 'Davidovich', 'first_name': 'Sasha'},
                {'last_name': 'Pevzner', 'first_name': 'Ilya'},
                {'last_name': 'Lesin', 'first_name': 'Alex'},
                {'last_name': 'Smith', 'first_name': 'John'},
            ]
            kwargs      = [
                {'weight_lbs': 170, '_replace': True},
                {},
                {'weight_lbs': 190, '_replace': True},
                {},
            ]
            classes     = [
                self.TestablePerson,
                self.TestablePerson,
                self.RuntimePerson,
                self.RuntimePerson,
            ]
            people      = [cls(**id_traits, **kwargs) for cls, id_traits, kwargs in zip(classes, id_traits, kwargs, strict = True)]

            ppl_found = [obj.__class__.existing_instance(**id_values) for obj, id_values in zip(people, id_traits, strict = True)]
            assert ppl_found == people

            # Positive / negative lookups with _throw flag
            assert self.RuntimePerson.existing_instance(last_name = 'Smith', first_name = 'John')

            assert not self.TestablePerson.existing_instance(last_name = 'Pevzner', first_name = 'Arthur', _throw = False)
            assert not self.TestablePerson.existing_instance_by_id(ID('Arthur|Pevzner'), _throw = False)

            assert self.TestablePerson.existing_instance(last_name = 'Pevzner', first_name = 'Ariella', _throw = False)
            assert self.TestablePerson.existing_instance_by_id(ID('Ariella|Pevzner'))

            for i, cls in enumerate(people):
                # existing_instance_by_id with ID and raw id value
                id1 = ppl_found[i].id()
                p3  = cls.existing_instance_by_id(_id = id1)

                id1_val = id1.value
                p4      = cls.existing_instance_by_id(_id_value = id1_val)
                assert p3 == p4

                id2_val = 'Smith|Josh'
                p5      = cls.existing_instance_by_id(_id_value = id2_val, _throw = False)
                assert p5 is None


@pytest.mark.parametrize('value', [{'x': 1}, {}, [], [1], np.float64(1.1)])
def test_any_trait(value):
    class X(Traitable):
        x: int  = T(T.ID)
        y: Any  = T()
        z: list = T()

        @classmethod
        def load_data(cls, id: ID) -> dict | None:
            return None

    with GRAPH_ON():
        x = X(x = 1, y = value, z = [value], _replace = True)
        assert x.y == value
        assert x.z[0] == value
        assert type(x.y) is type(value)
        assert type(x.z[0]) is type(value)
        s = x.serialize_object()

    with GRAPH_ON():
        x = X.deserialize_object(x.s_bclass, None, s)
        assert x.y == value
        assert x.z[0] == value
        assert type(x.y) is type(value)
        assert type(x.z[0]) is type(value)
        assert s == x.serialize_object()


@pytest.mark.parametrize('t', [T, RT])
def test_exceptions(t):
    class X(Traitable):
        x: int = t(T.ID)
        y: int = t(default = 1)

    with CACHE_ONLY():
        x       = X(_id = ID('1'))
        match   = (
            r'test_exceptions.<locals>.X/1: object is an invalid lazy reference to non-storable that does not exist in memory'
            if t is RT
            else r'test_exceptions.<locals>.X/1: object reference not found in store'
        )
        with pytest.raises(RuntimeError, match = match):
            assert x.y == 1


def test_multiple_inheritance():
    """Test universal multiple inheritance with __slots__=() and MRO resolution"""

    # Test 1: Basic multiple inheritance works
    class EntityA(Traitable):
        name: str   = RT(T.ID)
        value: int  = RT()

        def value_get(self) -> int:
            return 42

    class EntityB(Traitable):
        rev: int    = RT(T.ID)
        value: str  = RT()

        def value_get(self) -> str:
            return 'forty two'

    class Combined(EntityA, EntityB):
        extra: str = RT()

    assert EntityA.__slots__ == ()
    assert EntityB.__slots__ == ()
    assert Combined.__slots__ == ()

    # Verify MRO
    mro_names = [cls.__name__ for cls in Combined.__mro__]
    assert mro_names[:4] == ['Combined', 'EntityA', 'EntityB', 'Traitable']

    obj = Combined(name = 'test', rev = 1)

    assert obj.name == 'test'
    assert obj.value == 42
    assert obj.rev == 1

    assert isinstance(obj.T, TraitAccessor)
    assert obj.T.name.data_type is str
    assert obj.T.value.data_type is int
    assert obj.T.rev.data_type is int


def test_mutable_default():
    class X(Traitable):
        x: dict = RT(default = {})

    x = X()
    y = X()
    with GRAPH_ON():
        x.x.update(a = 1)

        assert x.x == {'a': 1}
        assert y.x == {}


def test_runtime_id_error():
    with pytest.raises(
        RuntimeError,
        match = r"<class 'test_traitable.test_runtime_id_error.<locals>.X'>.x is a RUNTIME ID trait - traitable must not be storable \(all traits must be RUNTIME\)",
    ):

        class X(Traitable):
            x: int = RT(T.ID)
            y: int = T()


def test_serialize_runtime_exogenous_reference():
    class X(Traitable):
        x: int = RT()

    x = X(x = 1)
    with pytest.raises(
        TypeError,
        match = rf'test_serialize_runtime_exogenous_reference.<locals>.X/{x.id_value()} - cannot serialize a non-storable exogenous reference',
    ):
        x.serialize(False)


def test_serialize_runtime_endogenous_reference():
    class X(Traitable):
        x: int = RT(T.ID)

    ser = X(x = 1).serialize_nx(False)
    assert ser == {'_id': [1]}

    x = Traitable.deserialize_nx(X.s_bclass, ser)
    assert isinstance(x, X)
    assert x.x == 1

    class Y(Traitable):
        x: int = RT()

    with pytest.raises(TypeError, match = r'Expected a string ID value, but found a list'):
        Y.deserialize_nx(Y.s_bclass, ser)


def test_verify_success():
    """verify() returns success when all verifiers pass and NOT_EMPTY constraints are satisfied."""

    class WithVerifier(Traitable):
        code: str   = RT()
        limit: int  = RT(0)

        def code_verify(self, t, value: str) -> RC:
            if value and not value.isalnum():
                return RC(False, 'code must be alphanumeric')
            return RC_TRUE

        def limit_verify(self, t, value: int) -> RC:
            if value is not None and value > 100:
                return RC(False, 'limit must be <= 100')
            return RC_TRUE

    e   = WithVerifier(code = 'valid', limit = 50)
    rc  = e.verify()
    assert rc
    rc.throw()


def test_verify_fails_when_verifier_returns_error():
    """verify() returns failure and error message when a verifier fails."""

    class WithVerifier(Traitable):
        code: str = RT()

        def code_verify(self, t, value: str) -> RC:
            if value and not value.isalnum():
                return RC(False, 'code must be alphanumeric')
            return RC_TRUE

    e       = WithVerifier()
    e.code  = 'invalid-code'
    assert e.code == 'invalid-code'
    rc = e.verify()
    assert not rc
    assert 'code' in rc.error().lower() or 'alphanumeric' in rc.error().lower()
    assert 'Failed in' in rc.error() or 'verify' in rc.error().lower()


def test_verify_not_called_on_set():
    """Verifiers are not run on assignment; only on verify() or save(). Invalid value can be set."""

    class WithVerifier(Traitable):
        limit: int = RT(0)

        def limit_verify(self, t, value: int) -> RC:
            if value is not None and value > 100:
                return RC(False, 'limit must be <= 100')
            return RC_TRUE

    e       = WithVerifier(limit = 50)
    e.limit = 150  # setter not defined; verifier not run on set
    assert e.limit == 150
    rc = e.verify()
    assert not rc
    assert '100' in rc.error()


class TestClassTrait:
    """Tests for cls.T.trait_name returning a ClassTrait (NamedCallable getter)."""

    class Item(Traitable):
        name: str       = T(T.ID)
        price: float    = T(0.0)
        qty: int        = T(1)

    def test_class_access_returns_class_trait(self):
        ct = self.Item.T.price
        assert isinstance(ct, ClassTrait)
        assert isinstance(ct, NamedCallable)
        assert ct.trait is self.Item.trait('price')

    def test_class_trait_name_and_cls(self):
        ct = self.Item.T.price
        assert ct.name == 'price'
        assert ct.label == 'price'
        assert ct.cls is self.Item

    def test_class_trait_is_callable_returns_instance_value(self):
        with CACHE_ONLY():
            item        = self.Item(name = 'ct_apple')
            item.price  = 1.5
            item.qty    = 3
            assert self.Item.T.price(item) == 1.5
            assert self.Item.T.qty(item) == 3

    def test_class_trait_reflects_updated_value(self):
        with CACHE_ONLY():
            item        = self.Item(name = 'ct_banana')
            item.price  = 0.5
            ct          = self.Item.T.price
            item.price  = 2.0
            assert ct(item) == 2.0

    def test_two_class_traits_are_independent(self):
        ct_price    = self.Item.T.price
        ct_qty      = self.Item.T.qty
        assert ct_price is not ct_qty
        assert ct_price.name == 'price'
        assert ct_qty.name == 'qty'

    def test_class_trait_serializes_as_class_id_and_trait_name(self):
        """serialize() emits [class_id, trait_name]; deserialization via ClassTrait.deserialize
        requires module-level classes and is tested through basket aggregator serialization."""
        ct          = self.Item.T.price
        serialized  = ct.serialize(embed = False)
        assert isinstance(serialized, list)
        assert len(serialized) == 2
        assert serialized[1] == 'price'
        # class_id uses '/' as delimiter and encodes the dotted class path
        assert 'Item' in serialized[0]

    def test_class_trait_stored_as_named_callable_trait(self):
        """ClassTrait can be stored on a NamedCallable-typed trait and called later."""

        class Pipeline(Traitable):
            extractor: NamedCallable = T()

        with CACHE_ONLY():
            item        = self.Item(name = 'ct_date')
            item.price  = 5.0
            p           = Pipeline(extractor = self.Item.T.price)
            assert p.extractor(item) == 5.0

    def test_instance_access_does_not_return_class_trait(self):
        """Accessing a trait on an instance returns the value, not a ClassTrait."""
        with CACHE_ONLY():
            item        = self.Item(name = 'ct_elderberry')
            item.price  = 7.0
            assert item.price == 7.0
            assert not isinstance(item.price, ClassTrait)


#=====================================================================================
#   Forward references between Traitable classes (analogous to typing.Self)
#=====================================================================================


class _ResolveKeyModuleLevelStub(Traitable):
    pass


class _ResolveKeyOuterStub:
    class Inner(Traitable):
        pass


class TestForwardRefTraitables:
    """Forward-reference Traitable annotations are resolved when the referenced
    class is later defined, similarly to how `Self` is replaced with `cls`."""

    def test_resolve_key_module_level_class(self):
        c = _ResolveKeyModuleLevelStub

        assert c.__qualname__ == '_ResolveKeyModuleLevelStub'

        full    = PyClass.name(c)
        dot     = full.rfind('.')
        assert dot >= 0
        embedded_key = f'{full[:dot]}.Peer'

        assert TraitableFwdRef.resolve_key(c, 'Peer') == embedded_key

    def test_resolve_key_nested_class_replaces_trailing_segment_only(self):
        inn = _ResolveKeyOuterStub.Inner

        assert inn.__qualname__ == '_ResolveKeyOuterStub.Inner'

        full            = PyClass.name(inn)
        dot             = full.rfind('.')
        embedded_key    = f'{full[:dot]}.Peer'

        assert TraitableFwdRef.resolve_key(inn, 'Peer') == embedded_key

    @staticmethod
    def _exec_module(source: str, module_name: str):
        """Execute `source` in a fresh module-like namespace and return the module.

        Simulates a real `.py` file so that annotations are resolved against the
        module's globals (not a function's locals).
        """
        import types as _types

        mod                         = _types.ModuleType(module_name)
        mod.__dict__['__name__']    = module_name
        # Make the module discoverable for `from __future__ import annotations` /
        # forward-ref eval that consults `sys.modules[cls.__module__].__dict__`.
        sys.modules[module_name] = mod
        try:
            exec(compile(source, f'<{module_name}>', 'exec'), mod.__dict__)
        except BaseException:
            sys.modules.pop(module_name, None)
            raise
        return mod

    def test_module_level_mutual_forward_ref(self):
        """A and B reference each other at module scope; both data_types resolve."""
        source  = (
            'from __future__ import annotations\n'
            'from core_10x.trait_definition import T\n'
            'from core_10x.traitable import Traitable\n'
            '\n'
            'class A(Traitable):\n'
            '    aid: int = T(T.ID)\n'
            '    b: B = T()\n'
            '\n'
            'class B(Traitable):\n'
            '    bid: int = T(T.ID)\n'
            '    a: A = T()\n'
        )
        mod     = self._exec_module(source, 'test_traitable_fwd_ref_mod_level')
        try:
            cls_a, cls_b = mod.A, mod.B
            assert cls_a.trait('b').data_type is cls_b
            assert cls_b.trait('a').data_type is cls_a
            assert cls_a.trait('b').t_def.data_type is cls_b
            assert cls_b.trait('a').t_def.data_type is cls_a

            with CACHE_ONLY(), DEBUG_ON(), CONVERT_VALUES_OFF():
                a   = cls_a(aid = 1)
                b   = cls_b(bid = 2)
                a.b = b
                b.a = a
                assert a.b is b
                assert b.a is a
        finally:
            sys.modules.pop('test_traitable_fwd_ref_mod_level', None)

    def test_function_local_forward_ref(self):
        """Forward refs work even when both classes are defined inside a function.

        With `from __future__ import annotations` (active in this file), the
        annotation `b: B` becomes the string 'B' automatically, so explicit
        quoting is unnecessary (and would produce the wrong stringified form).
        """

        class A(Traitable):
            aid: int    = T(T.ID)
            b: B        = T()  # forward ref to B defined just below

        class B(Traitable):
            bid: int    = T(T.ID)
            a: A        = T()

        assert A.trait('b').data_type is B
        assert B.trait('a').data_type is A

        with CACHE_ONLY():
            a   = A(aid = 1)
            b   = B(bid = 2)
            a.b = b
            b.a = a
            assert a.b is b
            assert b.a is a

    def test_self_reference_via_forward_ref_string(self):
        """A class forward-referencing itself by name (not Self) still resolves."""

        class Ref(Traitable):
            nid: int    = T(T.ID)
            parent: Ref = T()  # self-forward-ref by name (not via Self)

        assert Ref.trait('parent').data_type is Ref

        with CACHE_ONLY():
            root            = Ref(nid = 1)
            child           = Ref(nid = 2)
            child.parent    = root
            assert child.parent is root

    def test_unresolved_forward_ref_leaves_placeholder(self):
        """If the referenced class is never defined, the trait data type stays
        a disposable placeholder subclass that raises on use."""

        class HasUnresolved(Traitable):
            hid: int                        = T(T.ID)
            ghost: NeverDefinedTraitable    = T()  # noqa: F821 - intentionally never defined

        key = TraitableFwdRef.resolve_key(HasUnresolved, 'NeverDefinedTraitable')

        ph = HasUnresolved.trait('ghost').data_type

        assert ph.__name__.startswith('_TraitableFwdRefPlaceholder#')
        assert ph.__name__.split('#', 1)[1] == key

        assert key in Traitable.s_fwd_ref_pending

        assert any(entry[0] is HasUnresolved and entry[1] == 'ghost' for entry in Traitable.s_fwd_ref_pending[key])

        with pytest.raises(TypeError, match = r'NeverDefinedTraitable` is not defined'):
            ph()

        # Other tests assume no orphaned pending registrations.
        Traitable.s_fwd_ref_pending.pop(key, None)

    def test_non_identifier_string_annotation_still_errors(self):
        """A non-identifier string annotation (e.g. `list[B]`) with an unknown
        name does NOT get registered as a forward ref — it must error as before."""
        with pytest.raises(TypeError, match = 'undeclared name in string annotation'):

            class _BadFwd(Traitable):
                key: int                                = T(T.ID)
                items: list[NeverEverExistsTraitable]   = T()  # noqa: F821

    def test_missing_annotation_name_errors_on_placeholder_use(self):
        """Missing imports like `date` become placeholders; using the trait must
        report that the name is not defined."""
        source  = (
            'from __future__ import annotations\n'
            'from core_10x.trait_definition import T\n'
            'from core_10x.traitable import Traitable\n'
            '\n'
            'class MissingDate(Traitable):\n'
            '    key: str = T(T.ID)\n'
            '    md_date: date = T()\n'
        )
        mod     = self._exec_module(source, 'test_traitable_missing_date_ann')
        try:
            missing_date    = mod.MissingDate
            ph              = missing_date.trait('md_date').data_type
            assert ph.__name__.startswith('_TraitableFwdRefPlaceholder#')
            assert ph.__name__.endswith('.date')

            unresolved = r'`test_traitable_missing_date_ann\.date` is not defined'
            with CACHE_ONLY(), CONVERT_VALUES_OFF(), DEBUG_ON():
                obj = missing_date(key = 'a')
                with pytest.raises(TraitMethodError, match = unresolved):
                    obj.md_date = '2025-03-12'

            with CACHE_ONLY(), CONVERT_VALUES_ON():
                obj2 = missing_date(key = 'b')
                with pytest.raises(TraitMethodError, match = unresolved):
                    obj2.md_date = '2025-03-12'

            with pytest.raises(TypeError, match = unresolved):
                ph()
        finally:
            key = TraitableFwdRef.resolve_key(mod.MissingDate, 'date')
            Traitable.s_fwd_ref_pending.pop(key, None)
            sys.modules.pop('test_traitable_missing_date_ann', None)


#=====================================================================================
#   TS_TIME / TS_USER store-side trait flags
#=====================================================================================


def test_ts_flag_values_and_common_bit():
    assert T.TS_TIME.value() == 0x1000
    assert T.TS_USER.value() == 0x2000
    assert T.TS.value() == T.TS_TIME.value() | T.TS_USER.value()
    # Exclusive kinds under any-bit flags_on:
    assert not (T.TS_TIME.value() & T.TS_USER.value())


def test_event_base_uses_ts_flags():
    at  = EventBase.trait('_at')
    who = EventBase.trait('_who')
    assert at.flags_on(T.TS)
    assert who.flags_on(T.TS)
    assert (at.flags & T.TS.value()) == T.TS_TIME.value()
    assert (who.flags & T.TS.value()) == T.TS_USER.value()
    assert at.flags_on(T.TS_TIME)
    assert who.flags_on(T.TS_USER)
    assert not at.flags_on(T.TS_USER)
    assert not who.flags_on(T.TS_TIME)
    assert not at.flags_on(T.RUNTIME)
    assert not who.flags_on(T.RUNTIME)
    assert EventBase.is_storable()


def test_ts_time_wrong_type_integrity():
    with pytest.raises(RuntimeError, match = r'BadTime.when - str TS traits must be TS_USER'):

        class BadTime(Traitable):
            when: str   = T(T.TS_TIME)
            x: int      = T()


def test_ts_user_wrong_type_integrity():
    with pytest.raises(RuntimeError, match = r'BadUser.who - int trait cannot be a TS trait'):

        class BadUser(Traitable):
            who: int    = T(T.TS_USER)
            x: int      = T()


def test_ts_runtime_integrity():
    with pytest.raises(RuntimeError, match = r'must be storable'):

        class BadRt(Traitable):
            when: datetime  = RT(T.TS_TIME)
            x: int          = T()


def test_ts_bare_flag_integrity():
    with pytest.raises(RuntimeError, match = r'BareTs.meta - str TS traits must be TS_USER'):

        class BareTs(Traitable):
            meta: str   = T(T.TS)
            x: int      = T()


def test_ts_both_bits_integrity():
    with pytest.raises(RuntimeError, match = r'BothBits.when - datetime TS traits must be TS_TIME'):

        class BothBits(Traitable):
            when: datetime  = T(T.TS_TIME | T.TS_USER)
            x: int          = T()


def test_serialize_skips_ts_traits_and_post_serialize_marks_ts_fields():
    from core_10x.ts_store import TS_FIELDS_TAG, TsStore

    class Ev(Traitable, keep_history = False):
        name: str           = T(T.ID)
        saved_at: datetime  = T(T.TS_TIME)
        saved_by: str       = T(T.TS_USER)

    class Store:
        add_ts = TsStore.add_ts

    with CACHE_ONLY():
        ev      = Ev(name = 'e1')
        blob    = ev.serialize_object(False)
        assert 'saved_at' not in blob
        assert 'saved_by' not in blob
        assert blob['name'] == 'e1'

        ev.__class__.store  = classmethod(lambda cls: Store())
        post                = ev.post_serialize(blob)
        assert post[TS_FIELDS_TAG] == {
            'saved_at': T.TS_TIME.value(),
            'saved_by': T.TS_USER.value(),
        }
        assert 'saved_at' not in post
        assert 'saved_by' not in post
        assert 'saved_at' not in blob  # original not mutated


class SelectivePostSerializeEv(Traitable, keep_history = False, immutable = False):
    """Marks only ``saved_at`` for stamping — optional TS introduction on save."""

    value: int          = T(0)
    saved_at: datetime  = T(T.TS_TIME)
    saved_by: str       = T(T.TS_USER)

    def post_serialize(self, serialized_data: dict) -> dict:
        if not self._rev:
            return self.store().add_ts('saved_at', T.TS_TIME, dict(serialized_data))
        return self.store().add_ts('saved_by', T.TS_USER, dict(serialized_data)) | {'saved_at': self.saved_at}


def test_selective_post_serialize_skips_hydrate_for_omitted_ts_traits(ts_instance):
    """Custom post_serialize may inject only some TS traits; save hydrates those only."""
    ts_instance.username = 'test_user'
    with ts_instance:
        ev = SelectivePostSerializeEv()
        ev.save().throw()
        at = ev.saved_at
        assert ev.is_set('saved_at')
        assert not ev.is_set('saved_by')

        ev.save().throw()  #-- a newly marked store-side trait is not a change by itself
        assert not ev.is_set('saved_by')

        ev.value = 1
        ev.save().throw()
        assert ev.is_set('saved_at')
        assert ev.is_set('saved_by')
        assert ev.saved_at == at

        ev.reload()
        assert ev.saved_at == at


def test_runtime_unsets_ts_flags():
    class Ev(Traitable, keep_history = False):
        name: str           = T(T.ID)
        saved_at: datetime  = T(T.TS_TIME)
        saved_by: str       = T(T.TS_USER)

    runtime_ev  = Ev.runtime()
    rt_at       = runtime_ev.trait('saved_at')
    rt_by       = runtime_ev.trait('saved_by')
    assert rt_at.flags_on(T.RUNTIME)
    assert rt_by.flags_on(T.RUNTIME)
    assert not rt_at.flags_on(T.TS)
    assert not rt_by.flags_on(T.TS)
    assert not rt_at.flags_on(T.TS_TIME)
    assert not rt_by.flags_on(T.TS_USER)
    # Original class unchanged
    assert Ev.trait('saved_at').flags_on(T.TS)
    assert (Ev.trait('saved_at').flags & T.TS.value()) == T.TS_TIME.value()


@pytest.mark.parametrize('mode', [BSaveRefs.NONE, BSaveRefs.ALL, BSaveRefs.NEW_ONLY, True, False])
class TestCycles:
    class Ref(Traitable):
        ref: Self   = T()
        lref: list  = T()

    class Embeddable(AnonymousTraitable):
        ref: Self   = T()
        lref: list  = T()

    @pytest.fixture(autouse = True)
    def duck_db(self):
        with DuckDbStore():
            yield

    @classmethod
    def _serialization_context(cls, node):
        if node is cls.Ref:
            return contextlib.nullcontext()
        assert node is cls.Embeddable
        return pytest.raises(TraitMethodError, match = r'circular embedded serialization')

    @pytest.mark.parametrize('node', [Ref, Embeddable])
    def test_root_over_mutual_cycle(self, mode, node):
        a       = node()
        b       = node()
        a.ref   = b
        b.ref   = a
        root    = node()
        if node is self.Embeddable:  # a is held by b: an embedded object has one holder
            with pytest.raises(ValueError, match = 'is held by'):
                root.ref = a
            return

        root.ref = a
        with self._serialization_context(node):
            root.serialize_object(save_references = int(mode))

    @pytest.mark.parametrize('node', [Ref, Embeddable])
    def test_mutual_cycle(self, mode, node):
        a       = node()
        b       = node()
        a.ref   = b
        b.lref  = [a]
        with self._serialization_context(node):
            a.serialize_object(save_references = int(mode))

    @pytest.mark.parametrize('node', [Ref, Embeddable])
    def test_self_cycle(self, mode, node):
        a       = node()
        a.ref   = a
        with self._serialization_context(node):
            a.serialize_object(save_references = int(mode))

    @pytest.mark.parametrize('node', [Ref, Embeddable])
    def test_tree(self, mode, node):
        """Non-cyclic embed chain still serializes to a nested payload."""
        a       = node()
        b       = node()
        a.ref   = b
        a.lref  = [b] if node is self.Ref else [node()]  # an embedded object is stored in one place: the list gets its own
        ser     = a.serialize_object(save_references = int(mode))
        assert isinstance(ser, dict)
        assert ser.get('ref') is not None


def test_renamed_name_trait_hides_name():
    """When name_trait is not 'name', .name is not a trait."""

    class Mkt(NamedTraitable, name_trait = 'mkt_name', keep_history = False):
        mkt_name: str = T(T.ID)

    class Spot(Mkt):
        offset: int = T(0)

    class Cal(NamedTraitable, keep_history = False):
        pass

    # Storable endogenous ids lazy-load unless the cache is the only store.
    with CACHE_ONLY():
        mkt = Mkt(mkt_name = 'SOFR')
        assert mkt.mkt_name == 'SOFR'
        with pytest.raises(AttributeError):
            _ = mkt.name
        with pytest.raises(AttributeError):
            mkt.name = 'OTHER'

        spot = Spot(mkt_name = 'SONIA')
        assert spot.mkt_name == 'SONIA'
        with pytest.raises(AttributeError):
            _ = spot.name

        cal = Cal(name = 'UK')
        assert cal.name == 'UK'


def test_runtime_subclass_of_storable_hides_reserved_traits():
    class Stored(Traitable, keep_history = False):
        k: str = T(T.ID)
        v: int = T(0)

    class Transient(Stored):
        k = M(flags = (T.RUNTIME, None))
        v = M(flags = (T.RUNTIME, None))

    assert Stored.is_storable()
    assert not Transient.is_storable()
    assert Transient.trait('_rev') is None
    assert Transient.trait('_collection_name') is None

    with CACHE_ONLY():
        t = Transient(k = 'a')
        assert t.v == 0
        for trait_name in ('_rev', '_collection_name'):
            assert not hasattr(t, trait_name)
            with pytest.raises(AttributeError):
                setattr(t, trait_name, 'x')


#---------------------------------------------------------------------------
#   describe_class
#---------------------------------------------------------------------------


class _DescribeBase(Traitable):
    """A base."""

    k: str = T(T.ID)
    a: int = T(1)
    b: int = T(2)


class _DescribeChild(_DescribeBase):
    b: int = M(default = 5)
    c: str = T()


class _DescribeEmbeddable(Traitable, embeddable = True):
    x: int = T()


def test_describe_class_header_and_class_facts():
    d = _DescribeChild.describe_class()
    assert {k: d[k] for k in ('name', 'class_id', 'bases', 'storable', 'embeddable')} == {
        'name': '_DescribeChild',
        'class_id': PackageRefactoring.find_class_id(_DescribeChild),
        'bases': ['_DescribeBase'],
        'storable': True,
        'embeddable': False,
    }
    assert _DescribeBase.describe_class()['doc'] == 'A base.'
    assert _DescribeEmbeddable.describe_class()['embeddable'] is True


def test_describe_class_traits_and_inherited_from():
    traits = {t['name']: t for t in _DescribeChild.describe_class()['traits']}
    assert traits['k']['inherited_from'] == '_DescribeBase'
    assert traits['a']['inherited_from'] == '_DescribeBase'
    assert 'inherited_from' not in traits['b']  # modified via M(): a new Trait object, so it counts as own
    assert traits['b']['default'] == 5
    assert 'inherited_from' not in traits['c']
    assert 'RESERVED' in traits['_rev']['flags']  # reserved traits are included; filtering is up to the consumer


def test_embeddable_save_says_it_has_no_collection():
    """A bare save() of an embeddable instance fails with the real reason, however collection() is asked."""
    with CACHE_ONLY():
        rc = _DescribeEmbeddable(x = 1).save()
    assert not rc
    assert "'embeddable' traitable may not have a collection" in str(rc.error())

    with pytest.raises(AssertionError, match = 'may not have a collection'):
        _DescribeEmbeddable.collection(None, create_if_needed = True)


class _HeldLeaf(Traitable, embeddable = True):
    v: int = T()


class _HeldPart(Traitable, embeddable = True):
    x: int          = T()
    leaf: _HeldLeaf = T()


class _Holder(Traitable):
    name: str           = T(T.ID)
    part: _HeldPart     = T()
    parts: list         = T()
    preview: _HeldPart  = RT()


class TestEmbeddedSingleHolder:
    """
    An embedded object is stored in one place: one stored trait of one holder, or one container in it.
    A stored trait refuses a second holder at the assignment; a container is checked when its holder is serialized.
    """

    def test_a_second_holder_is_refused_at_the_assignment(self):
        with CACHE_ONLY():
            a, b, p = _Holder(name = 'sh_a1'), _Holder(name = 'sh_b1'), _HeldPart(x = 1)
            a.part  = p

            with pytest.raises(ValueError, match = r'_HeldPart/\w+ is held by _Holder/sh_a1\.part: it cannot also be held by _Holder/sh_b1\.part'):
                b.part = p
            assert b.part is XNone

    def test_a_move_needs_a_release(self):
        with CACHE_ONLY():
            a, b, p = _Holder(name = 'sh_a2'), _Holder(name = 'sh_b2'), _HeldPart(x = 1)
            a.part  = p
            a.part  = XNone
            b.part  = p
            assert b.part is p

            with pytest.raises(ValueError, match = r'is held by _Holder/sh_b2\.part'):
                a.part = p

    def test_set_again_where_it_is(self):
        with CACHE_ONLY():
            a, p    = _Holder(name = 'sh_a3'), _HeldPart(x = 1)
            a.part  = p
            a.part  = p
            assert a.part is p

    def test_a_runtime_trait_is_not_a_holder(self):
        with CACHE_ONLY():
            a, b, p     = _Holder(name = 'sh_a4'), _Holder(name = 'sh_b4'), _HeldPart(x = 1)
            a.preview   = p
            b.preview   = p
            b.part      = p
            a.preview   = p
            assert (a.preview, b.preview, b.part) == (p, p, p)

    def test_twice_in_one_container(self):
        with CACHE_ONLY():
            a, p    = _Holder(name = 'sh_a5'), _HeldPart(x = 1)
            a.parts = []
            a.parts.append(p)
            a.parts.append(p)  # nothing sees either append

            with pytest.raises(TraitMethodError, match = r'is stored twice: in _Holder/sh_a5\.parts and in _Holder/sh_a5\.parts'):
                a.serialize_object()

    def test_a_trait_and_a_container_of_one_holder(self):
        with CACHE_ONLY():
            a, q    = _Holder(name = 'sh_a6'), _HeldPart(x = 1)
            a.part  = q
            a.parts = [q]

            with pytest.raises(TraitMethodError, match = r'is stored twice: in _Holder/sh_a6\.part and in _Holder/sh_a6\.parts'):
                a.serialize_object()

    def test_two_holders_through_containers(self):
        with CACHE_ONLY():
            a, b, r             = _Holder(name = 'sh_a7'), _Holder(name = 'sh_b7'), _HeldPart(x = 1)
            a.parts, b.parts    = [r], [r]
            a.serialize_object()  # the first to be serialized takes it

            with pytest.raises(TraitMethodError, match = r'is held by _Holder/sh_a7\.parts: it cannot also be held by _Holder/sh_b7\.parts'):
                b.serialize_object()

    def test_a_move_through_a_container(self):
        """Taking it out of the container is the release: nothing has to be told."""
        with CACHE_ONLY():
            a, b, p = _Holder(name = 'sh_a8'), _Holder(name = 'sh_b8'), _HeldPart(x = 1)
            a.parts = [p]
            a.serialize_object()

            a.parts.remove(p)
            b.parts = [p]
            assert b.serialize_object()['parts'][1] == {'x': 1, 'leaf': None}
            a.serialize_object()

            c = _Holder(name = 'sh_c8')
            b.parts.remove(p)
            c.part = p  # the same through a trait

    def test_nested_embedding_records_the_direct_holder(self):
        with CACHE_ONLY():
            a, p, other, leaf   = _Holder(name = 'sh_a9'), _HeldPart(x = 1), _HeldPart(x = 2), _HeldLeaf(v = 1)
            p.leaf              = leaf
            a.part              = p
            a.serialize_object()

            with pytest.raises(ValueError, match = r'_HeldLeaf/\w+ is held by _HeldPart/\w+\.leaf'):
                other.leaf = leaf

    def test_loading_records_the_holder(self):
        with DuckDbStore():
            a, b    = _Holder(name = 'sh_a10'), _Holder(name = 'sh_b10')
            a.part  = _HeldPart(x = 1)
            a.save().throw()
            assert a.reload()  # builds a new embedded object from the store

            with pytest.raises(ValueError, match = r'is held by _Holder/sh_a10\.part'):
                b.part = a.part

    def test_the_record_is_per_scope(self):
        with CACHE_ONLY():
            a, b, p = _Holder(name = 'sh_a11'), _Holder(name = 'sh_b11'), _HeldPart(x = 1)
            a.part  = p

            with Scenario():
                a.part = XNone
                b.part = p  # a move inside the Scenario

            with pytest.raises(ValueError, match = r'is held by _Holder/sh_a11\.part'):
                b.part = p  # outside, a still holds it

    def test_an_embeddable_serialized_on_its_own_is_not_checked(self):
        with CACHE_ONLY():
            a, p = _Holder(name = 'sh_a12'), _HeldPart(x = 1)
            assert p.serialize(True) == {'x': 1, 'leaf': None}
            a.part = p
            assert p.serialize(True) == {'x': 1, 'leaf': None}

    def test_find_holders_with_and_without_a_record(self):
        with CACHE_ONLY():
            a, p, q, leaf   = _Holder(name = 'sh_a13'), _HeldPart(x = 1), _HeldPart(x = 2), _HeldLeaf(v = 1)
            p.leaf          = leaf
            a.part          = p  # recorded at the assignment
            a.parts         = []
            a.parts.append(q)  # no record: found by the scan

            cache = BTP.current().cache()
            for obj in (p, q, leaf):
                holders = cache.find_holders([obj])
                assert [(type(holder), holder.id().value) for holder in holders] == [(_Holder, 'sh_a13')]


class TestTraitNameCollisions:
    """A trait may not replace an inherited attribute that is not a trait, nor be replaced by one."""

    class Base(Traitable):
        key: str = RT(T.ID)
        foo: int = RT()

    class Mixin:
        def foo(self):
            return 'mixin'

    @staticmethod
    def collides(*names: str):
        return pytest.raises(TypeError, match = r'(.|\n)*'.join(f'`{name}`: trait name collides' for name in names))

    @staticmethod
    def collides_inherited(name: str):
        return pytest.raises(TypeError, match = f'`{name}`: inherited trait collides')

    def test_inherited_attribute(self):
        with self.collides('history'):

            class _Defined(Traitable):  # its own definition hides Traitable.history from getattr(cls, ...)
                history: str = RT()

        with self.collides('load'):

            class _AnnotationOnly(Traitable):
                load: str

        with self.collides('save'):

            class _OwnDefinitions(Traitable):
                s_own_trait_definitions = {'save': RT(data_type = int)}

        with self.collides('id'):

            class _Kernel(Traitable):
                id: str = RT()

    def test_every_collision_is_reported(self):
        with self.collides('save', 'load'):

            class _Two(Traitable):
                save: str = RT()
                load: str = RT()

    def test_mixin_attribute(self):
        with self.collides('foo'):

            class _MixinFirst(self.Mixin, self.Base):
                foo: int = RT()

        with self.collides_inherited('foo'):

            class _MixinFirstNotRedefined(self.Mixin, self.Base):
                pass

        class _MixinLast(self.Base, self.Mixin):  # the inherited trait comes first in the MRO
            foo: int = RT()

        class _MixinLastNotRedefined(self.Base, self.Mixin):
            pass

    @pytest.mark.parametrize('attr', [5, None, lambda self: 5])
    def test_attribute_over_an_inherited_trait(self, attr):
        with self.collides_inherited('foo'):
            type(self.Base)('Derived', (self.Base,), {'foo': attr, '__module__': __name__})

    def test_annotated_value_over_an_inherited_trait(self):
        with self.collides_inherited('foo'):

            class _Annotated(self.Base):
                foo: int = 5

    def test_redefined_and_modified_traits_are_allowed(self):
        class Redefined(self.Base):
            foo: str = RT('a')

        class Modified(self.Base):
            foo = M(default = 2)

        class WithGetter(self.Base):
            def foo_get(self):
                return 3

        assert (Redefined(key = 'a').foo, Modified(key = 'a').foo, WithGetter(key = 'a').foo) == ('a', 2, 3)

    def test_trait_deleted_in_a_base_may_come_back(self):
        class Renamed(NamedTraitable, name_trait = 'code'):
            code: str = T(T.ID)

        class NamedAgain(Renamed, name_trait = 'name'):
            code: str = T()
            name: str = T(T.ID)

        assert Renamed.trait('name') is None
        assert NamedAgain.trait('name')
