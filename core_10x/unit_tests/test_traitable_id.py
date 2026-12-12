from datetime import date

import pytest
from core_10x.exec_control import GRAPH_ON, INTERACTIVE
from core_10x.traitable import RT, T, Traitable
from core_10x.traitable_id import ID
from core_10x.ts_store import TsStore
from core_10x.xdate_time import XDateTime
from py10x_kernel import BSaveRefs

#----------------------------------------------------------------------------
#   Construction & basic attributes
#----------------------------------------------------------------------------


def test_id_default_construction():
    i = ID()
    assert i.value is None
    assert i.collection_name is None


def test_id_with_value_only():
    i = ID('abc')
    assert i.value == 'abc'
    assert i.collection_name is None


def test_id_with_value_and_collection():
    i = ID('abc', 'col')
    assert i.value == 'abc'
    assert i.collection_name == 'col'


#----------------------------------------------------------------------------
#   __bool__
#----------------------------------------------------------------------------


def test_id_bool_truthy_with_value():
    assert ID('abc')
    assert bool(ID('abc', 'col'))


def test_id_bool_falsy_without_value():
    assert not ID()
    assert not ID(None)
    assert not ID('')


#----------------------------------------------------------------------------
#   __repr__
#----------------------------------------------------------------------------


def test_id_repr_without_collection():
    assert repr(ID('abc')) == 'abc'


def test_id_repr_with_collection():
    assert repr(ID('abc', 'col')) == 'col/abc'


def test_id_repr_none_value():
    assert repr(ID()) == 'None'


#----------------------------------------------------------------------------
#   __eq__ and __hash__
#----------------------------------------------------------------------------


def test_id_equality_same_value_and_collection():
    assert ID('x', 'c') == ID('x', 'c')


def test_id_equality_same_value_no_collection():
    assert ID('x') == ID('x')


def test_id_inequality_different_values():
    assert ID('x') != ID('y')


def test_id_inequality_different_collections():
    assert ID('x', 'a') != ID('x', 'b')


def test_id_not_equal_to_non_id():
    assert ID('x') != 'x'
    assert ID('x') != 42


def test_id_hashable_in_set():
    s = {ID('a', 'c'), ID('b', 'c'), ID('a', 'c')}
    assert len(s) == 2


def test_id_usable_as_dict_key():
    d = {ID('k', 'c'): 'value'}
    assert d[ID('k', 'c')] == 'value'


#----------------------------------------------------------------------------
#   __lt__ and ordering (total_ordering)
#----------------------------------------------------------------------------


def test_id_lt_compares_collection_first():
    # ('a', 'z') < ('b', 'a') because 'a' < 'b'
    assert ID('z', 'a') < ID('a', 'b')


def test_id_lt_compares_value_when_collection_equal():
    assert ID('a', 'c') < ID('b', 'c')


def test_id_not_lt_when_equal():
    assert not (ID('a', 'c') < ID('a', 'c'))


def test_id_total_ordering_le_ge_gt():
    assert ID('a') <= ID('a')
    assert ID('a') <= ID('b')
    assert ID('b') >= ID('a')
    assert ID('b') > ID('a')


def test_id_sortable():
    ids = [ID('c'), ID('a'), ID('b')]
    assert sorted(ids) == [ID('a'), ID('b'), ID('c')]


def test_id_lt_none_collection_raises_type_error_vs_named():
    # Python 3 does not order None against strings, so mixing None and non-None
    # collection_names raises TypeError — document that boundary here.
    with pytest.raises(TypeError):
        _ = ID('z', None) < ID('a', 'c')


def test_id_lt_returns_not_implemented_for_non_id():
    result = ID('a').__lt__('x')
    assert result is NotImplemented


def test_id_eq_returns_not_implemented_for_non_id():
    result = ID('a').__eq__('x')
    assert result is NotImplemented


#---------------------------------------------------------------------------
# Unshared IDs, and agreement with the kernel's TID
#---------------------------------------------------------------------------


def test_unshared_ids_are_distinct():
    """Two objects under construction are not the same entity, so their (valueless) IDs
    must not compare equal -- otherwise a set collapses them and only one survives."""
    a, b    = ID(), ID()
    alias   = a
    assert a == alias, 'an unshared ID is still equal to itself'
    assert a != b


def test_unshared_id_is_not_equal_to_a_valued_one():
    assert ID() != ID('x')
    assert ID('x') != ID()


def test_id_eq_and_hash_agree_with_tid():
    """Python's ID rule (traitable_id.py) and the kernel's TID rule (cxx10x tid.h) are two
    separate implementations of one contract; this holds them together."""
    from core_10x.exec_control import CACHE_ONLY, INTERACTIVE
    from core_10x.trait_definition import T
    from core_10x.traitable import Traitable

    class Q(Traitable):
        name: str = T(T.ID)

    with CACHE_ONLY(), INTERACTIVE():
        unshared_a, unshared_b  = Q(), Q()
        shared                  = Q(name = 'q', _replace = True)
        same_id                 = Q(name = 'q')

        for left, right in ((unshared_a, unshared_a), (unshared_a, unshared_b), (shared, same_id), (unshared_a, shared)):
            assert (left.id() == right.id()) is left.xid()._equals(right.xid()), (left.id(), right.id())
            if left.id() == right.id() and left.id().value is not None:
                assert hash(left.id()) == hash(right.id())
            # The kernel still hashes invalid TIDs -- it needs them distinct inside
            # tracked_objects(), whose set never outlives the call.
            assert left.xid()._hash() == right.xid()._hash() or left.id() != right.id()


def test_unshared_traitable_cannot_be_put_in_a_set():
    """Refused rather than silently filed under a hash share() will change.

    Hashing an unshared traitable and then sharing it would leave the entry under the old
    hash: `in`, .get() and .remove() would all miss it while it kept the object alive. The
    kernel still hashes an invalid TID internally -- see _hash above -- because the
    containers it uses for those never outlive the share.
    """
    from core_10x.exec_control import CACHE_ONLY, INTERACTIVE
    from core_10x.trait_definition import T
    from core_10x.traitable import Traitable

    class R(Traitable):
        name: str = T(T.ID)

    with CACHE_ONLY(), INTERACTIVE():
        pending = R()
        with pytest.raises(TypeError, match = 'not hashable'):
            set().add(pending)
        with pytest.raises(TypeError, match = 'not hashable'):
            hash(pending.id())

        pending.name = 'landed'
        assert pending.share(False)

        # Hashable once the ID has landed, and stable from here on.
        holder = {pending}
        assert pending in holder
        assert hash(pending) == hash(R(name = 'landed'))


def test_same_id_of_different_classes_is_not_equal():
    """The class is part of a traitable's identity, as in the kernel's TID: same ID value and collection, different class."""

    class A(Traitable):
        name: str = RT(T.ID)

    class B(Traitable):
        name: str = RT(T.ID)

    class C(A):
        pass

    a, b, c = A(name = 'x'), B(name = 'x'), C(name = 'x')
    assert a.id() == b.id() == c.id()
    assert a != b and a != c
    assert hash(a) != hash(b) and hash(a) != hash(c)
    assert len({a, b, c}) == 3
    assert a == A(name = 'x') and hash(a) == hash(A(name = 'x'))
    assert A.same_values(a, 'x')


class _PendingId(Traitable):
    a: int = RT(T.ID)
    b: int = RT(T.ID)


def test_id_trait_values_of_unshared_endogenous():
    with INTERACTIVE():
        obj     = _PendingId()
        obj.a   = 1
        assert obj.id().value is None
        obj.b = 2
        assert obj.id().value is None
        assert obj.id_trait_values() == {'a': 1, 'b': 2}
        assert obj.id_trait_values(b = 3) == {'a': 1, 'b': 3}
        assert obj.morph(b = 3).id().value == '1|3'


def test_id_trait_values_and_morph_unknown_trait_names():
    class R(Traitable):
        name: str = RT(T.ID)
        age: int  = RT()

    obj = R(name = 'a')
    assert obj.morph(name = 'b').name == 'b'
    for method in (obj.id_trait_values, obj.morph):
        with pytest.raises(TypeError, match = r'R\.nmae - unknown trait'):
            method(nmae = 'b')
        with pytest.raises(TypeError, match = r'R\.age - not an ID trait'):
            method(age = 1)

    assert obj.id_trait_values(nmae = 'b', age = 1, _ignore_unknown_traits = True) == {'name': 'a'}
    assert obj.morph(nmae = 'b', age = 1, _ignore_unknown_traits = True) == obj


class _PendingRef(Traitable, keep_history = False):
    a: int          = T(T.ID)
    b: int          = T(T.ID)
    peer: Traitable = T()


class _Embedded(Traitable, embeddable = True):
    nxt: Traitable = T()


def test_saving_reference_to_unshared_endogenous_names_the_problem():
    with TsStore.instance_from_uri('duckdb://'), INTERACTIVE():
        pending     = _PendingRef()
        pending.a   = 1
        holder      = _PendingRef(a = 2, b = 2)  #-- serialize_object() returns None without an ID value, so go through a holder
        holder.peer = pending
        with pytest.raises(Exception, match = 'cannot copy the TID of an unshared endogenous traitable'):
            holder.serialize_object(BSaveRefs.ALL)


def test_circular_embedded_serialization_is_still_detected():
    obj     = _Embedded()
    obj.nxt = obj
    with pytest.raises(Exception, match = 'circular embedded serialization'):
        obj.serialize_nx(True)


#----------------------------------------------------------------------------
#   Escaping \ and | in endogenous IDs
#----------------------------------------------------------------------------


class Pair(Traitable):
    x: str = RT(T.ID)
    y: str = RT(T.ID)


@pytest.mark.parametrize('first, second', [
    (('a|', 'b'), ('a', '|b')),
    (('a\\', '|b'), ('a', '\\|b')),
    (('a', ''), ('a|', '')),
    (('', '|'), ('|', '')),
])
def test_distinct_id_values_give_distinct_ids(first, second):
    a = Pair(x = first[0], y = first[1])
    b = Pair(x = second[0], y = second[1])
    assert a.id().value != b.id().value
    assert a is not b


@pytest.mark.parametrize('x, y, expected', [
    ('a', 'b', 'a|b'),
    ('a|', 'b', 'a\\||b'),
    ('a\\', 'b', 'a\\\\|b'),
    ('a', '', 'a|'),
])
def test_id_escapes_separator_and_backslash(x, y, expected):
    assert Pair(x = x, y = y).id().value == expected


#----------------------------------------------------------------------------
#   Date IDs do not depend on the display format
#----------------------------------------------------------------------------


class Dated(Traitable):
    name: str   = RT(T.ID)
    d: date     = RT(T.ID)
    value: int  = RT()


@pytest.fixture
def set_date_format():
    """Sets the process-wide display format, as the first read of EnvVars.date_format does; restores it after."""
    original = XDateTime.s_default_format
    yield XDateTime.set_default_format
    XDateTime.set_default_format(original)


@pytest.mark.parametrize('fmt', [XDateTime.FORMAT_ISO, XDateTime.FORMAT_US, XDateTime.FORMAT_EU])
def test_date_id_does_not_depend_on_display_format(set_date_format, fmt):
    set_date_format(XDateTime.FORMAT_X10)
    before          = Dated(name = 'a', d = date(2026, 11, 15))
    before.value    = 1
    set_date_format(fmt)
    after = Dated(name = 'a', d = date(2026, 11, 15))
    assert after.id().value == before.id().value == 'a|20261115'
    assert after.value == 1


@pytest.mark.parametrize('fmt, expected', [
    (XDateTime.FORMAT_ISO,  '2026-11-15'),
    (XDateTime.FORMAT_US,   '11/15/2026'),
])
def test_date_display_follows_display_format(set_date_format, fmt, expected):
    set_date_format(fmt)
    assert Dated.trait('d').to_str(date(2026, 11, 15)) == expected


#----------------------------------------------------------------------------
#   Bool IDs
#----------------------------------------------------------------------------


class Flagged(Traitable):
    name: str   = RT(T.ID)
    on: bool    = RT(T.ID)


@pytest.mark.parametrize('on, expected', [(True, 'a|1'), (False, 'a|0')])
def test_bool_id_part(on, expected):
    assert Flagged(name = 'a', on = on).id().value == expected


#----------------------------------------------------------------------------
#   Float IDs
#----------------------------------------------------------------------------


class Priced(Traitable):
    name: str   = RT(T.ID)
    px: float   = RT(T.ID)
    qty: int    = RT()


@pytest.mark.parametrize('px, expected', [
    (1,             'a|1.0'),
    (1.0,           'a|1.0'),
    (1.5,           'a|1.5'),
    (0,             'a|0'),
    (0.0,           'a|0'),
    (-0.0,          'a|0'),
    (float('nan'),  'a|nan'),
    (float('inf'),  'a|inf'),
])
def test_float_id_part(px, expected):
    assert Priced(name = 'a', px = px).id().value == expected


@pytest.mark.parametrize('first, second', [(1, 1.0), (0, -0.0)])
def test_equal_floats_share_values(first, second):
    Priced(name = 'a', px = first).qty = 7
    assert Priced(name = 'a', px = second).qty == 7


#----------------------------------------------------------------------------
#   A RUNTIME ID_LIKE trait in a storable class
#----------------------------------------------------------------------------


class Routed(Traitable, keep_history = False):
    source: str     = RT(T.ID_LIKE)
    provider: str   = T(T.ID)
    tenor: str      = T(T.ID)
    quote: float    = T()

    def provider_get(self) -> str:
        return f'{self.source} feed'


def test_runtime_id_like_trait_in_a_storable_class():
    with TsStore.instance_from_uri('duckdb://'):
        with GRAPH_ON():
            q = Routed(source = 'A', tenor = '5Y', quote = 1.5, _update = True)
            assert q.id().value == 'A feed|5Y'
            assert q.id_trait_values() == {'source': 'A', 'provider': 'A feed', 'tenor': '5Y'}
            assert 'source' not in q.serialize_object()
            assert q.save()

        with GRAPH_ON():
            assert Routed.existing_instance(source = 'A', tenor = '5Y').quote == 1.5

        with GRAPH_ON():
            q = Routed.load(ID('A feed|5Y'))
            assert q.quote == 1.5
            assert q.id_trait_values() == {'provider': 'A feed', 'tenor': '5Y'}     #-- loaded: source has no value
            assert q.id_trait_values(source = 'B') == {'source': 'B', 'provider': 'A feed', 'tenor': '5Y'}
            assert q.morph(tenor = '10Y').id().value == 'A feed|10Y'


#----------------------------------------------------------------------------
#   ID trait values of a lazy reference
#----------------------------------------------------------------------------


class Quoted(Traitable, keep_history = False):
    mkt: str        = T(T.ID)
    tenor: str      = T(T.ID)
    quote: float    = T()


@pytest.mark.parametrize(
    'lazy_reference',
    (
        lambda: Quoted.existing_instance(mkt = 'SOFR', tenor = '5Y'),
        lambda: Quoted.existing_instance_by_id(_id_value = 'SOFR|5Y'),
    ),
    ids = ('existing_instance', 'existing_instance_by_id'),
)
def test_id_trait_values_and_morph_of_a_lazy_reference(lazy_reference):
    with TsStore.instance_from_uri('duckdb://'):
        with GRAPH_ON():
            assert Quoted(mkt = 'SOFR', tenor = '5Y', quote = 1.5, _update = True).save()

        #-- nothing is read first: the reference is loaded for its ID traits
        with GRAPH_ON():
            assert lazy_reference().id_trait_values() == {'mkt': 'SOFR', 'tenor': '5Y'}

        with GRAPH_ON():
            assert lazy_reference().morph(tenor = '10Y').id().value == 'SOFR|10Y'
