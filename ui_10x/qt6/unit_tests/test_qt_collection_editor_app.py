"""CEApp, the collection editor app: its setters store the value they get, then act on it. Picking a class is tested on Rio
too, in rio/unit_tests/test_collection_editor_app.py."""

import pytest
from PyQt6.QtWidgets import QListWidget, QTreeWidget

from core_10x.code_samples.person import Person
from core_10x.environment_variables import EnvVars
from core_10x.exec_control import CACHE_ONLY, INTERACTIVE
from ui_10x.apps.collection_editor_app import CEApp
from ui_10x.qt6.testlib import qt_helpers as h


@pytest.fixture
def main_store_uri():
    #-- not monkeypatch: on a class it saves the raw classproperty, and writing that back makes it the value
    saved = EnvVars.main_ts_store_uri
    yield
    EnvVars.main_ts_store_uri = saved


def test_main_store_uri_set(main_store_uri) -> None:
    app                 = CEApp(top_package = 'core_10x.code_samples')
    app.main_store_uri  = 'duckdb://localhost/ce_app'

    assert EnvVars.main_ts_store_uri == 'duckdb://localhost/ce_app'
    assert app.main_store_uri == 'duckdb://localhost/ce_app'


@pytest.fixture
def mock_db_ops(monkeypatch):
    with CACHE_ONLY():
        ilya = Person(first_name = 'Ilya', last_name = 'Pevzner', weight_lbs = 200, _replace = True)
    monkeypatch.setattr(Person, 'load_ids', lambda: [ilya.id()])
    monkeypatch.setattr(Person, 'load_data', lambda id: ilya)


def test_picking_a_class_shows_its_collection(mock_db_ops) -> None:
    with INTERACTIVE():
        app     = CEApp(top_package = 'core_10x.code_samples')
        widget  = h.show(app.main_widget())
        assert not widget.findChildren(QListWidget)

        h.click(h.trait_widgets(widget)['current_class'].button)
        picker  = h.dialog('Pick your choice')
        tree    = picker.findChildren(QTreeWidget)[0]
        h.click_item(tree, h.tree_items(tree)['core_10x'])
        assert picker.is_visible() and not app.current_class, 'a package is not a class to pick'

        h.click_item(tree, h.tree_items(tree)['core_10x.code_samples.person.Person'])

        assert not picker.is_visible(), 'picking a class closes the picker'
        assert app.current_class is Person
        rows = widget.findChildren(QListWidget)[0]
        assert [rows.item(r).text() for r in range(rows.count())] == ['Ilya|Pevzner']
