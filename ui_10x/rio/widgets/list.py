from __future__ import annotations

from functools import partial

from core_10x.named_constant import Enum

import rio
import ui_10x.platform_interface as i
from ui_10x.rio.component_builder import Widget


class FindFlags(Enum):
    MATCH_EXACTLY = ()


class ListItem(Widget, i.ListItem):
    __slots__           = ('_list_widget',)
    s_component_class   = rio.SimpleListItem
    args                = {'key': lambda kwargs: kwargs['text']}

    def _make_kwargs(self, **kwargs):
        kwargs = super()._make_kwargs(**kwargs)
        del kwargs['align_y']
        return kwargs

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._list_widget = None

    def row(self):
        if self._list_widget:
            return self._list_widget.row(self)

    def text(self) -> str:
        return self['text']

    def set_selected(self, selected: bool):
        return self._list_widget.set_selected(self, selected)


class ListWidget(Widget, i.ListWidget):
    __slots__               = ('_on_press',)
    s_component_class       = rio.ListView
    s_default_kwargs        = {'selection_mode': 'single'}
    s_unwrap_single_child   = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._on_press  = None
        self['grow_y']  = True
        self['align_y'] = 0  # keep items at top in tall splitter panes

    def add_items(self, items: list[i.ListItem | str]):
        for item in items:
            self.add_item(item)

    def clicked_connect(self, bound_method):
        self._on_press = self.callback(bound_method)

    def _handle_on_press(self, item):
        if self._on_press:
            self._on_press(item)

    def add_item(self, item: ListItem | str):
        item                = ListItem(text = item) if isinstance(item, str) else item
        item['on_press']    = partial(self._handle_on_press, item)
        item._list_widget   = self
        self.get_children().append(item)
        self.force_update()

    def clear(self):
        self['selected_items'] = []  #-- through the rendered list too: else the next build would restore the user's selection
        self.set_children([])

    def find_items(self, text, flags):
        assert flags == FindFlags.MATCH_EXACTLY, 'only MatchExactly supported'
        return [item for item in self.get_children() if text == item['text']]

    def row(self, item: ListItem) -> int:
        return self.get_children().index(item)

    def take_item(self, row: int):
        try:
            return self.get_children().pop(row)
        finally:
            self.force_update()

    def set_selected(self, item: ListItem, selected: bool):
        # Called from list-item on-click; duplicates some of rio ListView selection.
        selected_items  = list(self.get('selected_items') or ())  #-- a copy: once built, it is the rendered list's
        key             = item['key']
        old_selected    = key in selected_items

        if not old_selected and selected:
            if self['selection_mode'] == 'single':
                selected_items = []
            selected_items.append(key)

        if old_selected and not selected:
            selected_items.remove(key)
        self['selected_items'] = selected_items

    def set_enabled(self, enabled: bool):
        self['selection_mode'] = 'single' if enabled else 'none'
        for item in self.get_children():
            item['on_press'] = partial(self._handle_on_press, item) if enabled else None
