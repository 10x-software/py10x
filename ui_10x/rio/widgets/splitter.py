from __future__ import annotations

from core_10x.named_constant import Enum

import rio
import ui_10x.platform_interface as i
import ui_10x.rio.components as rio_components
from ui_10x.rio.component_builder import Widget


class Direction(Enum):
    VERTICAL    = 'vertical'
    HORIZONTAL  = 'horizontal'


Horizontal = Direction.HORIZONTAL


class Splitter(Widget, i.Splitter):
    s_component_class           = rio_components.Splitter
    s_pass_children_in_kwargs   = True
    s_unwrap_single_child       = False

    def _make_kwargs(self, **kwargs):
        kwargs = super()._make_kwargs(**kwargs)
        if kwargs['direction'] == Horizontal.label:
            del kwargs['align_y']
            kwargs['grow_y'] = True
        kwargs['child_proportions'] = []
        return kwargs

    def __init__(self, direction: Direction = Horizontal, **kwargs):
        super().__init__(**kwargs | {'direction': direction.label})

    #-- Proportions go to _kwargs: once built, self['child_proportions'] is the component's copy, reset from _kwargs on each rebuild.
    def add_widget(self, widget: Widget):
        self.add_children(widget)
        self._kwargs['child_proportions'].append(1)

    def set_handle_width(self, width: int):
        self['handle_size'] = width

    def set_stretch_factor(self, widget_index: int, factor: int):
        proportions = self._kwargs['child_proportions']
        if 0 <= widget_index < len(proportions):  #-- as QSplitter, which ignores an index with no pane
            proportions[widget_index] = factor  # TODO: normalize?

    def build(self) -> rio.Component:
        #-- keep the panes' current (maybe dragged) proportions, as QSplitter keeps their sizes; only a pane added since takes its factor
        if rendered := self.subcomponent:
            proportions     = self._kwargs['child_proportions']
            n               = min(len(proportions), len(rendered.child_proportions))
            proportions[:n] = rendered.child_proportions[:n]
        return super().build()

    def replace_widget(self, widget_index: int, widget: Widget):
        children = self.get_children()
        if 0 <= widget_index < len(children):
            children[widget_index] = widget
            self.force_update()

    def remove_widget(self, widget_index: int):
        children = self.get_children()
        if not 0 <= widget_index < len(children):
            return
        del children[widget_index]
        del self._kwargs['child_proportions'][widget_index]
        #-- a pane added since the last build is not on the mounted splitter yet
        if (rendered := self.subcomponent) and widget_index < len(rendered.child_proportions):
            rendered.forget_pane(widget_index)
        self.force_update()
