# Proposal: a block ended in another thread raises (NOT APPLIED)

Drafted 2026-12-06 and kept for later; not applied (AMD: "no, but pls save it somewhere"). Related: #177 (scopes leak
out of suspended generators and coroutines).

## The problem

A generator that `yield`s inside a scope block can be resumed in another thread, which then runs the block's exit:

- `with GRAPH_ON():` (any processor): the scope was pushed on thread A's stack and is popped from thread B's. B loses
  one of its own scopes and gets "Mismanaged XControl block"; A keeps the scope forever.
- `with UPWARD_DEPS_OFF():` in a shared graph: the block holds the graph's mutex from enter to exit, so while the
  generator is suspended every other thread in that graph waits. If B runs the exit, it unlocks a `std::recursive_mutex`
  that A owns: undefined behavior, not an error.

## The check

- A processor's `end_using()` raises "entered in another thread" if the processor is not on this thread's stack at
  all, and pops nothing. If it is on the stack but not on top (a `yield` inside the block, resumed in the same
  thread), the behavior stays as it is: pop, then raise, which leaves the stack balanced. Checking the top before
  popping would be worse there: in the GETTING_STARTED example the generator's scope would stay on the stack forever.
- `UpwardDepsOff` records its thread at `begin_using()`; in a shared graph `end_using()` from another thread raises and
  touches nothing (only the entering thread may unlock the mutex, so the graph stays locked). In a graph that is not
  shared there is no mutex, and the exec stack belongs to the processor, not the thread: no check.
- Not caught: the caller running inside a generator's suspended scope in the same thread. That needs
  `sys.monitoring` (Python 3.12+, `PY_YIELD`), as #177 says.

## The diffs

**`cxx10x/core_10x/stackable_context.h`**
```diff
 #include <deque>
 #include <cassert>
+#include <algorithm>
 ...
     Stackable* top() const {
         return m_stack.empty()? nullptr : m_stack.back();
     }
+
+    bool contains(const Stackable* stackable) const {     //-- from the top: the usual hit is the first
+        return std::find(m_stack.rbegin(), m_stack.rend(), stackable) != m_stack.rend();
+    }
```

**`cxx10x/core_10x/thread_context.h`**
```diff
     static BTraitableProcessor* traitable_proc_pop() {
         auto &context = current_context();
         return context.m_traitable_proc_stack.pop();
     }
+
+    static bool traitable_proc_entered(const BTraitableProcessor* proc) {
+        return current_context().m_traitable_proc_stack.contains(proc);
+    }
```

**`cxx10x/core_10x/btraitable_processor.h`**
```diff
     void                    check_thread() const;       //-- the Guard: only its creator and get_shared() callers may enter it
+    void                    check_entered_here() const; //-- a generator may end its block in another thread: popping there would end that thread's own block
 ...
 class PY10X_API UpwardDepsOff {
     ExecStack*              m_stack = nullptr;
     BasicGraphNode*         m_node  = nullptr;
     std::recursive_mutex*   m_mutex = nullptr;      //-- held for the whole block: its node stays on a shared processor's exec stack
+    std::thread::id         m_thread;
 ...
     void begin_using() {
         const auto proc = BTraitableProcessor::current();
         if ((m_mutex = proc->mutex()))
             lock_releasing_gil(m_mutex);
 
+        m_thread = std::this_thread::get_id();
         m_stack = proc->exec_stack();
 ...
     void end_using() {
+        //-- touches nothing: only the entering thread may unlock the mutex (undefined behavior here), so the graph stays locked
+        if (m_mutex && std::this_thread::get_id() != m_thread)
+            throw std::runtime_error("Mismanaged UpwardDepsOff block: entered in another thread");
+
         if (m_stack->parent() != m_node) {
```

**`cxx10x/core_10x/btraitable_processor.cpp`**
```diff
+void BTraitableProcessor::check_entered_here() const {
+    if (!ThreadContext::traitable_proc_entered(this))
+        throw py::value_error("Mismanaged XControl block: entered in another thread");
+}
+
 void BTraitableProcessor::end_using() const {
+    check_entered_here();
     auto tp = ThreadContext::traitable_proc_pop();
 ...
 void BTraitableProcessorSetValueTracker::end_using() const {
+    check_entered_here();
     auto tp = ThreadContext::traitable_proc_pop();
```

**`core_10x/unit_tests/test_threads.py`**: each test ends the block in the thread that entered it, so later tests
start clean.
```python
def test_a_block_ended_in_another_thread_raises():
    graph = GRAPH_ON()

    def scoped():
        with graph:
            yield

    gen = scoped()
    next(gen)
    with pytest.raises(ValueError, match = 'entered in another thread'):
        run_in_thread(lambda: next(gen, None))

    graph.end_using()       #-- the entering thread ends it


def test_an_upward_deps_off_block_ended_in_another_thread_raises():
    graph   = GRAPH_ON(share = 'test_threads.yield')
    off     = UPWARD_DEPS_OFF()

    def scoped():
        with off:
            yield

    with graph:
        gen = scoped()
        next(gen)           #-- this thread holds the graph's lock while gen is suspended

    with pytest.raises(RuntimeError, match = 'entered in another thread'):
        run_in_thread(lambda: next(gen, None))

    off.end_using()         #-- the entering thread releases the lock
    BTP.unshare('test_threads.yield')
```
