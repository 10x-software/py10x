import asyncio

import rio.testing.browser_client
from ui_10x.rio.testlib.browser_helpers import UI_SETTLE_S, wait_for_list_item_count, wait_for_list_selection, wait_until
from ui_10x.rio.component_builder import DynamicComponent
from ui_10x.rio.widgets import FindFlags, ListWidget


async def test_list_comprehensive() -> None:
    """Test ListWidget with comprehensive client-widget interaction verification."""
    widget = ListWidget()
    widget.add_items(['Item 1', 'Item 2', 'Item 3'])

    clicked_calls = []

    def clicked_handler(item):
        clicked_calls.append(item)

    widget.clicked_connect(clicked_handler)

    async with rio.testing.BrowserClient(lambda: DynamicComponent(widget)) as test_client:
        await asyncio.sleep(0.5)

        # 1) Verify client shows widget value (list items)
        assert widget.child_count() == 3
        await wait_for_list_item_count(test_client, 3)

        # 2) Modify client value (user clicking first item)
        await test_client.click(10, 1)
        await asyncio.sleep(0.5)

        # 3) Verify widget reflects client value
        assert len(clicked_calls) == 1
        assert clicked_calls[0]['text'] == 'Item 1'
        assert widget['selected_items'] == [clicked_calls[0]['key']]

        # Verify client shows selection
        await wait_for_list_selection(test_client, 'Item 1')

        # Test clicking second item (list is top-aligned; use item text, not window bottom).
        await test_client.playwright_page.get_by_text('Item 3', exact = True).click()
        await asyncio.sleep(0.5)
        assert len(clicked_calls) == 2
        assert clicked_calls[1]['text'] == 'Item 3'
        assert widget['selected_items'] == [clicked_calls[1]['key']]
        await wait_for_list_selection(test_client, 'Item 3')

        # Test widget changes propagate to client (clearing list)
        widget.clear()
        assert not widget.get_children()
        await test_client.wait_for_refresh()
        assert not widget.subcomponent.selected_items
        await wait_for_list_item_count(test_client, 0)

        # Test adding item
        widget.add_item('New Item')
        await test_client.wait_for_refresh()
        assert widget.child_count() == 1
        await wait_for_list_item_count(test_client, 1)

        # Test clicking new item
        await test_client.click(10, 1)
        await asyncio.sleep(0.5)
        assert len(clicked_calls) == 3
        assert clicked_calls[2]['text'] == 'New Item'


async def test_list_item_management() -> None:
    """Test ListWidget item management operations."""
    widget = ListWidget()
    widget.add_items(['A', 'B', 'C'])

    async with rio.testing.BrowserClient(lambda: DynamicComponent(widget)) as test_client:
        await asyncio.sleep(0.5)

        # Test initial state
        assert widget.child_count() == 3
        await wait_for_list_item_count(test_client, 3)

        # Test removing item
        removed_item = widget.take_item(1)  # Remove 'B'
        await test_client.wait_for_refresh()
        assert widget.child_count() == 2
        await wait_for_list_item_count(test_client, 2)
        assert removed_item['text'] == 'B'

        # Test adding another item with timeout protection
        widget.add_item('Inserted')
        await test_client.wait_for_refresh()
        assert widget.child_count() == 3
        await wait_for_list_item_count(test_client, 3)


async def test_list_disabled_interaction() -> None:
    """Test ListWidget disabled state blocks user interaction."""
    widget = ListWidget()
    widget.add_items(['Item 1', 'Item 2', 'Item 3'])

    clicked_calls = []

    def clicked_handler(item):
        clicked_calls.append(item)

    widget.clicked_connect(clicked_handler)

    async with rio.testing.BrowserClient(lambda: DynamicComponent(widget)) as test_client:
        await asyncio.sleep(0.5)

        # Test initial enabled state - clicks should work
        await test_client.click(10, 1)
        await asyncio.sleep(0.5)
        assert len(clicked_calls) == 1
        assert clicked_calls[0]['text'] == 'Item 1'
        assert widget['selected_items'] == [id(widget.get_children()[0])]

        # Disable widget
        widget.set_enabled(False)
        await test_client.wait_for_refresh()

        # Test that clicks are blocked when disabled. wait_for_refresh() completes the server round
        # trip but not the client re-render; settle so the click can't land while the item is still
        # pressable. (List items are pressable elements that, unlike buttons, don't expose
        # aria-disabled, so there is no per-item sensitivity attribute to wait on.)
        await asyncio.sleep(UI_SETTLE_S)
        initial_calls = len(clicked_calls)
        await test_client.click(10, 1)
        await asyncio.sleep(0.5)
        assert len(clicked_calls) == initial_calls  # No additional calls
        assert widget['selected_items'] == [id(widget.get_children()[0])]

        # Re-enable widget
        widget.set_enabled(True)
        await test_client.wait_for_refresh()

        # Test that clicks work again. Settle first so the browser has applied the re-enabled state
        # before the click, otherwise the click is dropped.
        await asyncio.sleep(UI_SETTLE_S)
        await test_client.click(10, 1)
        await asyncio.sleep(0.5)
        assert len(clicked_calls) == initial_calls + 1
        assert clicked_calls[-1]['text'] == 'Item 1'
        assert widget['selected_items'] == []


async def test_selection_survives_a_rebuild_and_clear_drops_it() -> None:
    """A rebuild (add_item) keeps the item the user selected; clear() drops it, though the user made it."""
    widget = ListWidget()
    widget.add_items(['A', 'B'])
    async with rio.testing.BrowserClient(lambda: DynamicComponent(widget)) as test_client:
        await asyncio.sleep(UI_SETTLE_S)
        widget.clear()  #-- from here on the rebuilds pass selected_items
        widget.add_items(['A', 'B'])
        await test_client.wait_for_refresh()
        await wait_for_list_item_count(test_client, 2)

        await test_client.playwright_page.get_by_text('B', exact = True).click()
        b_key = widget.find_items('B', FindFlags.MATCH_EXACTLY)[0]['key']
        await wait_until(lambda: widget['selected_items'] == [b_key], message = 'the click to select B')

        widget.add_item('C')
        await test_client.wait_for_refresh()
        await wait_for_list_item_count(test_client, 3)
        assert widget['selected_items'] == [b_key]
        await wait_for_list_selection(test_client, 'B')

        widget.clear()
        await test_client.wait_for_refresh()
        await wait_for_list_item_count(test_client, 0)
        assert widget['selected_items'] == []
        assert widget.subcomponent.selected_items == []
