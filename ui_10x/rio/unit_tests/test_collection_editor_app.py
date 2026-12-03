"""Rio counterpart of qt6/unit_tests/test_qt_collection_editor_app.py's UI test: picking a class shows its collection."""

import asyncio

import pytest
import rio.testing.browser_client
from core_10x.code_samples.person import Person
from core_10x.exec_control import BTP, CACHE_ONLY, INTERACTIVE
from core_10x.py_class import PyClass
from ui_10x.apps.collection_editor_app import CEApp
from ui_10x.rio.components import LineEditComponent
from ui_10x.rio.testlib.browser_helpers import (
    COLLECTION_EDITOR_TIMEOUT_MS,
    LIST_ITEMS_COUNT_JS,
    UI_SETTLE_S,
    press_rio_button,
    wait_for_selectable_item_text,
)
from ui_10x.rio.component_builder import DynamicComponent, UserSessionContext, session_context

import rio


@pytest.fixture
def mock_db_ops(monkeypatch):
    with CACHE_ONLY():
        ilya = Person(first_name = 'Ilya', last_name = 'Pevzner', weight_lbs = 200, _replace = True)
    monkeypatch.setattr(Person, 'load_ids', lambda: [ilya.id()])
    monkeypatch.setattr(Person, 'load_data', lambda id: ilya)


async def _press_label(test_client, label: str) -> None:
    await test_client.playwright_page.get_by_text(label, exact = True).click()
    await asyncio.sleep(UI_SETTLE_S)


async def test_picking_a_class_shows_its_collection(mock_db_ops) -> None:
    with INTERACTIVE():
        app: CEApp | None   = None
        widget              = None

        def on_session_start(session):
            nonlocal app, widget
            ctx             = UserSessionContext()
            ctx.interactive = BTP.current()
            session.attach(ctx)
            with session_context(session):
                app     = CEApp(top_package = 'core_10x.code_samples')
                widget  = app.main_widget()

        rio_app = rio.App(
            name                = 'collection_editor_app_test',
            build               = lambda: DynamicComponent(widget),
            on_session_start    = on_session_start,
        )
        async with rio.testing.BrowserClient(rio_app) as test_client:
            await asyncio.sleep(UI_SETTLE_S)
            assert await test_client.execute_js(LIST_ITEMS_COUNT_JS) == 0

            picker_button = next(b for b in test_client.get_components(rio.Button) if b.icon == 'material/arrow_downward')
            await press_rio_button(test_client, picker_button)
            await asyncio.sleep(UI_SETTLE_S)
            #-- on Rio, pressing a package's label opens it: it must not pick the package
            for node in ('core_10x', 'code_samples', 'person'):
                await _press_label(test_client, node)
                assert list(test_client.get_components(rio.SimpleTreeItem)), f'pressing package {node!r} closed the picker'
            assert not app.current_class

            await _press_label(test_client, PyClass.name(Person))

            assert not list(test_client.get_components(rio.SimpleTreeItem)), 'picking a class closes the picker'
            assert app.current_class is Person
            await wait_for_selectable_item_text(test_client, 'Ilya|Pevzner', timeout_ms = COLLECTION_EDITOR_TIMEOUT_MS)
            assert await test_client.execute_js(LIST_ITEMS_COUNT_JS) == 1
            await asyncio.sleep(UI_SETTLE_S)
            #-- the class field gets the class's name: handed the class itself, Rio failed to send it to the browser
            assert PyClass.name(Person) in [c.text for c in test_client.get_components(LineEditComponent)]

            searchable_list                         = app.col_editor.searchable_list
            session                                 = test_client.get_component(DynamicComponent).session
            session[UserSessionContext].interactive = None

        searchable_list.release()
        widget.component    = None
        widget.subcomponent = None
        widget              = None
        app                 = None  #-- the session still holds on_session_start, whose cells hold both
