import asyncio

import rio.testing.browser_client
from ui_10x.rio.component_builder import DynamicComponent
from ui_10x.rio.testlib.browser_helpers import UI_SETTLE_S, wait_for_js_value
from ui_10x.rio.widgets import TreeItem, TreeWidget

_SELECTED = '[...document.querySelectorAll(".rio-custom-tree-item.selected > .rio-tree-header-row")].map(e => e.innerText.trim()).join()'


async def test_pressed_item_is_selected() -> None:
    """The pressed item is highlighted, as in QTreeWidget, and its press handler runs; pressed again, it stays so."""
    tree    = TreeWidget()
    pressed = []
    tree.item_clicked_connect(lambda item: pressed.append(item['text']))
    for text in ('One', 'Two'):
        TreeItem(tree).set_text(0, text)

    async with rio.testing.BrowserClient(lambda: DynamicComponent(tree)) as client:
        await asyncio.sleep(UI_SETTLE_S)
        for text in ('One', 'Two'):
            await client.playwright_page.get_by_text(text, exact = True).click()
            await wait_for_js_value(client, _SELECTED, text)

        await client.playwright_page.get_by_text('Two', exact = True).click()
        await asyncio.sleep(UI_SETTLE_S)
        assert await client.execute_js(_SELECTED) == 'Two'

    assert pressed == ['One', 'Two', 'Two']
