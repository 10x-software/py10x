//
// Created by AMD on 5/21/2024.
//

#pragma once

#include <cstdint>
#include <format>
#include <optional>
#include "py_linkage.h"

#include "tid.h"
#include "btrait.h"
#include "btraitable_processor.h"
#include "thread_context.h"
#include "btraitable_class.h"

/*
[x] Traitables keep the following member variables:
  [x] creation_cache (ptr)

[x] Object cache keeps the storage flags:
      [x] load_required (bool)
      [x] must_exist_in_storage (bool)

[x] Traitable constructors:
    [x] Using trait values
      [x] trait values are only used for ID construction and must be ID or ID_LIKE - anything else will throw
      [x] constructor makes ID, sets ID and ID_LIKE traits (in share - accept_existing=true)
      [x] storage flags (in share - accept_exiting=true)
        [x] load_required = true (only if not runtime object) (in share, accept_existing=true)
        [x] must_exist_in_storage = false (in initialize())
      [x] creation_cache = current_cache (in BTraitable ctor) or existing_cache, if found (in share)
    [x] Using ID (lazy ref)
      [x] if runtime object and not in memory
        [x] same as below, but will throw on use. this is used in existing_object_by_id(_throw=False) for runtime objects.
      [x] storage flags (in BTraitable  ctor)
        [x] load_required = true (in BTraitable ctor)
        [x] must_exist_in_storage = true (in BTraitable ctor)
      [x] creation_cache = current_cache or existing_cache, if found (in BTraitable ctor)
    [x] Empty object (when is_empty_object_allowed)
      [x] storage flags (in share - accept_existing=false)
        [x] load_required = false (in share, accept_existing=false)
        [x] must_exist_in_storage = false (in share, accept_existing=false)
      [x] creation_cache = current_cache (in BTraitable ctor)

- Traitable validation/lazy load
    - When in the course of normal operations we need access to object cache, we do the following
      [x] if creation_cache is not reachable from the current cache via parent chain
          [x] it's an error! (in find_or_create_object_cache)
      [x] If creation_cache has load_required flag (this is all in lazy_load)
          [x] set load_required=false
          [x] load in creation_cache
            [x] If not found, and must_exist_in_storage==true
              [x] it's an error! + specific error for non-storable objects (in lazy_load)

- Note: get_value_off_graph already needs access to object_cache
  currently to make sure lazy load occurs if necessary, so we are not
  adding extra overhead, except onetime detection of creation_cache
  reachability.

- In debug mode deserialization (eager load)
      - Lazy load right away each reference made in debug mode: an object already loaded is not reloaded
      - A lazy load runs in debug mode only if the object was made in it and debug mode is still on
      - If not found, and must_exist_in_storage==true, it's an error
 */
class BTraitable;

//-- inside a Scenario, a ScenarioResult lives in its origin cache only: an operation on it runs there
class OriginScope {
    std::optional<OriginCacheScope> m_scope;

public:
    PY10X_API explicit OriginScope(const BTraitable* obj);
};

class PY10X_API BTraitable {
protected:
    TID     m_tid;
    mutable XCache* m_origin_cache;         //-- mutable: see lazy_load_flags()
    mutable uint64_t m_origin_cache_generation = 0;

public:
    explicit BTraitable(const BTraitableClass* cls, const py::object& id) : m_tid(cls, id) {
        const auto proc = ThreadContext::current_traitable_proc();
        const auto origin_cache = set_origin_cache(cls->is_global_cache() ? proc->default_cache() : proc->cache());
        if (m_tid.is_valid()) {
            //-- lazy reference, must exist in store unless exists in memory
            if (const auto existing_cache = origin_cache->find_origin_cache(m_tid))
                set_origin_cache(existing_cache);
            else {
                set_lazy_load_flags(XCache::LOAD_REQUIRED_MUST_EXIST|proc->flags()&BTraitableProcessor::DEBUG);
            }
        }
    }
    virtual ~BTraitable();

    py::object endogenous_id();

    void set_lazy_load_flags(const unsigned flags) const { origin_cache()->set_lazy_load_flags(m_tid, flags); }
    void clear_lazy_load_flags(unsigned lazy_load_flags) const { origin_cache()->clear_lazy_load_flags(m_tid, lazy_load_flags); }
    //-- a reference still to load moves to the cache above that came to know the object after the reference was made
    [[nodiscard]] unsigned lazy_load_flags() const {
        const auto cache = origin_cache();
        const auto flags = cache->lazy_load_flags(m_tid);
        if (!(flags & XCache::LOAD_REQUIRED))
            return flags;

        const auto cache_above = cache->find_origin_cache(m_tid);
        if (cache_above == cache)
            return flags;

        return set_origin_cache(cache_above)->lazy_load_flags(m_tid);
    }

    py::object lazy_load_if_needed();

    std::runtime_error runtime_error(const char *str) const {
        return std::runtime_error(std::format("{}/{}: object {}:\n{}", std::string(class_name()), std::string(id_value()), str, current_stacktrace()));
    }

    //-- why the object cannot be used in the current scope
    std::runtime_error not_usable_error() const {
        return runtime_error(
            m_origin_cache
                ? "not usable - origin cache is not reachable (made in another thread? share() its processor there, get_shared() it here)"
                : "not usable - evicted from the cache"
        );
    }

    static py::object exogenous_id();

    void initialize(const py::dict &trait_values, bool replace_existing, bool update_existing, bool ignore_unknown_traits);
    bool accept_existing(const py::dict& trait_values, bool ignore_unknown_traits);
    bool id_exists();

    void set_id_value(const py::object& id_value) const         { m_tid.set_id_value(id_value); }
    XCache* set_origin_cache(XCache *oc) const {
        m_origin_cache = oc;
        m_origin_cache_generation = oc ? oc->generation() : 0;
        return oc;
    }

    [[nodiscard]] bool origin_cache_is(const XCache* cache) const {
        return cache && m_origin_cache == cache && m_origin_cache_generation == cache->generation();
    }

    [[nodiscard]] XCache* origin_cache() const {
        const auto proc = ThreadContext::current_traitable_proc();
        if (origin_cache_is(proc->default_cache()) || proc->cache()->is_descendent_of_origin(this))
            return m_origin_cache;

        throw not_usable_error();
    }

    //-- where an embedded object is stored, as the current scope knows it
    struct Holder {
        const BTraitableClass*  cls = nullptr;
        py::object              id;
        const BTrait*           trait = nullptr;

        explicit operator bool() const  { return cls != nullptr; }
        [[nodiscard]] bool is(const BTraitable* holder, const BTrait* holder_trait) const;
        [[nodiscard]] py::str place() const;    //-- Class/id.trait
    };

    [[nodiscard]] Holder    holder() const;
    void                    set_holder(const BTraitable* holder, const BTrait* trait);
    [[nodiscard]] bool      is_held_by(const Holder& holder) const;     //-- a move through a container leaves the record behind: still there?
    void                    take_place(BTraitable* holder, const BTrait* trait, bool met_before);

    //-- the embedded object a value is, or nullptr
    static BTraitable*      embeddable_of(const py::handle& value);

    [[nodiscard]] const BTraitableClass*  my_class() const            { return m_tid.cls(); }
    [[nodiscard]] BUiClass*         bui_class() const           { return my_class()->bui_class(); }
    [[nodiscard]] py::str           class_name() const          { return my_class()->name(); }
    [[nodiscard]] const TID&        tid() const                 { return m_tid; }
    [[nodiscard]] py::object        id() const                  { return m_tid.id(); }
    [[nodiscard]] py::str           id_value() const            { return m_tid.id_value(); }
    [[nodiscard]] py::object        custom_coll_name() const    { return m_tid.coll_name(); }

    py::object from_any(const BTrait *trait, const py::object &value);
    py::object value_to_str(BTrait* trait);

    py::object share(const bool accept_existing) {
        return ThreadContext::current_traitable_proc()->share_object(this, accept_existing);
    }

    //-- low-level: see the docstring in py10x_kernel.cpp
    void evict_from_cache() {
        ThreadContext::current_traitable_proc()->evict_object(this);
    }

    [[nodiscard]] BTrait* check_trait(const py::str& trait_name) const {
        const auto trait = my_class()->find_trait(trait_name);
        if (!trait)
            throw py::type_error(py::str("Unknown trait {}.{}").format(class_name(), trait_name));

        return trait;
    }

    [[nodiscard]] bool is_valid(const py::str& trait_name) {
        return is_valid(check_trait(trait_name));
    }

    //-- as a read sees it: an object not loaded yet is loaded first
    [[nodiscard]] bool is_valid(const BTrait* trait) {
        const OriginScope scope(this);
        lazy_load_if_needed();
        const auto proc = ThreadContext::current_traitable_proc();
        return proc->is_valid(this, trait);
    }

    [[nodiscard]] bool is_valid_s(const py::str& trait_name) {
        return is_valid(trait_name);
    }

    [[nodiscard]] bool is_valid_t(const BTrait* trait) {
        return is_valid(trait);
    }

    [[nodiscard]] bool is_set(const py::str& trait_name) {
        return is_set(check_trait(trait_name));
    }

    //-- as a read sees it: an object not loaded yet is loaded first
    [[nodiscard]] bool is_set(const BTrait* trait) {
        const OriginScope scope(this);
        lazy_load_if_needed();
        const auto proc = ThreadContext::current_traitable_proc();
        return proc->is_set(this, trait);
    }

    [[nodiscard]] bool is_set_s(const py::str& trait_name) {
        return is_set(trait_name);
    }

    [[nodiscard]] bool is_set_t(const BTrait* trait) {
        return is_set(trait);
    }

    void invalidate_value(const py::str& trait_name) {
        invalidate_value(check_trait(trait_name));
    }

    void invalidate_value(const py::str& trait_name, const py::args& args) {
        invalidate_value(check_trait(trait_name), args);
    }

    void invalidate_value(BTrait* trait) {
        const OriginScope scope(this);
        auto proc = ThreadContext::current_traitable_proc();
        proc->invalidate_trait_value(this, trait);
    }

    void invalidate_value(BTrait* trait, const py::args& args) {
        const OriginScope scope(this);
        auto proc = ThreadContext::current_traitable_proc();
        proc->invalidate_trait_value(this, trait, args);
    }

    void invalidate_value_s(const py::str& trait_name) {
        invalidate_value(trait_name);
    }

    void invalidate_value_s_args(const py::str& trait_name, const py::args& args) {
        invalidate_value(trait_name, args);
    }

    void invalidate_value_t(BTrait* trait) {
        invalidate_value(trait);
    }

    void invalidate_value_t_args(BTrait* trait, const py::args& args) {
        invalidate_value(trait, args);
    }

    py::object get_value(const py::str& trait_name) {
        return get_value(check_trait(trait_name));
    }

    py::object get_value(const py::str& trait_name, const py::args& args) {
        return get_value(check_trait(trait_name), args);
    }

    py::object get_value(const BTrait* trait) {
        const OriginScope scope(this);
        auto proc = ThreadContext::current_traitable_proc();
        return proc->get_trait_value(this, trait);
    }

    py::object get_value(const BTrait* trait, const py::args& args) {
        const OriginScope scope(this);
        auto proc = ThreadContext::current_traitable_proc();
        return proc->get_trait_value(this, trait, args);
    }

    py::object get_value_s(const py::str& trait_name) {
        return get_value(trait_name);
    }

    py::object get_value_s_args(const py::str& trait_name, const py::args& args) {
        return get_value(trait_name, args);
    }

    py::object get_value_t(const BTrait* trait) {
        return get_value(trait);
    }

    py::object get_value_t_args(const BTrait* trait, const py::args& args) {
        return get_value(trait, args);
    }

    py::object get_choices(BTrait* trait) {
        const OriginScope scope(this);
        auto proc = ThreadContext::current_traitable_proc();
        return proc->get_choices(this, trait);
    }

    py::object get_style_sheet(const BTrait* trait) {
        if (trait->custom_f_style_sheet().is_none())
            return PyLinkage::XNone();

        const OriginScope scope(this);
        auto proc = ThreadContext::current_traitable_proc();
        return proc->get_style_sheet(this, trait);
    }

    py::object set_value(const py::str& trait_name, const py::object& value) {
        return set_value(check_trait(trait_name), value);
    }

    py::object set_value(const py::str& trait_name, const py::object& value, const py::args& args) {
        return set_value(check_trait(trait_name), value, args);
    }

    py::object set_value(BTrait* trait, const py::object& value) {
        const OriginScope scope(this);
        auto proc = ThreadContext::current_traitable_proc();
        return proc->set_trait_value(this, trait, value);
    }

    py::object set_value(BTrait* trait, const py::object& value, const py::args& args) {
        const OriginScope scope(this);
        auto proc = ThreadContext::current_traitable_proc();
        return proc->set_trait_value(this, trait, value, args);
    }

    py::object set_value_s(const py::str& trait_name, const py::object& value) {
        return set_value(trait_name, value);
    }

    py::object set_value_s_args(const py::str& trait_name, const py::object& value, const py::args& args) {
        return set_value(trait_name, value, args);
    }

    py::object set_value_t(BTrait* trait, const py::object& value) {
        return set_value(trait, value);
    }

    py::object set_value_t_args(BTrait* trait, const py::object& value, const py::args& args) {
        return set_value(trait, value, args);
    }

    py::object set_values(const py::dict& trait_values, bool ignore_unknown_traits);
    [[noreturn]] void throw_unknown_trait(const py::handle& trait_name) const;

    py::object verify();
    py::object verify_trait(const BTrait* trait);
    py::object verify_trait_value(const BTrait* trait, const py::object& value);

    py::object raw_set_value(const py::str& trait_name, const py::object& value) {
        return raw_set_value(check_trait(trait_name), value);
    }

    py::object raw_set_value(const py::str& trait_name, const py::object& value, const py::args& args) {
        return raw_set_value(check_trait(trait_name), value, args);
    }

    py::object raw_set_value(BTrait* trait, const py::object& value) {
        const OriginScope scope(this);
        auto proc = ThreadContext::current_traitable_proc();
        return proc->raw_set_trait_value(this, trait, value);
    }

    py::object raw_set_value(BTrait* trait, const py::object& value, const py::args& args) {
        const OriginScope scope(this);
        auto proc = ThreadContext::current_traitable_proc();
        return proc->raw_set_trait_value(this, trait, value, args);
    }

    py::object raw_set_value_s(const py::str& trait_name, const py::object& value) {
        return raw_set_value(trait_name, value);
    }

    py::object raw_set_value_s_args(const py::str& trait_name, const py::object& value, const py::args& args) {
        return raw_set_value(trait_name, value, args);
    }

    py::object raw_set_value_t(BTrait* trait, const py::object& value) {
        return raw_set_value(trait, value);
    }

    py::object raw_set_value_t_args(BTrait* trait, const py::object& value, const py::args& args) {
        return raw_set_value(trait, value, args);
    }

    //py::object  raw_get_value(BTrait* trait);

//    void load_if_needed() {
//        if (!BTraitableClass::instance_in_cache(m_tid) && my_class()->instance_in_store(tid()))
//            reload();
//    }

    py::object          get_revision();
    void                set_revision(const py::object& rev);

    py::dict            serialize_traits();
    py::object          serialize_object(unsigned save_references);
    py::object          serialize_nx(bool embed);      //-- Nucleus' method
    py::list            serialize_id_traits();
    static py::dict     deserialize_id_traits(const BTraitableClass* cls, const py::object& serialized_data);
    py::dict            id_trait_values(bool ignore_unknown_traits, const py::kwargs& override_id_traits);

    py::object          morph(bool ignore_unknown_traits, const py::kwargs& override_id_traits);

    //-- stored: the data is what the store holds for the object now; false for any other, e.g. a history record's
    static py::object   deserialize_object(const BTraitableClass* cls, const py::object& coll_name, const py::dict& serialized_data, bool reload = true, bool stored = true);
    virtual void        deserialize_traits(const py::dict& trait_values);
    //-- Fills the object from what the store returned, the revision before the traits: in the given cache, with its mutex held,
    //-- under a processor on it. A caller gives the origin cache for an object still to load, the current cache for a refresh.
    void                fill(XCache* cache, const py::object& rev, const py::dict& serialized_data);
    static py::object   deserialize_nx(const BTraitableClass* cls, const py::dict& serialized_data);
    py::object          _reload(const bool rev_only = false);
    bool                reload() {return !_reload().is_none();}

    static py::list     calc_values(const py::list& bucket, const py::str& trait_name);
    static py::object   calc_and_aggregate(const py::list& bucket, const py::str& attr_name, const py::object& f_aggregator);
    static py::list     calc_values_with_args(const py::list& bucket, const py::str& trait_name, const py::args& args);
    static py::object   calc_and_aggregate_with_args(const py::list& bucket, const py::str& attr_name, const py::object& f_aggregator, const py::args& args);

};


class PY10X_API BSaveRefs {
public:
    static constexpr unsigned NONE     = 0x0;
    static constexpr unsigned ALL      = 0x1;
    static constexpr unsigned NEW_ONLY = 0x2;
};

//-- escapes \ and | in an ID part, so distinct value tuples never join to the same ID
class PyIdEscaper {
    static PyObject* make(const char* s) {
        const auto obj = PyUnicode_FromString(s);
        if (!obj)
            throw py::error_already_set();
        return obj;     //-- leaked on purpose: destroying it after interpreter shutdown would crash
    }

public:
    //-- a new reference; an unchanged part comes back as itself, unallocated
    static PyObject* escape(PyObject* part) {
        static const auto bs = make("\\"), bs_bs = make("\\\\"), bar = make("|"), bs_bar = make("\\|");
        const auto step = py::reinterpret_steal<py::object>(PyUnicode_Replace(part, bs, bs_bs, -1));
        if (!step)
            throw py::error_already_set();
        const auto escaped = PyUnicode_Replace(step.ptr(), bar, bs_bar, -1);
        if (!escaped)
            throw py::error_already_set();
        return escaped;
    }
};

