"""One stored object referenced from two holders that live in different caches.

`Conv` lives in the graph, `Owner` (when its class is global_cache) in the default cache, and both hold a lazy reference to the
same `Cal`. Each reference gets the cache of its holder, so `Cal` is known in both. It must be loaded from the store once,
and a getter that reads it through both holders must not be invalidated while it runs.
"""

import pytest
from core_10x.exec_control import BTP, GRAPH_ON
from core_10x.traitable import RT, T, Traitable
from core_10x.ts_store import TsStore


class Cal(Traitable):
    name: str   = T(T.ID)
    days: list  = T()
    _days: set  = RT()

    def _days_get(self) -> set:
        return set(self.days)


class Owner(Traitable):
    name: str   = T(T.ID)
    cal: Cal    = T()


class Conv(Traitable):
    name: str       = T(T.ID)
    owner: Owner    = T()
    cal: Cal        = T()


class Reader(Traitable):
    name: str   = T(T.ID)
    first: int  = RT()
    second: int = RT()

    def first_get(self) -> int:     #-- Cal through Owner
        return len(Conv(name = self.name).owner.cal._days)

    def second_get(self) -> int:    #-- first, then Cal through Conv
        return self.first + len(Conv(name = self.name).cal._days)


class CalDC(Cal, global_cache = True): ...


class OwnerDC(Owner, global_cache = True): ...


class OwnerOfCalDC(Owner, global_cache = True):
    cal: CalDC = T()


class ConvOwnerDC(Conv):
    owner: OwnerDC = T()


class ConvAllDC(Conv):
    owner: OwnerOfCalDC = T()
    cal: CalDC          = T()


class ReaderOwnerDC(Reader):
    def first_get(self) -> int:
        return len(ConvOwnerDC(name = self.name).owner.cal._days)

    def second_get(self) -> int:
        return self.first + len(ConvOwnerDC(name = self.name).cal._days)


class ReaderAllDC(Reader):
    def first_get(self) -> int:
        return len(ConvAllDC(name = self.name).owner.cal._days)

    def second_get(self) -> int:
        return self.first + len(ConvAllDC(name = self.name).cal._days)


def _second_and_loads(monkeypatch, cal_class, owner_class, conv_class, reader_class, name: str) -> tuple:
    """Stores cal <- owner <- conv, drops them from memory, and reads `second` in a graph: (second, the caches Cal was loaded into)."""
    default_cache   = BTP.current().cache()
    load_data       = cal_class.load_data.__func__
    loads           = []

    def counted_load_data(cls, id):
        loads.append('default' if BTP.current().cache() is default_cache else 'graph')
        return load_data(cls, id)

    with TsStore.instance_from_uri('duckdb://'):
        cal     = cal_class(name = name, days = [1, 2, 3], _replace = True)
        owner   = owner_class(name = name, cal = cal, _replace = True)
        conv    = conv_class(name = name, owner = owner, cal = cal, _replace = True)
        for obj in (cal, owner, conv):
            obj.save().throw()
        for obj in (conv, owner, cal):
            obj.evict_from_cache()

        monkeypatch.setattr(cal_class, 'load_data', classmethod(counted_load_data))
        with GRAPH_ON():
            return reader_class(name = name).second, loads


def test_no_default_cache_class_loads_once_into_the_graph(monkeypatch):
    assert _second_and_loads(monkeypatch, Cal, Owner, Conv, Reader, 'plain') == (6, ['graph'])


def test_both_default_cache_loads_once_into_the_default_cache(monkeypatch):
    assert _second_and_loads(monkeypatch, CalDC, OwnerOfCalDC, ConvAllDC, ReaderAllDC, 'all') == (6, ['default'])


def test_default_cache_holder_only_loads_once_into_the_default_cache(monkeypatch):
    assert _second_and_loads(monkeypatch, Cal, OwnerDC, ConvOwnerDC, ReaderOwnerDC, 'owner') == (6, ['default'])


@pytest.fixture
def cal_to_load_in_both_caches():
    """In a graph: a stored Cal still to load in the graph (through Conv) and in the default cache (through OwnerDC)."""
    name = 'both'
    with TsStore.instance_from_uri('duckdb://'):
        cal     = Cal(name = name, days = [1, 2, 3], _replace = True)
        owner   = OwnerDC(name = name, cal = cal, _replace = True)
        conv    = ConvOwnerDC(name = name, owner = owner, cal = cal, _replace = True)
        for obj in (cal, owner, conv):
            obj.save().throw()
        for obj in (conv, owner, cal):
            obj.evict_from_cache()

        with GRAPH_ON():
            conv = ConvOwnerDC(name = name)
            conv.cal        #-- loads Conv: its Cal is known to the graph
            conv.owner.cal  #-- loads OwnerDC: its Cal is known to the default cache
            yield name


def test_an_object_made_by_id_is_the_one_in_the_cache_above(cal_to_load_in_both_caches, monkeypatch):
    default_cache   = BTP.current().default_cache()
    load_data       = Cal.load_data.__func__
    loads           = []

    def counted_load_data(cls, id):
        loads.append(BTP.current().cache() is default_cache)
        return load_data(cls, id)

    monkeypatch.setattr(Cal, 'load_data', classmethod(counted_load_data))
    assert Cal(name = cal_to_load_in_both_caches).days == [1, 2, 3]
    assert loads == [True]


def test_replacing_below_the_cache_above_is_refused(cal_to_load_in_both_caches):
    with pytest.raises(ValueError, match = 'origin cache'):
        Cal(name = cal_to_load_in_both_caches, days = [9], _replace = True)


@pytest.mark.parametrize('load', [lambda: Cal.load(Cal(name = 'above').id()), lambda: Cal.load_many()[0]], ids = ['load', 'load_many'])
def test_an_object_still_to_load_above_is_loaded_there_by_load(load):
    """Not into the scope that calls load(): its values would be gone with it, and the object would count as loaded."""
    with TsStore.instance_from_uri('duckdb://'):
        cal = Cal(name = 'above', days = [1, 2, 3], _replace = True)
        cal.save().throw()
        cal.evict_from_cache()

        ref = Cal.existing_instance(name = 'above')     #-- off-graph, and still to load
        with GRAPH_ON():
            assert load().days == [1, 2, 3]

        assert ref.days == [1, 2, 3]


def test_load_many_of_a_global_cache_class_in_a_scope_with_its_own_cache_loads_above_it():
    with TsStore.instance_from_uri('duckdb://'):
        cal = CalDC(name = 'many', days = [1, 2, 3], _replace = True)
        cal.save().throw()
        cal.evict_from_cache()

        with GRAPH_ON():
            loaded, = CalDC.load_many()
            assert loaded.days == [1, 2, 3]

        assert loaded.days == [1, 2, 3]


def test_load_of_an_object_already_loaded_above_refreshes_the_current_scope_only():
    """As reload() does: the scope above keeps what it has."""
    with TsStore.instance_from_uri('duckdb://'):
        cal = Cal(name = 'loaded', days = [1], _replace = True)
        cal.save().throw()
        with BTP.create_root():     #-- as another process would: the stored days change
            stored      = Cal.existing_instance(name = 'loaded')
            stored.days = [1, 2]
            stored.save().throw()

        with GRAPH_ON():
            assert Cal.load(cal.id()).days == [1, 2]
            assert cal.days == [1, 2]

        assert cal.days == [1]
