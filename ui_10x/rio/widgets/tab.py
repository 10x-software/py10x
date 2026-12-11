from __future__ import annotations

import rio
import ui_10x.platform_interface as i
from ui_10x.rio.component_builder import Widget


class TabWidget(Widget, i.TabWidget):
    __slots__               = ('labels',)
    s_component_class       = rio.Tabs
    s_unwrap_single_child   = False
    s_default_kwargs        = {'grow_x': True, 'grow_y': True, 'align_y': None}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.labels = []

    def add_tab(self, widget: Widget, label: str):
        self.labels.append(label)
        self.add_children(widget)

    def _build_children(self):
        return [rio.TabItem(label, child) for label, child in zip(self.labels, super()._build_children(), strict = True)]
