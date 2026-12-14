"""Splitter layout: proportional panes with fixed-size handles between them.

Measured in a real browser rather than asserted on the component tree, because what
is under test is the rendered geometry -- rio's own `proportions=` cannot express a
fixed-size child, so the split is applied as an explicit size per pane and only the
DOM shows whether that came out right.
"""

import asyncio

import rio.testing
import rio.testing.browser_client
import ui_10x.rio.widgets as ux
from ui_10x.rio.component_builder import DynamicComponent
from ui_10x.rio.components.splitter import Splitter
from ui_10x.rio.testlib.browser_helpers import UI_SETTLE_S, wait_for_label_client_text

import rio

# One entry per Row: its width, and the width of each child (panes and handles alternate).
_MEASURE = """(() => {
    const rows = [...document.querySelectorAll('.rio-linear-container.rio-row')];
    return rows.map(r => {
        const helper = r.firstElementChild;
        const kids = [...(helper ? helper.firstElementChild.children : [])];
        return {row: Math.round(r.getBoundingClientRect().width),
                kids: kids.map(c => Math.round(c.getBoundingClientRect().width))};
    });
})()"""

# Each pane carries margin=1 on both sides, which is outside its measured share.
_PANE_MARGIN_PX = 32


def _splitter(proportions, labels = ('A' * 48, 'B' * 48)):
    return Splitter(
        children            = [rio.Text(t, overflow = 'nowrap') for t in labels],
        direction           = 'horizontal',
        child_proportions   = proportions,
    )


async def _measure(proportions, settle = 1.2):
    """Render a splitter and return its Row geometry, plus a second reading.

    The second reading catches a relayout loop: pane sizes are derived from the measured
    width, which triggers a rebuild, so a bad derivation oscillates instead of settling.
    """
    app = rio.App(name = 'splitter_test', build = lambda: _splitter(proportions))
    async with rio.testing.BrowserClient(app) as client:
        await asyncio.sleep(settle)
        first = await client.execute_js(_MEASURE)
        await asyncio.sleep(1.0)
        return first[0], (await client.execute_js(_MEASURE))[0]


async def test_equal_proportions_split_evenly() -> None:
    first, second = await _measure([1.0, 1.0])

    pane_a, handle, pane_b = first['kids']
    assert pane_a == pane_b, f'equal proportions must give equal panes, got {first["kids"]}'
    assert pane_a + handle + pane_b == first['row']
    assert first == second, f'layout must settle, not oscillate: {first} then {second}'


async def test_proportions_are_honored() -> None:
    first, _ = await _measure([3.0, 1.0])

    pane_a, _handle, pane_b = first['kids']
    # Margins sit outside the proportional share, so compare the shares themselves.
    share_a, share_b = pane_a - _PANE_MARGIN_PX, pane_b - _PANE_MARGIN_PX
    assert share_a == 3 * share_b, f'expected 3:1, got {share_a}:{share_b}'


async def test_handle_is_fixed_and_grabbable() -> None:
    """The handle sits outside the split: it keeps its size whatever the panes do.

    Its width is the *hit* box (handle_hit_size), not the thin visible bar -- a 0.25rem
    bar is too small to grab, so the listener's child is the wider invisible box.
    """
    equal, _    = await _measure([1.0, 1.0])
    skewed, _   = await _measure([3.0, 1.0])

    assert equal['kids'][1] == skewed['kids'][1], 'handle width must not follow the proportions'
    assert equal['kids'][1] > 0
    assert equal['kids'][1] >= skewed['kids'][1]


async def test_single_child_has_no_handle() -> None:
    app = rio.App(name = 'splitter_one', build = lambda: _splitter([1.0], labels = ('only',)))
    async with rio.testing.BrowserClient(app) as client:
        await asyncio.sleep(1.2)
        rows = await client.execute_js(_MEASURE)

    assert len(rows[0]['kids']) == 1, f'one child means no handle, got {rows[0]["kids"]}'


#-- The ux.Splitter widget, whose rebuilds (replace_widget, add_widget) build the component above anew.

_HANDLE_CENTER = """(() => {
    const r = document.querySelector('.rio-linear-container.rio-row').firstElementChild.firstElementChild.children[1].getBoundingClientRect();
    return [r.x + r.width / 2, r.y + r.height / 2];
})()"""


def _widget(*stretch: int, labels = ('A' * 48, 'B' * 48)) -> ux.Splitter:
    widget = ux.Splitter()
    for text in labels:
        widget.add_widget(ux.Label(text))
    for i, factor in enumerate(stretch):
        widget.set_stretch_factor(i, factor)
    return widget


async def _drag_handle(client, dx: float) -> None:
    x, y    = await client.execute_js(_HANDLE_CENTER)
    mouse   = client.playwright_page.mouse
    await mouse.move(x, y)
    await mouse.down()
    await mouse.move(x + dx, y, steps = 10)
    await mouse.up()
    await asyncio.sleep(1.0)


async def test_drag_follows_the_pointer() -> None:
    """Every step of a drag counts, not only the first (a mouse sends many small ones), and the handle ends under the pointer."""
    widget = _widget()
    async with rio.testing.BrowserClient(lambda: DynamicComponent(widget)) as client:
        await asyncio.sleep(1.2)
        initial = (await client.execute_js(_MEASURE))[0]['kids']
        await _drag_handle(client, 150)
        dragged = (await client.execute_js(_MEASURE))[0]['kids']
        assert abs(dragged[0] - initial[0] - 150) <= 1, f'a 150px drag in 10 steps must move the handle 150px: {initial} then {dragged}'


# The first pane's text, and the gutter its scroll container keeps for a vertical scroll bar (rio's scroll_x 'never' with
# scroll_y 'auto' makes it stable): none where scroll bars overlay the content, as on macOS, some 15px on Linux and Windows.
_CONTENT_WIDTH = """(() => {
    const pane      = document.querySelector('.rio-linear-container.rio-row').firstElementChild.firstElementChild.children[0];
    const scroller  = pane.querySelector('.rio-scroll-container').firstElementChild;
    return Math.round(pane.querySelector('.rio-text').getBoundingClientRect().width + scroller.offsetWidth - scroller.clientWidth);
})()"""


async def test_zero_proportion_takes_its_content_size() -> None:
    """A pane of proportion 0 is as wide as its content, and stays so as the window narrows: the other panes give up the
    width, so the splitter must shrink with the window rather than keep its panes' sizes. A drag resizes it."""
    app = rio.App(name = 'splitter_natural', build = lambda: _splitter([0.0, 1.0], labels = ('A' * 10, 'B' * 48)))
    async with rio.testing.BrowserClient(app) as client:
        await asyncio.sleep(1.2)
        first                   = (await client.execute_js(_MEASURE))[0]
        pane_a, handle, pane_b  = first['kids']
        assert abs(pane_a - _PANE_MARGIN_PX - await client.execute_js(_CONTENT_WIDTH)) <= 1, f'not the width of its content: {first}'
        assert pane_a + handle + pane_b == first['row']

        page = client.playwright_page
        await page.set_viewport_size({'width': first['row'] - 200, 'height': page.viewport_size['height']})
        await asyncio.sleep(1.0)
        narrowed = (await client.execute_js(_MEASURE))[0]
        assert narrowed['row'] == first['row'] - 200 and abs(narrowed['kids'][0] - pane_a) <= 1, f'{first} then {narrowed}'
        assert sum(narrowed['kids']) == narrowed['row']

        await _drag_handle(client, 100)
        dragged = (await client.execute_js(_MEASURE))[0]['kids']
        assert abs(dragged[0] - pane_a - 100) <= 1 and sum(dragged) == narrowed['row'], f'{narrowed} then {dragged}'


async def test_fixed_pane_keeps_its_dragged_size_as_panes_come_and_go() -> None:
    """A pane of proportion 0 can be dragged, even from under the minimum a drag shrinks a pane to, and then is no share of
    the splitter: adding and removing a pane resizes only the others."""
    widget = _widget(0, 1, labels = ('A', 'B' * 48))
    async with rio.testing.BrowserClient(lambda: DynamicComponent(widget)) as client:
        await asyncio.sleep(1.2)
        initial = (await client.execute_js(_MEASURE))[0]['kids']
        await _drag_handle(client, 100)
        dragged = (await client.execute_js(_MEASURE))[0]['kids']
        assert abs(dragged[0] - initial[0] - 100) <= 1, f'{initial} then {dragged}'

        widget.add_widget(ux.Label('C' * 48))
        await asyncio.sleep(1.0)
        added = (await client.execute_js(_MEASURE))[0]['kids']
        assert len(added) == 5 and added[0] == dragged[0] and added[2] == added[4], f'{dragged} then {added}'

        widget.remove_widget(2)
        await asyncio.sleep(1.0)
        assert (await client.execute_js(_MEASURE))[0]['kids'] == dragged


async def test_replace_widget_keeps_the_split() -> None:
    """As QSplitter does: rebuilding for the new pane must not reset a dragged split to the stretch factors."""
    widget = _widget(1, 2)
    async with rio.testing.BrowserClient(lambda: DynamicComponent(widget)) as client:
        await asyncio.sleep(1.2)
        initial = (await client.execute_js(_MEASURE))[0]['kids']
        await _drag_handle(client, 150)
        dragged = (await client.execute_js(_MEASURE))[0]['kids']
        assert dragged[0] > initial[0], f'the drag must move the handle: {initial} then {dragged}'

        widget.replace_widget(1, ux.Label('C' * 48))
        await client.wait_for_refresh()
        await asyncio.sleep(1.0)
        assert (await client.execute_js(_MEASURE))[0]['kids'] == dragged


def test_stretch_factor_of_a_missing_pane_is_ignored() -> None:
    """As QSplitter: no IndexError, and -1 is not the last pane."""
    widget = _widget(1, labels = ('only',))
    for index in (1, -1):
        widget.set_stretch_factor(index, 2)
    assert widget['child_proportions'] == [1]


async def test_remove_widget_ignores_a_negative_index() -> None:
    """As set_stretch_factor: -1 is not the last pane, and must not shift dragged sizes."""
    widget = _widget(1, labels = ('only',))
    async with rio.testing.DummyClient(lambda: DynamicComponent(widget)):
        mounted                 = widget.subcomponent
        mounted._dragged_sizes  = {0: 40}
        mounted._natural_sizes  = {0: 12}
        widget.remove_widget(-1)
        assert len(widget.get_children()) == 1
        assert widget._kwargs['child_proportions'] == [1]
        assert list(mounted.child_proportions) == [1]
        assert mounted._dragged_sizes == {0: 40}
        assert mounted._natural_sizes == {0: 12}


async def test_remove_of_a_pane_not_on_the_mounted_splitter() -> None:
    """A pane added since the last build is only in the widget lists. Removing it must not index the mounted ones."""
    widget = _widget(4, 5)
    async with rio.testing.DummyClient(lambda: DynamicComponent(widget)):
        mounted                 = widget.subcomponent
        mounted._dragged_sizes  = {0: 30}
        widget.add_widget(ux.Label('C'))
        widget.remove_widget(2)  #-- before the add's refresh, so the mounted splitter is still shorter
        assert len(widget.get_children()) == 2
        assert widget._kwargs['child_proportions'] == [4, 5]
        assert list(mounted.child_proportions) == [4, 5]
        assert mounted._dragged_sizes == {0: 30}


async def test_remove_of_a_mounted_pane_while_another_is_pending() -> None:
    """The new pane stays. The mounted pane goes, and the panes after it keep their dragged sizes."""
    widget = _widget(1, 2, 3, labels = ('A', 'B', 'C'))
    async with rio.testing.DummyClient(lambda: DynamicComponent(widget)):
        mounted                 = widget.subcomponent
        mounted._dragged_sizes  = {0: 10, 2: 30}
        widget.add_widget(ux.Label('D'))
        widget.remove_widget(1)
        assert widget._kwargs['child_proportions'] == [1, 3, 1]
        assert list(mounted.child_proportions) == [1, 3]
        assert mounted._dragged_sizes == {0: 10, 1: 30}


async def test_single_pane_joined_by_another_keeps_a_dragged_split() -> None:
    widget = _widget(1, labels = ('A' * 48,))
    async with rio.testing.BrowserClient(lambda: DynamicComponent(widget)) as client:
        await asyncio.sleep(1.2)
        widget.add_widget(ux.Label('B' * 48))
        await asyncio.sleep(1.0)
        initial = (await client.execute_js(_MEASURE))[0]['kids']
        await _drag_handle(client, 150)
        dragged = (await client.execute_js(_MEASURE))[0]['kids']
        assert abs(dragged[0] - initial[0] - 150) <= 1, f'{initial} then {dragged}'

        widget.replace_widget(1, ux.Label('C' * 48))
        await asyncio.sleep(1.0)
        assert (await client.execute_js(_MEASURE))[0]['kids'] == dragged


async def test_replace_widget_of_a_single_pane() -> None:
    widget = _widget(labels = ('only',))
    async with rio.testing.BrowserClient(lambda: DynamicComponent(widget)) as client:
        await asyncio.sleep(UI_SETTLE_S)
        widget.replace_widget(0, ux.Label('replaced'))
        await client.wait_for_refresh()
        await wait_for_label_client_text(client, 'replaced')
