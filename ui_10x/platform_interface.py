from __future__ import annotations

import abc
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import date


class ABCMetaSlotted(abc.ABCMeta):
    def __new__(cls, name, bases, class_dict, **kwargs):
        class_dict.setdefault('__slots__', ())
        return super().__new__(cls, name, bases, class_dict, **kwargs)


class Object(abc.ABC, metaclass = ABCMetaSlotted): ...


QueuedConnection            = None
AutoConnection              = None
DirectConnection            = None
UniqueConnection            = None
BlockingQueuedConnection    = None


class BoundSignal(abc.ABC, metaclass = ABCMetaSlotted):
    @abc.abstractmethod
    def connect(self, method, type = None): ...

    @abc.abstractmethod
    def emit(self, *args): ...


class signal_decl(abc.ABC, metaclass = ABCMetaSlotted):
    """Declare as a class attribute; ``instance.NAME`` yields a ``BoundSignal``."""

    @abc.abstractmethod
    def __init__(self, *args): ...

    @abc.abstractmethod
    def __set_name__(self, owner, name): ...

    @abc.abstractmethod
    def __get__(self, instance, owner): ...


class MouseEvent(abc.ABC, metaclass = ABCMetaSlotted):
    @abc.abstractmethod
    def is_left_button(self) -> bool: ...

    @abc.abstractmethod
    def is_right_button(self) -> bool: ...


class Point(abc.ABC, metaclass = ABCMetaSlotted):
    @abc.abstractmethod
    def x(self) -> int: ...

    @abc.abstractmethod
    def y(self) -> int: ...


class SizePolicy(abc.ABC, metaclass = ABCMetaSlotted):
    MINIMUM_EXPANDING   = None
    PREFERRED           = None


class FontMetrics(abc.ABC, metaclass = ABCMetaSlotted):
    @abc.abstractmethod
    def average_char_width(self) -> float | int: ...

    @abc.abstractmethod
    def height(self) -> float | int: ...


class Color(abc.ABC, metaclass = ABCMetaSlotted): ...


class Widget(abc.ABC, metaclass = ABCMetaSlotted):
    """Qt deletes a widget's children with it, even ones Python still refers to; a Rio widget is just a Python object."""

    @abc.abstractmethod
    def __init__(self, *args, **kwargs) -> None: ...

    @abc.abstractmethod
    def set_layout(self, layout: Layout): ...

    @abc.abstractmethod
    def set_style_sheet(self, sh: str): ...

    @abc.abstractmethod
    def style_sheet(self) -> str: ...

    @abc.abstractmethod
    def set_enabled(self, enabled: bool): ...

    @abc.abstractmethod
    def set_geometry(self, *args): ...

    @abc.abstractmethod
    def width(self) -> int: ...

    @abc.abstractmethod
    def height(self) -> int: ...

    @abc.abstractmethod
    def map_to_global(self, point: Point) -> Point: ...

    # @abc.abstractmethod
    # def mouse_press_event(self, event: MouseEvent): ...
    #
    # @abc.abstractmethod
    # def focus_out_event(self, event): ...
    #
    @abc.abstractmethod
    def set_size_policy(self, *args): ...

    @abc.abstractmethod
    def set_minimum_width(self, width: int): ...

    # @abc.abstractmethod
    # def set_maximum_width(self, width: int): ...

    @abc.abstractmethod
    def set_minimum_height(self, height: int): ...

    @abc.abstractmethod
    def font_metrics(self) -> FontMetrics: ...


Horizontal  = 0
Vertical    = 1


class Layout(abc.ABC, metaclass = ABCMetaSlotted):
    @abc.abstractmethod
    def __init__(self, *args, **kwargs): ...

    @abc.abstractmethod
    def add_widget(self, widget: Widget, **kwargs): ...

    @abc.abstractmethod
    def set_spacing(self, spacing: int): ...

    @abc.abstractmethod
    def set_contents_margins(self, left, top, right, bottom): ...


class BoxLayout(Layout, abc.ABC, metaclass = ABCMetaSlotted):
    @abc.abstractmethod
    def add_layout(self, layout: Layout, **kwargs): ...


class HBoxLayout(BoxLayout, abc.ABC, metaclass = ABCMetaSlotted): ...


class VBoxLayout(BoxLayout, abc.ABC, metaclass = ABCMetaSlotted): ...


class FormLayout(Layout):
    @abc.abstractmethod
    def add_row(self, w1: Widget, w2: Widget = None): ...


class Splitter(Widget):
    @abc.abstractmethod
    def add_widget(self, widget: Widget): ...

    @abc.abstractmethod
    def set_handle_width(self, width: int): ...

    @abc.abstractmethod
    def set_stretch_factor(self, widget_index: int, factor: int):
        """The initial split only, so call it before the splitter is shown: then resizes and replace_widget keep the panes'
        current sizes. Qt sizes each pane by its size hint times its factor, Rio by the factors alone; a pane added to a
        shown splitter takes its factor as its share on Rio, its size hint on Qt.
        Factor 0 keeps a pane at its own size as the splitter resizes: until a drag, its content's on Rio, its size hint's
        on Qt, if another pane has a factor. Qt's factor is the pane widget's: one put in by replace_widget needs it again."""

    @abc.abstractmethod
    def replace_widget(self, widget_index: int, widget: Widget): ...

    @abc.abstractmethod
    def remove_widget(self, widget_index: int): ...


class TabWidget(Widget):
    @abc.abstractmethod
    def add_tab(self, widget: Widget, label: str): ...


class Label(Widget):
    @abc.abstractmethod
    def set_text(self, text: str): ...


class Style(abc.ABC, metaclass = ABCMetaSlotted):
    State_Active = None

    @abc.abstractmethod
    def standard_icon(self, style_icon): ...


class PushButton(Label):
    @abc.abstractmethod
    def clicked_connect(self, bound_method): ...

    @abc.abstractmethod
    def set_flat(self, flat: bool): ...


class LineEdit(Label, abc.ABC, metaclass = ABCMetaSlotted):
    @abc.abstractmethod
    def text(self) -> str: ...

    @abc.abstractmethod
    def text_edited_connect(self, bound_method):
        """Calls `bound_method(text)`. Qt: at every keystroke; Rio: after a short delay, with the latest text."""

    @abc.abstractmethod
    def editing_finished_connect(self, bound_method):
        """Qt: on Enter, and on losing focus after a change; Rio: whenever focus is lost."""

    @abc.abstractmethod
    def set_read_only(self, readonly: bool): ...

    @abc.abstractmethod
    def set_password_mode(self): ...

    @abc.abstractmethod
    def set_tool_tip(self, tooltip: str): ...

    @abc.abstractmethod
    def mouse_press_event(self, event: MouseEvent):
        """Override to handle clicks, passing the others on with `ux.LineEdit.mouse_press_event(self, event)`: without
        it Qt doesn't even place the cursor. Qt: on press; Rio: on release."""


class TextEdit(Widget, abc.ABC, metaclass = ABCMetaSlotted):
    @abc.abstractmethod
    def to_plain_text(self) -> str: ...

    @abc.abstractmethod
    def set_plain_text(self, text: str): ...

    @abc.abstractmethod
    def set_read_only(self, readonly: bool): ...

    @abc.abstractmethod
    def focus_out_event(self, event):
        """Override to act on losing focus, after `ux.TextEdit.focus_out_event(self, event)`. Called whether or not the
        text was edited, in Qt also for a read-only widget."""


class CheckBox(Label):
    @abc.abstractmethod
    def set_checked(self, checked: bool): ...

    @abc.abstractmethod
    def is_checked(self) -> bool: ...

    @abc.abstractmethod
    def state_changed_connect(self, bound_method):
        """Calls `bound_method(state)`. Qt: the int of a Qt.CheckState, 0 or 2; Rio: a bool."""


class ComboBox(Widget): ...


class GroupBox(Widget):
    """`GroupBox(title)` or `GroupBox(parent)`. Qt: the parent owns the box; Rio ignores it."""

    @abc.abstractmethod
    def set_title(self, title: str): ...


class RadioButton(Widget):
    @abc.abstractmethod
    def set_checked(self, checked: bool):
        """In a ButtonGroup, unchecking the checked button leaves none checked in Rio, and does nothing in Qt."""


class ButtonGroup(Widget):
    @abc.abstractmethod
    def add_button(self, rb: RadioButton, id: int): ...

    @abc.abstractmethod
    def button(self, id: int) -> RadioButton: ...

    @abc.abstractmethod
    def checked_id(self) -> int: ...


class ListItem(abc.ABC, metaclass = ABCMetaSlotted):
    @abc.abstractmethod
    def row(self): ...

    @abc.abstractmethod
    def set_selected(self, selected: bool): ...


MatchExactly = None


class ListWidget(Widget):
    """Clicking the selected item keeps it selected in Qt, and deselects it in Rio."""

    @abc.abstractmethod
    def add_item(self, item): ...

    @abc.abstractmethod
    def add_items(self, items: list): ...

    @abc.abstractmethod
    def clicked_connect(self, bound_method): ...

    @abc.abstractmethod
    def clear(self): ...

    @abc.abstractmethod
    def find_items(self, text, flags): ...

    @abc.abstractmethod
    def row(self, item: ListItem) -> int: ...

    @abc.abstractmethod
    def take_item(self, row: int): ...


class TreeItem(Widget):
    @abc.abstractmethod
    def child_count(self): ...

    @abc.abstractmethod
    def set_expanded(self, expanded: bool): ...

    @abc.abstractmethod
    def set_text(self, col: int, text: str): ...

    @abc.abstractmethod
    def set_tool_tip(self, col: int, tooltip: str): ...


class TreeWidget(Widget):
    @abc.abstractmethod
    def set_column_count(self, column_count: int): ...

    @abc.abstractmethod
    def set_header_labels(self, labels: list): ...

    @abc.abstractmethod
    def top_level_item_count(self) -> int: ...

    @abc.abstractmethod
    def top_level_item(self, i: int) -> TreeItem: ...

    @abc.abstractmethod
    def resize_column_to_contents(self, col: int): ...

    @abc.abstractmethod
    def item_expanded_connect(self, item): ...

    @abc.abstractmethod
    def item_clicked_connect(self, bound_method): ...

    @abc.abstractmethod
    def item_pressed_connect(self, bound_method): ...

    @abc.abstractmethod
    def item_changed_connect(self, bound_method): ...

    @abc.abstractmethod
    def edit_item(self, item, col: int): ...

    @abc.abstractmethod
    def open_persistent_editor(self, item, col: int): ...


class HorizontalHeader(abc.ABC, metaclass = ABCMetaSlotted):
    @abc.abstractmethod
    def setStretchLastSection(self, stretch: bool) -> None: ...


class TableView(abc.ABC, metaclass = ABCMetaSlotted):
    """Shared TableView surface (not a Widget — Qt subclasses QTableView)."""

    @abc.abstractmethod
    def __init__(self, entities_or_class, view = None): ...

    @abc.abstractmethod
    def horizontalHeader(self) -> HorizontalHeader: ...

    @abc.abstractmethod
    def render_traitable(self, row: int, entity) -> None: ...

    @abc.abstractmethod
    def extend_data(self, data) -> None: ...

    @abc.abstractmethod
    def fit_to_content(self) -> None:
        """Makes the columns as wide as their content; by default, they stretch to fill the table."""

    @abc.abstractmethod
    def selection_changed_connect(self, bound_method) -> None:
        """Lets the user select a row: calls `bound_method(entity)`, or with None once no row is selected. Unselecting is
        Ctrl-click (Cmd on macOS) in Qt, another click in Rio."""


class CalendarWidget(Widget):
    @abc.abstractmethod
    def set_grid_visible(self, grid_visible: bool): ...

    @abc.abstractmethod
    def set_selected_date(self, selected_date: date): ...

    @abc.abstractmethod
    def selected_date(self) -> date: ...


class Dialog(Widget):
    """Sized to its content, which text that wraps doesn't widen. Qt: by its layout's size hint; Rio: with a minimum width."""

    @abc.abstractmethod
    def set_window_title(self, title: str): ...

    @abc.abstractmethod
    def set_window_flags(self, flags): ...

    @abc.abstractmethod
    def reject(self): ...

    @abc.abstractmethod
    def done(self, rc: int): ...

    @abc.abstractmethod
    def set_modal(self, modal: bool): ...

    @abc.abstractmethod
    def exec(self):
        """Qt: blocks until the dialog closes and returns its result. Rio: so too at top level, but in a session it
        shows the dialog and returns at once, so use callbacks."""

    @abc.abstractmethod
    def show(self): ...


class MessageBox(abc.ABC, metaclass = ABCMetaSlotted):
    @classmethod
    @abc.abstractmethod
    def question(cls, parent: Widget, title: str, message: str, on_close: Callable[[Dialog], None]) -> bool:
        raise NotImplementedError

    @classmethod
    @abc.abstractmethod
    def warning(cls, parent: Widget, title: str, message: str, on_close: Callable[[Dialog], None]):
        raise NotImplementedError

    @classmethod
    @abc.abstractmethod
    def information(cls, parent: Widget, title: str, message: str, on_close: Callable[[Dialog], None]):
        raise NotImplementedError

    @classmethod
    @abc.abstractmethod
    def is_yes_button(cls, sb) -> bool:
        raise NotImplementedError


class Application(abc.ABC, metaclass = ABCMetaSlotted):
    @classmethod
    @abc.abstractmethod
    def instance(cls) -> Application: ...

    @abc.abstractmethod
    def style(self): ...


class TEXT_ALIGN:
    TOP       = None
    V_CENTER  = None
    BOTTOM    = None
    LEFT      = None
    CENTER    = None
    RIGHT     = None


class SCROLL(abc.ABC, metaclass = ABCMetaSlotted):
    OFF         = None
    ON          = None
    AS_NEEDED   = None


class ScrollArea(Widget):
    @abc.abstractmethod
    def set_widget(self, w: Widget): ...

    @abc.abstractmethod
    def set_horizontal_scroll_bar_policy(self, h): ...

    @abc.abstractmethod
    def set_vertical_scroll_bar_policy(self, h): ...


class StandardItem(abc.ABC, metaclass = ABCMetaSlotted):
    @abc.abstractmethod
    def __init__(self, *args): ...

    @abc.abstractmethod
    def append_column(self, column: tuple): ...


class StandardItemModel(abc.ABC, metaclass = ABCMetaSlotted):
    @abc.abstractmethod
    def set_item(self, row: int, col: int, item: StandardItem): ...

    @abc.abstractmethod
    def column_count(self, *args) -> int: ...

    @abc.abstractmethod
    def index(self, row: int, col: int): ...


class ModelIndex(abc.ABC, metaclass = ABCMetaSlotted):
    @abc.abstractmethod
    def is_valid(self) -> bool: ...

    @abc.abstractmethod
    def child(self, row: int, col: int): ...

    @abc.abstractmethod
    def parent(self): ...

    @abc.abstractmethod
    def model(self) -> StandardItemModel: ...

    @abc.abstractmethod
    def data(self, role): ...


class AbstractTableModel(abc.ABC, metaclass = ABCMetaSlotted): ...


class HeaderView(abc.ABC, metaclass = ABCMetaSlotted):
    @abc.abstractmethod
    def set_model(self, model): ...

    @abc.abstractmethod
    def section_resized_connect(self, bound_method): ...

    @abc.abstractmethod
    def init_style_option(self, *args): ...


class Palette(abc.ABC, metaclass = ABCMetaSlotted):
    ButtonText  = None
    Button      = None
    Window      = None

    @abc.abstractmethod
    def set_brush(self, br_type, brush): ...


class StyleOptionHeader(abc.ABC, metaclass = ABCMetaSlotted):
    palette: Palette


ForegroundRole = None
BackgroundRole = None


class Separator(abc.ABC, metaclass = ABCMetaSlotted): ...


def init(style = '') -> Application:           raise NotImplementedError
def to_clipboard(text: str, **kwargs):         raise NotImplementedError
def from_clipboard(**kwargs) -> str:           raise NotImplementedError
def separator(horizontal = True) -> Separator: raise NotImplementedError
def is_ui_thread() -> bool:                    raise NotImplementedError
