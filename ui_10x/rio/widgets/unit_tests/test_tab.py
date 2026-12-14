import asyncio

import rio.testing.browser_client
from ui_10x.rio.component_builder import DynamicComponent
from ui_10x.rio.testlib.browser_helpers import UI_SETTLE_S, wait_for_label_client_text
from ui_10x.rio.widgets import Label, TabWidget


async def test_tabs() -> None:
    """The first tab is in front; a click on another's label brings its widget, and back."""
    tabs = TabWidget()
    for text in ('One', 'Two'):
        tabs.add_tab(Label(f'Widget {text}'), text)

    async with rio.testing.BrowserClient(lambda: DynamicComponent(tabs)) as client:
        await asyncio.sleep(UI_SETTLE_S)
        await wait_for_label_client_text(client, 'Widget One')
        for text in ('Two', 'One'):
            await client.playwright_page.get_by_text(text, exact = True).first.click()
            await wait_for_label_client_text(client, f'Widget {text}')
