//
// Created by AMD on 3/7/2025
// A new incarnation of BCache that supports all objects, including ones with invalid IDs
//
#pragma once

#include <cstdint>
#include <mutex>
#include <new>
#include <ranges>

#include "py_linkage.h"
#include "tid.h"
#include "bnode.h"
#include "btraitable_class.h"
#include "btraitable_processor.h"
#include "debug.h"

#include "btrait.h"
//class BTrait;

class BTraitable;

//======================================================================================================================
//  Cache Structure
//
//  Note:
//      while we could map a node by a single key, we decided to have a double map: first by Traitable ID (its class
//      and ID) and then by Trait and possible args. This allows to clean up nodes of a Traitable when it goes
//      out of scope.
//
//  Cache:
//      TID  -> ObjectCache - object caches for permanent objects
//      TID* -> ObjectCache - object caches for temporary objects (with invalid IDs)
//      ObjectCache: node_key -> node
//
//======================================================================================================================

using NodesWithArgs = std::unordered_map<py::args, BasicNode*>;

class TraitNodesWithArgs : public std::unordered_map<const BTrait*, NodesWithArgs*> {
public:
    ~TraitNodesWithArgs() {
        for (auto item : *this) {
            auto nodes = item.second;
            for (const auto& i : *nodes) {
                auto node = i.second;
                node->unlink();
                delete node;
            }
            delete nodes;
        }
        clear();
    }

    BasicNode* find_node(const BTrait* trait, const py::args& args) const {
        auto iter = find(trait);
        if (iter == end())
            return nullptr;

        auto nwa = iter->second;
        auto it = nwa->find(args);
        return it != nwa->end() ? it->second : nullptr;
    }

    void insert_node(const BTrait* trait, BasicNode* node, const py::args& args) {
        NodesWithArgs* nwa;

        auto iter = find(trait);
        if (iter == end()) {
            nwa = new NodesWithArgs();
            insert({trait, nwa});
        } else
            nwa = iter->second;

        nwa->insert({args, node});
    }

    BasicNode* find_or_create_node(const BTrait* trait, int node_type, const py::args& args) {
        NodesWithArgs* nwa;

        auto iter = find(trait);
        if (iter == end()) {
            nwa = new NodesWithArgs();
            insert({ trait, nwa });
        } else {
            nwa = iter->second;
            auto it = nwa->find(args);
            if (it != nwa->end())
                return it->second;
        }

        auto node = trait->create_node(node_type);
        try {
            nwa->insert({ args, node });
        } catch (...) {     //-- hashing args may raise
            delete node;
            throw;
        }
        return node;
    }

    void remove_node(const BTrait* trait, const py::args& args) {
        auto iter = find(trait);
        if (iter == end())
            return;

        auto nwa = iter->second;
        auto it = nwa->find(args);
        if (it == nwa->end())
            return;

        auto node = it->second;
        node->unlink();
        delete node;
        nwa->erase(it);
    }
};

class ArglessNodes : public std::unordered_map<const BTrait*, BasicNode*> {
public:
    ~ArglessNodes() {
        for (auto item : *this) {
            auto node = item.second;
            node->unlink();
            delete node;
        }
        clear();
    }

    BasicNode* find_node(const BTrait* trait) const {
        auto it = find(trait);
        return it != end() ? it->second : nullptr;
    }

    BasicNode* find_or_create_node(const BTrait* const trait, const int node_type) {
        auto it = find(trait);
        if (it != end())
            return it->second;

        auto node = trait->create_node(node_type);
        insert({ trait, node });
        return node;
    }

    void remove_node(const BTrait* trait) {
        auto it = find(trait);
        if (it == end())
            return;

        auto node = it->second;
        node->unlink();
        delete node;
        erase(it);
    }
};

class ObjectCache {
    ArglessNodes        m_nodes;
    TraitNodesWithArgs  m_nodes_with_args;
    unsigned            m_lazy_load_flags = 0;

public:

    [[nodiscard]] const ArglessNodes& argless_nodes() const                                     { return m_nodes; }
    [[nodiscard]] const TraitNodesWithArgs& nodes_with_args() const                             { return m_nodes_with_args; }
    [[nodiscard]] unsigned lazy_load_flags() const                                              { return m_lazy_load_flags; }

    BasicNode*  find_node(const BTrait* trait) const                                            { return m_nodes.find_node(trait); }
    BasicNode*  find_node(const BTrait* trait, const py::args& args) const                      { return m_nodes_with_args.find_node(trait, args); }
    BasicNode*  find_node_t(const BTrait* trait) const                                          { return m_nodes.find_node(trait); }
    BasicNode*  find_node_t_args(const BTrait* trait, const py::args& args) const               { return m_nodes_with_args.find_node(trait, args); }

    void        insert_node(const BTrait* trait, BasicNode* node)                               { m_nodes.insert({trait, node}); }
    void        insert_node(const BTrait* trait, BasicNode* node, const py::args& args)         { m_nodes_with_args.insert_node(trait, node, args); }
    BasicNode*  find_or_create_node(const BTrait* trait, int node_type)                         { return m_nodes.find_or_create_node(trait, node_type); }
    BasicNode*  find_or_create_node(const BTrait* trait, int node_type, const py::args& args)   { return m_nodes_with_args.find_or_create_node(trait, node_type, args); }

    void        remove_node(const BTrait* trait)                                                { m_nodes.remove_node(trait); }
    void        remove_node(const BTrait* trait, const py::args& args)                          { m_nodes_with_args.remove_node(trait, args); }

    void        set_lazy_load_flags(const unsigned lazy_load_flags)                             { m_lazy_load_flags |= lazy_load_flags; }
    void        clear_lazy_load_flags(const unsigned lazy_load_flags)                           { m_lazy_load_flags &= ~lazy_load_flags; }

    //-- so that nothing keeps a value computed from this object; throws if a getter that read it is still evaluating
    void invalidate_nodes() const {
        for (const auto node : m_nodes | std::views::values)
            node->invalidate();

        for (const auto nodes : m_nodes_with_args | std::views::values)
            for (const auto node : *nodes | std::views::values)
                node->invalidate();
    }
};

class PY10X_API XCache {
protected:
    using IDs           = py::set;
    using IDsByClass    = std::unordered_map<const BTraitableClass*, IDs>;    // extra map to facilitate obj search

    using Data      = std::unordered_map<TID, ObjectCache*>;
    using TmpData   = std::unordered_map<const TID*, ObjectCache*>;

    static std::uint64_t    s_next_generation;

    XCache*         m_parent = nullptr;
    XCache*         m_root;                         //-- the top of its tree: itself if it has no parent
    std::recursive_mutex*   m_mutex = nullptr;      //-- the root's only: one for the whole tree, set by share() (docs/threads)
    const std::uint64_t m_generation;
    IDsByClass      m_ids_by_class;
    Data            m_data;
    TmpData         m_tmp_data;
    int             m_default_node_type = NODE_TYPE::BASIC;
    bool            m_scenario = false;     //-- this cache is the scope of a Scenario

    void _add_object_id(const TID& tid) {
        auto it = m_ids_by_class.find(tid.cls());
        if (it == m_ids_by_class.end()) {
            IDs obj_ids;
            obj_ids.add(tid.id());
            m_ids_by_class.insert({tid.cls(), obj_ids});
        } else
            it->second.add(tid.id());
    }

    void _remove_object_id(const TID& tid) {
        auto it = m_ids_by_class.find(tid.cls());
        if (it != m_ids_by_class.end())
            it->second.attr("discard")(tid.id());
    }

    ObjectCache* _find_or_create_object_cache(const TID& tid, ObjectCache* oc = nullptr) {
        if (tid.is_valid()) {
            auto it = m_data.find(tid);
            if (it != m_data.end())
                return it->second;

            if (!oc)
                oc = new ObjectCache();
            m_data.emplace(tid.copy_valid(), oc);
            _add_object_id(tid);
            return oc;
        }

        auto it = m_tmp_data.find(tid.ptr());
        if (it != m_tmp_data.end())
            return it->second;

        if (!oc)
            oc = new ObjectCache();
        m_tmp_data.insert({tid.ptr(), oc});
        return oc;
    }
    void _export_invalidation(const TID &tid, ObjectCache* dst_oc, const BTrait* trait) const;
    void _export_invalidation(const TID &tid, ObjectCache* dst_oc, const BTrait* trait, const py::args& args) const;

public:
    // lazy load flags flags
    static constexpr unsigned   LOAD_REQUIRED                = 64;
    static constexpr unsigned   MUST_EXIST_IN_STORE          = 128;
    static constexpr unsigned   LOAD_REV_ONLY                = 256;
    static constexpr unsigned   REPLACE_EXISTING             = 512;
    static constexpr unsigned   LOAD_REQUIRED_MUST_EXIST     = LOAD_REQUIRED|MUST_EXIST_IN_STORE;
    [[nodiscard]] unsigned lazy_load_flags(const TID& tid) const {
        if (!tid.is_valid())
            return 0;
        const ObjectCache * oc = find_object_cache(tid);
        if (!oc)
            throw py::value_error(py::str("{}/{} - no object cache found in origin cache").format(tid.cls()->name(), tid.id_value()));
        return oc->lazy_load_flags();
    }

    void set_lazy_load_flags(const TID& tid, const unsigned lazy_load_flags) {
        if (!tid.is_valid())
            throw py::value_error("Cannot set lazy load flags for temporary object");

       _find_or_create_object_cache(tid)->set_lazy_load_flags(lazy_load_flags);
    }

    void clear_lazy_load_flags(const TID & tid, unsigned lazy_load_flags) {
        if (!tid.is_valid())
            throw py::value_error("Cannot set lazy load flags for temporary object");
        _find_or_create_object_cache(tid)->clear_lazy_load_flags(lazy_load_flags);
    }

    static void clear() {
        const auto cache = default_cache();
        const auto mutex = cache->m_mutex;      //-- a shared tree stays shared
        cache->~XCache();
        new (cache) XCache();
        cache->m_mutex = mutex;
    }

    static XCache*  default_cache();        //-- one per thread, kept in ThreadContext

    [[nodiscard]] std::recursive_mutex* mutex() const   { return m_root->m_mutex; }
    void share()                                        { if (!m_root->m_mutex) m_root->m_mutex = new std::recursive_mutex(); }    //-- never freed: after unshare() a thread may still be inside

    XCache(const XCache&) = delete;     //-- owns its ObjectCaches; pybind would otherwise instantiate a copy for XCache*
    XCache& operator=(const XCache&) = delete;
    explicit XCache(XCache* parent = nullptr);
    ~XCache() {
        for (auto &oc: m_data | std::views::values) delete oc;
        for (auto &oc: m_tmp_data | std::views::values) delete oc;
    }

    [[nodiscard]] uint64_t generation() const          { return m_generation; }
    [[nodiscard]] int default_node_type() const             { return m_default_node_type; }
    void set_default_node_type(int node_type)               { m_default_node_type = node_type; }

    void mark_as_scenario()                                 { m_scenario = true; }

    //-- inside a Scenario at any depth: this cache, or one above it, is the scope of one
    [[nodiscard]] bool in_scenario() const {
        for (auto cache = this; cache; cache = cache->m_parent)
            if (cache->m_scenario)
                return true;
        return false;
    }

    ObjectCache* new_object_cache(const TID& tid) {
        auto oc = new ObjectCache();
        if (tid.is_valid()) {
            m_data.emplace(tid.copy_valid(), oc);
            _add_object_id(tid);
        }
        else
            m_tmp_data.insert({tid.ptr(), oc});
        return oc;
    }

    py::set object_ids_by_class(const BTraitableClass* cls) const;

    XCache *find_origin_cache(const TID &tid);

    [[nodiscard]] bool is_descendent_of_origin(const BTraitable* obj) const;

    BasicNode* find_set_or_invalid_node_in_parents(const TID& tid, const BTrait* trait) const {
        for (auto parent = m_parent; parent; parent = parent->m_parent)
            if (const auto node = parent->find_node(tid, trait))
                if (node->is_set() || !node->is_valid())
                    return node;
        return nullptr;
    }
    BasicNode* find_set_or_invalid_node_in_parents(const TID& tid, const BTrait* trait, const py::args& args) const {
        for (auto parent = m_parent; parent; parent = parent->m_parent)
            if (const auto node = parent->find_node(tid, trait, args))
                if (node->is_set() || !node->is_valid())
                    return node;
        return nullptr;
    }

    //---- The node a read takes its value from, as this cache sees it. Nothing is created or imported. One definition for
    //---- each kind of get, which the get and BTraitProcessor::find_node_* both take (docs/global_cache_plan.md, 0i).
    //---- own: this cache's node, null if it has none. The caller looks it up: each has its own, cheapest way to it

    //-- Off the graph a node is used only if it is set: one that is valid and not set, computed on the graph and kept, is
    //-- passed over, this cache's own too. So: the first node that is set or invalid, from this cache up
    [[nodiscard]] BasicNode* find_node_to_read_off_graph(BasicNode* own, const TID& tid, const BTrait* trait) const {
        if (own && (own->is_set() || !own->is_valid()))
            return own;
        return find_set_or_invalid_node_in_parents(tid, trait);
    }
    [[nodiscard]] BasicNode* find_node_to_read_off_graph(BasicNode* own, const TID& tid, const BTrait* trait, const py::args& args) const {
        if (own && (own->is_set() || !own->is_valid()))
            return own;
        return find_set_or_invalid_node_in_parents(tid, trait, args);
    }

    struct NodeToRead {
        BasicNode*  node;   //-- null: no node here, and none above that is set or invalid
        bool        own;    //-- this cache's own node, not one of a cache above
    };

    //-- On the graph this cache's own node is used whatever its state: what it computed is kept. Otherwise the first node
    //-- above that is set or invalid
    [[nodiscard]] NodeToRead find_node_to_read_on_graph(BasicNode* own, const TID& tid, const BTrait* trait) const {
        if (own)
            return { own, true };
        return { find_set_or_invalid_node_in_parents(tid, trait), false };
    }
    [[nodiscard]] NodeToRead find_node_to_read_on_graph(BasicNode* own, const TID& tid, const BTrait* trait, const py::args& args) const {
        if (own)
            return { own, true };
        return { find_set_or_invalid_node_in_parents(tid, trait, args), false };
    }

    ObjectCache* find_or_create_object_cache(BTraitable *obj);

    //-- Lookup in this cache ONLY! (ignore the parent)
    [[nodiscard]] ObjectCache* find_object_cache(const TID& tid) const {
        if (tid.is_valid()) {
            const auto it = m_data.find(tid);
            return it != m_data.end() ? it->second : nullptr;
        }
        auto it = m_tmp_data.find(tid.ptr());
        return it != m_tmp_data.end() ? it->second : nullptr;
    }

    void remove_temp_object_cache(const TID& tid) {
        const auto it = m_tmp_data.find(tid.ptr());
        if (it == m_tmp_data.end())
            return;

        const auto oc = it->second;
        m_tmp_data.erase(it);
        delete oc;
    }

    ObjectCache* remove_object_cache(const TID& tid, const bool discard = false) {
        auto it = m_data.find(tid);
        if (it == m_data.end())
            return nullptr;

        const auto oc = it->second;
        m_data.erase(it);
        _remove_object_id(tid);

        if (discard) {
            delete oc;
            return nullptr;
        }
        return oc;
    }

    bool make_permanent(const TID& tid) {
        if (!tid.is_valid())
            throw std::runtime_error("May not call this with a temp ID");

        if ( m_data.contains(tid) )
            return false; // already permanent

        const auto it = m_tmp_data.find(tid.ptr());
        if (it == m_tmp_data.end())
            throw std::runtime_error("Can't find this ID");

        m_data.emplace(tid.copy_valid(), it->second);
        _add_object_id(tid);
        m_tmp_data.erase(it);

        return true;
    }

//    [[nodiscard]] bool known_object(const TID& tid) const {
//        if (tid.is_valid()) {
//            auto it = m_data.find(tid);
//            return it != m_data.end();
//        }
//        auto it = m_tmp_data.find(tid.ptr());
//        return it != m_tmp_data.end();
//    }

    //-- Lookup in this cache ONLY! (ignore the parent)
    BasicNode* find_node(const TID& tid, const BTrait* trait) const {
        auto oc = find_object_cache(tid);
        if (!oc)
            return nullptr;

        return oc->find_node(trait);
    }

    //-- Lookup in this cache ONLY! (ignore the parent)
    BasicNode* find_node(const TID& tid, const BTrait* trait, const py::args& args) const {
        auto oc = find_object_cache(tid);
        if (!oc)
            return nullptr;

        return oc->find_node(trait, args);
    }

    BasicNode* find_or_create_node(BTraitable *obj, const BTrait* trait, const bool import_from_parents) {
        return find_or_create_node(obj, trait, m_default_node_type, import_from_parents);
    }

    BasicNode* find_or_create_node(BTraitable *obj, const BTrait* trait, const py::args& args, const bool import_from_parents) {
        return find_or_create_node(obj, trait, m_default_node_type, args, import_from_parents);
    }

    BasicNode* find_or_create_node(BTraitable *obj, const BTrait* trait, int node_type, bool import_from_parents);
    BasicNode* find_or_create_node(BTraitable *obj, const BTrait* trait, int node_type, const py::args& args, bool import_from_parents);

    void remove_node(const TID& tid, const BTrait* trait) {
        if (tid.is_valid()) {
            auto oci = m_data.find(tid);
            if (oci != m_data.end())
                oci->second->remove_node(trait);
        } else {
            auto oci = m_tmp_data.find(tid.ptr());
            if (oci != m_tmp_data.end())
                oci->second->remove_node(trait);
        }
    }

    void remove_node(const TID& tid, const BTrait* trait, const py::args& args) {
        if (tid.is_valid()) {
            auto oci = m_data.find(tid);
            if (oci != m_data.end())
                oci->second->remove_node(trait, args);
        } else {
            auto oci = m_tmp_data.find(tid.ptr());
            if (oci != m_tmp_data.end())
                oci->second->remove_node(trait, args);
        }
    }

    void export_nodes() const;

    py::dict find_dependencies(BTraitable* obj, const BTrait* trait, const py::dict& inputs_spec) const;

    //-- an embedded object is stored inside its holder: the ordinary objects of THIS cache holding any of objs, directly or through other embedded ones
    py::list find_holders(const py::list& objs) const;

    //-- is the object this value, or an item of it? (a list, tuple, set or dict, a few levels deep)
    static bool holds(const py::object& value, const TID& tid);

    //-- the value of a trait as this cache sees it, with nothing computed: the nearest node decides
    [[nodiscard]] BasicNode* find_valid_node(const TID& tid, const BTrait* trait) const {
        for (auto cache = this; cache; cache = cache->m_parent)
            if (const auto node = cache->find_node(tid, trait))
                return node->is_valid() ? node : nullptr;
        return nullptr;
    }

    void perturb_existing_node(BTraitableClass* cls, const py::object& id, const BTrait* trait, const py::object& value) const {
        if (const auto node = find_node(TID(cls, id), trait))
            node->set(value);
    }

    py::object read_existing_node(BTraitableClass* cls, const py::object& id, const BTrait* trait) const {
        const auto node = find_node(TID(cls, id), trait);
        if (!node)
            throw py::value_error(py::str("{}/{}.{} - no such node in cache").format(cls->name(), id, trait->name()));

        return node->value();
    }

};
