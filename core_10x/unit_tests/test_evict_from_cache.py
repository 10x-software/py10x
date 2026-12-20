import pytest
from core_10x.exec_control import GRAPH_ON, INTERACTIVE
from core_10x.traitable import RT, T, Traitable
from core_10x.ts_store import TsStore


class Evictable(Traitable):
    name: str       = T(T.ID)
    value: int      = T(0)
    doubled: int    = RT()

    def doubled_get(self) -> int:
        return 2 * self.value


class EvictableReader(Traitable):
    name: str   = T(T.ID)
    total: int  = RT()

    def total_get(self) -> int:
        return Evictable(name = self.name).doubled + 1


class EvictingReader(Traitable):
    name: str   = T(T.ID)
    total: int  = RT()

    def total_get(self) -> int:
        obj     = Evictable(name = self.name)
        value   = obj.value
        obj.evict_from_cache()
        return value


def test_an_evicted_object_is_not_found_in_memory():
    with TsStore.instance_from_uri('duckdb://'):
        obj = Evictable(name = 'a', value = 1, _update = True)
        assert Evictable.existing_instance(name = 'a').value == 1

        obj.evict_from_cache()
        assert Evictable.existing_instance(name = 'a', _throw = False) is None

        #-- as if it had never been constructed: a new one starts empty
        assert Evictable(name = 'a').value == 0


def test_an_evicted_stored_object_is_loaded_again():
    with TsStore.instance_from_uri('duckdb://'):
        obj = Evictable(name = 'b', value = 1, _update = True)
        obj.save().throw()
        obj.value = 5   #-- not saved: lost with the eviction
        obj.evict_from_cache()

        loaded = Evictable.existing_instance(name = 'b')
        assert loaded.value == 1
        assert loaded._rev == 1


def test_a_value_computed_from_an_evicted_object_is_computed_again():
    with TsStore.instance_from_uri('duckdb://'), GRAPH_ON():
        obj     = Evictable(name = 'c', value = 1, _update = True)
        reader  = EvictableReader(name = 'c')
        assert reader.total == 3

        obj.evict_from_cache()
        assert reader.total == 1    #-- from a new, empty object


def test_an_evicted_handle_is_not_usable():
    with TsStore.instance_from_uri('duckdb://'):
        obj = Evictable(name = 'd', value = 1, _update = True)
        obj.evict_from_cache()
        with pytest.raises(RuntimeError, match = 'evicted from the cache'):
            obj.value


def test_evicting_from_an_inner_scope_is_refused():
    with TsStore.instance_from_uri('duckdb://'):
        obj = Evictable(name = 'e', value = 1, _update = True)
        with GRAPH_ON():
            with pytest.raises(ValueError, match = 'only in the scope that made it'):
                obj.evict_from_cache()

        assert Evictable.existing_instance(name = 'e').value == 1


def test_a_handle_made_in_a_graph_that_has_read_the_object_evicts_the_graphs_part():
    """Such a handle belongs to the graph, the nearest scope that knows the object, so its eviction is not refused.
    It takes out what the graph knows of the object; the object stays in the scope it lives in."""
    with TsStore.instance_from_uri('duckdb://'):
        outer = Evictable(name = 'g', value = 1, _update = True)
        with GRAPH_ON():
            before = Evictable(name = 'g')      #-- the graph doesn't know the object yet: this handle is of the scope above
            with pytest.raises(ValueError, match = 'only in the scope that made it'):
                before.evict_from_cache()

            outer.value = 5     #-- a what-if: the graph knows the object now
            reader      = EvictableReader(name = 'g')
            assert reader.total == 11

            second = Evictable(name = 'g')
            second.evict_from_cache()
            with pytest.raises(RuntimeError, match = 'evicted from the cache'):
                _ = second.value

            assert outer.value == 1     #-- the what-if is gone, and what was computed from it
            assert reader.total == 3
            assert Evictable.existing_instance(name = 'g').value == 1

        assert outer.value == 1


def test_evicting_an_object_with_no_id_is_refused():
    with INTERACTIVE():
        obj = Evictable()
        with pytest.raises(ValueError, match = 'no ID yet'):
            obj.evict_from_cache()


def test_evicting_inside_a_getter_that_read_the_object_is_refused():
    with TsStore.instance_from_uri('duckdb://'), GRAPH_ON():
        Evictable(name = 'f', value = 1, _update = True)
        with pytest.raises(Exception, match = 'set/invalidate during get'):
            EvictingReader(name = 'f').total
