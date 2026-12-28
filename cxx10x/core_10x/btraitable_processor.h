//
// Created by AMD on 7/2/2024.
//

#pragma once

#include <deque>
#include <mutex>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>
#include <unordered_map>
#include <unordered_set>
#include <thread>
#include <utility>

#include "bnode.h"
#include "py_linkage.h"
#include "tid.h"

class BasicNode;
class BTraitable;
class BTrait;
class UpwardDepsOffScope;

class ExecStack : public std::deque<BasicNode*> {
public:
    [[nodiscard]]
    BasicNode*  parent() const                          { return empty() ? nullptr : back(); }

    void        replace_parent(BasicNode *new_parent)   { assert(!empty()); back() = new_parent; }
    void        push(BasicNode *parent)                 { push_back(parent); }
    void        pop()                                   { pop_back(); }
};

class NodeGuard {
    ExecStack* m_xstack;
public:
    NodeGuard(ExecStack* xstack, BasicNode* node) : m_xstack(xstack)    { xstack->push(node); }
    NodeGuard(const NodeGuard& ng) = default;
    ~NodeGuard()                                                        { m_xstack->pop(); }
};

class XCache;

//-- waits for the mutex with the GIL released: its owner may need the GIL to finish its getter (docs/threads)
inline void lock_releasing_gil(std::recursive_mutex* mutex) {
    if (mutex->try_lock())
        return;

    py::gil_scoped_release no_gil;
    mutex->lock();
}

//-- Locks a shared cache's mutex for one processor method, held while the getter's Python code runs.
//-- Not shared (mutex is null): nothing happens; the cost is one pointer check.
//-- Mutex free, or owned by this thread (a getter reading another trait): try_lock() succeeds at once, the GIL is untouched.
//-- Owned by another thread: the GIL is released, then lock() sleeps; once the lock is taken, no_gil takes the GIL back.
//-- Holding the mutex while waiting for the GIL is allowed; waiting for the mutex while holding the GIL is not: the owner
//-- may need the GIL to finish its getter, and both threads would wait forever.
class ProcLock {
    std::recursive_mutex*   m_mutex;

public:
    explicit ProcLock(std::recursive_mutex* mutex) : m_mutex(mutex) {
        if (m_mutex)
            lock_releasing_gil(m_mutex);
    }

    //-- needs no GIL; runs after the method's returned py::object is built, so the whole getter stays under the lock
    ~ProcLock()                             { if (m_mutex) m_mutex->unlock(); }

    ProcLock(const ProcLock&)               = delete;
    ProcLock& operator=(const ProcLock&)    = delete;
};

//-- the name is taken by another processor; Python sees a subclass of ValueError
class BtpSharingError : public std::runtime_error {
public:
    using std::runtime_error::runtime_error;
};

class PY10X_API BTraitableProcessor {
protected:

    static unsigned s_default_type;

    //-- no GIL deadlock: every thread taking it already holds the GIL and runs no Python while holding it
    static std::mutex                                       s_shared_mutex;     //-- guards s_shared and every m_threads
    static std::unordered_map<std::string, py::object>*     s_shared;           //-- never freed: no py::object may die after finalization

    XCache*     m_cache;
    XCache*     m_default_cache = nullptr;
    ExecStack   m_stack;
    unsigned    m_flags;
    bool        m_own_cache = false;

    std::vector<std::thread::id>    m_threads { std::this_thread::get_id() };   //-- the creator, plus each get_shared() caller until its thread ends

    static BTraitableProcessor* create_raw(unsigned flags);

public:

    static constexpr unsigned   PLAIN                = 0x0;
    static constexpr unsigned   DEBUG                = 0x1;
    static constexpr unsigned   CONVERT_VALUES       = 0x2;
    static constexpr unsigned   ON_GRAPH             = 0x4;
    static constexpr unsigned   PROC_TYPE            = ON_GRAPH | CONVERT_VALUES | DEBUG;

    static constexpr unsigned   EMPTY_OBJ_ALLOWED    = 0x8;

    static void set_default_type(unsigned proc_type)        { s_default_type = proc_type; }
    static unsigned default_type()                          { return s_default_type; }

    static BTraitableProcessor* create_default();
    static BTraitableProcessor* create_root();

    // int param: -1 - inherit, 0 - reset, 1 - set
    static BTraitableProcessor* create(int on_graph, int convert_values, int debug, bool use_parent_cache, bool use_default_cache);

    static BTraitableProcessor* create_with_cache(XCache *cache, unsigned flags);

    static BTraitableProcessor* create_interactive() {
        const auto proc = create(1, 1, 1, false, false);
        proc->allow_empty_objects(true);
        return proc;
    }

    static BTraitableProcessor* change_mode(int convert_values, int debug, bool use_default_cache) {
        return create(-1, convert_values, debug, true, use_default_cache);
    }

    static BTraitableProcessor* current();

    BTraitableProcessor() : m_cache(nullptr), m_flags(PLAIN) {}
    virtual ~BTraitableProcessor();

    [[nodiscard]] XCache*   own_cache() const               { return m_own_cache ? m_cache : nullptr; }
    void                    use_own_cache(XCache* c)        { m_cache = c; m_own_cache = true; }

    [[nodiscard]] XCache*   cache() const                   { return m_cache; }
    virtual void            use_cache(XCache* c)            { m_cache = c; }

    [[nodiscard]] XCache*   default_cache() const;
    [[nodiscard]] XCache*   own_default_cache() const       { return m_default_cache; }

    [[nodiscard]] bool      is_empty_object_allowed() const { return m_flags & EMPTY_OBJ_ALLOWED; }
    void                    allow_empty_objects(bool flag)  { flag ? m_flags |= EMPTY_OBJ_ALLOWED : m_flags &= ~EMPTY_OBJ_ALLOWED; }

    virtual ExecStack*      exec_stack()                    { return &m_stack; }

    [[nodiscard]] unsigned  flags() const                   { return m_flags; }
    void                    set_flags(unsigned flags)       { m_flags = flags; }
    [[nodiscard]] bool      flags_on(unsigned flags) const  { return m_flags & flags; }

    static void             check_value(BTraitable *obj, const BTrait *trait, const py::object &value);
    [[nodiscard]] bool      is_read_only_here(const BTraitable *obj, const BTrait *trait) const;

    virtual void            begin_using();
    virtual void            end_using() const;

    [[nodiscard]] std::recursive_mutex* mutex() const;      //-- its cache's: null unless shared

    void                    share(const std::string& name);
    static py::object       get_shared(const std::string& name);
    static void             unshare(const std::string& name);    //-- frees the name: threads that got the processor keep it
    static void             forget_thread();        //-- at the end of a thread: it leaves every shared processor

    //-- the methods reading or writing the cache take its mutex (ProcLock), then call their do_ version
    py::object              set_trait_value(BTraitable *obj, const BTrait *trait, const py::object &value);
    py::object              set_trait_value(BTraitable* obj, BTrait* trait, const py::object& value, const py::args& args);

    void                    invalidate_trait_value(BTraitable* obj, const BTrait* trait) const;
    void                    invalidate_trait_value(BTraitable* obj, const BTrait* trait, const py::args& args) const;

    //-- end of BTraitable::initialize(), which sets values via its own temporary processor, unseen here
    virtual void            post_initialize(BTraitable* obj, bool non_id_values_set)    {}

    //-- the node a get under this processor would take its value from: the trait processor's lookup for its kind of get.
    //-- No lock: the caller's
    [[nodiscard]] virtual BasicNode*    find_node(const BTraitable* obj, const BTrait* trait) const = 0;
    [[nodiscard]] virtual BasicNode*    find_node(const BTraitable* obj, const BTrait* trait, const py::args& args) const = 0;

    bool                    is_valid(const BTraitable* obj, const BTrait* trait) const;
    bool                    is_valid(const BTraitable* obj, const BTrait* trait, const py::args& args) const;
    bool                    is_set(const BTraitable* obj, const BTrait* trait) const;
    bool                    is_set(const BTraitable* obj, const BTrait* trait, const py::args& args) const;

    // BasicNode*              get_node(BTraitable* obj, BTrait* trait) const;
    // BasicNode*              get_node(BTraitable* obj, BTrait* trait, const py::args& args) const;

    bool                    accept_existing(BTraitable* obj) const;


    py::object              share_object(BTraitable *obj, bool accept_existing, const bool replace_existing=false) const;
    void                    evict_object(BTraitable* obj) const;

    void                    export_nodes() const;

    py::object              get_trait_value(BTraitable* obj, const BTrait* trait);
    py::object              get_trait_value(BTraitable* obj, const BTrait* trait, const py::args& args);

    py::object              get_choices(BTraitable* obj, BTrait* trait);
    py::object              get_style_sheet(BTraitable* obj, const BTrait* trait);

    py::object              adjust_set_value(BTraitable* obj, const BTrait* trait, const py::object& value) const;
    py::object              raw_set_trait_value(BTraitable* obj, const BTrait* trait, const py::object& value) const;
    py::object              raw_set_trait_value(BTraitable* obj, const BTrait* trait, const py::object& value, const py::args& args) const;

    //----
    //  For a given obj and trait (e.g., for portfolio.price node), find dependencies on all the instances of
    //  subclasses of each target class in inputs_spec, for that class's given trait names (e.g.,
    //  {MktQuotable: ('quote',), ...}).
    //  Returns: { cls: { id: [(trait, value), ...], ... }, ... }
    //----
    py::dict                find_dependencies(BTraitable* obj, const BTrait* trait, const py::dict& inputs_spec) const;

    // No-op off-graph; active on-graph. Defined after UpwardDepsOffScope below.
    [[nodiscard]] UpwardDepsOffScope upward_deps_off() const;

    class Use {
        bool    m_temp;
    public:
        explicit Use(BTraitableProcessor* proc, bool temp = false);
        ~Use();
    };

protected:
    void                    check_thread() const;       //-- the Guard: only its creator and get_shared() callers may enter it

    virtual py::object      do_set_trait_value(BTraitable *obj, const BTrait *trait, const py::object &value);
    virtual py::object      do_set_trait_value(BTraitable* obj, BTrait* trait, const py::object& value, const py::args& args);

    virtual void            do_invalidate_trait_value(BTraitable* obj, const BTrait* trait) const = 0;
    virtual void            do_invalidate_trait_value(BTraitable* obj, const BTrait* trait, const py::args& args) const = 0;

    virtual py::object      do_get_trait_value(BTraitable* obj, const BTrait* trait) = 0;
    virtual py::object      do_get_trait_value(BTraitable* obj, const BTrait* trait, const py::args& args) = 0;

    virtual py::object      do_get_choices(BTraitable* obj, BTrait* trait) = 0;
    virtual py::object      do_get_style_sheet(BTraitable* obj, const BTrait* trait) = 0;

    virtual py::object      do_adjust_set_value(BTraitable* obj, const BTrait* trait, const py::object& value) const = 0;
    virtual py::object      do_raw_set_trait_value(BTraitable* obj, const BTrait* trait, const py::object& value) const = 0;
    virtual py::object      do_raw_set_trait_value(BTraitable* obj, const BTrait* trait, const py::object& value, const py::args& args) const = 0;

    virtual py::dict        do_find_dependencies(BTraitable* obj, const BTrait* trait, const py::dict& inputs_spec) const;
};

//-- What follows runs under a processor on a given cache, mostly an object's origin cache: what it reads, makes or loads
//-- is there, whatever the current scope.
class PY10X_API OriginCacheScope {
    std::optional<BTraitableProcessor::Use> m_use;

public:
    //-- with the current processor's flags; none is entered if the current processor is on that cache already
    explicit OriginCacheScope(XCache* cache);

    //-- always a processor of its own, with these flags: a tracker on the same cache sees nothing of what runs under it.
    //-- A lazy load needs it (not a change, and in debug mode only if the reference was made in it), and so does initialize()
    OriginCacheScope(XCache* cache, unsigned flags);

    OriginCacheScope(const OriginCacheScope&)               = delete;
    OriginCacheScope& operator=(const OriginCacheScope&)    = delete;
};

/// Processor that delegates to a parent and tracks BTraitable objects on which set_value was called (ID traits excluded),
/// and objects constructed in its context that are new (_rev == 0) or got non-ID values.
/// begin_using()/end_using() never clear the tracked list (only construction starts it empty), so a single instance
/// can be entered (via `with`, or begin_using()/end_using() directly) repeatedly across many separate, non-nested
/// spans (e.g. once per trait access, across separate dispatches) while still accumulating everything ever set.
class BTraitableProcessorSetValueTracker : public BTraitableProcessor {
    BTraitableProcessor* m_parent;
    std::vector<py::object> m_objects_with_set_value_order;
    std::unordered_set<BTraitable*> m_objects_with_set_value_seen;

    void track(BTraitable* obj);    //-- once per object, in first-seen order

public:
    BTraitableProcessorSetValueTracker();

    void begin_using() override;
    void end_using() const override;

    ExecStack* exec_stack() override { return m_parent->exec_stack(); }

    [[nodiscard]] BasicNode* find_node(const BTraitable* obj, const BTrait* trait) const override                           { return m_parent->find_node(obj, trait); }
    [[nodiscard]] BasicNode* find_node(const BTraitable* obj, const BTrait* trait, const py::args& args) const override     { return m_parent->find_node(obj, trait, args); }

    [[nodiscard]] py::list tracked_objects() const;
    void clear();
    void update(const BTraitableProcessorSetValueTracker& other);

    void post_initialize(BTraitable* obj, bool non_id_values_set) override;

protected:
    py::object do_set_trait_value(BTraitable* obj, const BTrait* trait, const py::object& value) override;
    py::object do_set_trait_value(BTraitable* obj, BTrait* trait, const py::object& value, const py::args& args) override;

    void do_invalidate_trait_value(BTraitable* obj, const BTrait* trait) const override;
    void do_invalidate_trait_value(BTraitable* obj, const BTrait* trait, const py::args& args) const override;

    py::object do_get_trait_value(BTraitable* obj, const BTrait* trait) override;
    py::object do_get_trait_value(BTraitable* obj, const BTrait* trait, const py::args& args) override;

    py::object do_get_choices(BTraitable* obj, BTrait* trait) override;
    py::object do_get_style_sheet(BTraitable* obj, const BTrait* trait) override;

    py::object do_adjust_set_value(BTraitable* obj, const BTrait* trait, const py::object& value) const override;
    py::object do_raw_set_trait_value(BTraitable* obj, const BTrait* trait, const py::object& value) const override;
    py::object do_raw_set_trait_value(BTraitable* obj, const BTrait* trait, const py::object& value, const py::args& args) const override;
};

// A throwaway graph node is pushed onto the current processor's exec stack as a fake parent node.
// It effectively cuts the dependency chain upward. Always active (used from Python with-protocol).
class PY10X_API UpwardDepsOff {
    ExecStack*              m_stack = nullptr;
    BasicGraphNode*         m_node  = nullptr;
    std::recursive_mutex*   m_mutex = nullptr;      //-- held for the whole block: its node stays on a shared processor's exec stack

    void unlock()                           { if (m_mutex) std::exchange(m_mutex, nullptr)->unlock(); }

public:
    UpwardDepsOff() = default;
    UpwardDepsOff(const UpwardDepsOff&) = delete;
    UpwardDepsOff& operator=(const UpwardDepsOff&) = delete;

    void begin_using() {
        const auto proc = BTraitableProcessor::current();
        if ((m_mutex = proc->mutex()))
            lock_releasing_gil(m_mutex);

        m_stack = proc->exec_stack();
        m_node  = new BasicGraphNode();
        m_stack->push(m_node);
    }

    void end_using() {
        if (m_stack->parent() != m_node) {
            unlock();       //-- or every other thread waits forever
            throw std::runtime_error("Mismanaged UpwardDepsOff block");
        }

        m_stack->pop();
        m_node->unlink();          // detach from anything that parented onto it -- avoids dangling pointers
        delete m_node;
        unlock();
    }

    UpwardDepsOff* py_enter()               { begin_using(); return this; }
    void     py_exit(const py::args&) const { const_cast<UpwardDepsOff*>(this)->end_using(); }
};

class UpwardDepsOffScope {
    UpwardDepsOff m_off;
    bool          m_active = false;
public:
    UpwardDepsOffScope() = default;
    explicit UpwardDepsOffScope(bool active) {
        if (active) {
            m_off.begin_using();
            m_active = true;
        }
    }
    ~UpwardDepsOffScope() {
        if (m_active)
            m_off.end_using();
    }
};

inline UpwardDepsOffScope BTraitableProcessor::upward_deps_off() const {
    return UpwardDepsOffScope(flags_on(ON_GRAPH));
}
