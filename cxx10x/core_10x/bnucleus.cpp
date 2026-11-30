//
// Created by AMD on 3/26/2025.
//

#include "bnucleus.h"
#include "stack_check.h"

#include <algorithm>
#include <string>
#include <utility>
#include <vector>

py::object BNucleus::deserialize_record(const py::dict& record) {
    check_stack();
    auto XNone = PyLinkage::XNone();
    auto record_type = PyLinkage::dict_get(record, TYPE_TAG());
    if (record_type.is(XNone))
        return py::none();      //-- it's not a Nucleus record

    auto cls_id = PyLinkage::dict_get(record, CLASS_TAG());
    if (cls_id.is(XNone))
        throw py::type_error(py::str("Nucleus record is corrupted - '{}' is missing\n{}").format(CLASS_TAG(), record));

    auto data_type = PyLinkage::find_class(cls_id);

    auto serialized_data = PyLinkage::dict_get(record, OBJECT_TAG());
    if (serialized_data.is(XNone))
        throw py::type_error(py::str("Nucleus record is corrupted - '{}' is missing\n{}").format(OBJECT_TAG(), record));

    auto deserializer = deserialization_record_method(record_type);
    if (!deserializer)
        throw py::type_error(py::str("Unknown record type '{}'\n{}").format(record_type, record));

    return deserializer(data_type, serialized_data);
}

py::object deserialize_nx_record(const py::object& data_type, const py::object& serialized_data) {
    if (!PyLinkage::issubclass(data_type, PyLinkage::nucleus_class()))
        throw py::type_error(py::str("NX_RECORD - data_type = {} is not a subclass of Nucleus\n{}").format(data_type));

    return data_type.attr("deserialize")(serialized_data);
}

py::object deserialize_type_record(const py::object& data_type, const py::object& serialized_data) {
    const auto method = BNucleus::deserialization_method(data_type);
    if (!method)
        throw py::type_error(py::str("{} - deserializer is missing").format(data_type));

    return method(serialized_data);
}

py::object deserialize_pickle_record(const py::object& data_type, const py::object& serialized_data) {
    auto res = PyLinkage::unpickle(serialized_data);
    if (!py::type::of(res).is(data_type))
        throw py::type_error(py::str("PICKLE_RECORD - {} is expected, unpickled {}").format(data_type, py::type::of(res)));
    return res;
}

py::object BNucleus::serialize_any(const py::object& value, bool embed) {
    check_stack();
    auto cls = PyLinkage::type(value);

    //-- 1. Check if there's a built-in serializer
    if (const auto serializer = serialization_method(cls)) {
        auto serialized = serializer(value, embed);
        auto serialized_type = PyLinkage::type(serialized);

        if (!serialized_type.is(cls)) {     //-- different type, e.g., date serialized as str
            py::dict res;
            res[TYPE_TAG()] = TYPE_RECORD_TAG();
            res[CLASS_TAG()] = PyLinkage::find_class_id(cls);
            res[OBJECT_TAG()] = serialized;
            return res;
        } else
            return serialized;
    }

    //-- 2. Check if it is Nucleus
    if (PyLinkage::issubclass(cls, PyLinkage::nucleus_class())) {
        auto serialized = cls.attr("serialize")(value, embed);
        py::dict res;
        res[TYPE_TAG()] = NX_RECORD_TAG();
        res[CLASS_TAG()] = PyLinkage::find_class_id(cls);
        res[OBJECT_TAG()] = serialized;
        return res;
    }

    //-- 3. Last resort - let's try to pickle it
    py::dict res;
    res[TYPE_TAG()] = PICKLE_RECORD_TAG();
    res[CLASS_TAG()] = PyLinkage::find_class_id(cls);
    res[OBJECT_TAG()] = PyLinkage::pickle(value);
    return res;
}

py::object BNucleus::deserialize_any(const py::object& value) {
    auto cls = PyLinkage::type(value);
    const auto deserializer = deserialization_method(cls);
    if (!deserializer)
        throw py::value_error(py::str("May not deserialize {}").format(cls));

    return deserializer(value);
}

py::object BNucleus::serialize_any_typeless(const py::object& value, bool embed) {
    check_stack();
    auto cls = PyLinkage::type(value);

    //-- 1. Check if there's a built-in serializer
    if (const auto serializer = serialization_method(cls))
        return serializer(value, embed);

    //-- 2. Check if it is Nucleus
    if (PyLinkage::issubclass(cls, PyLinkage::nucleus_class()))
        return cls.attr("serialize")(value, embed);

    throw py::type_error(py::str("Don't know how to serialize '{}'").format(value));
}

//-- [ item-class-or-None, *serialized_list_items ]
py::object BNucleus::serialize_list(const py::object& list, bool embed) {
    py::list res;
    if (!py::len(list))
        return res;

    auto same_type = PyLinkage::same_exact_type(list);
    if (same_type.is_none()) {   //-- heterogeneous sequence
        res.append(same_type);
        for (const auto& item: list) {
            const auto value = serialize_any(item.cast<py::object>(), embed);
            res.append(value);
        }
    }
    else {
        if (!deserialization_method(same_type) && !PyLinkage::issubclass(same_type, PyLinkage::nucleus_class()))
            throw py::type_error(py::str("{} is not deserializable").format(same_type));

        res.append(PyLinkage::find_class_id(same_type));
        for (const auto& item: list) {
            const auto value = serialize_any_typeless(item.cast<py::object>(), embed);
            res.append(value);
        }
    }
    return res;
}

//-- A set has no order of its own, and its iteration order differs from one process to the next: it follows the hashes of its items.
//-- Its items are stored in one order, so that equal sets have one stored form and one ID: sorted by value where all items are
//-- of one type with a total order, otherwise by class id and the text of the stored form.
//-- NOTE: the sort is an overhead on every serialization of a set: about +3% for 5 items, +18% for 1,000, +45% for 100,000 (Debug build).
py::object BNucleus::ordered_set(const py::object& set) {
    py::list items(set);
    if (py::len(items) < 2)
        return items;

    const auto same_type = PyLinkage::same_exact_type(items);
    const bool has_total_order = !same_type.is_none() && (
        same_type.is(PyLinkage::str_class())    || same_type.is(PyLinkage::int_class())     || same_type.is(PyLinkage::float_class()) ||
        same_type.is(PyLinkage::bool_class())   || same_type.is(PyLinkage::bytes_class())   ||
        same_type.is(PyLinkage::date_class())   || same_type.is(PyLinkage::datetime_class())
    );
    if (has_total_order) {
        if (PyList_Sort(items.ptr()) == 0)
            return items;

        if (!PyErr_ExceptionMatches(PyExc_TypeError))
            throw py::error_already_set();

        PyErr_Clear();      //-- e.g. a naive and an aware datetime: they do not compare
    }

    std::vector<std::pair<std::string, py::object>> keyed;
    keyed.reserve(py::len(items));
    for (const auto& handle: items) {
        auto item = py::reinterpret_borrow<py::object>(handle);
        std::string key = py::str(PyLinkage::find_class_id(PyLinkage::type(item))).cast<std::string>();
        key += '\x1f';
        key += py::str(serialize_any(item, false)).cast<std::string>();
        keyed.emplace_back(std::move(key), std::move(item));
    }
    std::sort(keyed.begin(), keyed.end(), [](const auto& a, const auto& b) { return a.first < b.first; });

    py::list res;
    for (const auto& entry: keyed)
        res.append(entry.second);

    return res;
}

py::object BNucleus::deserialize_list(const py::object& list) {
    check_stack();
    auto seq = list.cast<py::sequence>();
    auto n = seq.size();
    py::list res;
    if (!n)
        return res;

    using Deserializer = std::function<py::object(const py::object&)>;
    Deserializer deserializer;

    py::object common_class = seq[0];
    if (!common_class.is_none()) {     //-- homogeneous list
        common_class = PyLinkage::find_class(common_class);
        deserializer = deserialization_method(common_class);
        if (!deserializer) {
            auto method_name = "deserialize";
            py::object f = py::getattr(common_class, method_name, py::none());
            if (f.is_none())
                throw py::type_error(py::str("{} is missing method {}()").format(common_class, method_name));

            deserializer = [f](const py::object& v) -> py::object { return f(v); };
        }
    }
    else
        deserializer = deserialize_any;

    for (auto i = 1; i < n; ++i) {
        py::object item = seq[i];
        const auto value = deserializer(item);
        res.append(value);
    }

    return res;
}

//py::object BNucleus::serialize_dict(const py::object& dict, bool embed) {
//    py::dict res;
//    for (const auto &[key, value] : dict.cast<py::dict>()) {
//        const auto serialized_value = serialize_any(value.cast<py::object>(), embed);
//        res[key] = serialized_value;
//    }
//    return res;
//}

py::object BNucleus::serialize_dict(const py::object& dict, bool embed) {
    py::dict res;
    res[DICT_KEYS_TAG()]    = serialize_list(PyLinkage::dict_keys(dict), embed);
    res[DICT_VALUES_TAG()]  = serialize_list(PyLinkage::dict_values(dict), embed);
    return res;
}

py::object BNucleus::deserialize_dict(const py::object& pydict) {
    const auto dict = pydict.cast<py::dict>();

    //-- Check if it's a Record
    auto rec = deserialize_record(dict);
    if (!rec.is_none())
        return rec;

    //-- Must be a dict then
    auto XNone = PyLinkage::XNone();
    auto serialized_keys    = PyLinkage::dict_get(dict, DICT_KEYS_TAG());
    if (serialized_keys.is(XNone))
        throw py::type_error(py::str("Dict record is corrupted; missing '{}:'\n{}").format(DICT_KEYS_TAG(), dict));

    auto serialized_values  = PyLinkage::dict_get(dict, DICT_VALUES_TAG());
    if (serialized_values.is(XNone))
        throw py::type_error(py::str("Dict record is corrupted; missing '{}:'\n{}").format(DICT_VALUES_TAG(), dict));

    auto keys   = deserialize_list(serialized_keys).cast<py::list>();
    auto values = deserialize_list(serialized_values).cast<py::list>();

    auto n = py::len(keys);
    if (n != py::len(values))
        throw py::value_error(py::str("Dict record is corrupted - keys and values don't match\n{}").format(dict));

    py::dict res;
    for (auto i = 0; i < n; ++i)
        res[keys[i]] = values[i];

    return res;
}

//py::object BNucleus::deserialize_dict(const py::object& dict) {
//    const auto rec = dict.cast<py::dict>();
//    if (const auto res1 = deserialize_record(rec); !res1.is_none())
//        return res1;
//
//    //-- this must be just a dict of values then
//    py::dict res2;
//    for (const auto &[key, serialized_value] : rec) {
//        const auto value = deserialize_any(serialized_value.cast<py::object>());
//        res2[key] = value;
//    }
//    return res2;
//}

BNucleus::DeserializationRecordMap * BNucleus::s_record_map = nullptr;
BNucleus::DeserializationRecordMethod BNucleus::deserialization_record_method(const py::object& record_tag) {
    if (!s_record_map) {
        s_record_map = new DeserializationRecordMap();
        s_record_map->insert({BNucleus::NX_RECORD_TAG(),     deserialize_nx_record});
        s_record_map->insert({BNucleus::TYPE_RECORD_TAG(),   deserialize_type_record});
        s_record_map->insert({BNucleus::PICKLE_RECORD_TAG(), deserialize_pickle_record});
    }
    auto it = s_record_map->find(record_tag);
    return it != s_record_map->end() ? it->second : nullptr;
}

BNucleus::SerializationMap* BNucleus::s_serialization_map = nullptr;
BNucleus::SerializationMethod BNucleus::serialization_method(const py::object& data_type) {
    if (!s_serialization_map) {
        s_serialization_map = new SerializationMap();
        s_serialization_map->insert({PyLinkage::type_class(),       serialize_type});
        s_serialization_map->insert({PyLinkage::bool_class(),       serialize_as_is});
        s_serialization_map->insert({PyLinkage::int_class(),        serialize_as_is});
        s_serialization_map->insert({PyLinkage::float_class(),      serialize_as_is});
        s_serialization_map->insert({PyLinkage::complex_class(),    serialize_complex});
        s_serialization_map->insert({PyLinkage::str_class(),        serialize_as_is});
        s_serialization_map->insert({PyLinkage::bytes_class(),      serialize_as_is});
        s_serialization_map->insert({PyLinkage::type(py::none()),   serialize_as_is});
        s_serialization_map->insert({PyLinkage::datetime_class(),   serialize_as_is});
        s_serialization_map->insert({PyLinkage::date_class(),       serialize_date});
        s_serialization_map->insert({PyLinkage::list_class(),       serialize_list});
        s_serialization_map->insert({PyLinkage::tuple_class(),      serialize_list});
        s_serialization_map->insert({PyLinkage::set_class(),        serialize_set});
        s_serialization_map->insert({PyLinkage::dict_class(),       serialize_dict});

        //-- known external classes
        s_serialization_map->insert({py::module_::import("numpy").attr("number"),   serialize_as_is});
        s_serialization_map->insert({py::module_::import("numpy").attr("float64"),   serialize_as_is});
    }

    auto it = s_serialization_map->find(data_type);
    if (it != s_serialization_map->end())
        return it->second;

    //-- data_type not registered exactly, but if it's itself a metaclass (a subclass of `type`), its instances
    //-- are classes -- e.g. TraitableMetaclass for any Traitable subclass -- so route through serialize_type.
    if (PyLinkage::issubclass(data_type, PyLinkage::type_class()))
        return serialize_type;

    return nullptr;
}

BNucleus::DeserializationMap* BNucleus::s_deserialization_map = nullptr;
BNucleus::DeserializationMethod BNucleus::deserialization_method(const py::object& data_type) {
    if (!s_deserialization_map) {
        s_deserialization_map = new DeserializationMap();
        s_deserialization_map->insert({PyLinkage::type_class(),         deserialize_type});
        s_deserialization_map->insert({PyLinkage::bool_class(),         deserialize_as_is});
        s_deserialization_map->insert({PyLinkage::int_class(),          deserialize_as_is});
        s_deserialization_map->insert({PyLinkage::float_class(),        deserialize_as_is});
        s_deserialization_map->insert({PyLinkage::complex_class(),      deserialize_complex});
        s_deserialization_map->insert({PyLinkage::str_class(),          deserialize_as_is});
        s_deserialization_map->insert({PyLinkage::bytes_class(),        deserialize_as_is});
        s_deserialization_map->insert({PyLinkage::type(py::none()),     deserialize_as_is});
        s_deserialization_map->insert({PyLinkage::datetime_class(),     deserialize_as_is});
        s_deserialization_map->insert({PyLinkage::date_class(),         deserialize_date});
        s_deserialization_map->insert({PyLinkage::list_class(),         deserialize_list});
        s_deserialization_map->insert({PyLinkage::tuple_class(),        deserialize_tuple});
        s_deserialization_map->insert({PyLinkage::set_class(),          deserialize_set});
        s_deserialization_map->insert({PyLinkage::dict_class(),         deserialize_dict});

        //-- known external classes
        s_deserialization_map->insert({py::module_::import("numpy").attr("number"), deserialize_as_is});
        s_deserialization_map->insert({py::module_::import("numpy").attr("float64"), deserialize_as_is});
    }

    auto it = s_deserialization_map->find(data_type);
    if (it != s_deserialization_map->end())
        return it->second;

    if (PyLinkage::issubclass(data_type, PyLinkage::type_class()))
        return deserialize_type;

    return nullptr;
}
