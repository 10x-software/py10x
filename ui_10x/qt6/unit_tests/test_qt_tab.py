"""Qt6 counterpart of rio/widgets/unit_tests/test_tab.py."""

import ui_10x.qt6.platform_implementation as ux
from ui_10x.qt6.testlib import qt_helpers as h


def test_tabs() -> None:
    tabs    = ux.TabWidget()
    labels  = [ux.Label(f'Widget {text}') for text in ('One', 'Two')]
    for label, text in zip(labels, ('One', 'Two'), strict = True):
        tabs.add_tab(label, text)
    h.show(tabs)
    assert [label.is_visible() for label in labels] == [True, False]

    h.click(tabs.tab_bar(), pos = tabs.tab_bar().tabRect(1).center())
    assert [label.is_visible() for label in labels] == [False, True]


def test_tab_label_is_shown_as_is() -> None:
    tabs = ux.TabWidget()
    tabs.add_tab(ux.Label(), 'P&L')
    assert tabs.tabText(0) == 'P&&L'    #-- which Qt shows as P&L
