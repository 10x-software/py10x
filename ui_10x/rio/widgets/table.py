"""Minimal Rio TableView: a spreadsheet-like grid of styled cells, with a flat header and row numbers (Phase 1).

Supports the guess_word surface: construct from entities, horizontalHeader stub,
and render_traitable. Does not import table_header_view / StandardItemModel.
"""

from __future__ import annotations

import inspect
from typing import TYPE_CHECKING

from core_10x.traitable import Traitable

import rio
import ui_10x.platform_interface as i
from ui_10x.rio.component_builder import Widget
from ui_10x.rio.style_sheet import StyleSheet
from ui_10x.traitable_view import TraitableView

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

# One cell: (display_text, background_color, foreground_color)
_Cell   = tuple[str, str, str]
_Row    = tuple[_Cell, ...]

_HEADING    = ('whitesmoke', 'dimgray')                     # background and foreground of the header and the row numbers
_LINE       = 1 / 16                                        # 1px, in rem
_JUSTIFY    = {-1: 'left', 0: 'center', 1: 'right'}         # by Ui's align_h


class _HorizontalHeader(i.HorizontalHeader):
    """Qt-compatible stub; stretch/resize are no-ops until Phase 2."""

    def setStretchLastSection(self, _stretch: bool) -> None:  # noqa: N802 — Qt API
        pass

    def set_stretch_last_section(self, stretch: bool) -> None:
        self.setStretchLastSection(stretch)


def _flat_columns(header: dict) -> list[tuple[str, str]]:
    """Leaf columns only: (trait_name, label). Nested headers are Phase 2."""
    cols: list[tuple[str, str]] = []
    for name, label_or_subtree in header.items():
        if isinstance(label_or_subtree, str):
            cols.append((name, label_or_subtree))
    return cols


def _loads_sheet(sheet: str) -> dict[str, str]:
    """Local CSS parse — avoid importing ui_10x.utils (circular via platform)."""
    res: dict[str, str] = {}
    for pair in (sheet or '').split(';'):
        pair = pair.strip()
        if not pair:
            continue
        name_value = pair.split(':', 1)
        if len(name_value) == 2:
            res[name_value[0].strip()] = name_value[1].strip()
    return res


def _cell_component(text: str, bg: str, fg: str, justify: str, grow_x: bool = True) -> rio.Component:
    content = rio.Text(
        text,
        justify     = justify,
        selectable  = False,
        fill        = StyleSheet.parse_color(fg),
        font_size   = 0.85,
        margin_x    = 0.5,
        align_y     = 0.5,
    )
    return rio.Rectangle(
        content     = content,
        fill        = StyleSheet.parse_color(bg),
        min_width   = 2.2,
        min_height  = 1.4,
        grow_x      = grow_x,
    )


def _heading_component(text: str, justify: str = 'center', grow_x: bool = True) -> rio.Component:
    return _cell_component(text, *_HEADING, justify, grow_x = grow_x)


class TraitableTableGrid(rio.Component):
    """Rio state-driven grid. Assign ``rows`` / ``rev`` to refresh in-session."""

    rev: int                            = 0
    headers: tuple[str, ...]            = ()
    rows: tuple[_Row, ...]              = ()
    justify: tuple[str, ...]            = ()    # by column
    on_row_press: rio.EventHandler[int] = None

    def _row(self, row: int, cells: _Row) -> list[rio.Component]:
        components = [
            _heading_component(str(row + 1), 'right', grow_x = False),
            *(_cell_component(*cell, justify) for cell, justify in zip(cells, self.justify, strict = True)),
        ]
        if not self.on_row_press:
            return components
        return [rio.PointerEventListener(c, on_press = lambda _event: self.on_row_press(row), grow_x = c.grow_x) for c in components]

    def build(self) -> rio.Component:
        if not self.headers:
            return rio.Text('(no columns)', italic = True)
        grid = rio.Grid(
            [_heading_component('', grow_x = False), *(_heading_component(h) for h in self.headers)],
            *(self._row(r, cells) for r, cells in enumerate(self.rows)),
            row_spacing     = _LINE,
            column_spacing  = _LINE,
            margin          = _LINE,
            key             = f'grid_{self.rev}',
        )
        # The lines are this background, seen between the cells.
        return rio.Rectangle(content = grid, fill = StyleSheet.parse_color('silver'), grow_x = True)


class TableView(Widget, i.TableView):
    """Rio stand-in for Qt ``QTableView`` + Traitable Model (Phase 1)."""

    __slots__               = ('_hv', '_rev', '_selected_row', '_selection_callback', 'entities', 'header_labels', 'trait_names', 'view')
    # Outer shell only; real UI is TraitableTableGrid (see build).
    s_component_class       = rio.Column
    s_unwrap_single_child   = True
    s_default_kwargs        = {'grow_x': True, 'grow_y': True, 'align_y': 0}

    def __init__(self, entities_or_class, view: TraitableView | None = None):
        assert entities_or_class, 'first arg must not be empty'

        if inspect.isclass(entities_or_class):
            assert issubclass(entities_or_class, Traitable), 'first arg is a class, but not a subclass of Traitable'
            proto           = entities_or_class
            entities: list  = []
        else:
            entities    = list(entities_or_class) if not isinstance(entities_or_class, list) else entities_or_class
            proto       = entities[0].__class__

        if not view:
            view = TraitableView.default(proto)

        columns                     = _flat_columns(view.header)
        self.view                   = view
        self.entities               = entities
        self.trait_names            = [name for name, _ in columns]
        self.header_labels          = [label for _, label in columns]
        self._hv                    = _HorizontalHeader()
        self._rev                   = 0
        self._selected_row          = None
        self._selection_callback    = None
        super().__init__()

    def horizontalHeader(self) -> _HorizontalHeader:  # noqa: N802 — Qt API
        return self._hv

    def _cell_text_and_style(self, entity: Traitable, trait_name: str) -> tuple[str, str]:
        trait = entity.__class__.trait(trait_name)
        if not trait:
            return '', ''
        value   = entity.get_trait_value(trait)
        text    = trait.to_str(value) if value is not None else ''
        sh      = entity.get_style_sheet(trait) or ''
        return text, sh

    def _snapshot_rows(self) -> tuple[_Row, ...]:
        rows: list[_Row] = []
        for row, entity in enumerate(self.entities):
            selected            = row == self._selected_row
            cells: list[_Cell]  = []
            for name in self.trait_names:
                text, sh    = self._cell_text_and_style(entity, name)
                data        = _loads_sheet(sh)
                cells.append(
                    (
                        text,
                        'lightblue' if selected else data.get('background-color') or 'white',
                        data.get('color') or 'black',
                    )
                )
            rows.append(tuple(cells))
        return tuple(rows)

    def _ensure_grid(self) -> TraitableTableGrid:
        grid = self.subcomponent
        if grid is None:
            grid                = TraitableTableGrid(
                rev     = self._rev,
                headers = tuple(self.header_labels),
                rows    = self._snapshot_rows(),
                justify = tuple(_JUSTIFY[self.view.ui_hint(name).param('align_h', -1)] for name in self.trait_names),
                key     = f'table_grid_{id(self)}',
            )
            self.subcomponent   = grid
        return grid

    def _bind_row_press(self, grid: TraitableTableGrid) -> None:
        #-- _row listens only when this is already set, so a connect after build must write the live grid
        grid.on_row_press = self.callback(self._press_row) if self._selection_callback else None

    def build(self) -> rio.Component:
        grid            = self._ensure_grid()
        grid.headers    = tuple(self.header_labels)
        grid.rows       = self._snapshot_rows()
        self._bind_row_press(grid)
        return grid

    def render_traitable(self, row: int, entity: Traitable | None):
        """Refresh one row after an in-place update (guess_word passes entity=None)."""
        if entity is not None and 0 <= row < len(self.entities):
            self.entities[row] = entity
        self._rev += 1
        rows = self._snapshot_rows()
        grid = self.subcomponent
        if grid is not None:
            grid.headers    = tuple(self.header_labels)
            grid.rows       = rows
            grid.rev        = self._rev
            return
        self.force_update()

    def extend_data(self, data: Iterable[Traitable] | Sequence[Traitable]):
        """Append rows and refresh. Phase 2 may add resize-to-contents parity."""
        if data:
            self.entities.extend(data)
            self.render_traitable(-1, None)

    def fit_to_content(self):
        self['align_x'] = 0

    def selection_changed_connect(self, bound_method):
        self._selection_callback = self._without_strong_method_self(bound_method)
        if self.subcomponent is not None:
            self._bind_row_press(self.subcomponent)

    def _press_row(self, row: int):
        self._selected_row = None if row == self._selected_row else row
        self.render_traitable(-1, None)
        self._selection_callback(None if self._selected_row is None else self.entities[row])
