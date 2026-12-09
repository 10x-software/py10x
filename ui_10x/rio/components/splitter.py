from __future__ import annotations

import dataclasses
import typing as t

import rio


@dataclasses.dataclass(frozen = True)
class _OnDrag:
    """A handle's drag callback, equal to its previous build's. Every drag step rebuilds the splitter, and a new lambda
    would compare unequal: rio would send the handle again, and the browser, given its drag flags again, drops the drag
    under way, so only the drag's first step would count."""
    splitter: Splitter
    index: int

    def __call__(self, event: rio.PointerMoveEvent) -> None:
        self.splitter.on_drag(self.index, event)


@dataclasses.dataclass(frozen = True)
class _OnSize:
    """A pane's size callback, equal to its previous build's, as _OnDrag."""
    splitter: Splitter
    index: int

    def __call__(self, size: float) -> None:
        self.splitter.on_pane_size(self.index, size)


class _Measured(rio.Component):
    """A pane that tells its size along the split, margins included."""
    content: rio.Component
    horizontal: bool
    on_size: rio.EventHandler[[float]]

    def build(self) -> rio.Component:
        return self.content

    @rio.event.on_resize
    def _on_resize(self, event: rio.event.ComponentResizeEvent) -> None:
        self.on_size(event.width if self.horizontal else event.height)


class Splitter(rio.Component):
    """
    A custom Rio component that arranges children horizontally like a Row,
    or vertically as a column with draggable splitters between them for resizing.
    """

    # Props
    children: list[rio.Component]                                   = []
    direction: t.Literal['horizontal', 'vertical']                  = 'vertical'
    handle_size: float                                              = 0.25  # Width of the *visible* splitter bar
    # 0.25rem (≈4px) is too thin to grab, and the listener only watches its child's box.
    handle_hit_size: float                                          = 0.75
    min_size_percent: float                                         = 10.0  # Minimum width for each child (%)
    # A pane of proportion 0 takes its content's size, until a drag makes it a proportion as the rest.
    child_proportions: t.Literal['homogeneous'] | t.Sequence[float] = 'homogeneous'
    _natural_sizes: dict[int, float]                                = {}    # panes of proportion 0, as rendered
    _component_width: float                                         = 0.0
    _component_height: float                                        = 0.0

    def __post_init__(self):
        if not isinstance(self.child_proportions, (list, tuple)):
            num_children            = len(self.children)
            self.child_proportions  = [1.0] * num_children if num_children else []
        else:
            assert len(self.child_proportions) == len(self.children)
            assert all(p >= 0 for p in self.child_proportions), 'Proportions must be non-negative'
            self.child_proportions = list(self.child_proportions)

    def on_drag(self, index: int, event: rio.PointerMoveEvent) -> None:
        """
        Handle drag events on the splitter at the given index.
        Adjusts the proportions of the two adjacent children.
        """
        horizontal = self.direction == 'horizontal'
        if not all(self.child_proportions):
            sizes = self._pane_sizes()
            if not sizes:
                return
            self.child_proportions = sizes

        # Convert drag movement to a proportion change: of the size the panes share, so the handle follows the pointer
        total_proportion    = sum(self.child_proportions)
        relative_size       = event.relative_x if horizontal else event.relative_y
        delta_proportion    = (relative_size / self._available()) * total_proportion

        # Adjust the proportions of the left and right children
        prev_index = index
        next_index = index + 1

        # Calculate current sizes as percentages to check minimum constraints
        current_sizes   = [(p / total_proportion * 100.0) for p in self.child_proportions]
        new_left_size   = current_sizes[prev_index] + (delta_proportion / total_proportion * 100.0)
        new_right_size  = current_sizes[next_index] - (delta_proportion / total_proportion * 100.0)

        # Check minimum size constraints
        if new_left_size >= self.min_size_percent and new_right_size >= self.min_size_percent:
            self.child_proportions[prev_index] += delta_proportion
            self.child_proportions[next_index] -= delta_proportion
            # Ensure proportions don't go negative
            self.child_proportions[prev_index] = max(0.0, self.child_proportions[prev_index])
            self.child_proportions[next_index] = max(0.0, self.child_proportions[next_index])

        self.child_proportions = self.child_proportions  # force refresh

    def on_pane_size(self, index: int, size: float) -> None:
        if self._natural_sizes.get(index) != size:
            self._natural_sizes = self._natural_sizes | {index: size}

    def _available(self) -> float:
        """The size the panes of a proportion share along the split: the handles are fixed and sit outside the split, and so
        do the panes of proportion 0, so their size comes off the top, and so do the panes' margins (margin = 1 on each
        side). Not positive until the first on_resize."""
        measured    = self._component_width if self.direction == 'horizontal' else self._component_height
        handles     = max(len(self.children) - 1, 0) * max(self.handle_size, self.handle_hit_size)
        natural     = sum(self._natural_sizes.get(i, 0.0) for i, p in enumerate(self.child_proportions) if not p)
        return measured - handles - natural - 2 * sum(1 for p in self.child_proportions if p)

    def _pane_sizes(self) -> list[float]:
        """Each pane's size along the split, margins excluded. Empty until the splitter and its panes of proportion 0 are
        measured."""
        proportions = self.child_proportions
        available   = self._available()
        if available <= 0 or any(not p and i not in self._natural_sizes for i, p in enumerate(proportions)):
            return []
        total = sum(proportions)
        return [available * p / total if p else self._natural_sizes[i] - 2 for i, p in enumerate(proportions)]

    def build(self) -> rio.Component:
        if not self.children:
            return rio.Rectangle()

        # Panes and handles are plain siblings with explicit sizes, not Stack-wrapped children
        # under the container's `proportions=`: a Stack pins its children to min-content, so
        # proportions could never grow a pane past its natural width, and `proportions` has no
        # way to express a fixed-size handle — at proportion 0 rio's max(natural / proportion)
        # min-size pass divides by zero, and the resulting `Infinitypx` is dropped by the CSS
        # parser, silently costing the container its content-derived minimum.
        horizontal  = self.direction == 'horizontal'
        size_attr   = 'min_width' if horizontal else 'min_height'
        hit_size    = max(self.handle_size, self.handle_hit_size)

        # Empty until measured; panes grow evenly until then.
        pane_sizes = self._pane_sizes()

        components: list[rio.Component] = []
        for i, child in enumerate(self.children):
            if not self.child_proportions[i]:
                pane = _Measured(
                    rio.Rectangle(
                        content = rio.ScrollContainer(
                            content     = child,
                            scroll_x    = 'never' if horizontal else 'auto',
                            scroll_y    = 'auto' if horizontal else 'never',
                        ),
                        grow_x  = not horizontal,
                        grow_y  = horizontal,
                        margin  = 1,
                    ),
                    horizontal  = horizontal,
                    on_size     = _OnSize(self, i),
                    grow_x      = not horizontal,
                    grow_y      = horizontal,
                )
            else:
                pane = rio.Rectangle(
                    content = rio.ScrollContainer(content = child),
                    # Growing on top of an exact share would let a pane with wide content steal its
                    # neighbor's space, so grow along the split axis only while sizes are unknown.
                    # Across the other axis always, so panes fill height the dialog gains.
                    grow_x  = (not pane_sizes) if horizontal else True,
                    grow_y  = True if horizontal else (not pane_sizes),
                    margin  = 1,  # counted in _available()
                    **({size_attr: pane_sizes[i]} if pane_sizes else {}),
                )
            components.append(pane)

            if i < len(self.children) - 1:
                handle = rio.PointerEventListener(
                    content         = rio.Stack(
                        # PointerEventListener's hit region is exactly its child's rendered box,
                        # so the grabbable area is this invisible one, not the thin bar over it.
                        rio.Rectangle(
                            **{size_attr: hit_size},
                            fill    = rio.Color.TRANSPARENT,
                            cursor  = 'move',
                        ),
                        rio.Rectangle(
                            **{size_attr: self.handle_size},
                            fill    = rio.Color.from_hex('#808080'),
                            align_x = 0.5 if horizontal else None,
                            align_y = None if horizontal else 0.5,
                        ),
                    ),
                    on_drag_move    = _OnDrag(self, i),
                )
                components.append(handle)

        container = rio.Row if horizontal else rio.Column
        # The panes' sizes come from the splitter's, so they must not set it: else it could only grow, as the window or a
        # pane of proportion 0 does, never shrink back. Until a rebuild sizes them anew, the panes may overflow it.
        return rio.ScrollContainer(
            container(*components, spacing = 0),
            scroll_x    = 'auto' if horizontal else 'never',
            scroll_y    = 'never' if horizontal else 'auto',
        )

    @rio.event.on_resize
    def _on_resize(self, event: rio.event.ComponentResizeEvent) -> None:
        self._component_width   = event.width
        self._component_height  = event.height
