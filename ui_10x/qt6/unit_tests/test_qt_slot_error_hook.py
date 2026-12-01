"""The app's `sys.excepthook` (`ux.SlotErrorHook`, installed by `ux.init()`): a slot's exception is reported and
shown, and the app runs on.

PyQt aborts the process on a slot's exception while the hook is Python's default, so the app's event loop runs in a
subprocess here. In-process tests call the hook directly, and run under the `slot_errors()` of the `qt_ui` fixture.
"""

import os
import subprocess
import sys

import pytest
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QMessageBox

import ui_10x.qt6.platform_implementation as ux
from ui_10x.qt6.testlib import qt_helpers as h

_APP = """
import sys
import time

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QMessageBox

import ui_10x.qt6.platform_implementation as ux


def reported(*args):
    print('reported', args[0].__name__, flush = True)
    sys.__excepthook__(*args)


sys.excepthook = reported
app = ux.init()
ux.init.clear()
assert ux.init() is app and type(sys.excepthook) is ux.SlotErrorHook and sys.excepthook.previous is reported


def fail():
    raise {error}


def boxes():
    return [w.text() for w in QApplication.topLevelWidgets() if isinstance(w, QMessageBox) and w.isVisible()]


def poll():
    shown[:] = boxes()  #-- quit() closes every window
    if shown or time.monotonic() > deadline:
        app.quit()


shown       = []
deadline    = time.monotonic() + 10
QTimer.singleShot(0, fail)
QTimer.singleShot(0, fail)
poller = QTimer()
poller.timeout.connect(poll)
poller.start(20)
print('exec', app.exec(), shown, flush = True)
"""


def _run_app(error: str) -> subprocess.CompletedProcess:
    """Runs an app whose two slots raise `error`, and quits once an error box is shown (or after 10s)."""
    return subprocess.run(
        [sys.executable, '-c', _APP.format(error = error)],
        env             = {**os.environ, 'QT_QPA_PLATFORM': 'offscreen'},
        capture_output  = True,
        text            = True,
        timeout         = 60,
        check           = False,    #-- the tests read the exit code
    )


def test_app_runs_on_after_a_slot_error() -> None:
    result = _run_app("IndexError('no pane 7')")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ['reported IndexError', 'reported IndexError', "exec 0 ['IndexError: no pane 7']"]
    assert result.stderr.count('IndexError: no pane 7') == 2, result.stderr
    assert 'in fail' in result.stderr


def test_keyboard_interrupt_in_a_slot_ends_the_app() -> None:
    result = _run_app('KeyboardInterrupt')

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ['reported KeyboardInterrupt', 'reported KeyboardInterrupt', 'exec 130 []']


def _raised(error: BaseException) -> tuple:
    try:
        raise error
    except BaseException as e:  # noqa: BLE001 -- what the hook gets
        return type(e), e, e.__traceback__


def _settle() -> None:
    """Runs what the hook deferred: what is queued after it runs after it."""
    done = []
    QTimer.singleShot(0, lambda: done.append(True))
    h.wait_until(lambda: done, message = 'the queue to drain')


@pytest.fixture
def reported() -> list[BaseException]:
    return []


@pytest.fixture
def hook(reported) -> ux.SlotErrorHook:
    return ux.SlotErrorHook(lambda _type, error, _traceback: reported.append(error))


def test_hook_shows_one_box_at_a_time(hook, reported) -> None:
    first, second = IndexError('no pane 7'), KeyError('cls')
    hook(*_raised(first))
    hook(*_raised(second))
    _settle()

    assert reported == [first, second]
    box = h.message_box()
    assert box.text() == 'IndexError: no pane 7'
    assert 'Traceback' in box.detailedText()
    assert 'IndexError: no pane 7' in box.detailedText()

    h.click(box.button(QMessageBox.StandardButton.Ok))
    assert not h.dialogs()

    hook(*_raised(second))
    _settle()
    assert h.message_box().text() == "KeyError: 'cls'"


def test_box_can_turn_itself_off(hook, reported) -> None:
    hook(*_raised(IndexError('no pane 7')))
    _settle()
    box = h.message_box()
    h.click(box.checkBox())
    h.click(box.button(QMessageBox.StandardButton.Ok))

    hook(*_raised(IndexError('no pane 8')))
    _settle()
    assert not h.dialogs()
    assert [str(e) for e in reported] == ['no pane 7', 'no pane 8']


class _BrokenBox(QMessageBox):
    def __init__(self, *args) -> None:
        raise RuntimeError('no box')


def test_error_showing_the_box_is_reported_and_turns_it_off(monkeypatch, hook, reported) -> None:
    monkeypatch.setattr(ux, 'QMessageBox', _BrokenBox)

    hook(*_raised(IndexError('no pane 7')))
    _settle()
    hook(*_raised(IndexError('no pane 8')))
    _settle()

    assert [str(e) for e in reported] == ['no pane 7', 'no box', 'no pane 8']
    assert not h.dialogs()


def test_slot_error_still_fails_a_test(hook, reported) -> None:
    """The app's hook under the test's, as `qt_ui` has it: the test's gets the error, the app's doesn't."""
    calls = []

    def fail():
        calls.append(True)
        raise IndexError('no pane 7')

    test_hook       = sys.excepthook
    sys.excepthook  = hook
    try:
        with pytest.raises(IndexError, match = 'no pane 7'), h.slot_errors():
            QTimer.singleShot(0, fail)
            h.wait_until(lambda: calls, message = 'the slot')
        assert sys.excepthook is hook
    finally:
        sys.excepthook = test_hook

    _settle()
    assert not reported
    assert not h.dialogs()
