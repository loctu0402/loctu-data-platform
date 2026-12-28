from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
import requests

import fivetran
from fivetran import SyncFailed, SyncTimeout, trigger, wait


class Answer:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return {"code": "Success", "data": self.data}


class FakeFivetran:
    def __init__(self, succeeded_at=(), result="STARTED", failed_at=None):
        self.succeeded_at, self.result, self.failed_at = iter(succeeded_at), result, failed_at
        self.headers, self.posts = {}, []

    def post(self, url, **options):
        self.posts.append((url, options["json"]))
        return Answer({"result": self.result})

    def get(self, url, **options):
        return Answer({"id": url.rsplit("/", 1)[1], "succeeded_at": next(self.succeeded_at), "failed_at": self.failed_at,
                       "status": {"setup_state": "connected", "sync_state": "syncing", "update_state": "on_schedule"}})


def test_wait_returns_the_first_sync_after_the_trigger():
    since = datetime(2026, 12, 2, 0, 31, tzinfo=timezone.utc)
    session = FakeFivetran(succeeded_at=["2026-12-01T17:00:00Z", "2026-12-02T00:40:00Z"])
    assert wait("conn", since, session, sleep=lambda s: None) == datetime(2026, 12, 2, 0, 40, tzinfo=timezone.utc)


def test_wait_gives_up_with_a_message_that_names_the_connection():
    session = FakeFivetran(succeeded_at=["2026-12-01T17:00:00Z"] * 5)
    with pytest.raises(SyncTimeout, match="no sync of conn succeeded"):
        wait("conn", datetime(2026, 12, 2, tzinfo=timezone.utc), session, timeout_s=60, poll_s=30, sleep=lambda s: None)


def test_a_connection_that_never_synced_is_waited_for():
    session = FakeFivetran(succeeded_at=[None, "2026-12-02T00:40:00.870504Z"])
    assert wait("conn", datetime(2026, 12, 2, tzinfo=timezone.utc), session, sleep=lambda s: None).minute == 40


def test_a_sync_that_failed_after_the_trigger_is_not_waited_out():
    session = FakeFivetran(succeeded_at=["2026-12-01T17:00:00Z"] * 60, failed_at="2026-12-02T00:35:00.043659Z")
    with pytest.raises(SyncFailed, match="the sync of conn failed at 2026-12-02 00:35"):
        wait("conn", datetime(2026, 12, 2, 0, 31, tzinfo=timezone.utc), session, sleep=lambda s: None)


def test_a_failure_from_before_the_trigger_does_not_count():
    session = FakeFivetran(succeeded_at=[None, "2026-12-02T00:40:00Z"], failed_at="2026-12-01T17:00:00Z")
    assert wait("conn", datetime(2026, 12, 2, 0, 31, tzinfo=timezone.utc), session, sleep=lambda s: None).minute == 40


def test_slow_answers_count_towards_the_limit(monkeypatch):
    passed = [0]

    def spend(seconds):
        passed[0] += seconds

    class Slow(FakeFivetran):
        def get(self, url, **options):
            spend(25)
            return super().get(url, **options)

    monkeypatch.setattr(fivetran, "time", SimpleNamespace(monotonic=lambda: passed[0]))
    with pytest.raises(SyncTimeout, match="within 120 s"):
        wait("conn", datetime(2026, 12, 2, tzinfo=timezone.utc), Slow([None] * 9), timeout_s=120, poll_s=30, sleep=spend)
    assert 120 <= passed[0] <= 145


@pytest.mark.parametrize("result", ["STARTED", "ALREADY_RUNNING"])
def test_trigger_asks_for_a_sync_and_leaves_a_running_one_alone(result):
    session = FakeFivetran(result=result)
    trigger("conn", session)
    assert session.posts == [("https://api.fivetran.com/v1/connections/conn/sync", {"force": False})]


def test_a_paused_connection_stops_the_step_at_once():
    with pytest.raises(RuntimeError, match="conn did not start a sync: PAUSED"):
        trigger("conn", FakeFivetran(result="PAUSED"))


@pytest.fixture
def settings(monkeypatch):
    monkeypatch.setenv("FIVETRAN_API_KEY", "the-key")
    monkeypatch.setenv("FIVETRAN_API_SECRET", "the-secret")
    monkeypatch.setenv("FIVETRAN_CONNECTION_ID", "conn")


def test_main_signs_in_and_prints_the_sync_time(settings, monkeypatch, capsys):
    session = FakeFivetran()
    monkeypatch.setattr(requests, "Session", lambda: session)
    monkeypatch.setattr(fivetran, "wait", lambda connection_id, since, session: datetime(2026, 12, 2, 0, 40, tzinfo=timezone.utc))
    assert fivetran.main(["--as-of", "2026-12-01"]) == 0
    assert session.auth == ("the-key", "the-secret")
    assert capsys.readouterr().out == "conn synced at 2026-12-02 00:40:00+00:00 for 2026-12-01\n"


def test_a_failed_request_prints_no_credential(settings, monkeypatch, capsys):
    class Broken(FakeFivetran):
        def post(self, url, **options):
            raise requests.ConnectionError(f"refused {self.auth} {self.headers}")

    monkeypatch.setattr(requests, "Session", Broken)
    assert fivetran.main(["--as-of", "2026-12-01"]) == 1
    printed = "".join(capsys.readouterr())
    assert "ConnectionError" in printed and "the-key" not in printed and "the-secret" not in printed
