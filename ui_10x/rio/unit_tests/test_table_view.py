"""Smoke tests for minimal Rio TableView (guess_word Phase 1)."""

from __future__ import annotations

import asyncio
import gc
import sys

import rio.testing
import rio.testing.browser_client
import ui_10x.platform_interface as i
from core_10x.exec_control import CACHE_ONLY
from core_10x.traitable import RT, T, Traitable, Ui
from ui_10x.rio.component_builder import DynamicComponent
from ui_10x.rio.testlib.browser_helpers import UI_SETTLE_S, wait_for_js_truthy, wait_for_js_value
from ui_10x.rio.widgets.layout import VBoxLayout
from ui_10x.rio.widgets.table import TableView

import rio


class StyledCell(Traitable):
    letter: str = T(Ui(label = 'L'))
    bg: str     = RT(T.HIDDEN, default = 'lightgray')
    fg: str     = RT(T.HIDDEN, default = 'black')

    def letter_style_sheet(self):
        return T.colors(self.bg, self.fg)


def test_table_view_construct_and_render() -> None:
    with CACHE_ONLY():
        rows = [
            StyledCell(letter = 'A', bg = 'darkgreen', fg = 'white'),
            StyledCell(letter = 'B'),
        ]

        table = TableView(rows)
        assert isinstance(table, i.TableView)
        assert table.trait_names == ['letter']
        assert table.header_labels == ['L']
        table.horizontalHeader().setStretchLastSection(False)

        text, sh = table._cell_text_and_style(rows[0], 'letter')
        assert text == 'A'
        assert 'darkgreen' in sh
        assert 'white' in sh

        rows[1].letter  = 'Z'
        rows[1].bg      = 'white'
        rows[1].fg      = 'black'
        table.render_traitable(1, None)
        text2, sh2 = table._cell_text_and_style(table.entities[1], 'letter')
        assert text2 == 'Z'
        assert 'background-color: white' in sh2

        table.entities.clear()
        del table, rows


async def test_table_view_browser_render_traitable() -> None:
    """Update cells while the table is nested under a host (same as ``rio run``)."""
    with CACHE_ONLY():
        row     = StyledCell(letter = 'X')
        table   = TableView([row])

        def host_factory(_table = table):
            class Host(rio.Component):
                def build(self) -> rio.Component:
                    return _table()

            return Host()

        try:
            async with rio.testing.BrowserClient(host_factory) as test_client:
                await asyncio.sleep(UI_SETTLE_S)
                await wait_for_js_truthy(
                    test_client,
                    """(() => {
                        const texts = [...document.querySelectorAll('.rio-text')]
                            .map(el => el.children[0]?.innerText || '');
                        return texts.includes('X') && texts.includes('L');
                    })()""",
                )

                row.letter  = 'Y'
                row.bg      = 'darkgreen'
                row.fg      = 'white'
                table.render_traitable(0, None)
                await test_client.wait_for_refresh()
                await asyncio.sleep(UI_SETTLE_S)

                await wait_for_js_truthy(
                    test_client,
                    """(() => {
                        const texts = [...document.querySelectorAll('.rio-text')]
                            .map(el => el.children[0]?.innerText || '');
                        return texts.includes('Y') && !texts.includes('X');
                    })()""",
                )
        finally:
            table.entities.clear()
            table.component     = None
            table.subcomponent  = None
            del table, row
            gc.collect()


_GRID_WIDTHS = "[...document.querySelectorAll('.rio-grid')].map(e => Math.round(e.getBoundingClientRect().width))"


async def test_table_view_fit_to_content() -> None:
    """A table fills its pane, unless fitted to its content, before it is shown or after."""
    with CACHE_ONLY():
        tables  = [TableView([StyledCell(letter = letter)]) for letter in 'XX']
        tables[1].fit_to_content()
        box     = VBoxLayout()
        for table in tables:
            box.add_widget(table)
        try:
            async with rio.testing.BrowserClient(lambda _box = box: DynamicComponent(_box)) as client:
                await asyncio.sleep(UI_SETTLE_S)
                stretched, fitted = await client.execute_js(_GRID_WIDTHS)
                assert stretched > 0.9 * await client.execute_js('window.innerWidth')
                assert fitted < 0.2 * stretched

                tables[0].fit_to_content()
                await client.wait_for_refresh()
                await wait_for_js_value(client, f'({_GRID_WIDTHS}).join()', f'{fitted},{fitted}')
        finally:
            for table in tables:
                table.entities.clear()
                table.component     = None
                table.subcomponent  = None
            del table, tables, box
            gc.collect()


_SELECTED = """[...document.querySelectorAll('.rio-rectangle')]
    .filter(e => getComputedStyle(e).backgroundColor === 'rgb(173, 216, 230)').map(e => e.innerText.trim()).join()"""  # lightblue


async def test_table_view_selection() -> None:
    """A pressed row is selected, alone; pressed again, no row is."""
    with CACHE_ONLY():
        rows        = [StyledCell(letter = letter) for letter in 'XY']
        table       = TableView(rows)
        selected    = []
        table.selection_changed_connect(selected.append)
        try:
            async with rio.testing.BrowserClient(lambda _table = table: DynamicComponent(_table)) as client:
                await asyncio.sleep(UI_SETTLE_S)
                for letter, highlighted in (('X', 'X'), ('Y', 'Y'), ('Y', '')):
                    await client.playwright_page.locator('.rio-pointer-event-listener', has_text = letter).click()
                    await wait_for_js_value(client, _SELECTED, highlighted)
            assert selected == [*rows, None]
        finally:
            table.entities.clear()
            table.component     = None
            table.subcomponent  = None
            selected.clear()
            del table, rows
            gc.collect()


async def test_selection_changed_connect_after_build() -> None:
    """The grid is already up: connect must install the click handler, and a rebuild must leave it there."""
    with CACHE_ONLY():
        row     = StyledCell(letter = 'X')
        table   = TableView([row])
        try:
            async with rio.testing.DummyClient(lambda: DynamicComponent(table)) as client:
                grid = table.subcomponent
                assert grid.on_row_press is None
                table.selection_changed_connect(lambda _entity: None)
                assert grid.on_row_press is not None
                table.force_update()
                await client.wait_for_refresh()
                assert table.subcomponent.on_row_press is not None
        finally:
            table.entities.clear()
            table.component     = None
            table.subcomponent  = None


async def test_table_view_selection_after_show() -> None:
    """Connecting once the table is on screen still selects the pressed row."""
    with CACHE_ONLY():
        rows        = [StyledCell(letter = letter) for letter in 'XY']
        table       = TableView(rows)
        selected    = []
        try:
            async with rio.testing.BrowserClient(lambda _table = table: DynamicComponent(_table)) as client:
                await asyncio.sleep(UI_SETTLE_S)
                table.selection_changed_connect(selected.append)
                await client.wait_for_refresh()
                await client.playwright_page.locator('.rio-pointer-event-listener', has_text = 'X').click()
                await wait_for_js_value(client, _SELECTED, 'X')
            assert selected == [rows[0]]
        finally:
            table.entities.clear()
            table.component     = None
            table.subcomponent  = None
            selected.clear()
            del table, rows
            gc.collect()


def test_table_view_dispatcher_rio() -> None:
    """``ui_10x.table_view`` follows the Rio impl and must not pull table_header_view."""
    for mod in list(sys.modules):
        if mod == 'ui_10x.table_view' or mod.startswith('ui_10x.qt6.table_view'):
            del sys.modules[mod]
    sys.modules.pop('ui_10x.table_header_view', None)

    import ui_10x.table_view as tv

    assert tv.TableView is TableView
    assert 'ui_10x.table_header_view' not in sys.modules
    assert 'ui_10x.qt6.table_view' not in sys.modules
