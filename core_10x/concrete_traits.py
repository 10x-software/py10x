import ast
import inspect
from base64 import b64decode

from core_10x.named_constant import EnumBits, NamedCallable, NamedConstant
from core_10x.nucleus import Nucleus
from core_10x.package_refactoring import PackageRefactoring
from core_10x.py_class import PyClass
from core_10x.rc import RC
from core_10x.trait import T, Trait
from core_10x.ui_hint import Ui
from core_10x.xdate_time import XDateTime, date, datetime
from core_10x.xnone import XNone, XNoneType


class primitive_trait(Trait, register = False):
    s_ui_hint = Ui.NONE

    def default_value(self):
        return self.default

    def same_values(self, value1, value2) -> bool:
        return value1 == value2

    def from_str(self, s: str):
        try:
            v   = ast.literal_eval(s)
            dt  = self.data_type
            return v if type(v) is dt else dt(v)
        except Exception:
            return XNone

    def from_any_xstr(self, value):
        return self.data_type(value)

    # def to_str(self, v) -> str:
    #      return str(v)

    def to_id(self, v) -> str:
        return str(v)

    def serialize(self, value):
        return value

    def deserialize(self, value):
        return value


class bool_trait(primitive_trait, data_type = bool):
    s_ui_hint     = Ui.check()

    FORMATS       = [
        ('yes', ''),
        ('yes', 'no'),
        ('true', 'false'),
        ('on', 'off')
    ]
    s_fmt         = FORMATS[0]

    def to_id(self, value: bool) -> str:
        return '1' if value else '0'

    def from_str(self, s: str):
        res = super().from_str(s)
        if res is not XNone:
            return res
        s = s.strip().lower()
        return next((f[0] == s for f in self.FORMATS if s in f), XNone)


class int_trait(primitive_trait, data_type = int):
    s_ui_hint   = Ui.line()

    s_fmt       = ','


class float_trait(primitive_trait, data_type = float):
    s_ui_hint   = Ui.line()

    s_fmt       = ',.2f'

    # def from_str(self, s: str) -> RC:
    #    return RC(True, locale.atof(s))

    def is_acceptable_type(self, data_type: type) -> bool:
        return data_type is float or data_type is int

    def to_id(self, v) -> str:
        return '0' if v == 0 else str(float(v))     #-- v == 0 is True for 0, 0.0 and -0.0

class str_trait(primitive_trait, data_type = str):
    s_ui_hint = Ui.line(align_h = -1)

    # pattern = ''
    # placeholder = ''
    def check_ts(self, cls, rc: RC) -> bool:
        # Exact kind within the TS mask (rejects both bits, bare TS, or wrong kind).
        if (self.flags & T.TS.value()) != T.TS_USER.value():
            rc.add_error(f'{cls.__name__}.{self.name} - {self.data_type.__name__} TS traits must be TS_USER')
        return True

    def from_str(self, s: str):
        return s

    def to_str(self, v) -> str:
        return v

    def to_id(self, value: str) -> str:
        return value


# class bin_trait(Trait, data_type = bytes):
#     w = 0   #-- max width, if any and relevant
#     h = 0   #-- max height, if any and relevant
#
# def pixmap(*args, **kwargs):
#     tdef: TraitDefinition = T(bytes, *args, **kwargs)
#     tdef.set_widget_type(Ui.WIDGET_TYPE.PIXMAP)
#     return tdef


class datetime_trait(Trait, data_type = datetime):
    s_ui_hint = Ui.line(align_h = 0)

    def check_ts(self, cls, rc: RC) -> bool:
        # Exact kind within the TS mask (rejects both bits, bare TS, or wrong kind).
        if (self.flags & T.TS.value()) != T.TS_TIME.value():
            rc.add_error(f'{cls.__name__}.{self.name} - {self.data_type.__name__} TS traits must be TS_TIME')
        return True

    def from_str(self, s: str):
        dt = XDateTime.str_to_datetime(s)
        if dt is None:
            return XNone
        return dt

    def from_any_xstr(self, value):
        dt = XDateTime.to_datetime(value)
        if dt is None:
            return XNone
        return dt

    def to_str(self, v: datetime) -> str:
        return XDateTime.datetime_to_str(v)

    # s_acceptable_types = { datetime, date, int, str }
    # def is_acceptable_type(self, data_type: type) -> bool:
    #     return data_type in self.s_acceptable_types

    #-- NOTES:
    #-- 1) we believe datetime is mostly acceptable for a storage, e.g., Mongo
    #-- 2) it is in UTC, so no locale's datetime issues

    def serialize(self, value: datetime):
        return value

    def deserialize(self, value):
        if isinstance(value, str):  #-- traitable store does not support datetime, stores as isoformat by convention
            return datetime.fromisoformat(value)
        return value

    def to_id(self, value) -> str:
        return XDateTime.datetime_to_str(value, with_ms = True)


class date_trait(Trait, data_type = date):
    s_ui_hint           = Ui.line(min_width = 10, align_h = 0)
    s_serialize_to_type = str

    def from_str(self, s: str):
        dt = XDateTime.str_to_date(s)
        if dt is None:
            return XNone
        return dt

    def from_any_xstr(self, value):
        dt = XDateTime.to_date(value)
        if dt is None:
            return XNone
        return dt

    def to_str(self, v: date) -> str:
        return XDateTime.date_to_str(v)

    # s_acceptable_types = { datetime, date, int, str }
    # def is_acceptable_type(self, data_type: type) -> bool:
    #     return data_type in self.s_acceptable_types

    def serialize(self, value: date):
        return XDateTime.date_to_str(value, format = XDateTime.FORMAT_X10)

    def deserialize(self, value):
        return XDateTime.str_to_date(value, format = XDateTime.FORMAT_X10)

    def to_id(self, value) -> str:
        return XDateTime.date_to_str(value, format = XDateTime.FORMAT_X10)


class bytes_trait(Trait, data_type = bytes):
    s_ui_hint = Ui.NONE

    def to_str(self, value):
        return value.decode(encoding = 'utf-8')

    def to_id(self, value) -> str:
        return self.to_str(value)

    def same_values(self, value1, value2) -> bool:
        return value1 == value2

    def from_str(self, s: str):
        return bytes(s, encoding = 'utf-8')

    def from_any_xstr(self, value):
        return XNone  # may not be called!

    # def is_acceptable_type(self, data_type: type) -> bool:
    #    ...

    def serialize(self, value):
        return value

    def deserialize(self, value):
        if isinstance(value, str):  #-- traitable store does not support bytest type, stores as base64 by convention
            return b64decode(value)
        return value


class class_trait(Trait, data_type = type):
    s_ui_hint           = Ui.line(align_h = -1)
    s_serialize_to_type = str

    def to_str(self, value):
        return PyClass.name(value)

    def to_id(self, value) -> str:
        return PackageRefactoring.find_class_id(value)

    def same_values(self, value1, value2) -> bool:
        return value1 is value2

    def from_str(self, s: str):
        return PackageRefactoring.find_class(s)

    def from_any_xstr(self, value):
        return XNone  # may not be called!

    def is_acceptable_type(self, data_type: type) -> bool:
        return inspect.isclass(data_type)

    def serialize(self, value):
        return PackageRefactoring.find_class_id(value)

    def deserialize(self, value: str):
        return PackageRefactoring.find_class(value)


class list_trait(Trait, data_type = list):
    s_ui_hint = Ui.line()

    def from_any_xstr(self, value):
        return self.data_type(value)

    def to_str(self, v) -> str:
        return str(v)

    def to_id(self, value) -> str:
        return str(value)

    def default_value(self) -> list:
        return list(self.default)

    def shallow_copy(self, value: list) -> list:
        return list(value)

    def deep_copy(self, value: list) -> list:
        return Trait.copy_containers(value if type(value) is list else list(value))

    def serialize(self, value: list):
        return Nucleus.serialize_list(value, self.flags_on(T.EMBEDDED))

    def deserialize(self, value: list):
        return Nucleus.deserialize_list(value)


class set_trait(list_trait, data_type = set):
    s_serialize_to_type = list

    def to_id(self, value) -> str:
        #-- the items in the one order a set is stored in, written as str() writes a set: the same ID in every process
        return f'{{{str(Nucleus.ordered_set(value))[1:-1]}}}' if value else str(value)

    def default_value(self) -> set:
        return set(self.default)

    def shallow_copy(self, value: set) -> set:
        return set(value)

    def deep_copy(self, value: set) -> set:
        return set(value)  #-- what a set holds is hashable: nothing in it can change in place

    def serialize(self, value: set):
        return Nucleus.serialize_set(value, self.flags_on(T.EMBEDDED))     #-- in one order: Nucleus.ordered_set()

    def deserialize(self, value: list):
        return Nucleus.deserialize_set(value)


class dict_trait(Trait, data_type = dict):
    s_ui_hint = Ui.line(flags = Ui.SELECT_ONLY)

    def from_any_xstr(self, value):
        return self.data_type(value)

    def use_format_str(self, fmt: str, value) -> str:
        return str(value) if not fmt else fmt.join(f"'{key}' -> '{val}'" for key, val in value.items())

    def to_str(self, v) -> str:
        return str(v)

    def to_id(self, value) -> str:
        return str(value)

    def default_value(self) -> dict:
        return dict(self.default)

    def shallow_copy(self, value: dict) -> dict:
        return dict(value)

    def deep_copy(self, value: dict) -> dict:
        return Trait.copy_containers(value if type(value) is dict else dict(value))

    def serialize(self, value: dict):
        return Nucleus.serialize_dict(value, self.flags_on(T.EMBEDDED))

    def deserialize(self, value: dict):
        return Nucleus.deserialize_dict(value)


class any_trait(Trait, data_type = XNoneType):  #-- any
    s_ui_hint           = Ui.NONE
    s_serialize_to_type = dict

    def check_integrity(self, cls, rc: RC):
        super().check_integrity(cls, rc)
        #-- values of different classes would give the same ID part; an ID_LIKE trait is not in the ID
        if self.flags_on(T.ID) and not self.flags_on(T.ID_LIKE - T.ID):
            rc.add_error(f'{cls.__name__}.{self.name} - a trait of any type may NOT be an ID trait')

    def to_str(self, v) -> str:
        return str(v)

    def to_id(self, value) -> str:
        return str(value)

    def from_str(self, s: str):
        return None

    def from_any_xstr(self, value):
        return value

    def is_acceptable_type(self, data_type: type) -> bool:
        return True

    def serialize(self, value):
        return Nucleus.serialize_any(value, self.flags_on(T.EMBEDDED))

    def deserialize(self, value):
        return Nucleus.deserialize_any(value)

    def same_values(self, value1, value2) -> bool:
        return value1 is value2


class nucleus_trait(Trait, data_type = Nucleus, base_class = True):
    s_ui_hint           = Ui.NONE
    s_serialize_to_type = (dict, str)

    #-- <class id>~<ID>^<collection>: an ID part with the class of its value, and a reference to a traitable
    _REF_CLS_SEP        = '~'
    _REF_COLL_SEP       = '^'
    _REF_ID_ESCAPES     = str.maketrans({c: f'%{ord(c):02X}' for c in f'%{_REF_CLS_SEP}{_REF_COLL_SEP}'})

    def value_class_id(self, value) -> str:
        """The class id that a value's ID part and serialized form have: of a subclass value; none for the trait's own class."""
        return '' if type(value) is self.data_type else PackageRefactoring.find_class_id(type(value))

    @classmethod
    def join_class_id(cls, class_id: str, id_value: str) -> str:
        """`<class id>~<ID>`, or the ID alone with no class id. The ID is escaped: a `~` that is not escaped only follows a class id."""
        id_value = id_value.translate(cls._REF_ID_ESCAPES)
        return f'{class_id}{cls._REF_CLS_SEP}{id_value}' if class_id else id_value

    def to_str(self, v) -> str:
        return self.data_type.to_str(v)

    def to_id(self, v) -> str:
        return self.join_class_id(self.value_class_id(v), self.data_type.to_id(v))

    def from_str(self, s: str) -> Nucleus:
        return self.data_type.from_str(s)

    def from_any_xstr(self, value) -> Nucleus:
        return self.data_type.from_any_xstr(value)

    def is_acceptable_type(self, data_type: type) -> bool:
        return issubclass(data_type, self.data_type)

    def same_values(self, value1, value2) -> bool:
        return self.data_type.same_values(value1, value2)

    def serialize(self, value: Nucleus):
        embed = self.flags_on(T.EMBEDDED)
        return Nucleus.serialize_any(value, embed) if self.value_class_id(value) else value.serialize(embed)

    def deserialize(self, serialized_value) -> Nucleus:
        if isinstance(serialized_value, dict) and (value := Nucleus.deserialize_record(serialized_value)):
            return value

        return self.data_type.deserialize(serialized_value)

    def choices(self):
        return self.data_type.choose_from()


class named_constant_trait(nucleus_trait, data_type = NamedConstant, base_class = True):
    s_ui_hint = Ui.choice(flags = Ui.SELECT_ONLY)

    def is_acceptable_type(self, data_type: type) -> bool:
        return data_type is self.data_type


class named_callable_trait(nucleus_trait, data_type = NamedCallable, base_class = True):
    s_ui_hint = Ui.choice(flags = Ui.SELECT_ONLY)

    def is_acceptable_type(self, data_type: type) -> bool:
        return data_type is self.data_type

    def serialize(self, value: NamedCallable):
        if value.name is None:
            raise TypeError(f'Trait {self.name} = {value} - is just a callable, but supposed to be a NamedCallable')

        return super().serialize(value)

    @staticmethod
    def default_setter(obj, trait: Trait, value: NamedCallable) -> RC:
        if not isinstance(value, NamedCallable):
            if not callable(value):
                raise TypeError(f'{obj.__class__}/{obj.id()}.{trait.name}: attempt to set a non-callable {value}')
            value = NamedCallable.just_func(value)

        return obj.raw_set_trait_value(trait, value)

    def post_ctor(self):
        if not self.f_set:
            self.set_f_set(self.__class__.default_setter, False)


class flags_trait(nucleus_trait, data_type = EnumBits, base_class = True):
    s_ui_hint = Ui.line()

    def is_acceptable_type(self, data_type: type) -> bool:
        return data_type is self.data_type
