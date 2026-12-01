import asyncio

import pytest
import rio.testing
from ui_10x import platform_interface as i
from ui_10x.rio.testlib.browser_helpers import (
    UI_SETTLE_S,
    wait_for_line_edit_disabled,
    wait_for_line_edit_tooltip,
    wait_for_line_edit_type,
    wait_for_line_edit_value,
    wait_until,
)
from ui_10x.rio.component_builder import DynamicComponent
from ui_10x.rio.widgets import LineEdit


async def test_line_edit_comprehensive() -> None:
    """Test LineEdit with comprehensive client-widget interaction verification."""
    widget      = LineEdit('Initial Text')
    find_input  = 'document.querySelector(".rio-input-box").querySelector("input")'

    edited_calls    = []
    finished_calls  = []

    def edited_handler(text):
        edited_calls.append(text)

    def finished_handler():
        finished_calls.append(True)

    widget.text_edited_connect(edited_handler)
    widget.editing_finished_connect(finished_handler)

    async with rio.testing.BrowserClient(lambda: DynamicComponent(widget)) as test_client:
        await asyncio.sleep(0.5)

        # 1) Verify client shows widget value
        assert widget.text() == 'Initial Text'
        await wait_for_line_edit_value(test_client, 'Initial Text')

        # 2) Modify client value (user typing)
        await test_client.execute_js(find_input + '.focus();')
        await test_client.execute_js(find_input + '.value = "User Typed Text";')
        await test_client.execute_js(find_input + '.dispatchEvent(new Event("input"));')
        await asyncio.sleep(1)  # wait for change delay

        # 3) Verify widget reflects client value
        assert widget.text() == 'User Typed Text'
        assert widget.text() == await test_client.execute_js(find_input + '.value')
        assert len(edited_calls) == 1
        assert widget.text() == edited_calls[0]

        # Test editing finished
        await test_client.execute_js(find_input + '.blur();')
        await wait_until(lambda: len(finished_calls) == 1, message = 'editing_finished handler to run')
        assert widget.text() == await test_client.execute_js(find_input + '.value')

        # Test widget changes propagate to client with timeout protection
        widget.set_text('Widget Updated')
        await test_client.wait_for_refresh()
        await wait_for_line_edit_value(test_client, 'Widget Updated')
        assert widget.text() == 'Widget Updated'

        # Test tooltip functionality
        widget.set_tool_tip('Helpful tip')
        await test_client.wait_for_refresh()
        await test_client._page.mouse.move(1, 1)
        await wait_for_line_edit_tooltip(test_client, 'Helpful tip')

        # Test password mode with timeout protection
        await wait_for_line_edit_type(test_client, 'text')
        widget.set_password_mode()
        await test_client.wait_for_refresh()
        await wait_for_line_edit_type(test_client, 'password')


async def test_line_edit_disabled_interaction() -> None:
    """Test LineEdit disabled state blocks user interaction."""

    right_button_presses    = []
    left_button_presses     = []

    class MyLineEdit(LineEdit):
        def mouse_press_event(self, event: i.MouseEvent):
            if event.is_right_button():
                right_button_presses.append(event)
            else:
                left_button_presses.append(event)

    widget = MyLineEdit('Initial Text')

    edited_calls = []

    def edited_handler(text):
        edited_calls.append(text)

    widget.text_edited_connect(edited_handler)

    async with rio.testing.BrowserClient(lambda: DynamicComponent(widget)) as test_client:
        await asyncio.sleep(0.5)

        # Test initial enabled state - typing should work
        async def test_interaction(old_content, new_content, enabled = True):
            initial_left    = len(left_button_presses)
            initial_right   = len(right_button_presses)
            initial_edited  = len(edited_calls)
            await test_client.click(10, 20, button = 'right')  # handler
            await test_client._page.click('.rio-input-box input', click_count = 3, force = True)  # select all
            await test_client._page.keyboard.press(new_content)
            await asyncio.sleep(1)

            right, left, edited, content = (1, 3, 1, new_content) if enabled else (1, 3, 0, old_content)

            assert len(right_button_presses) == right + initial_right
            assert len(left_button_presses) == left + initial_left
            assert len(edited_calls) == edited + initial_edited
            assert edited_calls[-1] == content
            assert widget.text() == content

        await test_interaction(widget.text(), 'A')

        # Disable widget
        widget.set_enabled(False)
        await test_client.wait_for_refresh()

        # Verify client shows disabled state
        await wait_for_line_edit_disabled(test_client, True)

        # Test that typing is blocked when disabled
        await test_interaction(widget.text(), 'B', enabled = False)

        # Re-enable widget
        widget.set_enabled(True)
        await test_client.wait_for_refresh()

        # Verify client shows enabled state
        await wait_for_line_edit_disabled(test_client, False)

        # Test that typing works again
        await test_interaction(widget.text(), 'C')



async def test_typed_text_survives_a_rebuild() -> None:
    """A rebuild passes the widget's props anew: it must pass what the user typed, not the text it was created with."""
    widget = LineEdit('initial')
    async with rio.testing.BrowserClient(lambda: DynamicComponent(widget)) as test_client:
        await asyncio.sleep(UI_SETTLE_S)
        for typed in ('typed by user', 'typed after a rebuild'):
            await test_client.playwright_page.fill('.rio-input-box input', typed)
            await test_client.playwright_page.keyboard.press('Tab')
            await wait_until(lambda t = typed: widget.text() == t, message = f'{typed!r} to reach the widget')

            widget.force_update()
            await test_client.wait_for_refresh()
            assert widget.text() == typed
            await wait_for_line_edit_value(test_client, typed)

        widget.set_text('set by code')  #-- the last writer wins
        await test_client.wait_for_refresh()
        await wait_for_line_edit_value(test_client, 'set by code')
        assert widget.text() == 'set by code'
