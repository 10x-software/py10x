from py10x_kernel import BFlags, BSaveRefs

from core_10x.traitable import RC, RT, T, Trait, Traitable, XNone


class TraitableHeir(Traitable):
    """Traitable whose unset traits fall back to the same-named traits of ``_grantor``.

    Heir traits are those with neither a custom getter nor a default (``s_grantor_traits``); a trait the
    grantor's class lacks reads as ``XNone``. Unset heir traits are left out of ``serialize_object``, so a
    stored heir keeps following its grantor. See GETTING_STARTED.md § TraitableHeir.
    """

    _grantor: Traitable = T()

    s_grantor_traits    = {}

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)

        cls.s_grantor_traits    = dir = {}
        grantor_trait           = cls.trait('_grantor')
        trait: Trait
        for trait in cls.traits():
            if trait is grantor_trait or trait.flags_on(T.RESERVED):
                continue
            if not trait.has_custom_getter() and trait.default is XNone:  #-- trait has neither getter nor default value
                trait.set_f_get(lambda self, trait_name = trait.name: self.heir_getter(trait_name), False)
                dir[trait.name] = trait

    def heir_getter(self, trait_name: str):
        grantor = self._grantor
        if not grantor:
            return XNone
        trait = grantor.__class__.trait(trait_name)
        return grantor.get_trait_value(trait) if trait else XNone

    def serialize_object(self, save_references: int = BSaveRefs.NONE) -> dict | None:
        serialized_data = super().serialize_object(save_references = save_references)
        if serialized_data is None:
            return None

        for name, trait in self.__class__.s_grantor_traits.items():
            if not self.is_trait_set(trait):
                serialized_data.pop(name, None)  #-- runtime heir traits are never serialized

        return serialized_data
