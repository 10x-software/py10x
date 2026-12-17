"""Unit tests for the Bundle facility (core_10x.traitable.Bundle).

A `Bundle` is a `Traitable` whose subclasses all share the bundle base's
collection.  The first concrete subclass becomes the *bundle base*
(``s_bundle_base``); every further subclass is a *member*.

``Bundle.collection`` on a member opens the base collection, then
``extend_trait_dir`` with that member's ``s_dir`` so hybrid stores promote
member-specific columns progressively (no ``member.collection = base.collection``
rebind).

Because all members live in one collection, the serialized record carries a
class id that lets the framework rebuild the right concrete subclass.
``Bundle`` supports two flavors, selected by the ``members_known`` keyword
on the bundle base:

* ``members_known=False`` (default): members are *not* tracked.  Each member
  serializes its full ``PackageRefactoring`` class id and deserialization
  goes through the package refactoring registry.
* ``members_known=True``: members register themselves on the base under
  ``cls.__name__``.  Each member serializes just its short class name and
  deserialization is a dict lookup on the base.
"""

from __future__ import annotations

import json
from datetime import timezone, UTC

import pytest
from core_10x.exec_control import CACHE_ONLY
from core_10x.package_refactoring import PackageRefactoring
from core_10x.traitable import RT, Bundle, BundleHistory, NotStorableHelper, StorableHelperAsOf, T, Traitable

#---------------------------------------------------------------------------
# Bundle with members_known=True - short-name registry
#---------------------------------------------------------------------------


class Animals(Bundle, members_known = True):
    """Bundle base with an explicit member registry."""

    name: str = T(T.ID)


class Dog(Animals):
    breed: str = T()


class Cat(Animals):
    indoor: bool = T()


class TestBundleMembersKnown:
    def test_base_class_is_set_to_first_subclass(self):
        assert Animals.s_bundle_base is Animals
        assert Dog.s_bundle_base is Animals
        assert Cat.s_bundle_base is Animals

    def test_members_registered_by_short_name(self):
        members = Animals.s_bundle_members
        assert isinstance(members, dict)
        assert members['Dog'] is Dog
        assert members['Cat'] is Cat

    def test_serialize_class_id_returns_short_name(self):
        assert Dog.serialize_class_id() == 'Dog'
        assert Cat.serialize_class_id() == 'Cat'

    def test_deserialize_class_id_round_trip(self):
        assert Animals.deserialize_class_id(Dog.serialize_class_id()) is Dog
        assert Animals.deserialize_class_id(Cat.serialize_class_id()) is Cat

    def test_deserialize_unknown_member_raises(self):
        with pytest.raises(ValueError, match = 'unknown bundle member'):
            Animals.deserialize_class_id('Hamster')

    def test_deserialize_empty_id_raises(self):
        with pytest.raises(ValueError, match = 'missing serialized class ID'):
            Animals.deserialize_class_id('')

    def test_is_bundle_for_base_and_members(self):
        # is_bundle() must be True for any class that overrode
        # serialize_class_id, which Bundle does.
        assert Animals.is_bundle()
        assert Dog.is_bundle()
        assert Cat.is_bundle()

    def test_serialize_class_id_func_differs_from_traitable(self):
        """Underlying function for `serialize_class_id` is the Bundle override,
        not the Traitable default.  This is the property `is_bundle()` is
        *intended* to detect."""
        assert Animals.serialize_class_id.__func__ is not Traitable.serialize_class_id.__func__
        assert Dog.serialize_class_id.__func__ is not Traitable.serialize_class_id.__func__


#---------------------------------------------------------------------------
# Bundle with members_known=False (default) - full class-id form
#---------------------------------------------------------------------------


class Vehicles(Bundle):
    """Bundle base without a member registry (default)."""

    plate: str = T(T.ID)


class Car(Vehicles):
    doors: int = T()


class TestBundleMembersUnknown:
    def test_base_class_is_set(self):
        assert Vehicles.s_bundle_base is Vehicles
        assert Car.s_bundle_base is Vehicles

    def test_no_member_registry(self):
        assert Vehicles.s_bundle_members is None

    def test_serialize_class_id_is_package_refactoring_id(self):
        from core_10x.package_refactoring import PackageRefactoring

        sid = Car.serialize_class_id()
        assert isinstance(sid, str)
        assert sid == PackageRefactoring.find_class_id(Car)

    def test_deserialize_class_id_resolves_via_package_refactoring(self):
        sid = Car.serialize_class_id()
        assert Vehicles.deserialize_class_id(sid) is Car

    def test_deserialize_empty_id_raises(self):
        with pytest.raises(ValueError, match = 'missing serialized class ID'):
            Vehicles.deserialize_class_id('')

    def test_is_bundle_true_even_without_registry(self):
        assert Vehicles.is_bundle()
        assert Car.is_bundle()


#---------------------------------------------------------------------------
# Bundle vs. plain Traitable
#---------------------------------------------------------------------------


class TestIsBundleDistinguishesPlainTraitable:
    class _PlainTraitable(Traitable):
        pid: str = T(T.ID)

    def test_plain_traitable_serialize_class_id_is_none(self):
        assert self._PlainTraitable.serialize_class_id() is None

    def test_plain_traitable_serialize_class_id_func_matches_traitable(self):
        """The underlying function for `serialize_class_id` on a non-Bundle
        Traitable IS the Traitable default - this is the property
        ``is_bundle()`` is *meant* to test by-function-identity."""
        assert self._PlainTraitable.serialize_class_id.__func__ is Traitable.serialize_class_id.__func__

    def test_plain_traitable_is_not_a_bundle(self):
        assert not self._PlainTraitable.is_bundle()


#---------------------------------------------------------------------------
# Storable requirement for direct (non-base) members
#---------------------------------------------------------------------------


class TestBundleStorableRequirement:
    def test_non_storable_member_rejected(self):
        """A member that is not storable (no stored ID trait) is rejected by
        Bundle.__init_subclass__.

        We use an *abstract* bundle base (no ID traits, hence not storable
        itself).  The base passes the first-subclass branch and is therefore
        not checked.  A second subclass that also lacks ID traits goes
        through the storable assertion.
        """

        class _AbstractBundle(Bundle, members_known = True):
            pass  # no ID trait -> not storable

        # Base itself is allowed (storable check only applies to subsequent
        # subclasses) and the registry is initialized.
        assert _AbstractBundle.s_bundle_base is _AbstractBundle
        assert _AbstractBundle.s_bundle_members == {}

        with pytest.raises(RuntimeError, match = 'is not storable'):

            class _NonStorableMember(_AbstractBundle):
                pass  # still no ID trait -> not storable

    def test_storable_member_accepted(self):
        """A member with a stored ID trait passes the storable check and registers."""

        class _AbstractBundle2(Bundle, members_known = True):
            pass

        class _StorableMember(_AbstractBundle2):
            mid: str = T(T.ID)

        assert _AbstractBundle2.s_bundle_members['_StorableMember'] is _StorableMember


#---------------------------------------------------------------------------
# Non-storable bundle base + storable members - history classes must STILL
# share a single history collection (lazily created on the bundle base).
#---------------------------------------------------------------------------


class AbstractAnimals(Bundle, members_known = True):
    """Bundle base without ID traits - not storable on its own."""


class Wolf(AbstractAnimals):
    name: str       = T(T.ID)
    howl_pitch: int = T()


class Bear(AbstractAnimals):
    name: str   = T(T.ID)
    den: str    = T()


class TestBundleHistoryWithNonStorableBase:
    """When the bundle base is non-storable but the members are storable, the
    members' history classes must still share a common ``<Base>#history``
    collection.  The fix is to lazily create the bundle base's history class
    when the first storable member is encountered (so subsequent siblings can
    register against it as Bundle members)."""

    def test_lazy_base_history_class_created(self):
        # The non-storable bundle base now has a history class lazily attached.
        base_hist = AbstractAnimals.s_history_class
        assert isinstance(base_hist, type)
        assert issubclass(base_hist, BundleHistory)
        assert base_hist.__name__ == 'AbstractAnimals#history'
        assert base_hist.s_traitable_class is AbstractAnimals
        assert base_hist.s_bundle_base is base_hist

    def test_member_history_classes_are_bundle_members_of_lazy_base(self):
        base_hist = AbstractAnimals.s_history_class
        wolf_hist = Wolf.s_history_class
        bear_hist = Bear.s_history_class

        assert wolf_hist.s_bundle_base is base_hist
        assert bear_hist.s_bundle_base is base_hist

        # AbstractAnimals is members_known=True, so its lazy history class is too.
        assert base_hist.s_bundle_members is not None
        assert base_hist.s_bundle_members['Wolf#history'] is wolf_hist
        assert base_hist.s_bundle_members['Bear#history'] is bear_hist

    def test_member_history_classes_share_base_history_collection(self, bundle_history_store):
        # History members open base history collection then union own s_dir.
        base_hist = AbstractAnimals.s_history_class
        assert Wolf.s_history_class.collection() is base_hist.collection()
        assert Bear.s_history_class.collection() is base_hist.collection()

    def test_lazy_base_storage_helper_promotes_non_storable_base(self, bundle_history_store):
        """The non-storable bundle base also gets a real (storable) storage
        helper at the same time as its lazy history class so base.collection()
        works for cross-member queries. Members open that same physical collection."""
        assert not AbstractAnimals.is_storable()
        assert Wolf.collection() is not None
        assert Bear.collection() is not None
        assert Wolf.collection() is Bear.collection()
        assert Wolf.collection() is AbstractAnimals.collection()

    def test_storage_helper_after_promotion_within_as_of(self, bundle_history_store):
        """Helper cache is ephemeral; a real ``s_history_class`` must re-derive WithHistory."""
        from datetime import datetime

        from core_10x.traitable import AsOfContext, StorableHelperWithHistory

        class AbstractBase(Bundle, members_known = True):
            """Bundle base without ID traits - not storable on its own."""

        assert not AbstractBase.s_history_class
        assert isinstance(AbstractBase.s_storage_helper, NotStorableHelper)
        with AsOfContext(as_of_time = datetime.now(UTC).replace(tzinfo = None)):
            class Derived(AbstractBase):
                name: str = T(T.ID)

            assert AbstractBase.s_history_class  # promotion installed a real history class
            assert type(AbstractBase.s_storage_helper) is StorableHelperAsOf
            assert type(AbstractBase.s_storage_helper_cached) is StorableHelperAsOf

        assert AbstractBase.s_storage_helper_cached is None
        assert type(AbstractBase.s_storage_helper) is StorableHelperWithHistory

    def test_member_main_record_routes_to_base_collection(self, bundle_history_store):
        """Saving a storable member of a NON-storable bundle base actually
        persists to a real collection (the base's) - the whole point of
        promoting the base's storage helper.  Without the lazy promotion, the
        base's helper would be ``NotStorableHelper`` and the save would
        silently no-op."""
        w = Wolf(name = 'wolf_main')
        assert w._rev == 0
        w.howl_pitch = 7
        w.save().throw()

        b       = Bear(name = 'bear_main')
        b.den   = 'oak_hollow'
        b.save().throw()

        # Both members landed in the SAME (base's) collection.
        base_coll = AbstractAnimals.collection()
        assert base_coll is Wolf.collection()
        assert base_coll is Bear.collection()

        docs = {doc['_id']: doc for doc in base_coll.find()}
        assert w.id().value in docs
        assert b.id().value in docs
        assert docs[w.id().value]['_cls'] == 'Wolf'
        assert docs[w.id().value]['howl_pitch'] == 7
        assert docs[b.id().value]['_cls'] == 'Bear'
        assert docs[b.id().value]['den'] == 'oak_hollow'

        # Schema store: member-specific scalar traits must promote to SQL columns
        # (union of all members' trait dirs), not sit only in the JSON blob.
        store       = bundle_history_store
        coll_name   = base_coll.collection_name()
        sql_cols    = set(base_coll._collection_columns()) - {'_id', '_rev', '_data'}

        for obj, member_field in (
            (w, 'howl_pitch'),
            (b, 'den'),
        ):
            assert member_field in base_coll.col_trait_dir
            data = store._con.execute(
                f'SELECT _data FROM "{coll_name}" WHERE _id = ?',
                [obj.id_value()],
            ).fetchone()[0]
            blob = json.loads(data)
            if store.s_supports_add_column_if_not_exists:
                row = store._con.execute(
                    f'SELECT "{member_field}" FROM "{coll_name}" WHERE _id = ?',
                    [obj.id_value()],
                ).fetchone()
                assert row[0] == obj.get_value(member_field)
                assert member_field in sql_cols
                assert member_field not in blob
            else:
                assert member_field not in sql_cols
                assert member_field in blob
                assert blob[member_field] == obj.get_value(member_field)

    def test_member_history_records_share_lazy_base_history_collection(self, bundle_history_store):
        """History records for storable members of a non-storable bundle base
        all land in the ONE lazily-created ``<Base>#history`` collection,
        mirroring the storable-base case."""
        w               = Wolf(name = 'wolf_hist', _replace = True)
        w.howl_pitch    = 3
        w.save().throw()

        b       = Bear(name = 'bear_hist', _replace = True)
        b.den   = 'cave'
        b.save().throw()

        base_hist_coll = AbstractAnimals.s_history_class.collection()
        assert Wolf.s_history_class.collection() is base_hist_coll
        assert Bear.s_history_class.collection() is base_hist_coll

        cls_values = {doc['_cls'] for doc in base_hist_coll.find()}
        assert {'Wolf#history', 'Bear#history'} <= cls_values

    def test_member_history_query_filters_by_class_with_lazy_base(self, bundle_history_store):
        """``Wolf.history()`` returns only Wolf history records even though
        Wolves and Bears live in the same shared (lazily-created) history
        collection on the non-storable base."""
        w               = Wolf(name = 'wolf_filter', _replace = True)
        w.howl_pitch    = 5
        w.save().throw()

        b       = Bear(name = 'bear_filter', _replace = True)
        b.den   = 'pine'
        b.save().throw()

        wolf_history = list(Wolf.history())
        bear_history = list(Bear.history())

        assert all(h['_cls'] == 'Wolf#history' for h in wolf_history)
        assert all(h['_cls'] == 'Bear#history' for h in bear_history)

        wolf_ids = {h['_traitable_id'] for h in wolf_history}
        bear_ids = {h['_traitable_id'] for h in bear_history}
        assert w.id().value in wolf_ids
        assert b.id().value in bear_ids
        assert b.id().value not in wolf_ids
        assert w.id().value not in bear_ids


#---------------------------------------------------------------------------
# The serialized class id leads a bundle's endogenous ID: classes sharing the
# bundle collection may have equal ID traits.
#---------------------------------------------------------------------------


class TestBundleIdIncludesClassId:
    def test_members_with_equal_id_traits_get_distinct_ids(self):
        with CACHE_ONLY():
            d = Dog(name = 'twin')
            c = Cat(name = 'twin')
            a = Animals(name = 'twin')
            assert (d.id().value, c.id().value, a.id().value) == ('Dog|twin', 'Cat|twin', 'Animals|twin')
            assert d is not c

    def test_members_unknown_id_uses_full_class_id(self):
        with CACHE_ONLY():
            assert Car(plate = 'twin').id().value == f'{Car.serialize_class_id()}|twin'

    def test_id_trait_values_are_escaped(self):
        with CACHE_ONLY():
            assert Dog(name = 'a|b').id().value == 'Dog|a\\|b'

    def test_plain_traitable_id_has_no_class_id(self):
        with CACHE_ONLY():
            assert TestIsBundleDistinguishesPlainTraitable._PlainTraitable(pid = 'twin').id().value == 'twin'

    def test_members_with_equal_id_traits_are_stored_apart(self, bundle_history_store):
        d       = Dog(name = 'twin_store', _replace = True)
        d.breed = 'lab'
        d.save().throw()

        c           = Cat(name = 'twin_store', _replace = True)
        c.indoor    = True
        c.save().throw()

        docs = {doc['_id']: doc for doc in Animals.collection().find() if doc['name'] == 'twin_store'}
        assert docs.keys() == {'Dog|twin_store', 'Cat|twin_store'}
        assert docs['Dog|twin_store']['breed'] == 'lab'
        assert docs['Cat|twin_store']['indoor'] is True

        assert [(type(x), x.breed) for x in Dog.load_many()] == [(Dog, 'lab')]
        assert [(type(x), x.indoor) for x in Cat.load_many()] == [(Cat, True)]


#---------------------------------------------------------------------------
# Round-trip behavior with CACHE_ONLY context
#---------------------------------------------------------------------------


class TestBundleInstancesRoundTrip:
    """End-to-end check that bundle members can be instantiated and that the
    polymorphic class id maps back to the right subclass."""

    def test_instantiate_members_in_cache_only(self):
        with CACHE_ONLY():
            d           = Dog(name = 'rex_bundle', _replace = True)
            d.breed     = 'lab'
            c           = Cat(name = 'whiskers_bundle', _replace = True)
            c.indoor    = True

            assert isinstance(d, Dog)
            assert isinstance(c, Cat)
            assert type(d).serialize_class_id() == 'Dog'
            assert type(c).serialize_class_id() == 'Cat'

    def test_class_id_lookup_via_base(self):
        """Given only the base class and a serialized id, recover the concrete class."""
        with CACHE_ONLY():
            d               = Dog(name = 'rex_bundle2', _replace = True)
            sid             = type(d).serialize_class_id()
            recovered_cls   = Animals.deserialize_class_id(sid)
            assert recovered_cls is Dog


#---------------------------------------------------------------------------
# Bundle + TraitableHistory
#---------------------------------------------------------------------------
#
# Bundle members share the bundle base's collection via ``Bundle.collection``
# (base open + member ``s_dir``).  History classes mirror the same structure:
# `<Base>#history` is itself a Bundle base, and every `<Member>#history` is a
# Bundle member of `<Base>#history`, so all member histories share one history
# collection (`<Base>#history`).  Class-based filtering on read time (in
# `StorableHelperWithHistory._find`) ensures that querying via a member's
# history class returns only that member's records, even though they all live
# in the shared collection.
#---------------------------------------------------------------------------


class TestBundleHistoryStaticWiring:
    """Static (no-store) checks of how Bundle interacts with TraitableHistory."""

    def test_each_member_has_its_own_history_class(self):
        # Per-class history classes are still distinct objects: each carries
        # its own `s_traitable_class` and serializes a distinct `_cls`.
        assert Dog.s_history_class is not Animals.s_history_class
        assert Cat.s_history_class is not Animals.s_history_class
        assert Dog.s_history_class is not Cat.s_history_class

        assert Dog.s_history_class.__name__ == 'Dog#history'
        assert Cat.s_history_class.__name__ == 'Cat#history'
        assert Animals.s_history_class.__name__ == 'Animals#history'

        assert Dog.s_history_class.s_traitable_class is Dog
        assert Cat.s_history_class.s_traitable_class is Cat
        assert Animals.s_history_class.s_traitable_class is Animals

    def test_member_history_class_resolves_its_own_class_id(self):
        """Each history class resolves to its own ``<Member>#history`` class
        id, which is what the framework writes to ``_cls`` on history records
        and uses for class-based filtering on reads."""
        from core_10x.package_refactoring import PackageRefactoring

        assert PackageRefactoring.find_class_id(Dog.s_history_class).endswith('/Dog#history')
        assert PackageRefactoring.find_class_id(Cat.s_history_class).endswith('/Cat#history')
        assert PackageRefactoring.find_class_id(Animals.s_history_class).endswith('/Animals#history')

    def test_history_classes_form_a_bundle_mirroring_main_classes(self):
        """The history-class hierarchy mirrors the main-class hierarchy:
        ``<Base>#history`` is the bundle base for histories, and every
        ``<Member>#history`` is a Bundle member of ``<Base>#history``."""
        animals_hist    = Animals.s_history_class
        dog_hist        = Dog.s_history_class
        cat_hist        = Cat.s_history_class

        assert issubclass(animals_hist, Bundle)
        assert issubclass(dog_hist, Bundle)
        assert issubclass(cat_hist, Bundle)

        assert animals_hist.s_bundle_base is animals_hist
        assert dog_hist.s_bundle_base is animals_hist
        assert cat_hist.s_bundle_base is animals_hist

        # Animals is a `members_known=True` bundle, so its history is too.
        assert animals_hist.s_bundle_members is not None
        assert animals_hist.s_bundle_members['Dog#history'] is dog_hist
        assert animals_hist.s_bundle_members['Cat#history'] is cat_hist


#---------------------------------------------------------------------------
# Empirical save/history tests against the in-memory DuckDbStore
#---------------------------------------------------------------------------


@pytest.fixture
def bundle_history_store(ts_instance):
    """Store fixture mirroring the one in core_10x.testlib.traitable_history_tests.

    NOTE: ``ts_instance`` is module-scoped, so every test in this file shares
    the same DuckDbStore.  The fixture clears collections between tests, but
    cannot reset class-level ``s_storage_helper_cached`` attributes, which is
    where the runtime bug is sensitive to ordering.  We pick test scenarios
    that do not depend on a virgin helper cache.
    """
    store           = ts_instance
    store.username  = 'test_user'
    store.begin_using()
    yield store
    for cn in store.collection_names():
        store.delete_collection(cn)
    store.end_using()


class TestBundleHistoryBehavior:
    """Live save/history checks against a DuckDbStore."""

    def test_members_share_base_collection_handle(self, bundle_history_store):
        """Members open the same physical collection as the base (not a rebound method)."""
        assert Dog.collection() is Animals.collection() is Cat.collection()

    def test_main_record_routes_to_base_collection(self, bundle_history_store):
        """Main records go to the bundle base's collection - this is the
        whole point of Bundle."""
        d       = Dog(name = 'dog_main', _replace = True)
        d.breed = 'lab'
        d.save().throw()

        base_coll = Animals.collection()
        assert base_coll is Dog.collection()
        assert base_coll.count() >= 1
        loaded = next(doc for doc in base_coll.find() if doc['_id'] == d.id().value)
        assert loaded['_cls'] == 'Dog'
        assert loaded['breed'] == 'lab'

        c           = Cat(name = 'cat_main_cols', _replace = True)
        c.indoor    = True
        c.save().throw()
        # Progressive union of Dog.breed + Cat.indoor via each member's s_dir on open:
        # SQL columns on a schema store (not only the JSON blob), else in the blob.
        store       = bundle_history_store
        coll_name   = base_coll.collection_name()
        sql_cols    = set(base_coll._collection_columns()) - {'_id', '_rev', '_data'}
        for obj, member_field in ((d, 'breed'), (c, 'indoor')):
            assert member_field in base_coll.col_trait_dir
            blob = json.loads(store._con.execute(f'SELECT _data FROM "{coll_name}" WHERE _id = ?', [obj.id_value()]).fetchone()[0])
            if store.s_supports_add_column_if_not_exists:
                row = store._con.execute(f'SELECT "{member_field}" FROM "{coll_name}" WHERE _id = ?', [obj.id_value()]).fetchone()
                assert row[0] == obj.get_value(member_field)
                assert member_field in sql_cols
                assert member_field not in blob
            else:
                assert member_field not in sql_cols
                assert member_field in blob
                assert blob[member_field] == obj.get_value(member_field)

    def test_member_s_dir_promotes_columns_progressively(self, bundle_history_store):
        """Each member open unions that member's s_dir — not a pre-merged schema."""
        store = bundle_history_store
        # Fresh collection handle: base open alone must not invent member columns.
        Animals.delete_collection()
        base_coll = Animals.collection()
        assert 'breed' not in base_coll.col_trait_dir
        assert 'indoor' not in base_coll.col_trait_dir

        d       = Dog(name = 'dog_prog', _replace = True)
        d.breed = 'pug'
        d.save().throw()
        coll = Dog.collection()
        assert coll is base_coll
        assert 'breed' in coll.col_trait_dir
        assert 'indoor' not in coll.col_trait_dir
        if store.s_supports_add_column_if_not_exists:
            assert 'breed' in set(coll._collection_columns())
            assert 'indoor' not in set(coll._collection_columns())

        c           = Cat(name = 'cat_prog', _replace = True)
        c.indoor    = False
        c.save().throw()
        assert 'breed' in coll.col_trait_dir and 'indoor' in coll.col_trait_dir
        if store.s_supports_add_column_if_not_exists:
            cols = set(coll._collection_columns())
            assert 'breed' in cols and 'indoor' in cols

    def test_history_records_share_the_base_history_collection(self, bundle_history_store):
        """All members' history records land in the ONE shared
        ``<Base>#history`` collection - the history-class hierarchy mirrors
        the bundle's main-class hierarchy."""
        d       = Dog(name = 'dog_share', _replace = True)
        d.breed = 'beagle'
        d.save().throw()

        c           = Cat(name = 'cat_share', _replace = True)
        c.indoor    = True
        c.save().throw()

        animals_hist_coll   = Animals.s_history_class.collection()
        dog_hist_coll       = Dog.s_history_class.collection()
        cat_hist_coll       = Cat.s_history_class.collection()

        # All three resolve to the same shared collection.
        assert dog_hist_coll is animals_hist_coll
        assert cat_hist_coll is animals_hist_coll

        cls_values = {doc['_cls'] for doc in animals_hist_coll.find()}
        assert {'Dog#history', 'Cat#history'} <= cls_values

    def test_unknown_member_promotes_own_s_dir_on_save(self, bundle_history_store):
        """members_known=False: member still shares base collection and unions its s_dir."""
        store = bundle_history_store
        Vehicles.delete_collection()

        car         = Car(plate = 'ABC-1', _replace = True)
        car.doors   = 4
        car.save().throw()

        coll = Car.collection()
        assert coll is Vehicles.collection()
        assert coll.collection_name() == PackageRefactoring.find_class_id(Vehicles)
        assert 'doors' in coll.col_trait_dir
        loaded = coll.load(car.id().value)
        assert loaded['doors'] == 4
        assert loaded['_cls'] == Car.serialize_class_id()
        if store.s_supports_add_column_if_not_exists:
            assert 'doors' in set(coll._collection_columns())
            blob = json.loads(
                store._con.execute(
                    f'SELECT _data FROM "{coll.collection_name()}" WHERE _id = ?',
                    [car.id().value],
                ).fetchone()[0]
            )
            assert 'doors' not in blob

    def test_member_history_query_filters_by_class(self, bundle_history_store):
        """``Cat.history()`` returns only Cat records even though Cats and
        Dogs live in the same shared history collection - the framework
        filters by ``_cls`` in ``StorableHelperWithHistory._find``."""
        d       = Dog(name = 'dog_filter', _replace = True)
        d.breed = 'lab'
        d.save().throw()

        c           = Cat(name = 'cat_filter', _replace = True)
        c.indoor    = True
        c.save().throw()

        cat_history = list(Cat.history())
        dog_history = list(Dog.history())

        assert all(h['_cls'] == 'Cat#history' for h in cat_history)
        assert all(h['_cls'] == 'Dog#history' for h in dog_history)

        cat_ids = {h['_traitable_id'] for h in cat_history}
        dog_ids = {h['_traitable_id'] for h in dog_history}
        assert c.id().value in cat_ids
        assert d.id().value in dog_ids
        assert d.id().value not in cat_ids
        assert c.id().value not in dog_ids


#---------------------------------------------------------------------------
# custom_collection: the base's flag holds for every member
#---------------------------------------------------------------------------


class Zoo(Bundle, members_known = True, custom_collection = True):
    name: str = T(T.ID)


class Lion(Zoo):
    mane: str = T()


class Seal(Zoo):
    pool: int = T()


class TestBundleCustomCollection:
    def test_members_inherit_custom_collection(self):
        assert Lion.s_custom_collection and Seal.s_custom_collection
        assert Lion.s_history_class.s_custom_collection

    def test_member_requires_collection_name(self):
        with CACHE_ONLY(), pytest.raises(TypeError, match = 'requires _collection_name'):
            Lion(name = 'leo')

    @pytest.mark.parametrize('custom_collection', [True, False])
    def test_member_must_match_base(self, custom_collection):
        class _Base(Bundle, members_known = True, custom_collection = custom_collection):
            bid: str = T(T.ID)

        class _Same(_Base, custom_collection = custom_collection):
            pass

        with pytest.raises(RuntimeError, match = 'differs from its bundle base'):

            class _Other(_Base, custom_collection = not custom_collection):
                pass

    def test_members_share_the_named_collection(self, bundle_history_store):
        a       = Lion(name = 'leo', _collection_name = 'zoo_a', _replace = True)
        a.mane  = 'gold'
        a.save().throw()
        s       = Seal(name = 'sid', _collection_name = 'zoo_a', _replace = True)
        s.pool  = 3
        s.save().throw()
        b       = Lion(name = 'leo', _collection_name = 'zoo_b', _replace = True)
        b.mane  = 'black'
        b.save().throw()

        assert a is not b
        assert Lion.collection('zoo_a') is Zoo.collection('zoo_a') is Seal.collection('zoo_a')
        assert {doc['_id'] for doc in Zoo.collection('zoo_a').find()} == {'Lion|leo', 'Seal|sid'}
        assert {doc['_id'] for doc in Zoo.collection('zoo_b').find()} == {'Lion|leo'}

        assert [(type(x), x.mane) for x in Lion.load_many(_coll_name = 'zoo_a')] == [(Lion, 'gold')]
        assert {(type(x), x.id().collection_name) for x in Zoo.load_many(_coll_name = 'zoo_a')} == {(Lion, 'zoo_a'), (Seal, 'zoo_a')}

    def test_history_goes_to_the_named_history_collection(self, bundle_history_store):
        for coll_name, mane in (('zoo_a', 'gold'), ('zoo_b', 'black')):
            lion        = Lion(name = 'leo', _collection_name = coll_name, _replace = True)
            lion.mane   = mane
            lion.save().throw()
        seal        = Seal(name = 'sid', _collection_name = 'zoo_a', _replace = True)
        seal.pool   = 3
        seal.save().throw()

        assert {'zoo_a#history', 'zoo_b#history'} <= set(bundle_history_store.collection_names())
        assert [(h['_cls'], h['_traitable_id'], h['mane']) for h in Lion.history(_collection_name = 'zoo_a')] == [('Lion#history', 'Lion|leo', 'gold')]
        with pytest.raises(RuntimeError, match = 'requires custom _collection_name'):
            Lion.history()
