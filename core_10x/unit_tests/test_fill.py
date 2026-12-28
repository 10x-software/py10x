"""An object is filled from what the store returned in one way, whichever call does it (docs/global_cache_plan.md, 0d)."""

from datetime import datetime

import pytest
from core_10x.exec_control import BTP, DEFAULT_CACHE, GRAPH_OFF, GRAPH_ON
from core_10x.traitable import T, Traitable
from core_10x.ts_store import TsStore

REVISIONS = []


class Filled(Traitable):
    name: str   = T(T.ID)
    v: int      = T()

    def deserialize_traits(self, trait_values):
        REVISIONS.append(self.get_revision())   #-- as the fill gets to the traits
        super().deserialize_traits(trait_values)


class HalfFilled(Traitable):
    name: str   = T(T.ID)
    v: int      = T()
    w: int      = T()
    readable    = True

    @classmethod
    def w_deserialize(cls, trait, value):
        if not cls.readable:
            raise ValueError('w cannot be read')
        return value


FILLS       = dict(
    lazy_load   = lambda ref: ref.v,
    reload      = lambda ref: ref.reload(),
    load        = lambda ref: type(ref).load(ref.id()),
    load_many   = lambda ref: type(ref).load_many(),
    as_of       = lambda ref: type(ref).as_of(ref.id(), datetime.max),
)
REFRESHES   = {name: fill for name, fill in FILLS.items() if name != 'lazy_load'}     #-- a lazy load fills once


def _stored(cls, name: str, **values) -> Traitable:
    """A stored object, at revision 1, that is still to load."""
    obj = cls(name = name, **values, _replace = True)
    obj.save().throw()
    obj.evict_from_cache()
    return cls.existing_instance(name = name)


@pytest.mark.parametrize('fill', FILLS.values(), ids = FILLS.keys())
def test_the_revision_is_set_before_the_traits_of_an_object_still_to_load(fill):
    with TsStore.instance_from_uri('duckdb://'):
        ref = _stored(Filled, 'to load', v = 1)
        REVISIONS.clear()
        fill(ref)
        assert REVISIONS == [1]


@pytest.mark.parametrize('fill', REFRESHES.values(), ids = REFRESHES.keys())
def test_the_revision_is_set_before_the_traits_in_a_refresh(fill):
    with TsStore.instance_from_uri('duckdb://'):
        ref = _stored(Filled, 'loaded', v = 1)
        assert ref.v == 1
        with BTP.create_root():     #-- as another process would: the stored revision moves on
            stored      = Filled.existing_instance(name = 'loaded')
            stored.v    = 2
            stored.save().throw()

        REVISIONS.clear()
        fill(ref)
        assert REVISIONS == [2]
        assert ref.v == 2


@pytest.mark.parametrize('scope', [GRAPH_ON, GRAPH_OFF], ids = ['GRAPH_ON', 'GRAPH_OFF'])
def test_reload_under_default_cache_of_an_object_still_to_load_fills_it_once(scope):
    """The lazy load has filled the cache the processor is on: the scope around it is not the one to compare with."""
    with TsStore.instance_from_uri('duckdb://'):
        ref = _stored(Filled, 'default', v = 1)
        REVISIONS.clear()
        with scope(), DEFAULT_CACHE():
            assert ref.reload()

        assert REVISIONS == [1]


@pytest.mark.xfail(reason = 'the revision is set first, so a half-filled object has the stored one: docs/global_cache_plan.md, 0d', strict = True)
@pytest.mark.parametrize('fill', FILLS.values(), ids = FILLS.keys())
def test_an_object_whose_fill_raised_is_not_saved_over_the_stored_one(fill, monkeypatch):
    with TsStore.instance_from_uri('duckdb://'):
        ref = _stored(HalfFilled, 'half', v = 1, w = 2)
        monkeypatch.setattr(HalfFilled, 'readable', False)
        with pytest.raises(Exception, match = 'w cannot be read'):
            fill(ref)

        monkeypatch.undo()
        ref.save()      #-- accepted today: the object counts as loaded, at the stored revision, with no w
        with BTP.create_root():
            assert HalfFilled.existing_instance(name = 'half').w == 2
