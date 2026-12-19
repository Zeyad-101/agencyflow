import time
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import select, text

from backend.app import db
from backend.app.models import Run
from backend.app.providers import ProviderError


def test_recovery_and_redaction(clients, api, caplog):
    a, b = clients
    url = f"/v1/clients/{a}/runs"
    assert api.get(url).status_code == 200
    from backend.app.operations import execute
    from backend.app.validation import normalize_email

    assert normalize_email(" Ada@EXAMPLE.Example ") == "ada@example.example"

    def retry_delays(status, retry_after=0):
        delays = []

        def fail():
            raise ProviderError(status, "secret-token", retry_after=retry_after)

        result = execute(uuid4(), fail, client_id=a, workflow="demo", sleep=delays.append)
        assert result["review"]
        return delays

    assert retry_delays(503) == [5, 30, 120] and retry_delays(422) == []
    assert retry_delays(429, retry_after=60) == [60, 60, 120]
    runs = api.get(url).json()
    assert len(runs) == 9 and sum(r["outcome"] == "review" for r in runs) == 3
    assert all(r["finished_at"] and r["failure_reason"] for r in runs)
    assert "secret-token" not in caplog.text + str(runs)
    assert api.get(f"/v1/clients/{b}/runs").json() == []


def test_retry_same_operation_and_checkpoint(clients, api, monkeypatch):
    a, b = clients
    op = uuid4()
    url = f"/v1/runs/{op}/retry"
    headers = {"Idempotency-Key": "again"}
    assert api.post(url, params={"client_id": a}, headers=headers).status_code == 404
    assert api.post(url).status_code == 422
    from backend.app.operations import execute, commands

    def missing():
        raise ProviderError(422, "invalid")

    failed = execute(op, missing, client_id=a, workflow="sample", payload={"value": 4})
    url = f"/v1/runs/{failed['run_id']}/retry"
    assert api.post(url, params={"client_id": b}, headers=headers).status_code == 404

    def recover(client_id, operation_id, payload):
        assert (client_id, operation_id) == (a, op)
        return {"value": payload["value"] + 1}

    monkeypatch.setitem(commands, "sample", (recover, None))
    for _ in range(2):
        assert api.post(url, params={"client_id": a}, headers=headers).json() == {"value": 5}
    assert execute(op, missing, client_id=a, workflow="sample", payload={"value": 4}) == {"value": 5}
    with db.session_for(a) as session:
        runs = session.scalars(select(Run).order_by(Run.attempt)).all()
        assert [(r.operation_id, r.attempt, r.outcome) for r in runs] == [
            (op, 1, "review"), (op, 2, "success")]


def test_timeout_needs_reconciliation(clients, api, monkeypatch):
    a, _ = clients
    assert api.get(f"/v1/clients/{a}/runs").is_success
    from backend.app.operations import execute

    writes = []

    def timeout():
        writes.append("folder")
        raise ProviderError(504, "unknown")

    options = dict(client_id=a, workflow="folder", sleep=lambda _: None)
    op = uuid4()
    assert execute(op, timeout, **options)["review"]
    assert execute(op, timeout, **options)["review"]
    assert execute(uuid4(), timeout, reconcile=lambda: {"found": True}, **options) == {"found": True}
    from backend.app.operations import command, commands
    monkeypatch.setitem(commands, "folder", None)

    @command("folder", reconcile=lambda *_: {"found": True})
    def recreate(*args):
        return timeout()

    failed = execute(op, timeout, **options)
    response = api.post(f"/v1/runs/{failed['run_id']}/retry", params={"client_id": a},
                        headers={"Idempotency-Key": "reconcile"})
    assert response.json() == {"found": True}
    assert writes == ["folder", "folder"]


def test_shared_error_workflow_creates_one_incident():
    with db.engine.connect() as conn:
        assert conn.scalar(text("SELECT to_regclass('workflow_incidents')")) is not None
        count = text("SELECT count(*) FROM workflow_incidents WHERE workflow = 'AgencyFlowProbe'")
        before = conn.scalar(count)
        response = httpx.post("http://n8n:5678/webhook/recovery-probe")
        assert response.status_code == 500
        for _ in range(50):
            if conn.scalar(count) > before:
                break
            time.sleep(.2)
        assert conn.scalar(count) == before + 1


@pytest.mark.parametrize("failure", ["lost", "malformed"])
def test_uncertain_write_responses_reconcile_first(clients, monkeypatch, failure):
    from backend.app.operations import execute
    from backend.app.providers import Provider

    client_id = clients[0]
    provider = Provider()
    real_post = httpx.post
    scope = {"client_id": str(client_id)}

    op = uuid4()

    def corrupt(url, **kwargs):
        response = real_post(url, **kwargs)
        if url.endswith("/drive.folder"):
            response.raise_for_status()
            if failure == "lost":
                raise httpx.ReadError("response lost")
            return httpx.Response(200, json={"invalid": True})
        return response

    monkeypatch.setattr(httpx, "post", corrupt)

    def create():
        return provider.call("drive.folder", scope | {"name": failure}, str(op))

    def lookup():
        ledger = provider.call("ledger", scope, "inspect")
        return next(row["result"] for row in ledger["writes"] if row["key"] == str(op))

    result = execute(op, create, client_id=client_id, workflow="folder",
                     reconcile=lookup, sleep=lambda _: None)
    assert result == lookup()
    requests = provider.call("ledger", scope, "inspect")["requests"]
    assert sum(row["key"] == str(op) for row in requests) == 1


def test_restart_preserves_deadline_and_retry_budget(clients, monkeypatch):
    from datetime import UTC, datetime, timedelta
    from backend.app import operations

    class Clock(datetime):
        elapsed = 0

        @classmethod
        def now(cls, tz=UTC):
            return datetime(2026, 11, 2, tzinfo=tz) + timedelta(seconds=cls.elapsed)

    monkeypatch.setattr(operations, "datetime", Clock)
    client_id, op = clients[0], uuid4()
    options = dict(client_id=client_id, workflow="unavailable")
    calls = []

    def unavailable():
        calls.append(Clock.elapsed)
        raise ProviderError(503, "busy", retry_after=60 if len(calls) == 1 else 0)

    def stop(delay):
        raise InterruptedError

    with pytest.raises(InterruptedError):
        operations.execute(op, unavailable, sleep=stop, **options)

    Clock.elapsed = 17

    def advance(seconds):
        Clock.elapsed += seconds

    result = operations.execute(op, unavailable, sleep=advance, **options)
    assert calls == [0, 60, 90, 210]
    assert result["review"]
    assert operations.execute(op, unavailable, sleep=advance, **options) == result
    manual = (UUID(result["run_id"]), "again")
    with pytest.raises(InterruptedError):
        operations.execute(op, unavailable, sleep=stop, retry=manual, **options)
    Clock.elapsed = 212
    final = operations.execute(op, unavailable, sleep=advance, retry=manual, **options)
    assert final["review"]
    assert operations.execute(op, unavailable, sleep=advance, retry=manual, **options) == final
    assert calls == [0, 60, 90, 210, 210, 215, 245, 365]
