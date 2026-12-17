from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from core_10x.py_class import PyClass
from core_10x.traitable import T
from py10x_kernel import BTraitableProcessor

from xxcommon.event import Event
from xxcommon.event_processor import EventProcessor


class Ping(Event):
    n: int = T(0)


class PingCounter(EventProcessor, inputs = (Ping,), outputs = ()):
    total: int = T(0)

    def Ping_process(self, event: Ping):
        self.total = self.total + event.n


class Pong(Event):
    n: int = T(0)


class PongCounter(EventProcessor, inputs = (Pong,), outputs = ()):
    total: int = T(0)

    def Pong_process(self, event: Pong):
        self.total = self.total + event.n


def test_event_immutable():
    assert Event.s_immutable
    assert Event.s_history_class is None

    assert Pong.s_immutable
    assert Pong.s_history_class is None


@pytest.fixture
def event_store(mocker):
    # Monotonic store clock so event _at values sit strictly below each watermark query.
    # TS_TIME is stamped in SQL via _server_time_col_sql_expr (not Python server_time alone).
    clock = [datetime(2026, 6, 1, 12, 0, 0)]

    def server_time_sql(self):
        clock[0] += timedelta(milliseconds = 10)
        return f"CAST('{clock[0].strftime('%Y-%m-%d %H:%M:%S.%f')}' AS TIMESTAMP)"

    from infra_10x.duckdb_store import DuckDbStore

    mocker.patch.object(DuckDbStore, '_server_time_col_sql_expr', server_time_sql)

    store = DuckDbStore()
    with store:
        yield


def test_process_pending_events_loads_and_dispatches(event_store):
    Ping(n = 1).save().throw()
    Ping(n = 2).save().throw()

    proc = PingCounter()
    assert proc.process_pending_events() == 2
    assert proc.total == 3

    assert proc.process_pending_events() == 0
    assert proc.total == 3


def test_event_at_watermark_is_processed_once(event_store, mocker):
    # saved exactly at a pass's watermark, with and without an earlier pass
    from infra_10x.duckdb_store import DuckDbStore

    proc = PingCounter()
    for n in (1, 2):
        Ping(n = n).save().throw()
        [event] = Ping.load_many(_order = {'_at': -1}, _at_most = 1)
        mocker.patch.object(DuckDbStore, 'server_time', return_value = event._at + timedelta(milliseconds = 1))
        assert proc.process_pending_events() == 1
        assert proc.last_watermarks == {PyClass.name(Ping): event._at}
        assert proc.process_pending_events() == 0
    assert proc.total == 3


def test_string_annotated_process_method_resolves(event_store):
    Pong(n = 4).save().throw()
    Pong(n = 5).save().throw()

    proc = PongCounter()
    assert proc.process_pending_events() == 2
    assert proc.total == 9


def test_refused_save_raises(event_store):
    # the same processor runs in two places: the one whose copy is out of date can't store its watermarks
    proc    = PingCounter()
    Ping(n = 1).save().throw()
    proc.process_pending_events()
    proc_id = proc.id()

    Ping(n = 2).save().throw()
    with BTraitableProcessor.create_root():  # an empty cache, as in another process
        assert PingCounter.existing_instance_by_id(proc_id).process_pending_events() == 1

    with pytest.raises(RuntimeError):
        proc.process_pending_events()


def test_run_until_something_raises(event_store, mocker):
    # sleeps only when nothing is pending, and picks up what was saved meanwhile
    Ping(n = 1).save().throw()
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 2:
            raise KeyboardInterrupt
        Ping(n = 2).save().throw()

    # event_processor's own time only: time.sleep is shared by every thread, and other threads (pymongo's) would run this
    mocker.patch('xxcommon.event_processor.time', mocker.Mock(sleep = sleep))
    proc = PingCounter()
    with pytest.raises(KeyboardInterrupt):
        proc.run(poll_seconds = 5)
    assert proc.total == 3
    assert sleeps == [5, 5]
