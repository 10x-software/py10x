//
// Created by AMD on 1/23/2025.
//

#pragma once

#include <string>

#include "btraitable_class.h"
#include "py_linkage.h"

class BTraitableClass;

class PY10X_API TID {
    const BTraitableClass*    m_class;
    py::object          m_id;           //-- python's Traitable.ID instance
    mutable py::object  m_id_value;     //-- m_id's value, changed only by set_id_value()
    mutable py::object  m_coll_name;    //-- m_id's collection_name as of set_id_value(): Traitable._collection_name_set changes it only before
    mutable std::size_t m_hash;

    //-- an invalid TID is identified by its address (XCache::TmpData, operator==), so a copy would be a different entity: use copy_valid()
    TID(const TID&) = default;

public:
    TID(const BTraitableClass* cls, const py::object& id);
    TID& operator=(const TID&) = delete;
    TID(TID&&) = default;

    [[nodiscard]] TID copy_valid() const;

    static bool is_valid(const py::object& id)                      { return !id.attr("value").is_none(); }

    void set_id_value(const py::object& id_value) const {
        m_id.attr("value") = id_value;
        m_id_value = id_value;
        m_coll_name = m_id.attr("collection_name");
        m_hash = compute_hash();
    }

    [[nodiscard]] bool                  is_valid() const            { return !id_value().is_none(); }
    [[nodiscard]] const TID*            ptr() const                 { return const_cast<TID *>(this); }
    [[nodiscard]] py::object            id() const                  { return m_id; }
    [[nodiscard]] const py::object&     id_value() const            { return m_id_value; }
    [[nodiscard]] py::object            coll_name() const           { return is_valid() ? m_coll_name : py::object(m_id.attr("collection_name")); }
    [[nodiscard]] const BTraitableClass*      cls() const           { return m_class; }
    [[nodiscard]] py::object            traitable_id() const        { return PyLinkage::traitable_id(id_value(), coll_name()); }

    bool operator ==(const TID& other) const {
        return this == &other || is_valid() && other.is_valid() && m_class == other.m_class &&
            (m_id.is(other.m_id) || id_value().equal(other.id_value()) && m_coll_name.equal(other.m_coll_name));
    }
    void serialize_id(const py::dict& res) const;
    static py::object deserialize_id(const py::dict& serialized_data, bool must_exist = true);

private:
    [[nodiscard]] std::size_t hash() const              { return m_hash; }
    [[nodiscard]] std::size_t compute_hash() const {
        std::size_t seed = 0;
        if (!is_valid()) {
            hash_combine(seed, m_id.ptr());
            return seed;
        }
        hash_combine(seed, m_class);
        hash_combine(seed, py::hash(id_value()));
        hash_combine(seed, py::hash(m_coll_name));
        return seed;
    }
    template <typename T>
    static void hash_combine(std::size_t& seed, T v) {
        seed ^= std::hash<T>{}(v) + 0x9e3779b9 + (seed << 6) + (seed >> 2);
    }
    friend struct std::hash<TID>;
};

template<>
struct std::hash<TID> {
    std::size_t operator()(TID const& key) const {
        return key.hash();
    }
};

template<>
struct std::equal_to<TID> {
    bool operator() (const TID& a, const TID& b) const    { return a == b; }
};

