from __future__ import annotations

import inspect

from py10x_kernel import BNucleus

from core_10x.package_refactoring import PackageRefactoring


class Nucleus:
    __slots__           = ()
    TYPE_TAG            = BNucleus.TYPE_TAG
    CLASS_TAG           = BNucleus.CLASS_TAG
    REVISION_TAG        = BNucleus.REVISION_TAG
    HOLDER_TAG          = BNucleus.HOLDER_TAG
    OBJECT_TAG          = BNucleus.OBJECT_TAG
    COLLECTION_TAG      = BNucleus.COLLECTION_TAG
    ID_TAG              = BNucleus.ID_TAG
    NX_RECORD_TAG       = BNucleus.NX_RECORD_TAG
    TYPE_RECORD_TAG     = BNucleus.TYPE_RECORD_TAG
    PICKLE_RECORD_TAG   = BNucleus.PICKLE_RECORD_TAG

    serialize_any       = BNucleus.serialize_any
    deserialize_any     = BNucleus.deserialize_any

    serialize_type      = BNucleus.serialize_type
    deserialize_type    = BNucleus.deserialize_type
    serialize_complex   = BNucleus.serialize_complex
    deserialize_complex = BNucleus.deserialize_complex
    serialize_date      = BNucleus.serialize_date
    deserialize_date    = BNucleus.deserialize_date
    serialize_list      = BNucleus.serialize_list
    deserialize_list    = BNucleus.deserialize_list
    ordered_set         = BNucleus.ordered_set
    serialize_set       = BNucleus.serialize_set
    deserialize_set     = BNucleus.deserialize_set
    serialize_dict      = BNucleus.serialize_dict
    deserialize_dict    = BNucleus.deserialize_dict
    deserialize_record  = BNucleus.deserialize_record

    #===================================================================================================================
    #   The following methods must be implemented by a subclass of Nucleus
    #===================================================================================================================

    def __repr__(self):
        return self.to_str()

    #-- values of different classes are never equal, and the class is in the hash; it relies on same_values(a, b) => a.to_id() == b.to_id()
    def __eq__(self, other):
        return type(other) is type(self) and self.__class__.same_values(self, other)

    def __ne__(self, other):
        return not self.__eq__(other)

    def __hash__(self):
        return hash((self.__class__, self.to_id()))

    def to_str(self) -> str:
        return str(self)

    def to_id(self) -> str:
        return self.to_str()

    def serialize(self, embed: bool):
        raise NotImplementedError

    @classmethod
    def deserialize(cls, serialized_data) -> Nucleus:
        raise NotImplementedError

    @classmethod
    def from_str(cls, s: str) -> Nucleus:
        raise NotImplementedError

    @classmethod
    def from_any_xstr(cls, value) -> Nucleus:
        raise NotImplementedError

    @classmethod
    def from_any(cls, value) -> Nucleus:
        if isinstance(value, cls):
            return value

        if isinstance(value, str):
            return cls.from_str(value)

        return cls.from_any_xstr(value)

    @classmethod
    def same_values(cls, value1, value2) -> bool:
        raise NotImplementedError

    @classmethod
    def choose_from(cls):
        return {}

    #-- Introspection methods

    @classmethod
    def _class_header(cls) -> dict:
        #-- common to all describe_class() implementations
        #-- own docstring only: inspect.getdoc() falls back to a base's doc (e.g. Enum's implementation notes)
        return {'name': cls.__name__, 'class_id': PackageRefactoring.find_class_id(cls), 'doc': inspect.cleandoc(cls.__dict__.get('__doc__') or '')}

    @classmethod
    def describe_class(cls, **kwargs) -> dict:
        raise NotImplementedError
