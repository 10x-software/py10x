#pragma once

#include <cstdint>

#include "btraitable_processor.h"
#include "bflags.h"
#include "btrait_processor.h"
#include "bnode.h"

class BTraitable;
class BTraitableProcessor;

class BTraitFlags {
public:
    //---- Trait Flags
    static constexpr unsigned RESERVED      = 0x1;
    static constexpr unsigned ID            = 0x2;
    static constexpr unsigned HASH          = 0x4;
    static constexpr unsigned READ_ONLY     = 0x8;      //-- never set, never loaded: the value comes from the getter or the default
    static constexpr unsigned NOT_EMPTY     = 0x10;
    static constexpr unsigned RUNTIME       = 0x20;
    static constexpr unsigned EMBEDDED      = 0x40;
    static constexpr unsigned EVAL_ONCE     = 0x80;
    static constexpr unsigned EXPENSIVE     = 0x100;
    static constexpr unsigned HIDDEN        = 0x200;
    static constexpr unsigned FAUX          = 0x400;
    static constexpr unsigned ID_LIKE       = ID | FAUX;
    static constexpr unsigned STICKY        = 0x800;    //-- set after get: the getter's value is kept as set, graph on or off
    static constexpr unsigned TS_TIME       = 0x1000;
    static constexpr unsigned TS_USER       = 0x2000;
    static constexpr unsigned TS            = TS_TIME | TS_USER;
    static constexpr unsigned NOT_EMBEDDABLE = 0x4000;
    static constexpr unsigned NOT_A_DEPENDENCY = 0x8000;

    static constexpr unsigned LAST_FLAG = NOT_A_DEPENDENCY; //TODO: remove?

    // TODO: review the below CUSTOM_F_*- they do not seem to be used anywhere..
    static constexpr uint64_t CUSTOM_F_GET           = static_cast<uint64_t>(0x1)       << 32;
    static constexpr uint64_t CUSTOM_F_VERIFY        = static_cast<uint64_t>(0x2)       << 32;
    static constexpr uint64_t CUSTOM_F_FROM_STR      = static_cast<uint64_t>(0x4)       << 32;
    static constexpr uint64_t CUSTOM_F_FROM_ANY_XSTR = static_cast<uint64_t>(0x8)       << 32;
    static constexpr uint64_t CUSTOM_F_TO_STR        = static_cast<uint64_t>(0x10)      << 32;
    static constexpr uint64_t CUSTOM_F_SERIALIZE     = static_cast<uint64_t>(0x20)      << 32;
    static constexpr uint64_t CUSTOM_F_TO_ID         = static_cast<uint64_t>(0x40)      << 32;
    static constexpr uint64_t CUSTOM_F_CHOICES       = static_cast<uint64_t>(0x80)      << 32;

    static const BFlags* flag(const unsigned v)     { return new BFlags(v); }
};

class PY10X_API BTrait {
    bool            m_getter_has_args;
public:
    BTraitProcessor*    m_proc = nullptr;

    uint64_t        m_flags = 0x0;

    py::object      m_name;
    std::string     m_cpp_name;

    py::object      m_datatype;     // XNone, must be set to a py class from py
    py::object      m_default;      // XNone, may be set to a concrete instance of m_datatype from py

    py::object      f_get;              // value getter from py         ANY     f(obj, [*args])
    py::object      f_get_instrumented; // instrumented (AST-rewritten) f_get -- may be unset

    py::object      f_set;              // value setter from py         RC      f(obj, trait, value, [*args])
    py::object      f_verify;           // value verifier from py       RC      f(obj, trait, value)
    py::object      f_from_str;         // string converter from py     RC      f(obj, trait, value: str)
    py::object      f_from_any_xstr;    // data converter from py       RC      f(obj, trait, value)
    py::object      f_to_str;           // value formatter from py      str     f(obj, trait, value)
    py::object      f_serialize;        // serialize value              ANY     f(obj, trait, value)
    py::object      f_deserialize;      // deserialize value            RC      f(obj, trait, value)
    py::object      f_to_id;            // value to ID                  str     f(obj, trait, value)
    py::object      f_choices;          // optional choices             ANY     f(obj, trait)

    py::object      f_is_acceptable_type;   //                      bool    f(obj, trait, value_or_type)
    py::object      f_style_sheet;      // style sheet from py          dict    f(obj, trait)
    py::object      f_shallow_copy;     // a value's own copy           ANY     f(trait, value); unset: the value can't change in place
    py::object      f_deep_copy;        // the same, all the way down   ANY     f(trait, value); unset: nothing in the value can change in place

protected:
    py::error_already_set trait_error(const py::error_already_set& exc, BTraitable* obj, const BTraitableClass* cls, const py::object& f, const py::object* value, const py::args* args) const;
    py::error_already_set trait_error(const py::error_already_set& exc, const BTraitableClass* cls, const py::object& f, const py::object* value, const py::args* args) const {
        return trait_error(exc, nullptr, cls, f, value, args);
    }
    py::error_already_set trait_error(const py::error_already_set& exc, BTraitable* obj, const py::object& f, const py::object* value, const py::args* args) const {
        return trait_error(exc, obj, nullptr, f, value, args);
    }

    static bool s_use_instrumented_getters;

public:

    BTrait();
    BTrait(const BTrait& src) = default;
    ~BTrait()   { delete m_proc; }

    static void set_use_instrumented_getters(bool active)           { s_use_instrumented_getters = active; }
    static bool use_instrumented_getters()                          { return s_use_instrumented_getters; }

    void create_proc();

    [[nodiscard]]BTraitProcessor* proc() const                      { return m_proc; }

    void set_getter_has_args()                                      { m_getter_has_args = true; }
    [[nodiscard]]bool getter_has_args() const                       { return m_getter_has_args; }

    void set_name(const py::object& name) {
        m_name = name;
        m_cpp_name = name.cast<std::string>();
    }

    [[nodiscard]] const std::string& cpp_name() const               { return m_cpp_name; }

    [[nodiscard]] const py::object& name() const                    { return m_name; }
    [[nodiscard]] const py::object& data_type() const               { return m_datatype; }

    [[nodiscard]] bool flags_on(const uint64_t flags) const         { return m_flags & flags; }
    [[nodiscard]] bool flags_on(const BFlags& flags) const          { return m_flags & flags.value(); }
    [[nodiscard]] bool flags_on_uint(const uint64_t flags) const    { return m_flags & flags; }
    [[nodiscard]] bool flags_on_bflags(const BFlags& flags) const   { return m_flags & flags.value(); }

    [[nodiscard]] BasicNode* create_node(int node_type) const {
        auto node = BasicNode::create(node_type);
        if (flags_on(BTraitFlags::NOT_A_DEPENDENCY))
            node->set_not_a_dependency(true);
        return node;
    }

    [[nodiscard]] bool has_custom_getter() const                    { return m_flags & BTraitFlags::CUSTOM_F_GET; }

    void set_flags(uint64_t flags_to_set)                           { m_flags |= flags_to_set; }
    void reset_flags(uint64_t flags_to_reset)                       { m_flags &= ~flags_to_reset; }
    void modify_flags(uint64_t to_set, uint64_t to_reset)           { m_flags = (m_flags | to_set) & ~to_reset; }

    void set_f_get(const py::object &f, bool custom)                { f_get = f; if (custom) m_flags |= BTraitFlags::CUSTOM_F_GET; }
    void set_f_get_instrumented(const py::object &f)                { f_get_instrumented = f; }
    void set_cxx_f_get(const py::object &f, bool custom)            { set_f_get(f,custom); } // TODO: optional optimization
    void set_f_set(const py::object &f, bool custom)                { f_set = f; }
    void set_f_verify(const py::object &f, bool custom)             { f_verify = f; if (custom) m_flags |= BTraitFlags::CUSTOM_F_VERIFY; }
    void set_f_from_str(const py::object &f, bool custom)           { f_from_str = f; if (custom) m_flags |= BTraitFlags::CUSTOM_F_FROM_STR; }
    void set_f_from_any_xstr(const py::object &f, bool custom)      { f_from_any_xstr = f; if (custom) m_flags |= BTraitFlags::CUSTOM_F_FROM_ANY_XSTR; }
    void set_f_to_str(const py::object &f, bool custom)             { f_to_str = f; if (custom) m_flags |= BTraitFlags::CUSTOM_F_TO_STR; }
    void set_f_serialize(const py::object &f, bool custom)          { f_serialize = f; if (custom) m_flags |= BTraitFlags::CUSTOM_F_SERIALIZE; }
    void set_f_is_acceptable_type(const py::object &f, bool custom) { f_is_acceptable_type = f; }
    void set_f_deserialize(const py::object &f, bool custom)        { f_deserialize = f; }
    void set_f_to_id(const py::object &f, bool custom)              { f_to_id = f; if (custom) m_flags |= BTraitFlags::CUSTOM_F_TO_ID; }
    void set_f_choices(const py::object &f, bool custom)            { f_choices = f; if (custom) m_flags |= BTraitFlags::CUSTOM_F_CHOICES; }
    void set_f_style_sheet(const py::object &f, bool custom)        { f_style_sheet = f; }
    void set_f_shallow_copy(const py::object &f)                    { f_shallow_copy = f; }
    void set_f_deep_copy(const py::object &f)                       { f_deep_copy = f; }

    //-- a value on its way into another scope: that scope must own what it holds, or changing it in place reaches the scope it came from
    [[nodiscard]] py::object shallow_copy(const py::object& value) const;
    [[nodiscard]] py::object deep_copy(const py::object& value) const;      //-- and own what is inside it too

    //-- a list, dict or set copied all the way down (a tuple only if something in it was copied); anything else, a Traitable included, is shared
    static py::object copy_containers(const py::object& value);

    //-- Trait Method wrappers

    py::object wrapper_f_get(BTraitable* obj) const;
    py::object wrapper_f_get(BTraitable* obj, const py::args& args) const;

    py::object wrapper_f_set(BTraitable* obj, const py::object& value) const;
    py::object wrapper_f_set(BTraitable* obj, const py::object& value, const py::args& args) const;

    py::object wrapper_f_verify(BTraitable* obj) const;
    py::object wrapper_f_verify(BTraitable* obj, const py::object& value) const;

    py::object wrapper_f_from_str(BTraitable* obj, const py::object& value) const;
    py::object wrapper_f_from_any_xstr(BTraitable* obj, const py::object& value) const;
    py::object wrapper_f_to_str(BTraitable* obj, const py::object& value) const;
    bool       wrapper_f_is_acceptable_type(BTraitable* obj, const py::object& value) const;
    py::object wrapper_f_serialize(const BTraitableClass* cls, const py::object& value) const;
    py::object wrapper_f_deserialize(const BTraitableClass* cls, const py::object& value) const;
    py::object wrapper_f_to_id(BTraitable* obj, const py::object& value) const;
    py::object wrapper_f_choices(BTraitable* obj) const;
    py::object wrapper_f_style_sheet(BTraitable* obj) const;

    // TODO: review the below custom_f_*- they do not seem to be used anywhere..
    [[nodiscard]] py::object custom_f_get() const           { return m_flags & BTraitFlags::CUSTOM_F_GET ? f_get : py::none(); }
    [[nodiscard]] py::object custom_f_set() const           { return f_set; }
    [[nodiscard]] py::object custom_f_verify() const        { return m_flags & BTraitFlags::CUSTOM_F_VERIFY ? f_verify : py::none(); }
    [[nodiscard]] py::object custom_f_from_str() const      { return m_flags & BTraitFlags::CUSTOM_F_FROM_STR ? f_from_str : py::none(); }
    [[nodiscard]] py::object custom_f_from_any_xstr() const { return m_flags & BTraitFlags::CUSTOM_F_FROM_ANY_XSTR ? f_from_any_xstr : py::none(); }
    [[nodiscard]] py::object custom_f_to_str() const        { return m_flags & BTraitFlags::CUSTOM_F_TO_STR ? f_to_str : py::none(); }
    [[nodiscard]] py::object custom_f_serialize() const     { return m_flags & BTraitFlags::CUSTOM_F_SERIALIZE ? f_serialize : py::none(); }
    [[nodiscard]] py::object custom_f_to_id() const         { return m_flags & BTraitFlags::CUSTOM_F_TO_ID ? f_to_id : py::none(); }
    [[nodiscard]] py::object custom_f_choices() const       { return m_flags & BTraitFlags::CUSTOM_F_CHOICES ? f_choices : py::none(); }
    [[nodiscard]] py::object custom_f_style_sheet() const   { return f_style_sheet; }

};

