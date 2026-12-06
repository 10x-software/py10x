#include "thread_context.h"

#include <utility>

ThreadContext &ThreadContext::current_context() {
    thread_local ThreadContext ctx;
    return ctx;
}

//-- Python frees a thread's threading.local values in that thread, with the GIL held, when it ends (docs/threads)
void ThreadContext::free_at_thread_end() {
    const auto threading = py::module_::import("threading");
    if (threading.attr("current_thread")().is(threading.attr("main_thread")()))
        return;     //-- its thread-local data is freed only at interpreter shutdown

    static const auto local = new py::object(threading.attr("local")());    //-- never freed: no py::object may die after finalization
    py::setattr(*local, "end_of_thread", py::capsule(&current_context(), [](void*) {
        try {
            end_of_thread();
        } catch (...) {}    //-- nothing may leave a capsule's destructor
    }));
}

void ThreadContext::end_of_thread() {
    BTraitableProcessor::forget_thread();

    auto& context = current_context();
    while (context.m_traitable_proc_stack.pop()) {}
    while (context.m_cache_stack.pop()) {}

    const auto proc  = std::exchange(context.m_default_proc, nullptr);
    const auto cache = std::exchange(context.m_default_cache, nullptr);
    if (cache && cache->mutex())
        return;     //-- a shared tree lives on: other threads still use it

    delete proc;
    delete cache;
}
