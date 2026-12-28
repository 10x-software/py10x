//
// Created by AMD on 2/22/2025.
//

#include "btrait_processor.h"
#include "bnode.h"
#include "btrait.h"
#include "btraitable.h"
#include "btraitable_processor.h"
#include "thread_context.h"


py::object BTraitProcessor::get_value_off_graph(BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait) {
    const auto cache = proc->cache();
    const auto oc = cache->find_or_create_object_cache(obj); // handle lazy load
    if (const auto node = cache->find_node_to_read_off_graph(oc->find_node(trait), obj->tid(), trait))
        if (node->is_valid())
            return node->value();

    auto value = trait->wrapper_f_get(obj);
    if (trait->flags_on(BTraitFlags::OFFGRAPH_SET))
        raw_set_value_off_graph(proc, obj, trait, value);

    return value;
}

py::object BTraitProcessor::get_value_off_graph(BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait, const py::args& args) {
    const auto cache = proc->cache();
    const auto oc = cache->find_or_create_object_cache(obj); // handle lazy load
    if (const auto node = cache->find_node_to_read_off_graph(oc->find_node(trait, args), obj->tid(), trait, args))
        if (node->is_valid())
            return node->value();

    auto value = trait->wrapper_f_get(obj, args);
    if (trait->flags_on(BTraitFlags::OFFGRAPH_SET))
        raw_set_value_off_graph(proc, obj, trait, value, args);

    return value;
}

py::object BTraitProcessor::get_node_value_on_graph(BTraitableProcessor* proc, BasicNode *node, const PyBoundMethod& f) {
    auto xstack = proc->exec_stack();
    auto parent = xstack->parent();
    py::object value;

    if (!node->is_valid()) {
        NodeGuard node_guard(xstack, node);      // push node to the stack
        {
            GetterGuard getter_guard(node);     //-- protect node from set/invalidate during its getter; unlink its stale children after it, even on a throw
            value = f();
        }
        node->assign(value);
    } else
        value = node->value();

    if (parent && !node->is_not_a_dependency()) {
        node->add_parent(parent);
        // TODO: layer -> notify_node_parent_addition(node, parent);
    }

    return value;
}

py::object BTraitProcessor::get_value_on_graph(BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait) {
    const auto node = proc->cache()->find_or_create_node(obj, trait, true);
    auto bound_getter = [trait, obj]() { return trait->wrapper_f_get(obj); };
    return BTraitProcessor::get_node_value_on_graph(proc, node, bound_getter);
}

py::object BTraitProcessor::get_value_on_graph(BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait, const py::args& args) {
    const auto node = proc->cache()->find_or_create_node(obj, trait, args, true);
    auto bound_getter = [trait, obj, args]() { return trait->wrapper_f_get(obj, args); };
    return BTraitProcessor::get_node_value_on_graph(proc, node, bound_getter);
}

py::object BTraitProcessor::get_choices_off_graph(BTraitableProcessor *proc, BTraitable *obj, BTrait *trait) {
    return trait->wrapper_f_choices(obj);
}

py::object BTraitProcessor::get_choices_on_graph(BTraitableProcessor *proc, BTraitable *obj, BTrait *trait) {
    const auto node = proc->cache()->find_or_create_node(obj, trait, PyLinkage::choices_args(), true);
    auto bound_getter = [trait, obj]() { return trait->wrapper_f_choices(obj); };
    return BTraitProcessor::get_node_value_on_graph(proc, node, bound_getter);
}

py::object BTraitProcessor::get_style_sheet_off_graph(BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait) {
    return trait->wrapper_f_style_sheet(obj);
}

py::object BTraitProcessor::get_style_sheet_on_graph(BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait) {
    const auto node = proc->cache()->find_or_create_node(obj, trait, PyLinkage::style_sheet_args(), true);
    auto bound_getter = [trait, obj]() { return trait->wrapper_f_style_sheet(obj); };
    return BTraitProcessor::get_node_value_on_graph(proc, node, bound_getter);
}

//---- Finding the node a get would take its value from

//-- the cache's lookup for that kind of get: get_value_off_graph makes it too, and so does the on-graph get, in
//-- XCache::find_or_create_node

BasicNode* BTraitProcessor::find_node_off_graph(const BTraitableProcessor* proc, const BTraitable* obj, const BTrait* trait) const {
    const auto cache = proc->cache();
    const auto& tid = obj->tid();
    return cache->find_node_to_read_off_graph(cache->find_node(tid, trait), tid, trait);
}

BasicNode* BTraitProcessor::find_node_off_graph(const BTraitableProcessor* proc, const BTraitable* obj, const BTrait* trait, const py::args& args) const {
    const auto cache = proc->cache();
    const auto& tid = obj->tid();
    return cache->find_node_to_read_off_graph(cache->find_node(tid, trait, args), tid, trait, args);
}

BasicNode* BTraitProcessor::find_node_on_graph(const BTraitableProcessor* proc, const BTraitable* obj, const BTrait* trait) const {
    const auto cache = proc->cache();
    const auto& tid = obj->tid();
    return cache->find_node_to_read_on_graph(cache->find_node(tid, trait), tid, trait).node;
}

BasicNode* BTraitProcessor::find_node_on_graph(const BTraitableProcessor* proc, const BTraitable* obj, const BTrait* trait, const py::args& args) const {
    const auto cache = proc->cache();
    const auto& tid = obj->tid();
    return cache->find_node_to_read_on_graph(cache->find_node(tid, trait, args), tid, trait, args).node;
}

//---- Invalidating trait value

void BTraitProcessor::invalidate_value_off_graph(const BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait) const {
    const auto cache = proc->cache();
    cache->remove_node(obj->tid(), trait);
    if (auto node = cache->find_set_or_invalid_node_in_parents(obj->tid(), trait))
        if (node->is_valid())
            cache->find_or_create_node(obj, trait, false); // create invalid node
}

void BTraitProcessor::invalidate_value_off_graph(const BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait, const py::args& args) const {
    const auto cache = proc->cache();
    cache->remove_node(obj->tid(), trait, args);
    if (const auto node = cache->find_set_or_invalid_node_in_parents(obj->tid(), trait, args))
        if (node->is_valid())
            cache->find_or_create_node(obj, trait, args, false); // create invalid node
}

void BTraitProcessor::invalidate_value_on_graph(const BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait) const {
    const auto cache = proc->cache();
    const auto &tid = obj->tid();
    cache->find_or_create_object_cache(obj); // handle lazy load
    auto node = cache->find_node(tid, trait);
    if (node)
        node->invalidate();
    else if (const auto parent_node = cache->find_set_or_invalid_node_in_parents(tid, trait))
        if (parent_node->is_valid())
            node = cache->find_or_create_node(obj, trait, false); // create invalid node

    if (node && proc->is_empty_object_allowed())    // INTERACTIVE: remember it, so export_nodes can invalidate the parent too
        node->set_invalidated(true);
}

void BTraitProcessor::invalidate_value_on_graph(const BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait, const py::args& args) {
    const auto cache = proc->cache();
    const auto &tid = obj->tid();
    cache->find_or_create_object_cache(obj); // handle lazy load
    auto node = cache->find_node(tid, trait, args);
    if (node)
        node->invalidate();
    else if (const auto parent_node = cache->find_set_or_invalid_node_in_parents(tid, trait, args))
        if (parent_node->is_valid())
            node = cache->find_or_create_node(obj, trait, args, false); // create invalid node

    if (node && proc->is_empty_object_allowed())    // INTERACTIVE: remember it, so export_nodes can invalidate the parent too
        node->set_invalidated(true);
}

//---- Setting (raw) trait value

void BTraitProcessor::hold_embedded(BTraitable* obj, const BTrait* trait, const py::object& value) {
    if (trait->flags_on(BTraitFlags::RUNTIME))
        return;     //-- a runtime trait is a reference, not a holder

    const auto embedded = BTraitable::embeddable_of(value);
    if (!embedded)
        return;

    const auto held = embedded->holder();
    if (held.is(obj, trait))
        return;     //-- set again where it already is

    if (held && embedded->is_held_by(held))
        throw py::value_error(py::str("{}/{} is held by {}: it cannot also be held by {}/{}.{}")
            .format(embedded->class_name(), embedded->id_value(), held.place(), obj->class_name(), obj->id_value(), trait->name()));

    embedded->set_holder(obj, trait);
}

py::object BTraitProcessor::raw_set_value_off_graph(const BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait, const py::object& value) const {
    auto cache = proc->cache();
    auto node = cache->find_or_create_node(obj, trait, false);
    hold_embedded(obj, trait, value);
    node->set(value);
    return PyLinkage::RC_TRUE();
}

py::object BTraitProcessor::raw_set_value_off_graph(const BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait, const py::object& value, const py::args& args ) const {
    auto cache = proc->cache();
    auto node = cache->find_or_create_node(obj, trait, args, false);
    node->set(value);
    return PyLinkage::RC_TRUE();
}

py::object BTraitProcessor::raw_set_value_on_graph(const BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait, const py::object& value) const {
    auto cache = proc->cache();
    auto node = cache->find_or_create_node(obj, trait, false);   // TODO: make sure an existing BASIC node, if any, is converted to GRAPH
    hold_embedded(obj, trait, value);
    node->set(value);
    return PyLinkage::RC_TRUE();
}

py::object BTraitProcessor::raw_set_value_on_graph(const BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait, const py::object& value, const py::args& args) const {
    auto cache = proc->cache();
    auto node = cache->find_or_create_node(obj, trait, args, false);   // TODO: make sure an existing BASIC node, if any, is converted to GRAPH
    node->set(value);
    return PyLinkage::RC_TRUE();
}

//======================================================================================================================
//  Eval Once Trait
//  - always evaluates in the object's origin cache
//  - may not be set or invalidated
//======================================================================================================================

py::object EvalOnceProc::get_value_off_graph(BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait) {
    const auto cache = obj->origin_cache();    // Eval Once trait must be evaluated in origin cache
    const auto node = cache->find_or_create_node(obj, trait, NODE_TYPE::BASIC, true);
    if(node->is_valid())
        return node->value();

    //-- the getter runs in the origin cache too, not in the scope that first reads the trait: this way the EVAL_ONCE value
    //-- does not depend on the scope where it was first evaluated
    const OriginCacheScope scope(cache);
    auto value = trait->wrapper_f_get(obj);
    node->assign(value);
    return value;
}

py::object EvalOnceProc::get_value_off_graph(BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait, const py::args& args) {
    const auto cache = obj->origin_cache();    // Eval Once trait must be evaluated in origin cache
    const auto node = cache->find_or_create_node(obj, trait, NODE_TYPE::BASIC, args, true);
    if(node->is_valid())
        return node->value();

    const OriginCacheScope scope(cache);
    auto value = trait->wrapper_f_get(obj, args);
    node->assign(value);
    return value;
}

BasicNode* EvalOnceProc::find_node_off_graph(const BTraitableProcessor* proc, const BTraitable* obj, const BTrait* trait) const {
    return obj->origin_cache()->find_node(obj->tid(), trait);     // Eval Once trait is kept in origin cache, whatever the scope
}

BasicNode* EvalOnceProc::find_node_off_graph(const BTraitableProcessor* proc, const BTraitable* obj, const BTrait* trait, const py::args& args) const {
    return obj->origin_cache()->find_node(obj->tid(), trait, args);
}

py::object EvalOnceProc::raw_set_value_off_graph(const BTraitableProcessor *proc, BTraitable *obj, const BTrait *trait, const py::object &value) const {
    const auto cache = obj->origin_cache();    // Eval Once trait must be evaluated in origin cache
    const auto node = cache->find_or_create_node(obj, trait, NODE_TYPE::BASIC, true);
    if(node->is_valid())
       dont_touch_me(obj,trait);
    node->assign(value);
    return PyLinkage::RC_TRUE();
}

py::object EvalOnceProc::raw_set_value_off_graph(const BTraitableProcessor *proc, BTraitable *obj, const BTrait *trait, const py::object &value, const py::args &args) const {
    const auto cache = obj->origin_cache();    // Eval Once trait must be evaluated in origin cache
    const auto node = cache->find_or_create_node(obj, trait, NODE_TYPE::BASIC, args, true);
    if(node->is_valid())
        dont_touch_me(obj,trait);
    node->assign(value);
    return PyLinkage::RC_TRUE();
}

void EvalOnceProc::invalidate_value_off_graph(const BTraitableProcessor *proc, BTraitable *obj, const BTrait *trait) const {
    const auto cache = obj->origin_cache();    // Eval Once trait must be evaluated in origin cache
    const auto node = cache->find_or_create_node(obj, trait, NODE_TYPE::BASIC, true);
    if(node->is_valid())
        dont_touch_me(obj, trait);
}

void EvalOnceProc::invalidate_value_off_graph(const BTraitableProcessor *proc, BTraitable *obj, const BTrait *trait, const py::args &args) const {
    const auto cache = obj->origin_cache();    // Eval Once trait must be evaluated in origin cache
    const auto node = cache->find_or_create_node(obj, trait, NODE_TYPE::BASIC, args, true);
    if(node->is_valid())
        dont_touch_me(obj, trait);
}

py::object EvalOnceProc::dont_touch_me(const BTraitable *obj, const BTrait* trait) {
    throw py::type_error(py::str("Trying to modify EVAL_ONCE trait {}.{}").format(obj->class_name(), trait->name()));
}
