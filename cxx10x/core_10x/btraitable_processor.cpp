//
// Created by AMD on 7/2/2024.
//

#include "btraitable_processor.h"

#include <algorithm>
#include <filesystem>

#include "bnode.h"
#include "bprocess_context.h"
#include "btrait.h"
#include "btraitable.h"
#include "xcache.h"
#include "brc.h"


unsigned BTraitableProcessor::s_default_type = PLAIN;   // = OffGraphNoConvertNoDebug;

std::mutex                                      BTraitableProcessor::s_shared_mutex;
std::unordered_map<std::string, py::object>*    BTraitableProcessor::s_shared = new std::unordered_map<std::string, py::object>();

BTraitableProcessor::~BTraitableProcessor() {
    if (m_own_cache)
        delete m_cache;
}

BTraitableProcessor* BTraitableProcessor::create_default() {
    const auto proc = create_raw(s_default_type);
    proc->use_cache(XCache::default_cache());
    proc->m_default_cache = proc->cache();     //-- fixed here: a processor used by another thread keeps its creator's
    return proc;
}

//---- Sharing between threads (docs/threads)

std::recursive_mutex* BTraitableProcessor::mutex() const {
    return m_cache->mutex();
}

void BTraitableProcessor::share(const std::string& name) {
    std::lock_guard lock(s_shared_mutex);
    if (const auto it = s_shared->find(name); it != s_shared->end()) {
        if (&it->second.cast<BTraitableProcessor&>() == this)
            return;

        throw BtpSharingError(std::format("Another processor is already shared as '{}'", name));
    }

    m_cache->share();
    //-- the existing Python owner (e.g. GRAPH_ON's), if any: the registry keeps it alive
    (*s_shared)[name] = py::cast(this, py::return_value_policy::reference);
}

py::object BTraitableProcessor::get_shared(const std::string& name) {
    std::lock_guard lock(s_shared_mutex);
    const auto it = s_shared->find(name);
    if (it == s_shared->end())
        throw py::key_error(py::str("No processor is shared as '{}'").format(name));

    auto& threads = it->second.cast<BTraitableProcessor&>().m_threads;
    if (const auto tid = std::this_thread::get_id(); std::ranges::find(threads, tid) == threads.end())
        threads.push_back(tid);

    return it->second;
}

void BTraitableProcessor::unshare(const std::string& name) {
    py::object proc;    //-- dropped after the registry's lock: freeing a processor may run Python code, and so switch threads
    {
        std::lock_guard lock(s_shared_mutex);
        const auto it = s_shared->find(name);
        if (it == s_shared->end())
            throw py::key_error(py::str("No processor is shared as '{}'").format(name));

        proc = std::move(it->second);
        s_shared->erase(it);
    }
}

void BTraitableProcessor::forget_thread() {
    std::lock_guard lock(s_shared_mutex);
    const auto tid = std::this_thread::get_id();
    for (const auto& shared : *s_shared | std::views::values)
        std::erase(shared.cast<BTraitableProcessor&>().m_threads, tid);
}

void BTraitableProcessor::check_thread() const {
    std::lock_guard lock(s_shared_mutex);
    if (std::ranges::find(m_threads, std::this_thread::get_id()) == m_threads.end())
        throw py::value_error("This processor belongs to another thread: share() it there, get_shared() it here");
}

//---- The methods reading or writing the cache: its mutex, then their do_ version

py::object BTraitableProcessor::set_trait_value(BTraitable *obj, const BTrait *trait, const py::object& value) {
    ProcLock lock(mutex());
    return do_set_trait_value(obj, trait, value);
}

py::object BTraitableProcessor::set_trait_value(BTraitable *obj, BTrait *trait, const py::object& value, const py::args& args) {
    ProcLock lock(mutex());
    return do_set_trait_value(obj, trait, value, args);
}

void BTraitableProcessor::invalidate_trait_value(BTraitable* obj, const BTrait* trait) const {
    ProcLock lock(mutex());
    do_invalidate_trait_value(obj, trait);
}

void BTraitableProcessor::invalidate_trait_value(BTraitable* obj, const BTrait* trait, const py::args& args) const {
    ProcLock lock(mutex());
    do_invalidate_trait_value(obj, trait, args);
}

py::object BTraitableProcessor::get_trait_value(BTraitable* obj, const BTrait* trait) {
    ProcLock lock(mutex());
    return do_get_trait_value(obj, trait);
}

py::object BTraitableProcessor::get_trait_value(BTraitable* obj, const BTrait* trait, const py::args& args) {
    ProcLock lock(mutex());
    return do_get_trait_value(obj, trait, args);
}

py::object BTraitableProcessor::get_choices(BTraitable* obj, BTrait* trait) {
    ProcLock lock(mutex());
    return do_get_choices(obj, trait);
}

py::object BTraitableProcessor::get_style_sheet(BTraitable* obj, const BTrait* trait) {
    ProcLock lock(mutex());
    return do_get_style_sheet(obj, trait);
}

py::object BTraitableProcessor::adjust_set_value(BTraitable* obj, const BTrait* trait, const py::object& value) const {
    ProcLock lock(mutex());
    return do_adjust_set_value(obj, trait, value);
}

py::object BTraitableProcessor::raw_set_trait_value(BTraitable* obj, const BTrait* trait, const py::object& value) const {
    ProcLock lock(mutex());
    return do_raw_set_trait_value(obj, trait, value);
}

py::object BTraitableProcessor::raw_set_trait_value(BTraitable* obj, const BTrait* trait, const py::object& value, const py::args& args) const {
    ProcLock lock(mutex());
    return do_raw_set_trait_value(obj, trait, value, args);
}

py::dict BTraitableProcessor::find_dependencies(BTraitable* obj, const BTrait* trait, const py::dict& inputs_spec) const {
    ProcLock lock(mutex());
    return do_find_dependencies(obj, trait, inputs_spec);
}

bool BTraitableProcessor::accept_existing(BTraitable *obj) const {
    // returns true if the object existed in cache or storage
    ProcLock lock(mutex());
    const auto id_value = obj->tid().is_valid() ? obj->id_value() : obj->endogenous_id();
    const auto cls = obj->my_class();
    const auto tid = TID(cls, PyLinkage::traitable_id(id_value, obj->tid().coll_name()));
    const auto cache = obj->origin_cache();
    if (const auto origin_cache = cache->find_origin_cache(tid)) {
        if (origin_cache->lazy_load_flags(tid) & XCache::MUST_EXIST_IN_STORE && !cls->instance_in_store(tid)) {
            // e.g. created with existing_object_by_id
            origin_cache->set_lazy_load_flags(tid, XCache::REPLACE_EXISTING);
            return false;
        }
        origin_cache->remove_temp_object_cache(obj->tid());
        obj->set_id_value(id_value);
        obj->set_origin_cache(origin_cache);
        return true;
    }

    if (!cls->instance_in_store(tid))
        return false;

    cache->remove_temp_object_cache(obj->tid());
    obj->set_id_value(id_value);
    obj->set_origin_cache(cache);
    obj->set_lazy_load_flags(XCache::LOAD_REQUIRED_MUST_EXIST| flags() & DEBUG);
    return true;
}

py::object BTraitableProcessor::share_object(BTraitable* obj, const bool accept_existing, const bool replace_existing) const {
    if (accept_existing && replace_existing)
        throw py::value_error("Cannot use both accept_existing and replace_existing");

    ProcLock lock(mutex());
    if (obj->tid().is_valid())
        return PyLinkage::RC_TRUE();

    const auto id_value = obj->endogenous_id(); //-- raises if any id trait is undefined
    const auto &tid = obj->tid();
    const auto &cls = tid.cls();
    const auto valid_tid = TID(cls, PyLinkage::traitable_id(id_value, tid.coll_name()));
    const auto cache = obj->origin_cache();
    if (const auto origin_cache = cache->find_origin_cache(valid_tid)) {
        if (! (origin_cache->lazy_load_flags(valid_tid) & XCache::REPLACE_EXISTING)) {
            // -- possible conflict with existing instance!
            if (accept_existing) {
                cache->remove_temp_object_cache(tid);
                obj->set_id_value(id_value);
                obj->set_origin_cache(origin_cache);
                return PyLinkage::RC_TRUE();
            }
            if (!replace_existing) {
                BRC rc;
                rc.add_data(id_value);
                return rc();
            }
        }
        // -- replacing existing instance
        if (cache!=origin_cache)
            throw py::value_error("Cannot only replace the existing instance in origin cache");
        BTraitable existing_obj(cls, valid_tid.traitable_id());
        existing_obj.clear_lazy_load_flags(existing_obj.lazy_load_flags()); // don't load existing object - we will lazy load revision later, as needed
        // copy _rev from existing object and invalidate all set traits
        obj->set_revision(existing_obj.get_revision());
        // invalidate all set traits to maintain dependencies
        for (const auto &trait_value_handle: cls->trait_dir() | std::views::values) {
            const auto trait = trait_value_handle.cast<BTrait*>();
            if (is_set(&existing_obj, trait))
                invalidate_trait_value(&existing_obj, trait);
        }
        // discard object cache to prepare for make_permanent
        cache->remove_object_cache(valid_tid, true);
    }

    // -- object does not exist in any cache
    obj->set_id_value(id_value);
    obj->set_origin_cache(cache);
    cache->make_permanent(tid);
    if ((accept_existing || replace_existing) && cls->may_exist_in_store() && obj->get_revision().cast<int>()==0) {
        auto lazy_load_flags = XCache::LOAD_REQUIRED | flags() & DEBUG;
        if (replace_existing)
            lazy_load_flags |= XCache::LOAD_REV_ONLY;
        obj->set_lazy_load_flags(lazy_load_flags);
    }
    return PyLinkage::RC_TRUE();
}

void BTraitableProcessor::evict_object(BTraitable* obj) const {
    ProcLock lock(mutex());
    const auto& tid = obj->tid();
    if (!tid.is_valid())
        throw py::value_error("Cannot evict an object that has no ID yet");

    const auto origin_cache = obj->origin_cache();
    if (origin_cache != cache())
        throw py::value_error(py::str("{}/{}: may be evicted only in the scope that made it").format(tid.cls()->name(), tid.id_value()));

    //-- first: unlinking the nodes, which the removal does, does not invalidate what was computed from them
    if (const auto oc = origin_cache->find_object_cache(tid))
        oc->invalidate_nodes();

    origin_cache->remove_object_cache(tid, true);
    obj->set_origin_cache(nullptr);
}

void BTraitableProcessor::export_nodes() const {
    ProcLock lock(mutex());
    m_cache->export_nodes();
}

void BTraitableProcessor::begin_using() {
    check_thread();
    if (const auto cache = own_cache())
        ThreadContext::cache_push(cache);

    ThreadContext::traitable_proc_push(this);
}

void BTraitableProcessor::end_using() const {
    auto tp = ThreadContext::traitable_proc_pop();
    if (tp != this)
        throw py::value_error(py::str("Mismanaged XControl block"));

    if (own_cache())
        ThreadContext::cache_pop();
}

//-- The node a get would take its value from, as this scope sees it: this cache's own, otherwise the one it would import from
//-- the caches above. Nothing is created or imported.
BasicNode* BTraitableProcessor::node_as_seen(const BTraitable* obj, const BTrait* trait) const {
    const auto node = cache()->find_node(obj->tid(), trait);
    return node ? node : cache()->find_set_or_invalid_node_in_parents(obj->tid(), trait);
}

BasicNode* BTraitableProcessor::node_as_seen(const BTraitable* obj, const BTrait* trait, const py::args& args) const {
    const auto node = cache()->find_node(obj->tid(), trait, args);
    return node ? node : cache()->find_set_or_invalid_node_in_parents(obj->tid(), trait, args);
}

bool BTraitableProcessor::is_valid(const BTraitable* obj, const BTrait* trait) const {
    ProcLock lock(mutex());
    const auto node = node_as_seen(obj, trait);
    return node != nullptr && node->is_valid();
}

bool BTraitableProcessor::is_valid(const BTraitable* obj, const BTrait* trait, const py::args& args) const {
    ProcLock lock(mutex());
    const auto node = node_as_seen(obj, trait, args);
    return node != nullptr && node->is_valid();
}

bool BTraitableProcessor::is_set(const BTraitable* obj, const BTrait* trait) const {
    ProcLock lock(mutex());
    const auto node = node_as_seen(obj, trait);
    return node != nullptr && node->is_set();
}

bool BTraitableProcessor::is_set(const BTraitable* obj, const BTrait* trait, const py::args& args) const {
    ProcLock lock(mutex());
    const auto node = node_as_seen(obj, trait, args);
    return node != nullptr && node->is_set();
}

// BasicNode* BTraitableProcessor::get_node(BTraitable *obj, BTrait *trait) const {
//     return cache()->find_node(obj->tid(), trait);
// }
//
// BasicNode* BTraitableProcessor::get_node(BTraitable *obj, BTrait *trait, const py::args& args) const {
//     return cache()->find_node(obj->tid(), trait, args);
// }

//---- Setting a value

void BTraitableProcessor::check_value(BTraitable *obj, const BTrait *trait, const py::object& value) {
    const auto value_type = PyLinkage::type(value);
    if (const auto rc = trait->wrapper_f_is_acceptable_type(obj, value_type); !rc)
        throw py::type_error(py::str("{}.{} ({}) - invalid value '{}'").format(obj->class_name(), trait->name(), trait->data_type(), value));
}

//-- a failed RC, not an exception: a constructor given such a value throws it, as for any failed set
//-- checked in raw_set_trait_value, the one place every set ends in: a setter is still called and may set other traits
static py::object read_only_rc(BTraitable *obj, const BTrait *trait) {
    BRC rc;
    (void)rc.add_error(py::str("{}.{} - a READ_ONLY trait may not be set in the scope its object lives in").format(obj->class_name(), trait->name()));
    return rc();
}

//-- a set writes into this processor's cache: in the object's own scope it would replace the real value, below it is a what-if
bool BTraitableProcessor::is_read_only_here(const BTraitable *obj, const BTrait *trait) const {
    return trait->flags_on(BTraitFlags::READ_ONLY) && obj->origin_cache_is(cache());
}

py::object BTraitableProcessor::do_set_trait_value(BTraitable *obj, const BTrait *trait, const py::object& value) {
    if (trait->flags_on(BTraitFlags::ID) && obj->tid().is_valid() && obj->is_set(trait)) {
        const auto trait_value=get_trait_value(obj, trait);
        const auto trait_type = trait->flags_on(BTraitFlags::FAUX) ? "ID_LIKE" : "ID";
        throw py::value_error(py::str("{}.{} ({}) - cannot change {} trait value from '{}' to '{}'").format(obj->class_name(), trait->name(), trait->data_type(), trait_type, trait_value,value));
    }
    const auto converted_value = adjust_set_value(obj, trait, value);
    if (!trait->f_set.is_none()) {     // custom setter is defined
        const auto guard = upward_deps_off();
        return trait->wrapper_f_set(obj, converted_value);
    }
    return raw_set_trait_value(obj, trait, converted_value);
}

py::object BTraitableProcessor::do_set_trait_value(BTraitable *obj, BTrait *trait, const py::object& value, const py::args& args) {
    const auto converted_value = adjust_set_value(obj, trait, value);
    if (!trait->f_set.is_none()) {    // custom setter is defined
        const auto guard = upward_deps_off();
        return trait->wrapper_f_set(obj, converted_value, args);
    }

    return raw_set_trait_value(obj, trait, converted_value, args);
}

py::dict BTraitableProcessor::do_find_dependencies(BTraitable* obj, const BTrait* trait, const py::dict& inputs_spec) const {
    return {};
}

class OffGraphNoConvertNoDebug : public BTraitableProcessor {
protected:
    void do_invalidate_trait_value(BTraitable* obj, const BTrait* trait) const final {
        trait->proc()->invalidate_value_off_graph(this, obj, trait);
    }

    void do_invalidate_trait_value(BTraitable* obj, const BTrait* trait, const py::args& args) const final {
        trait->proc()->invalidate_value_off_graph(this, obj, trait, args);
    }

    py::object do_get_trait_value(BTraitable* obj, const BTrait* trait) final {
        return trait->proc()->get_value_off_graph(this, obj, trait);
    }

    py::object do_get_trait_value(BTraitable* obj, const BTrait* trait, const py::args& args) final {
        return trait->proc()->get_value_off_graph(this, obj, trait, args);
    }

    py::object do_get_choices(BTraitable* obj, BTrait* trait) final {
        return trait->proc()->get_choices_off_graph(this, obj, trait);
    }

    py::object do_get_style_sheet(BTraitable* obj, const BTrait* trait) final {
        return trait->proc()->get_style_sheet_off_graph(this, obj, trait);
    }

    py::object do_adjust_set_value(BTraitable* obj, const BTrait* trait, const py::object& value) const override {
        return value;
    }

    py::object do_raw_set_trait_value(BTraitable* obj, const BTrait* trait, const py::object& value) const final {
        if (is_read_only_here(obj, trait))
            return read_only_rc(obj, trait);

        return trait->proc()->raw_set_value_off_graph(this, obj, trait, value);
    }

    py::object do_raw_set_trait_value(BTraitable* obj, const BTrait* trait, const py::object& value, const py::args& args) const final {
        if (is_read_only_here(obj, trait))
            return read_only_rc(obj, trait);

        return trait->proc()->raw_set_value_off_graph(this, obj, trait, value, args);
    }

};

class OffGraphNoConvertDebug : public OffGraphNoConvertNoDebug {
protected:
    py::object do_adjust_set_value(BTraitable* obj, const BTrait* trait, const py::object& value) const final {
        if (value.is_none() || value.is(PyLinkage::XNone()))
            return value;

        check_value(obj, trait, value);
        return value;
    }
};

class OffGraphConvertNoDebug : public OffGraphNoConvertNoDebug {
protected:
    py::object do_adjust_set_value(BTraitable* obj, const BTrait* trait, const py::object& value) const final {
        if (value.is_none() || value.is(PyLinkage::XNone()))
            return value;

        return obj->from_any(trait, value);
    }
};

class OffGraphConvertDebug : public OffGraphNoConvertNoDebug {
protected:
    py::object do_adjust_set_value(BTraitable* obj, const BTrait* trait, const py::object& value) const final {
        if (value.is_none() || value.is(PyLinkage::XNone()))
            return value;
        auto converted_value = obj->from_any(trait, value);
        check_value(obj, trait, converted_value);
        return converted_value;
    }
};

class OnGraphNoConvertNoDebug : public BTraitableProcessor {
protected:
    void do_invalidate_trait_value(BTraitable* obj, const BTrait* trait) const final {
        trait->proc()->invalidate_value_on_graph(this, obj, trait);
    }

    void do_invalidate_trait_value(BTraitable* obj, const BTrait* trait, const py::args& args) const final {
        trait->proc()->invalidate_value_on_graph(this, obj, trait, args);
    }

    py::object do_get_trait_value(BTraitable* obj, const BTrait* trait) final {
        return trait->proc()->get_value_on_graph(this, obj, trait);
    }

    py::object do_get_trait_value(BTraitable* obj, const BTrait* trait, const py::args& args) final {
        return trait->proc()->get_value_on_graph(this, obj, trait, args);
    }

    py::object do_get_choices(BTraitable* obj, BTrait* trait) final {
        return trait->proc()->get_choices_on_graph(this, obj, trait);
    }

    py::object do_get_style_sheet(BTraitable* obj, const BTrait* trait) final {
        return trait->proc()->get_style_sheet_on_graph(this, obj, trait);
    }

    py::object do_adjust_set_value(BTraitable *obj, const BTrait* trait, const py::object& value) const override {
        return value;
    }

    py::object do_raw_set_trait_value(BTraitable* obj, const BTrait* trait, const py::object& value) const override {
        if (is_read_only_here(obj, trait))
            return read_only_rc(obj, trait);

        return trait->proc()->raw_set_value_on_graph(this, obj, trait, value);
    }

    py::object do_raw_set_trait_value(BTraitable* obj, const BTrait* trait, const py::object& value, const py::args& args) const override {
        if (is_read_only_here(obj, trait))
            return read_only_rc(obj, trait);

        return trait->proc()->raw_set_value_on_graph(this, obj, trait, value, args);
    }

    py::dict do_find_dependencies(BTraitable* obj, const BTrait* trait, const py::dict& inputs_spec) const final {
        return cache()->find_dependencies(obj, trait, inputs_spec);
    }

};

class OnGraphNoConvertDebug : public OnGraphNoConvertNoDebug {
protected:
    py::object do_adjust_set_value(BTraitable* obj, const BTrait* trait, const py::object& value) const final {
        if (value.is_none() || value.is(PyLinkage::XNone()))
            return value;

        check_value(obj, trait, value);
        return value;
    }
};

class OnGraphConvertNoDebug : public OnGraphNoConvertNoDebug {
protected:
    py::object do_adjust_set_value(BTraitable* obj, const BTrait* trait, const py::object& value) const final {
        if (value.is_none() || value.is(PyLinkage::XNone()) || py::isinstance(value, trait->m_datatype))
            return value;

        const auto guard = upward_deps_off();
        return obj->from_any(trait, value);
    }
};

class OnGraphConvertDebug : public OnGraphNoConvertNoDebug {
protected:
    py::object do_adjust_set_value(BTraitable* obj, const BTrait* trait, const py::object& value) const final {
        if (value.is_none() || value.is(PyLinkage::XNone()) || py::isinstance(value, trait->m_datatype))
            return value;

        const auto guard = upward_deps_off();
        auto converted_value = obj->from_any(trait, value);
        check_value(obj, trait, converted_value);
        return converted_value;
    }
};

BTraitableProcessor* BTraitableProcessor::create_raw(const unsigned int flags) {
    BTraitableProcessor *proc;
    switch(flags & PROC_TYPE) {
        case PLAIN:                         proc = new OffGraphNoConvertNoDebug();  break;
        case DEBUG:                         proc = new OffGraphNoConvertDebug();    break;
        case CONVERT_VALUES:                proc = new OffGraphConvertNoDebug();    break;
        case CONVERT_VALUES | DEBUG:        proc = new OffGraphConvertDebug();      break;

        case ON_GRAPH:                      proc = new OnGraphNoConvertNoDebug();   break;
        case ON_GRAPH|DEBUG:                proc = new OnGraphNoConvertDebug();     break;
        case ON_GRAPH|CONVERT_VALUES:       proc = new OnGraphConvertNoDebug();     break;
        case ON_GRAPH|CONVERT_VALUES|DEBUG: proc = new OnGraphConvertDebug();       break;

        default:
            throw std::runtime_error("Unrecognized flags");
    }

    proc->set_flags(flags);
    return proc;
}

BTraitableProcessor* BTraitableProcessor::create_root() {
    // create a processor with no parent cache
    const auto parent = current();
    const auto flags = parent->flags();
    const auto proc = create_raw(flags);
    const auto cache = new XCache();
    if (flags & ON_GRAPH)
        cache->set_default_node_type(NODE_TYPE::BASIC_GRAPH);
    proc->use_own_cache(cache);
    proc->m_default_cache = cache;
    return proc;
}

BTraitableProcessor* BTraitableProcessor::create(const int on_graph, const int convert_values, const int debug, const bool use_parent_cache, const bool use_default_cache) {
    auto parent = current();
    auto parent_flags = parent->flags();

    auto flags = parent_flags;
    if (on_graph >= 0)
        flags = on_graph == 1 ? flags | ON_GRAPH : flags & ~ON_GRAPH;

    if (convert_values >= 0)
        flags = convert_values == 1 ? flags | CONVERT_VALUES : flags & ~CONVERT_VALUES;

    if (debug >= 0)
        flags = debug == 1? flags | DEBUG : flags & ~DEBUG;

    auto proc = create_raw(flags);
    proc->m_default_cache = parent->m_default_cache;

    // 1. use_parent_cache uses parent's cache as its own *only* when parent and new proc are either ON_GRAPH or OFF_GRAPH
    // 2. use_default_cache forces using the default cache *only* when the new processor is OFF_GRAPH
    // 3. when both use_parent_cache and use_default_cache are true, use_default_cache takes precedence for OFF_GRAPH processors
    // TODO: should we throw exceptions when parameters are ignored?

    if (flags & ON_GRAPH) {
        if (!use_parent_cache || !(parent_flags & ON_GRAPH)) {
            auto cache = new XCache(parent->cache());
            cache->set_default_node_type(NODE_TYPE::BASIC_GRAPH);
            proc->use_own_cache(cache);
        }
        else
            proc->use_cache(parent->cache());
    }
    else {  //-- OFF_GRAPH
        if (use_default_cache)
            proc->use_cache(parent->default_cache());

        else {
            if (!use_parent_cache || parent_flags & ON_GRAPH) {
                auto cache = new XCache(parent->cache());
                proc->use_own_cache(cache);
            } else
                proc->use_cache(parent->cache());
        }
    }

    return proc;
}

BTraitableProcessor * BTraitableProcessor::create_with_cache(XCache *cache, const unsigned flags) {
    const auto proc_type = cache->default_node_type() == NODE_TYPE::BASIC_GRAPH ? ON_GRAPH : PLAIN;
    const auto proc = create_raw(proc_type | (flags & PROC_TYPE & ~ON_GRAPH));
    proc->m_default_cache = current()->m_default_cache;
    proc->use_cache(cache);
    return proc;
}

BTraitableProcessor* BTraitableProcessor::current() {
    return ThreadContext::current_traitable_proc();
}

XCache* BTraitableProcessor::default_cache() const {
    return m_default_cache ? m_default_cache : XCache::default_cache();
}

OriginCacheScope::OriginCacheScope(XCache* cache) {
    if (const auto current = BTraitableProcessor::current(); cache != current->cache())
        m_use.emplace(BTraitableProcessor::create_with_cache(cache, current->flags()), true);
}

OriginCacheScope::OriginCacheScope(XCache* cache, const unsigned flags) {
    m_use.emplace(BTraitableProcessor::create_with_cache(cache, flags), true);
}

BTraitableProcessor::Use::Use(BTraitableProcessor *proc, bool temp) : m_temp(temp) {
    ThreadContext::traitable_proc_push(proc);
}

BTraitableProcessor::Use::~Use() {
    auto tp = ThreadContext::traitable_proc_pop();
    if (m_temp)
        delete tp;
}

//---- BTraitableProcessorSetValueTracker
BTraitableProcessorSetValueTracker::BTraitableProcessorSetValueTracker()
    : m_parent(BTraitableProcessor::current())
{
    BTraitableProcessor::use_cache(m_parent->cache());
    m_default_cache = m_parent->own_default_cache();
    set_flags(m_parent->flags());
}

void BTraitableProcessorSetValueTracker::begin_using() {
    check_thread();     //-- overrides begin_using() without calling it
    ThreadContext::traitable_proc_push(this);
}

void BTraitableProcessorSetValueTracker::end_using() const {
    auto tp = ThreadContext::traitable_proc_pop();
    if (tp != this)
        throw py::value_error(py::str("Mismanaged XControl block"));
}

py::list BTraitableProcessorSetValueTracker::tracked_objects() const {
    py::list result;
    std::unordered_set<TID> seen;
    seen.reserve(m_objects_with_set_value_order.size());
    for (const py::object& obj : m_objects_with_set_value_order) {
        const auto& tid = obj.cast<BTraitable*>()->tid();
        if (!tid.is_valid() || seen.insert(tid.copy_valid()).second)
            result.append(obj);
    }
    return result;
}

void BTraitableProcessorSetValueTracker::update(const BTraitableProcessorSetValueTracker& other) {
    for (const py::object& obj : other.m_objects_with_set_value_order)
        if (m_objects_with_set_value_seen.insert(obj.cast<BTraitable*>()).second)
            m_objects_with_set_value_order.push_back(obj);
}

void BTraitableProcessorSetValueTracker::clear() {
    m_objects_with_set_value_order.clear();
    m_objects_with_set_value_seen.clear();
}

void BTraitableProcessorSetValueTracker::track(BTraitable* obj) {
    if (m_objects_with_set_value_seen.insert(obj).second)
        m_objects_with_set_value_order.push_back(py::cast(obj, py::return_value_policy::reference));
}

py::object BTraitableProcessorSetValueTracker::do_set_trait_value(BTraitable* obj, const BTrait* trait, const py::object& value) {
    if (!trait->flags_on(BTraitFlags::ID))
        track(obj);
    return m_parent->set_trait_value(obj, trait, value);
}

py::object BTraitableProcessorSetValueTracker::do_set_trait_value(BTraitable* obj, BTrait* trait, const py::object& value, const py::args& args) {
    if (!trait->flags_on(BTraitFlags::ID))
        track(obj);
    return m_parent->set_trait_value(obj, trait, value, args);
}

void BTraitableProcessorSetValueTracker::post_initialize(BTraitable* obj, bool non_id_values_set) {
    //-- changed (as via set_trait_value) or new (_rev == 0: may cost a store read, so checked last)
    if (non_id_values_set || (obj->my_class()->may_exist_in_store() && obj->get_revision().equal(py::int_(0))))
        track(obj);
    m_parent->post_initialize(obj, non_id_values_set);  //-- for nested trackers
}

void BTraitableProcessorSetValueTracker::do_invalidate_trait_value(BTraitable* obj, const BTrait* trait) const {
    m_parent->invalidate_trait_value(obj, trait);
}

void BTraitableProcessorSetValueTracker::do_invalidate_trait_value(BTraitable* obj, const BTrait* trait, const py::args& args) const {
    m_parent->invalidate_trait_value(obj, trait, args);
}

py::object BTraitableProcessorSetValueTracker::do_get_trait_value(BTraitable* obj, const BTrait* trait) {
    return m_parent->get_trait_value(obj, trait);
}

py::object BTraitableProcessorSetValueTracker::do_get_trait_value(BTraitable* obj, const BTrait* trait, const py::args& args) {
    return m_parent->get_trait_value(obj, trait, args);
}

py::object BTraitableProcessorSetValueTracker::do_get_choices(BTraitable* obj, BTrait* trait) {
    return m_parent->get_choices(obj, trait);
}

py::object BTraitableProcessorSetValueTracker::do_get_style_sheet(BTraitable* obj, const BTrait* trait) {
    return m_parent->get_style_sheet(obj, trait);
}

py::object BTraitableProcessorSetValueTracker::do_adjust_set_value(BTraitable* obj, const BTrait* trait, const py::object& value) const {
    return m_parent->adjust_set_value(obj, trait, value);
}

py::object BTraitableProcessorSetValueTracker::do_raw_set_trait_value(BTraitable* obj, const BTrait* trait, const py::object& value) const {
    return m_parent->raw_set_trait_value(obj, trait, value);
}

py::object BTraitableProcessorSetValueTracker::do_raw_set_trait_value(BTraitable* obj, const BTrait* trait, const py::object& value, const py::args& args) const {
    return m_parent->raw_set_trait_value(obj, trait, value, args);
}

