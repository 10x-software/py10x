//
// Created by AMD on 2/22/2025.
//

#pragma once

#include "py_linkage.h"

class BasicNode;
class BTrait;
class BTraitable;
class BTraitableProcessor;

using PyBoundMethod = std::function<py::object()>;

class BTraitProcessor {
public:

    static py::object get_node_value_on_graph(BTraitableProcessor* proc, BasicNode* node, const PyBoundMethod& f, bool keep_as_set = false);

    //---- Getting trait value

    virtual py::object  get_value_off_graph(BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait);
    virtual py::object  get_value_off_graph(BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait, const py::args& args);

    virtual py::object  get_value_on_graph(BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait);
    virtual py::object  get_value_on_graph(BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait, const py::args& args);

    py::object get_choices_off_graph(BTraitableProcessor* proc, BTraitable* obj, BTrait* trait);
    py::object get_choices_on_graph(BTraitableProcessor* proc, BTraitable* obj, BTrait* trait);

    py::object get_style_sheet_off_graph(BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait);
    py::object get_style_sheet_on_graph(BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait);

    //---- Finding trait node

    //-- the node a get in proc's scope would take its value from, or nullptr. It creates and imports nothing.
    //-- The caller holds proc's mutex
    virtual BasicNode* find_node(const BTraitableProcessor* proc, const BTraitable* obj, const BTrait* trait) const;
    virtual BasicNode* find_node(const BTraitableProcessor* proc, const BTraitable* obj, const BTrait* trait, const py::args& args) const;

    //---- Invalidating trait value

    virtual void invalidate_value_off_graph(const BTraitableProcessor *proc, BTraitable *obj, const BTrait *trait) const;
    virtual void invalidate_value_off_graph(const BTraitableProcessor *proc, BTraitable *obj, const BTrait *trait, const py::args &args) const;

    virtual void invalidate_value_on_graph(const BTraitableProcessor *proc, BTraitable *obj, const BTrait *trait) const;
    virtual void invalidate_value_on_graph(const BTraitableProcessor *proc, BTraitable *obj, const BTrait *trait, const py::args &args);

    //---- Setting (raw) trait value

    //-- an embeddable is stored in one place: a stored trait that is set to one takes it, unless another holder has it
    static void hold_embedded(BTraitable* obj, const BTrait* trait, const py::object& value);

    virtual py::object raw_set_value_off_graph(const BTraitableProcessor *proc, BTraitable *obj, const BTrait *trait, const py::object &value) const;
    virtual py::object raw_set_value_off_graph(const BTraitableProcessor *proc, BTraitable *obj, const BTrait *trait, const py::object &value, const py::args &args) const;

    virtual py::object raw_set_value_on_graph(const BTraitableProcessor *proc, BTraitable *obj, const BTrait *trait, const py::object &value) const;
    virtual py::object raw_set_value_on_graph(const BTraitableProcessor *proc, BTraitable *obj, const BTrait *trait, const py::object &value, const py::args &args) const;

};

class EvalOnceProc : public BTraitProcessor {
    static py::object dont_touch_me(const BTraitable* obj, const BTrait* trait);

public:

    py::object get_value_off_graph(BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait) final;
    py::object get_value_off_graph(BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait, const py::args& args) final;

    py::object get_value_on_graph(BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait) final {
        return get_value_off_graph(proc, obj, trait);
    }

    py::object get_value_on_graph(BTraitableProcessor* proc, BTraitable* obj, const BTrait* trait, const py::args& args) final {
        return get_value_off_graph(proc, obj, trait, args);
    }

    BasicNode* find_node(const BTraitableProcessor* proc, const BTraitable* obj, const BTrait* trait) const final;
    BasicNode* find_node(const BTraitableProcessor* proc, const BTraitable* obj, const BTrait* trait, const py::args& args) const final;

    void invalidate_value_off_graph(const BTraitableProcessor *proc, BTraitable *obj, const BTrait *trait) const final;

    void invalidate_value_off_graph(const BTraitableProcessor *proc, BTraitable *obj, const BTrait *trait, const py::args &args) const final;

    py::object raw_set_value_off_graph(const BTraitableProcessor *proc, BTraitable *obj, const BTrait *trait, const py::object &value) const final;

    py::object raw_set_value_off_graph(const BTraitableProcessor *proc, BTraitable *obj, const BTrait *trait, const py::object &value, const py::args &args) const final;

    py::object raw_set_value_on_graph(const BTraitableProcessor *proc, BTraitable *obj, const BTrait *trait, const py::object &value) const final {
        return raw_set_value_off_graph(proc, obj, trait, value);
    }

    py::object raw_set_value_on_graph(const BTraitableProcessor *proc, BTraitable *obj, const BTrait *trait, const py::object &value, const py::args &args) const final {
        return raw_set_value_off_graph(proc, obj, trait, value, args);
    }

};
