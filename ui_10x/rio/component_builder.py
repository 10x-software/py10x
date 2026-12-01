from __future__ import annotations

import asyncio
import inspect
import operator
import types
import weakref
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial, reduce
from typing import TYPE_CHECKING

from core_10x.exec_control import BTP, INTERACTIVE
from core_10x.named_constant import Enum, NamedConstant
from core_10x.traitable import Traitable

import rio
import ui_10x.platform_interface as i
from rio.observables.observable_property import AttributeBinding
from ui_10x.rio.style_sheet import StyleSheet

if TYPE_CHECKING:
    from collections.abc import Callable

    from core_10x.rc import RC
    from core_10x.ts_store import TsStore
    from py10x_kernel import BTraitableProcessor


@dataclass
class UserSessionContext:
    traitable_store: TsStore            = None
    interactive: BTraitableProcessor    = None
    authenticated: bool                 = False

    def begin_using(self):
        if self.traitable_store:
            self.traitable_store.begin_using()

        if not self.interactive:
            self.interactive = INTERACTIVE()
            print('interactive in', BTP.current(), self.interactive)

        self.interactive.begin_using()

    def end_using(self):
        self.interactive.end_using()
        if self.traitable_store:
            self.traitable_store.end_using()

    def __enter__(self):
        return self.begin_using()

    def __exit__(self, *args):
        self.end_using()


CURRENT_SESSION: rio.Session | None = None
# One asyncio loop for the process; set on ``session_context`` entry.
# Sessions are per-user — captured on each ``BoundSignal.connect``, not here.
UI_LOOP: asyncio.AbstractEventLoop | None = None


@contextmanager
def session_context(session: rio.Session):
    global CURRENT_SESSION, UI_LOOP
    if CURRENT_SESSION is session:
        yield
    else:
        assert CURRENT_SESSION is None, 'Must exit from session context first! Are you using async calls in session context?'
        CURRENT_SESSION = session
        UI_LOOP         = asyncio.get_running_loop()
        try:
            user_session = session[UserSessionContext]
        except Exception:  # noqa:BLE001 - TODO better handling?
            user_session = None

        if user_session:
            user_session.begin_using()
        try:
            yield
        finally:
            if user_session:
                user_session.end_using()
            CURRENT_SESSION = None


class ConnectionType(NamedConstant):
    @staticmethod
    def _dispatch_direct(session: rio.Session, handler: Callable[[...], None], *args) -> None:
        with session_context(session):
            handler(*args)

    @staticmethod
    def _dispatch_queued(session: rio.Session, handler: Callable[[...], None], *args) -> None:
        async def run(s = session, h = handler, a = args):
            ConnectionType._dispatch_direct(s, h, *a)
            await s._refresh()

        session.create_task(run())

    DIRECT = _dispatch_direct
    QUEUED = _dispatch_queued


class BoundSignal(i.BoundSignal):
    """Per-instance signal; ``instance.SIGNAL`` from ``signal_decl``.

    ``connect`` requires ``session_context`` so a Qt-style ``connect`` cannot
    appear to succeed while unbound. The session is stored by weakref for
    off-thread emit (``UxAsync`` timers). Off-thread hops use process-wide
    ``UI_LOOP``.
    """

    __slots__ = ('handlers',)

    def __init__(self):
        self.handlers: set[tuple[weakref.ref, Callable[[...], None], ConnectionType]] = set()

    def connect(self, handler: Callable[[...], None], type: ConnectionType = ConnectionType.QUEUED) -> bool:
        assert CURRENT_SESSION, 'Connect must be called in session context'
        self.handlers.add((weakref.ref(CURRENT_SESSION), handler, type))
        return True

    def emit(self, *args) -> None:
        def _emit(handlers = self.handlers, a = args):
            for session_ref, handler, conn in handlers:
                if session := session_ref():
                    conn.value(session, handler, *a)

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            if UI_LOOP and not UI_LOOP.is_closed():
                UI_LOOP.call_soon_threadsafe(_emit)
        else:
            _emit()


class MouseEvent(i.MouseEvent):
    __slots__ = ('event',)

    def __init__(self, event: rio.PointerEvent):
        self.event = event

    def is_left_button(self) -> bool:
        return self.event.button == 'left'

    def is_right_button(self) -> bool:
        return self.event.button == 'right'


class FontMetrics(i.FontMetrics):
    __slots__ = ('_widget',)

    def __init__(self, w: Widget):
        self._widget = w

    def average_char_width(self) -> float:
        session = ComponentBuilder.current_session()
        assert session, 'Font metrics must be read in session context'
        # Callers multiply a character count from a Ui hint by this to get *pixels*, which
        # ComponentBuilder.build then divides by `pixels_per_font_height`. A proportional
        # font averages roughly half its height per character.
        return 0.5 * session.pixels_per_font_height

    def height(self) -> float:
        session = ComponentBuilder.current_session()
        assert session, 'Font metrics must be read in session context'
        # One text line is one font height -- rio's own definition of the unit, so `build`
        # dividing by `pixels_per_font_height` turns N lines into exactly N font heights.
        return float(session.pixels_per_font_height)


class SizePolicy(Enum):
    MINIMUM_EXPANDING   = ()
    PREFERRED           = ()


class TEXT_ALIGN(NamedConstant):
    s_vertical  = 0xF << 4

    LEFT        = 1
    CENTER      = 6
    RIGHT       = 11
    TOP         = LEFT << 4
    V_CENTER    = CENTER << 4
    BOTTOM      = RIGHT << 4

    @classmethod
    def from_str(cls, s: str) -> TEXT_ALIGN:
        return super().from_str(s.upper())  # type: ignore[return-value]

    def rio_attr(self) -> str:
        return 'align_y' if self.value & self.s_vertical else 'align_x'

    def rio_value(self) -> float:
        return ((self.value >> 4 if self.value & self.s_vertical else self.value) - 1) / 10


class DynamicComponent(rio.Component):
    builder: ComponentBuilder | None = None

    def __post_init__(self):
        self.key = f'dc_{id(self.builder)}'

    def build(self) -> rio.Component:
        builder = self.builder
        assert builder, 'DynamicComponent has no builder'
        with session_context(self.session):
            built = builder.build()
            if not builder.component:
                builder.component = self
            else:
                assert builder.component is self, 'DynamicComponent reused!'
            #-- as rio's reconciliation: a build of the same type and key updates the rendered component, which stays; else it replaces it
            rendered = builder.subcomponent
            if type(rendered) is not type(built) or rendered.key != built.key:
                builder.subcomponent = built
            return built


class ComponentBuilder:
    """Builds a Rio component from the widget's props, `_kwargs`, anew on every (re)build.

    Once built, a prop's value is the rendered component's: the user (typing, selecting, dragging) or the component
    itself may change it. `self[k]` reads that value, else `_kwargs[k]`; `self[k] = v` writes both. So the rendered
    component holds the last write from either side, and `build` copies its changed props back into `_kwargs`: else
    the rebuild, passing `_kwargs` anew, would revert them.

    Widget code reads and writes props through `self[k]` only:
    - Never write `self._kwargs[k]`: the rendered component misses it, and `build` may overwrite it with its value.
    - Never mutate in place a value read through `self[k]`: once built, it is the rendered component's, and rio sees
      no change. Assign a new one: `self[k] = [*self[k], x]`.
    The children of a multi-child widget are builders, not a prop: use `get_children()` (mutable in place, then
    `force_update()`), `set_children()` and `add_children()`.
    """

    __slots__                               = ('__weakref__', '_kwargs', 'component', 'subcomponent')

    s_component_class: type[rio.Component]  = None
    s_forced_kwargs                         = {}
    s_default_kwargs                        = {}
    s_children_attr                         = 'children'
    s_single_child                          = False
    s_pass_children_in_kwargs               = False
    s_size_adjustments                      = (
        'min_width',
        'min_height',
        'max_width',
        'max_height',
        'margin_left',
        'margin_top',
        'margin_right',
        'margin_bottom',
        'margin_x',
        'margin_y',
        'margin',
    )
    s_layout_attrs                          = ('grow_x', 'grow_y', 'align_x', 'align_y')

    @staticmethod
    def current_session():
        return CURRENT_SESSION

    def _get_children(self) -> list:
        children = self.get_children()
        if self.s_single_child and children is None:
            return []
        return [children] if self.s_single_child else children

    def get_children(self):
        return self._kwargs[self.s_children_attr]

    def set_children(self, children):
        if self.s_single_child:  #-- a prop, e.g. LineEdit's text
            self[self.s_children_attr] = children
        else:
            self._kwargs[self.s_children_attr] = children
        self.force_update()

    def child_count(self):
        return len(self.get_children())

    def _set_children(self, children):
        if self.s_single_child and not children:
            self.set_children(None)
        else:
            assert not self.s_single_child or len(children) == 1
            self.set_children(children[0] if self.s_single_child else children)

    def _make_kwargs(self, **kwargs):
        defaults = {kw: value(self, kwargs) if callable(value) else value for kw, value in self.s_default_kwargs.items()}
        return defaults | kwargs | self.s_forced_kwargs | {'key': id(self)}

    def __init__(self, *children, **kwargs):
        assert self.s_component_class, f'{self.__class__.__name__}: has no s_component_class'
        self._kwargs        = self._make_kwargs(**kwargs)
        self.component      = None
        self.subcomponent   = None
        kw_kids             = self._kwargs.get(self.s_children_attr)
        if self.s_single_child:
            self._set_children(children or [kw_kids])
        else:
            self._set_children([])
            self.add_children(*children)
            if kw_kids is not None:
                self.add_children(*kw_kids)

    def add_children(self, *children):
        existing_children = set(self._get_children())
        if self.s_single_child:
            new_children = [child for child in children if child is not None and child not in existing_children]
            if new_children:
                assert not existing_children
                self._set_children(new_children)
        else:
            self.get_children().extend(child for child in children if child is not None and child not in existing_children)
        self.force_update()

    def with_children(self, *args):
        if not args:
            return self
        return self.__class__(*args, **self._kwargs)

    def _build_children(self):
        return [child() if isinstance(child, ComponentBuilder) else child for child in self._get_children() if child is not None]

    @classmethod
    def create_component(cls, *children, **kwargs) -> rio.Component | None:
        if cls.s_component_class:
            if cls.s_pass_children_in_kwargs:
                # noinspection PyAugmentAssignment
                kwargs      = kwargs | {'children': list(children)}
                children    = ()
            return cls.s_component_class(*children, **kwargs)
        return None

    def _rendered(self) -> rio.Component | None:
        """The component built from `_kwargs`; None before the first build, or while it renders as its single child."""
        rendered = self.subcomponent
        return rendered if isinstance(rendered, self.s_component_class) else None

    def _holds_builders(self, item) -> bool:
        """Whether `item` holds child builders, which the rendered component holds built."""
        return item == self.s_children_attr and not self.s_single_child

    def _holds_as_is(self, item) -> bool:
        """Whether the rendered component holds prop `item` as `_kwargs` does: not built, nor a size in rem."""
        return not self._holds_builders(item) and item not in self.s_size_adjustments

    @classmethod
    def _to_rio(cls, item, value, session: rio.Session):
        return value / session.pixels_per_font_height if item in cls.s_size_adjustments else value  #-- sizes are px, as in Qt

    def _keep_rendered_changes(self):
        rendered = self._rendered()
        if rendered is None:
            return
        #-- props assigned since creation: by the user or the component, or by self[k] = v, which wrote the same to _kwargs
        for item in self._kwargs.keys() & rendered._properties_assigned_after_creation_:
            if self._holds_as_is(item):
                value               = vars(rendered)[item]  #-- not getattr: rio would rebuild the widget whenever the prop changes
                self._kwargs[item]  = value.get_value() if isinstance(value, AttributeBinding) else value

    def build(self) -> rio.Component | None:
        self._keep_rendered_changes()
        session         = self.current_session()
        kwargs          = {k: self._to_rio(k, v, session) for k, v in self._kwargs.items() if k != self.s_children_attr}
        children: list  = self._build_children()
        return self.create_component(*children, **kwargs)

    def __call__(self) -> rio.Component:
        kw = {k: self[k] for k in self.s_layout_attrs if k in self}
        return DynamicComponent(builder = self, **kw) if not self.component else self.component

    def __getitem__(self, item):
        rendered = self._rendered()
        if rendered is not None and self._holds_as_is(item) and hasattr(rendered, item):
            return getattr(rendered, item)
        return self._kwargs[item]

    def __contains__(self, item):
        return item in self._kwargs

    @classmethod
    def _not_supported(cls, message = 'not supported', item = None):
        item = item or inspect.stack()[1].function
        print(f'{cls.__name__}.{item}: - {message}')

    def __setitem__(self, item, value):
        if item != self.s_children_attr and not hasattr(self.s_component_class, item):
            self._not_supported(item = item)
            return

        rendered = self._rendered()
        if rendered is not None and not self._holds_builders(item) and hasattr(rendered, item):
            setattr(rendered, item, self._to_rio(item, value, rendered.session))
        self._kwargs[item] = value

    def force_update(self):
        component: rio.Component = self.component
        if component:
            component.force_refresh()

    def setdefault(self, item, default):
        try:
            value = self[item]
        except KeyError:
            value = self[item] = default
        return value

    def get(self, item, default = None):
        try:
            return self[item]
        except KeyError:
            return default

    @staticmethod
    def _without_strong_method_self(callback: Callable[[...], None]) -> Callable[[...], None]:
        """Avoid session-long leaks: Rio keeps widgets (and their on_* handlers) alive.

        A bound method in a handler pins ``__self__`` (editors, stockers, Traitables).
        When panes/dialogs are replaced but the session still holds the old widget
        tree, that becomes a production memory leak. WeakMethod keeps refresh/click
        working while the controller lives; after it is dropped the handler no-ops.

        Used by all ``clicked_connect`` / signal wiring that goes through
        ``callback()`` (including ``ux_push_button``).
        """
        method = callback.func if isinstance(callback, partial) and isinstance(callback.func, types.MethodType) else callback
        if not isinstance(method, types.MethodType):
            return callback
        try:
            wm = weakref.WeakMethod(method)
        except TypeError:
            # __self__ not weak-referenceable (should be rare after ComponentBuilder.__weakref__)
            return callback

        if isinstance(callback, partial):
            p_args, p_kwargs = callback.args, callback.keywords or {}

            def call(*args, **kwargs):
                m = wm()
                if m is not None:
                    return m(*p_args, *args, **p_kwargs, **kwargs)
                return None

            return call

        def call(*args, **kwargs):
            m = wm()
            if m is not None:
                return m(*args, **kwargs)
            return None

        return call

    def callback(self, callback):
        callback = self._without_strong_method_self(callback)

        def cb(widget, *args, **kwargs):
            with session_context(widget.subcomponent.session):
                # note - callback must not yield the event loop!
                return callback(*args, **kwargs)

        return types.MethodType(cb, self)


class Widget(ComponentBuilder, i.Widget):
    __slots__                   = ('_layout',)

    s_component_class           = rio.Container
    s_stretch_arg               = 'grow_x'
    s_default_layout_factory    = lambda: FlowLayout()
    s_default_kwargs            = {'grow_y': False, 'align_y': 0}
    s_unwrap_single_child       = True

    def __init_subclass__(cls, **kwargs):
        cls.s_default_layout_factory    = None
        cls.s_default_kwargs            = super().s_default_kwargs | cls.s_default_kwargs

    def __init__(self, *children, **kwargs):
        super().__init__(*children, **kwargs)
        layout_factory  = self.__class__.s_default_layout_factory
        self._layout    = layout_factory() if layout_factory else None

    def __getstate__(self):
        assert getattr(self, '__dict__', self) is self, f'widgets should not have __dict__: {self}'

        def unbind(o):
            if isinstance(o, types.MethodType) and o.__self__:
                if isinstance((s := o.__self__), Traitable):
                    return '__rebind_traitable__', type(s), s.id(), o.__func__
                if o.__self__ is self:
                    return '__rebind_self__', o.__func__
                raise RuntimeError(f'cannot handle bound method {o}')
            return o

        def slot_set(c):
            slots = getattr(c, '__slots__', ())
            return {slots} if isinstance(slots, str) else set(slots)

        all_slots = reduce(operator.or_, (slot_set(base) for base in self.__class__.__mro__), set())
        return {k: unbind(getattr(self, k)) for k in all_slots}

    def __setstate__(self, state):
        for k, v in state.items():
            if isinstance(v, tuple):
                if v[0] == '__rebind_traitable__':
                    t_class, t_id, func = v[1:]
                    v                   = func.__get__(t_class(t_id))
                elif v[0] == '__rebind_self__':
                    v = v[1].__get__(self)
            setattr(self, k, v)

    def set_layout(self, layout: i.Layout):
        self._layout = layout

    def _build_children(self):
        return [self._layout.with_children(*self._get_children()).build()] if self._layout else super()._build_children()

    def set_stretch(self, stretch):
        assert stretch in (0, 1), 'Only stretch of 0 or 1 is currently supported'
        self[self.s_stretch_arg] = bool(stretch)

    def apply_style_sheet(self, style: dict) -> RC:
        style = dict(style)
        if text_align := TEXT_ALIGN.from_str(style.pop('text-align', '')):
            self[text_align.rio_attr()] = text_align.rio_value()
        if hasattr(self.s_component_class, 'text_style'):
            ss                  = StyleSheet()
            rc                  = ss.set_values(sheet = style)
            self['text_style']  = ss.text_style or None
            return rc
        if hasattr(self.s_component_class, 'fill') and (color := style.pop('color', None)):
            self['fill'] = StyleSheet.parse_color(color)
        return StyleSheet.rc(style)

    def set_style_sheet(self, sh: str):
        from ui_10x.utils import UxStyleSheet  # TODO: circular import

        rc = self.apply_style_sheet(UxStyleSheet.loads(sh))
        if not rc:
            print(f'{self.__class__.__name__}.set_style_sheet: \n{rc.error()}')

    def set_minimum_height(self, height: int):
        self['min_height'] = height

    def set_minimum_width(self, width: int):
        self['min_width'] = width

    def set_maximum_width(self, width: int):
        self['max_width'] = width

    def set_size_policy(self, x_policy: SizePolicy, y_policy: SizePolicy):
        self['grow_x'] = x_policy == SizePolicy.MINIMUM_EXPANDING
        self['grow_y'] = y_policy == SizePolicy.MINIMUM_EXPANDING

    def set_tool_tip(self, tooltip: str):
        self['tooltip'] = tooltip

    def set_text(self, text: str):
        if self.s_single_child:
            self[self.s_children_attr] = text
            return
        self._not_supported()

    def set_read_only(self, read_only: bool):
        self['is_sensitive'] = not read_only

    def style_sheet(self) -> str:
        from ui_10x.utils import UxStyleSheet  # TODO: circular import

        if hasattr(self.s_component_class, 'text_style'):
            ss              = StyleSheet()
            ss.text_style   = self.get('text_style')
            return UxStyleSheet.dumps(ss.sheet)

        self._not_supported()
        return ''

    def set_enabled(self, enabled: bool):
        self['is_sensitive'] = enabled

    def font_metrics(self) -> FontMetrics:
        return FontMetrics(self)

    def set_geometry(self, *args):
        ##TODO
        self._not_supported()

    def width(self) -> int:
        ##TODO
        self._not_supported()
        return 0

    def height(self) -> int:
        ##TODO
        self._not_supported()
        return 0

    def map_to_global(self, point: Point) -> Point:
        ##TODO
        self._not_supported()
        return point

    @classmethod
    def create_component(cls, *children, **kwargs) -> rio.Component | None:
        if cls.s_unwrap_single_child and len(children) == 1 and isinstance(first_child := children[0], rio.Component):
            # Wrapper layout attrs (defaults / key) do not apply to the unwrapped child.
            noise       = {'key', 'grow_x', 'grow_y', 'align_x', 'align_y'}
            leftover    = {k: v for k, v in kwargs.items() if k not in noise}
            if leftover:
                cls._not_supported(f'ignored kwargs {leftover}')
            return first_child
        return super().create_component(*children, **kwargs)


class Layout(Widget, i.Layout):
    def add_widget(self, widget: Widget, stretch = None, **kwargs):
        assert not kwargs, f'kwargs not supported: {kwargs}'
        assert widget is not None
        if stretch is not None:
            widget.set_stretch(stretch)
        self.get_children().append(widget)

    def add_layout(self, layout: Layout, stretch = None, **kwargs):
        self.add_widget(layout, stretch = stretch, **kwargs)

    def set_spacing(self, spacing: int):
        assert spacing == 0, 'Only zero is supported'
        self['spacing'] = 0

    def set_contents_margins(self, left, top, right, bottom):
        self['margin_left']     = left
        self['margin_top']      = top
        self['margin_right']    = right
        self['margin_bottom']   = bottom


class FlowLayout(Layout, i.Layout):
    s_component_class = rio.FlowContainer


class Point(i.Point):
    __slots__ = ('_x', '_y')

    def __init__(self, x: int = 0, y: int = 0):
        self._x = x
        self._y = y

    def x(self) -> int:
        return self._x

    def y(self) -> int:
        return self._y
