from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import T, Traitable


class SelectableTraitableRecord(Traitable):
    selectable_base_class: type     = T(T.ID)
    selected_class: type            = T()

class SelectableTraitableClass:
    """
    Mixin (deliberately not a Traitable) for classes whose concrete implementation should be
    swappable without touching call sites. Declaring no traits of its own means it can be
    added via multiple inheritance alongside a class's real, existing base chain instead of
    replacing it, e.g.:

        class ZeroRateCurve(TenorBasedSyntheticCurve, SelectableTraitableClass, ...):
            def payload_get(self): ...

    A company can then override the implementation without touching ZeroRateCurve's call sites:

        class CompanyZRC(ZeroRateCurve):
            def payload_get(self): ...

        SelectableTraitableRecord(selectable_base_class = ZeroRateCurve, selected_class = CompanyZRC, _replace = True).save()

    Callers then build via `ZeroRateCurve.selected_class()(**trait_values)` instead of
    `ZeroRateCurve(**trait_values)`, and transparently get CompanyZRC (or whatever is
    registered) instead. `selectable_base_class` is a `type` ID trait, so the registration
    survives a future PackageRefactoring.move_class() rename of the base class itself.
    """
    @classmethod
    def selected_class(cls) -> type[Traitable]:
        """
        The registered class, or cls itself if none is registered. Either way the answer comes from a record in memory after the first
        call: the store is looked up once per session (a registration saved by another process later is not seen until a restart).
        None registered: the record is an in-memory default (selected_class = cls) that is never saved. So the unregistered case behaves
        as the registered one: the record's selected_class is a graph input (set it in a Scenario to price with another class, e.g., to
        compare), and an in-process registration (SelectableTraitableRecord(..., _replace = True)) replaces it, re-pricing its dependents.
        """
        record = SelectableTraitableRecord.existing_instance(selectable_base_class = cls, _throw = False)
        if record is None:
            with CACHE_ONLY():
                record = SelectableTraitableRecord(_replace = True, selectable_base_class = cls, selected_class = cls)
        return record.selected_class
