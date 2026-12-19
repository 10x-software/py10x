//
// Created by AMD on 3/19/2024.
//
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>
#include <unordered_map>

#include "bcurve.h"

namespace py = pybind11;
using pybind11::literals::operator""_a;

#include "py_linkage.h"
#include "bnucleus.h"
#include "btrait.h"
#include "bflags.h"
#include "tid.h"
#include "bnode.h"
#include "btraitable_class.h"
#include "btraitable_ui_extension.h"
#include "btraitable.h"
#include "bprocess_context.h"
#include "xcache.h"
#include "os_user.h"
#include "btraitable_processor.h"

struct PyBTraitable : BTraitable {
    using BTraitable::BTraitable;

    void deserialize_traits(const py::dict& trait_values) override {
        PYBIND11_OVERRIDE(void, BTraitable, deserialize_traits, trait_values);
    }
};

//-- The thread's processor stack holds raw pointers, so begin_using from Python keeps the Python owner alive until
//-- end_using. Holds are counted per processor: ending from Python a processor the kernel pushed itself (e.g. the
//-- default one) releases nothing. All calls run under the GIL.
static std::unordered_map<const BTraitableProcessor*, unsigned> s_py_holds;

static void py_begin_using(const py::object& self) {
    auto& proc = self.cast<BTraitableProcessor&>();
    proc.begin_using();
    ++s_py_holds[&proc];
    self.inc_ref();
}

static void py_end_using(const py::object& self) {
    const auto& proc = self.cast<const BTraitableProcessor&>();
    proc.end_using();   //-- raises on a mismatch, before the release
    const auto it = s_py_holds.find(&proc);
    if (it == s_py_holds.end())
        return;
    if (!--it->second)
        s_py_holds.erase(it);
    self.dec_ref();
}

PYBIND11_MODULE(py10x_kernel, m)
{
    m.doc() = "10x kernel";
    m.attr("__version__") =
        #ifdef VERSION_INFO
            VERSION_INFO
        #else
            "unknown"
        #endif
        ;

    //py::module_ cache_layer_m = m.def_submodule( "cache_layer", "cpp.cache_layer" );

    py::enum_<CORE_10X>(m, "CORE_10X")
            .value("PACKAGE_NAME",                      CORE_10X::PACKAGE_NAME)
            .value("XNONE_MODULE_NAME",                 CORE_10X::XNONE_MODULE_NAME)
            .value("XNONE_CLASS_NAME",                  CORE_10X::XNONE_CLASS_NAME)
            .value("RC_MODULE_NAME",                    CORE_10X::RC_MODULE_NAME)
            .value("RC_TRUE_NAME",                      CORE_10X::RC_TRUE_NAME)
            .value("NUCLEUS_MODULE_NAME",               CORE_10X::NUCLEUS_MODULE_NAME)
            .value("NUCLEUS_CLASS_NAME",                CORE_10X::NUCLEUS_CLASS_NAME)
            .value("TRAITABLE_ID_MODULE_NAME",          CORE_10X::TRAITABLE_ID_MODULE_NAME)
            .value("TRAITABLE_ID_CLASS_NAME",           CORE_10X::TRAITABLE_ID_CLASS_NAME)
            .value("TRAIT_METHOD_ERROR_MODULE_NAME",    CORE_10X::TRAIT_METHOD_ERROR_MODULE_NAME)
            .value("TRAIT_METHOD_ERROR_CLASS_NAME",     CORE_10X::TRAIT_METHOD_ERROR_CLASS_NAME)
            .value("PACKAGE_REFACTORING_MODULE_NAME",   CORE_10X::PACKAGE_REFACTORING_MODULE_NAME)
            .value("PACKAGE_REFACTORING_CLASS_NAME",    CORE_10X::PACKAGE_REFACTORING_CLASS_NAME)
            .value("PACKAGE_REFACTORING_FIND_CLASS",    CORE_10X::PACKAGE_REFACTORING_FIND_CLASS)
            .value("PACKAGE_REFACTORING_FIND_CLASS_ID", CORE_10X::PACKAGE_REFACTORING_FIND_CLASS_ID)
            .export_values()
            ;

    py::class_<PyLinkage>(m, "PyLinkage")
            .def_static("init",                         &PyLinkage::init)
            .def_static("clear",                        &PyLinkage::clear)
            .def_static("same_type",                    &PyLinkage::same_exact_type)
            .def_static("uuid7",                        &PyLinkage::uuid7)
            ;

    py::class_<BNucleus>(m, "BNucleus")
            .def_static("TYPE_TAG",                     &BNucleus::TYPE_TAG)
            .def_static("CLASS_TAG",                    &BNucleus::CLASS_TAG)
            .def_static("REVISION_TAG",                 &BNucleus::REVISION_TAG)
            .def_static("HOLDER_TAG",                   &BNucleus::HOLDER_TAG)
            .def_static("OBJECT_TAG",                   &BNucleus::OBJECT_TAG)
            .def_static("COLLECTION_TAG",               &BNucleus::COLLECTION_TAG)
            .def_static("ID_TAG",                       &BNucleus::ID_TAG)
            .def_static("NX_RECORD_TAG",                &BNucleus::NX_RECORD_TAG)
            .def_static("TYPE_RECORD_TAG",              &BNucleus::TYPE_RECORD_TAG)
            .def_static("PICKLE_RECORD_TAG",            &BNucleus::PICKLE_RECORD_TAG)

            .def_static("serialize_any",                &BNucleus::serialize_any, "value"_a, "embed"_a)
            .def_static("deserialize_any",              &BNucleus::deserialize_any)

            .def_static("serialize_type",               &BNucleus::serialize_type)
            .def_static("deserialize_type",             &BNucleus::deserialize_type)
            .def_static("serialize_complex",            &BNucleus::serialize_complex)
            .def_static("deserialize_complex",          &BNucleus::deserialize_complex)
            .def_static("serialize_date",               &BNucleus::serialize_date)
            .def_static("deserialize_date",             &BNucleus::deserialize_date)
            .def_static("serialize_list",               &BNucleus::serialize_list)
            .def_static("deserialize_list",             &BNucleus::deserialize_list)
            .def_static("ordered_set",                  &BNucleus::ordered_set)
            .def_static("serialize_set",                &BNucleus::serialize_set)
            .def_static("deserialize_set",              &BNucleus::deserialize_set)
            .def_static("serialize_dict",               &BNucleus::serialize_dict)
            .def_static("deserialize_dict",             &BNucleus::deserialize_dict)
            .def_static("deserialize_record",           &BNucleus::deserialize_record)
            ;

    py::class_<BProcessContext>(m, "BProcessContext")
            .def_readonly_static("CACHE_ONLY",          &BProcessContext::CACHE_ONLY)
            .def_readonly_static("TP_TYPE",             &BProcessContext::TP_TYPE)
            .def_readonly_static("BPC",                 &BProcessContext::PC)
            .def("flags",                               &BProcessContext::flags)
            .def("flags_on",                            &BProcessContext::flags_on)
            .def("replace_flags",                       &BProcessContext::replace_flags)
            .def("set_flags",                           &BProcessContext::set_flags)
            .def("reset_flags",                         &BProcessContext::reset_flags)
            .def("set_reset_flags",                     &BProcessContext::set_reset_flags)
            .def("topic",                               &BProcessContext::topic)
            .def("set_topic",                           &BProcessContext::set_topic)
            ;

    py::class_<BTraitFlags>(m, "BTraitFlags")
            .def_property_readonly_static("RESERVED",       [](const py::object&) { return BFlags(BTraitFlags::RESERVED); })
            .def_property_readonly_static("ID",             [](const py::object&) { return BFlags(BTraitFlags::ID); })
            .def_property_readonly_static("HASH",           [](const py::object&) { return BFlags(BTraitFlags::HASH); })
            .def_property_readonly_static("READ_ONLY",      [](const py::object&) { return BFlags(BTraitFlags::READ_ONLY); })
            .def_property_readonly_static("NOT_EMPTY",      [](const py::object&) { return BFlags(BTraitFlags::NOT_EMPTY); })
            .def_property_readonly_static("RUNTIME",        [](const py::object&) { return BFlags(BTraitFlags::RUNTIME); })
            .def_property_readonly_static("EMBEDDED",       [](const py::object&) { return BFlags(BTraitFlags::EMBEDDED); })
            .def_property_readonly_static("EVAL_ONCE",      [](const py::object&) { return BFlags(BTraitFlags::EVAL_ONCE); })
            .def_property_readonly_static("EXPENSIVE",      [](const py::object&) { return BFlags(BTraitFlags::EXPENSIVE); })
            .def_property_readonly_static("HIDDEN",         [](const py::object&) { return BFlags(BTraitFlags::HIDDEN); })
            .def_property_readonly_static("ID_LIKE",        [](const py::object&) { return BFlags(BTraitFlags::ID_LIKE); })
            .def_property_readonly_static("OFFGRAPH_SET",   [](const py::object&) { return BFlags(BTraitFlags::OFFGRAPH_SET); })
            .def_property_readonly_static("TS_TIME",        [](const py::object&) { return BFlags(BTraitFlags::TS_TIME); })
            .def_property_readonly_static("TS_USER",        [](const py::object&) { return BFlags(BTraitFlags::TS_USER); })
            .def_property_readonly_static("TS",             [](const py::object&) { return BFlags(BTraitFlags::TS); })
            .def_property_readonly_static("NOT_EMBEDDABLE", [](const py::object&) { return BFlags(BTraitFlags::NOT_EMBEDDABLE); })
            .def_property_readonly_static("NOT_A_DEPENDENCY", [](const py::object&) { return BFlags(BTraitFlags::NOT_A_DEPENDENCY); })
            ;

    py::class_<BSaveRefs>(m, "BSaveRefs")
            .def_property_readonly_static("NONE",     [](const py::object&) { return BFlags(BSaveRefs::NONE); })
            .def_property_readonly_static("ALL",      [](const py::object&) { return BFlags(BSaveRefs::ALL); })
            .def_property_readonly_static("NEW_ONLY", [](const py::object&) { return BFlags(BSaveRefs::NEW_ONLY); })
            ;

    py::class_<BTrait>(m, "BTrait")
            .def(py::init<>())
            .def(py::init<const BTrait&>())
            .def("create_proc",                 &BTrait::create_proc)
            .def_static("set_use_instrumented_getters", &BTrait::set_use_instrumented_getters)
            .def_static("use_instrumented_getters",     &BTrait::use_instrumented_getters)

            .def_readwrite("name",              &BTrait::m_name)
            .def_readwrite("flags",             &BTrait::m_flags)
            .def_readwrite("data_type",         &BTrait::m_datatype)
            .def_readwrite("default",           &BTrait::m_default)

            .def_readonly("f_get",              &BTrait::f_get)
            .def_readonly("f_set",              &BTrait::f_set)
            .def_readonly("f_verify",           &BTrait::f_verify)
            .def_readonly("f_from_str",         &BTrait::f_from_str)
            .def_readonly("f_from_any_xstr",    &BTrait::f_from_any_xstr)
            .def_readonly("f_to_str",           &BTrait::f_to_str)
            .def_readonly("f_serialize",        &BTrait::f_serialize)
            .def_readonly("f_deserialize",      &BTrait::f_deserialize)
            .def_readonly("f_to_id",            &BTrait::f_to_id)
            //.def_readonly("f_acceptable_type", &BTrait::f_is_acceptable_type)

            .def("has_custom_getter",           &BTrait::has_custom_getter)
            .def("getter_has_args",             &BTrait::getter_has_args)
            .def("set_getter_has_args",         &BTrait::set_getter_has_args)
            .def("set_name",                    &BTrait::set_name)
            .def("flags_on",                    py::overload_cast<const uint64_t>(&BTrait::flags_on, py::const_))
            .def("flags_on",                    py::overload_cast<const BFlags&>(&BTrait::flags_on, py::const_))
            .def("set_flags",                   &BTrait::set_flags)
            .def("reset_flags",                 &BTrait::reset_flags)
            .def("modify_flags",                &BTrait::modify_flags)

            .def("set_f_get",                   &BTrait::set_f_get)
            .def("set_f_get_instrumented",      &BTrait::set_f_get_instrumented)
            .def("set_cxx_f_get",               &BTrait::set_cxx_f_get)
            .def("set_f_set",                   &BTrait::set_f_set)
            .def("set_f_verify",                &BTrait::set_f_verify)
            .def("set_f_from_str",              &BTrait::set_f_from_str)
            .def("set_f_from_any_xstr",         &BTrait::set_f_from_any_xstr)
            .def("set_f_is_acceptable_type",    &BTrait::set_f_is_acceptable_type)
            .def("set_f_to_str",                &BTrait::set_f_to_str)
            .def("set_f_serialize",             &BTrait::set_f_serialize)
            .def("set_f_deserialize",           &BTrait::set_f_deserialize)
            .def("set_f_to_id",                 &BTrait::set_f_to_id)
            .def("set_f_choices",               &BTrait::set_f_choices)
            .def("set_f_style_sheet",           &BTrait::set_f_style_sheet)
            .def("set_f_shallow_copy",          &BTrait::set_f_shallow_copy)
            .def("set_f_deep_copy",             &BTrait::set_f_deep_copy)
            .def_static("copy_containers",      &BTrait::copy_containers)
            .def("custom_f_get",                &BTrait::custom_f_get)
            .def("custom_f_verify",             &BTrait::custom_f_verify)
            .def("custom_f_from_str",           &BTrait::custom_f_from_str)
            .def("custom_f_from_any_xstr",      &BTrait::custom_f_from_any_xstr)
            .def("custom_f_to_str",             &BTrait::custom_f_to_str)
            .def("custom_f_serialize",          &BTrait::custom_f_serialize)
            .def("custom_f_to_id",              &BTrait::custom_f_to_id)
            .def("custom_f_choices",            &BTrait::custom_f_choices)
            ;

    py::class_<NODE_TYPE>(m, "NODE_TYPE")
            .def_readonly_static("BASIC",       &NODE_TYPE::BASIC)
            .def_readonly_static("TREE",        &NODE_TYPE::TREE)
            .def_readonly_static("BASIC_GRAPH", &NODE_TYPE::BASIC_GRAPH)
            .def_readonly_static("BASIC_UI",    &NODE_TYPE::UI)
            //.def_readonly_static("GRAPH",       &NODE_TYPE::GRAPH)
            ;

    py::class_<BasicNode>(m, "BasicNode")
            .def_static("create",               &BasicNode::create)
            .def("is_valid",                    &BasicNode::is_valid)
            .def("is_set",                      &BasicNode::is_set)
            .def("is_valid_and_not_set",        &BasicNode::is_valid_and_not_set)
            .def("make_valid",                  &BasicNode::make_valid)
            .def("make_invalid",                &BasicNode::make_invalid)
            .def("value",                       &BasicNode::value)
            .def("parents",                     &BasicNode::parents)
            .def("children",                    &BasicNode::children)
            .def("assign",                      &BasicNode::assign)
            .def("set",                         &BasicNode::set)
            .def("invalidate",                  &BasicNode::invalidate)
            .def("add_child",                   &BasicNode::add_child)
            .def("add_parent",                  &BasicNode::add_parent)
            .def("children",                    &BasicNode::children)
            .def("parents",                     &BasicNode::parents)
            ;

    py::class_<ObjectCache>(m, "ObjectCache")
            .def("find_node",                   &ObjectCache::find_node_t)
            .def("find_node_with_args",         &ObjectCache::find_node_t_args)
            ;

    py::class_<XCache>(m, "XCache")
            .def_static("clear", &XCache::clear)
            .def("__repr__", [](const XCache& obj) {
                std::ostringstream oss;
                oss << "<XCache object at 0x" << std::hex << reinterpret_cast<uintptr_t>(&obj) << ">";
                return oss.str();
                })
            .def("object_ids_by_class",         &XCache::object_ids_by_class)
            .def("perturb_existing_node",       &XCache::perturb_existing_node)
            .def("read_existing_node",          &XCache::read_existing_node)
            .def("find_holders",                &XCache::find_holders)
            .def("mark_as_scenario",            &XCache::mark_as_scenario)
            .def("in_scenario",                 &XCache::in_scenario)
//            .def(py::init<>())
//            .def("find_object_cache",           &XCache::find_object_cache)
//            .def("find_node",                   py::overload_cast<const TID&, BTrait*>(XCache::find_node))
//            .def("find_node",                   py::overload_cast<const TID&, BTrait*, const py::args&>(&XCache::find_node))
//            .def("default_node_type",           &XCache::default_node_type)
            ;

//    py::class_<SimpleCacheLayer, BCache>(m, "SimpleCacheLayer")
//            .def(py::init<>())
//            .def(py::init<BCache*>())
//            ;

    py::class_<TID>(m, "TID")
            .def("class_name",                  [](TID* tid) { return tid->cls()->name(); } )
            .def("id",                          &TID::id)
            .def("_equals",                     [](const TID& a, const TID& b) { return a == b; }) // testing only
            .def("_hash",                       [](const TID& t) { return std::hash<TID>{}(t); }) // testing only
            ;

    py::class_<BTraitableClass>(m, "BTraitableClass")
            .def(py::init<const py::object&>())
            .def("name",                        &BTraitableClass::name)
            .def("trait_dir",                   &BTraitableClass::trait_dir)
            .def("is_storable",                 &BTraitableClass::is_storable)
            .def("is_id_endogenous",            &BTraitableClass::is_id_endogenous)
            .def("is_custom_collection",        &BTraitableClass::is_custom_collection)
            .def("is_global_cache",             &BTraitableClass::is_global_cache)
            .def("load",                        &BTraitableClass::load,
                        "id"_a, "reload"_a=true
                )
            ;

    py::class_<BTraitable,PyBTraitable>(m, "BTraitable")
            .def(py::init<const BTraitableClass*, const py::object&>())
            .def("initialize",                  &BTraitable::initialize,
                    "Initialize object",
                    "trait_values"_a, "_replace"_a=false, "_update"_a=false, "_ignore_unknown_traits"_a=false
                    )
            .def("share",                       &BTraitable::share,
                        "Share object",
                        "accept_existing"_a
                )
            .def("evict_from_cache",            &BTraitable::evict_from_cache,
                        "Low-level. Takes the object out of the scope that made it: memory is then as if it had never been constructed there.\n"
                        "Unsaved changes are lost, values computed from it are invalidated, and this handle becomes unusable.\n"
                        "The kernel does not track handles: another handle to the same object, used afterwards, makes an empty object appear under its ID.\n"
                        "The caller must hold the only handle.\n"
                        "Raises ValueError if called from an inner scope, or on an object that has no ID yet."
                )
            .def("accept_existing",             &BTraitable::accept_existing,
                        "trait_values"_a, "_ignore_unknown_traits"_a=false
                )
            .def("id_exists",                   &BTraitable::id_exists)
            .def("id",                          &BTraitable::id)
            .def("id_value",                    &BTraitable::id_value)
            .def("id_trait_values",             &BTraitable::id_trait_values,
                        "ID trait values, some replaced; a name that is not an ID trait raises TypeError, or is skipped with _ignore_unknown_traits=True",
                        py::kw_only(), "_ignore_unknown_traits"_a=false
                )
            .def("morph",                       &BTraitable::morph,
                        "Object with some ID traits replaced; a name that is not an ID trait raises TypeError, or is skipped with _ignore_unknown_traits=True",
                        py::kw_only(), "_ignore_unknown_traits"_a=false
                )
            .def("_collection_name_get",        &BTraitable::custom_coll_name)
            //-- keep_alive: the TID is a non-owning view into the traitable, so the traitable
            //-- must outlive it. Without this, `X(x=1).xid()` on a temporary leaves a dangling
            //-- TID in pybind's registry and the interpreter faults on the way down.
            .def("xid",                         &BTraitable::tid, py::return_value_policy::reference,
                                                py::keep_alive<0, 1>())
            .def("from_any",                    &BTraitable::from_any)
            .def("value_to_str",                &BTraitable::value_to_str)
            .def("get_revision",                &BTraitable::get_revision)
            .def("set_revision",                &BTraitable::set_revision)
            .def("get_value",                   &BTraitable::get_value_s)
            .def("get_value_with_args",         &BTraitable::get_value_s_args)
            .def("get_trait_value",             &BTraitable::get_value_t)
            .def("get_trait_value_with_args",   &BTraitable::get_value_t_args)
            .def("verify_trait",                &BTraitable::verify_trait)
            .def("verify_trait_value",          &BTraitable::verify_trait_value)
            .def("verify",                      &BTraitable::verify)
            .def("get_style_sheet",             &BTraitable::get_style_sheet)
            .def("get_choices",                 &BTraitable::get_choices)
            .def("set_value",                   &BTraitable::set_value_s)
            .def("set_value_with_args",         &BTraitable::set_value_s_args)
            .def("set_trait_value",             &BTraitable::set_value_t)
            .def("set_trait_value_with_args",   &BTraitable::set_value_t_args)
            .def("is_valid",                    &BTraitable::is_valid_s)
            .def("is_trait_valid",              &BTraitable::is_valid_t)
            .def("is_set",                      &BTraitable::is_set)
            .def("invalidate_value",            &BTraitable::invalidate_value_s)
            .def("invalidate_value_with_args",  &BTraitable::invalidate_value_s_args)
            .def("invalidate_trait_value",      &BTraitable::invalidate_value_t)
            .def("invalidate_trait_value_with_args",    &BTraitable::invalidate_value_t_args)
            .def("raw_set_value",               &BTraitable::raw_set_value_s)
            .def("raw_set_value_with_args",     &BTraitable::raw_set_value_s_args)
            .def("raw_set_trait_value",         &BTraitable::raw_set_value_t)
            .def("raw_set_trait_value_with_args",   &BTraitable::raw_set_value_t_args)
            .def("_set_values",                 &BTraitable::set_values)
            .def("serialize_nx",                &BTraitable::serialize_nx)
            .def_static("deserialize_nx",       &BTraitable::deserialize_nx)
            .def("serialize_object",            &BTraitable::serialize_object,
                        "Serialize object",
                        "save_references"_a=0
                )
            .def("deserialize_traits",          &BTraitable::deserialize_traits)
            .def_static("deserialize_object",   &BTraitable::deserialize_object,
                        "Deserialize object",
                        "bclass"_a, "collection_name"_a, "serialized_data"_a, "reload"_a=true
                )
            .def("reload",                      &BTraitable::reload)
            .def("bui_class",                   &BTraitable::bui_class, py::return_value_policy::reference)

            .def_static("calc_values",                      &BTraitable::calc_values)
            .def_static("calc_values_with_args",            &BTraitable::calc_values_with_args)
            .def_static("calc_and_aggregate",               &BTraitable::calc_and_aggregate)
            .def_static("calc_and_aggregate_with_args",     &BTraitable::calc_and_aggregate_with_args)
            ;

    py::register_exception<BtpSharingError>(m, "BtpSharingError", PyExc_ValueError);

    py::class_<BTraitableProcessor>(m, "BTraitableProcessor")
            .def_readonly_static("PLAIN",       &BTraitableProcessor::PLAIN)
            .def_readonly_static("DEBUG",       &BTraitableProcessor::DEBUG)
            .def_readonly_static("CONVERT_VALUES",  &BTraitableProcessor::CONVERT_VALUES)
            .def_readonly_static("ON_GRAPH",    &BTraitableProcessor::ON_GRAPH)
            .def_static("create",               &BTraitableProcessor::create,
                        "Create a new BTraitableProcessor based on parameters",
                        "on_graph"_a, "convert_values"_a, "debug"_a, "use_parent_cache"_a, "use_default_cache"_a
                )
            .def_static("create_interactive",   &BTraitableProcessor::create_interactive)
            .def_static("create_root",          &BTraitableProcessor::create_root)
            .def_static("change_mode",          &BTraitableProcessor::change_mode,
                        "Change the current BTraitableProcessor based on parameters",
                        "convert_values"_a, "debug"_a, "use_default_cache"_a
                )
            .def_static("current",              &BTraitableProcessor::current, py::return_value_policy::reference)
            .def("cache",                       &BTraitableProcessor::cache, py::return_value_policy::reference)
            .def("default_cache",               &BTraitableProcessor::default_cache, py::return_value_policy::reference)
            .def("global_cache",                &BTraitableProcessor::global_cache, py::return_value_policy::reference)
            .def("begin_using",                 &py_begin_using)
            .def("end_using",                   &py_end_using)
            .def("__enter__",                   [](const py::object& self) { py_begin_using(self); return self; })
            .def("__exit__",                    [](const py::object& self, const py::args&) { py_end_using(self); })
            .def("flags",                       &BTraitableProcessor::flags)
            .def("share_object",                &BTraitableProcessor::share_object)
            .def("export_nodes",                &BTraitableProcessor::export_nodes)
            .def("find_dependencies",           &BTraitableProcessor::find_dependencies)
            .def("share",                       &BTraitableProcessor::share, "name"_a)
            .def_static("get_shared",           &BTraitableProcessor::get_shared, "name"_a)
            .def_static("unshare",              &BTraitableProcessor::unshare, "name"_a)
            .def("__repr__", [](const BTraitableProcessor& obj) {
                std::ostringstream oss;
                oss << "<BTraitableProcessor object at 0x" << std::hex << reinterpret_cast<uintptr_t>(&obj) << ">";
                return oss.str();
                })
        ;

    py::class_<BTraitableProcessorSetValueTracker, BTraitableProcessor>(m, "BTraitableProcessorSetValueTracker")
            .def(py::init<>())
            .def("tracked_objects", &BTraitableProcessorSetValueTracker::tracked_objects)
            .def("clear", &BTraitableProcessorSetValueTracker::clear)
            .def("update", &BTraitableProcessorSetValueTracker::update)
            ;

    py::class_<UpwardDepsOff>(m, "UpwardDepsOff")
            .def(py::init<>())
            .def("begin_using",                 &UpwardDepsOff::begin_using)
            .def("end_using",                   &UpwardDepsOff::end_using)
            .def("__enter__",                   &UpwardDepsOff::py_enter)
            .def("__exit__",                    &UpwardDepsOff::py_exit)
            ;

    py::class_<BFlags>(m, "BFlags")
            .def(py::init<>())
            .def(py::init<unsigned>())
            .def(py::init<const BFlags&>())
            .def("value",                       &BFlags::value)
            .def("on",                          &BFlags::on)
            .def("off",                         &BFlags::off)
            .def("on_off",                      &BFlags::on_off)
            .def("set",                         &BFlags::set)
            .def("reset",                       &BFlags::reset)
            .def("set_reset",                   &BFlags::set_reset)
            .def("next",                        &BFlags::next)
            .def("__repr__",                    &BFlags::repr)
            .def("__int__",                     &BFlags::value)
            .def("__index__",                   &BFlags::value)
            .def("__or__",                      &BFlags::add)
            .def("__add__",                     &BFlags::add)
            .def("__and__",                     &BFlags::bit_and)
            .def("__sub__",                     &BFlags::sub)
            .def("__eq__",                      &BFlags::operator==)
            .def("__ne__",                      &BFlags::operator!=)
            .def("__hash__",                    [](const BFlags& f) { return py::hash(py::int_(f.value())); })
            .def("__deepcopy__",                &BFlags::copy, py::arg("memo"))
            .def_static("modified",             &BFlags::modify)
            .def_static("check",                &BFlags::check)
            ;

    py::class_<BUiClass>(m, "BUiClass")
            .def("create_ui_node",              &BUiClass::create_ui_node)
            .def("update_ui_node",              &BUiClass::update_ui_node)
            ;

    py::class_<OsUser>(m, "OsUser")
            .def_readonly_static("me",          &OsUser::me)
            .def("name",                        &OsUser::name)
            ;

    py::enum_<IPKind>(m, "IPKind")
            .value("NO_INTERP",  IPKind::NO_INTERP)
            .value("ZERO",       IPKind::ZERO)
            .value("LINEAR",     IPKind::LINEAR)
            .value("NEAREST",    IPKind::NEAREST)
            .value("NEAREST_UP", IPKind::NEAREST_UP)
            .value("PREVIOUS",   IPKind::PREVIOUS)
            .value("NEXT",       IPKind::NEXT)
            .value("SLINEAR",    IPKind::SLINEAR)
            .value("QUADRATIC",  IPKind::QUADRATIC)
            .value("CUBIC",      IPKind::CUBIC)
            ;

    py::enum_<Extrap>(m, "Extrap")
            .value("LINEAR",     Extrap::LINEAR)
            .value("FLAT",       Extrap::FLAT)
            ;

    py::class_<BCurve>(m, "BCurve")
            .def(py::init<>())
            .def(py::init<std::vector<double>, std::vector<double>>())
            .def("update",                  &BCurve::update)
            .def("update_many",             &BCurve::update_many)
            .def("remove",                  &BCurve::remove)
            .def("value",                   &BCurve::value)
            .def("set_ip_kind",             &BCurve::set_ip_kind)
            .def("set_beginning_of_time",   &BCurve::set_beginning_of_time)
            .def("clear_beginning_of_time", &BCurve::clear_beginning_of_time)
            .def("set_linear",              &BCurve::set_linear)
            .def("set_flat",                &BCurve::set_flat)
            .def_property_readonly("times",  &BCurve::times)
            .def_property_readonly("values", &BCurve::values)
            .def_property_readonly("size",   &BCurve::size)
            ;

    py::class_<BDateCurve>(m, "BDateCurve")
            .def(py::init<>())
            .def(py::init<std::vector<int>, std::vector<double>>())
            .def("set_times",               &BDateCurve::set_times)
            .def("set_values",              &BDateCurve::set_values)
            .def("set_dates",               &BDateCurve::set_dates)
            .def("start_time",              &BDateCurve::start_time)
            .def("end_time",                &BDateCurve::end_time)
            .def("set_beginning_of_time",   py::overload_cast<int>(&CurveTemplate<int>::set_beginning_of_time))
            .def("update",                  &BDateCurve::update)
            .def("update_many",             &BDateCurve::update_many)
            .def("remove",                  &BDateCurve::remove)
            .def("value",                   &BDateCurve::value)
            .def("set_ip_kind",             &BDateCurve::set_ip_kind)
            .def("set_beginning_of_time",   &BDateCurve::set_beginning_of_time)
            .def("clear_beginning_of_time", &BDateCurve::clear_beginning_of_time)
            .def("set_linear",              &BDateCurve::set_linear)
            .def("set_flat",                &BDateCurve::set_flat)
            .def_property_readonly("beginning_of_time_as_date", &BDateCurve::beginning_of_time_as_date)
            .def_property_readonly("beginning_of_time",       &BDateCurve::beginning_of_time)
            .def_property_readonly("times",  &BDateCurve::times)
            .def_property_readonly("values", &BDateCurve::values)
            .def_property_readonly("dates",  &BDateCurve::dates)
            .def_property_readonly("size",   &BDateCurve::size)
            .def("dates_values",            &BDateCurve::dates_values,
                    py::arg("min_date") = py::none(), py::arg("max_date") = py::none())
            ;

}
