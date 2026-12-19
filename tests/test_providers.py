from uuid import uuid4

import httpx
import pytest


@pytest.fixture
def provider():
    from backend.app.providers import Provider
    return Provider()


def test_reset_refuses_connected_storage(provider, monkeypatch):
    scope = {"client_id": str(uuid4())}
    provider.call("form.submit", scope | {"company": "Example"}, "form")
    monkeypatch.setenv("AGENCYFLOW_MODE", "connected")
    with pytest.raises(ValueError):
        provider.reset_demo(scope["client_id"])
    assert provider.call("ledger", scope, "inspect")["writes"]
    monkeypatch.setenv("AGENCYFLOW_MODE", "demo")
    provider.reset_demo(scope["client_id"])
    assert not provider.call("ledger", scope, "inspect")["writes"]


def test_capture_once(provider, stack, monkeypatch):
    monkeypatch.setenv("LEMLIST_API_KEY", "dummy")
    assert stack.ready("simulator")
    client = str(uuid4())
    message = dict(client_id=client, recipient="review@example.test", subject=client, body="Sample")
    result = provider.call("report.deliver", message, "report")
    assert result == provider.call("report.deliver", message, "report")
    assert result["simulated"]
    ledger = provider.call("ledger", {"client_id": client}, "inspect")
    assert len(ledger["requests"]) == 2
    assert all(r["destination"] == "mail" for r in ledger["requests"])
    assert len(ledger["writes"]) == 1
    inbox = httpx.get("http://mail:8025/api/v1/search", params={"query": "subject:" + client})
    assert [item["Subject"] for item in inbox.json()["messages"]] == ["[Simulation] " + client]


@pytest.mark.parametrize(("operation", "body", "html"), [
    ("report.deliver", "<p>SIMULATED</p><table><tr><td>North &amp; South</td></tr></table>", True),
    ("report.deliver", '<p onclick="alert(1)">Unexpected</p>', False),
    ("inbox.send", "<p>Preview</p>", False),
])
def test_capture_formats(provider, operation, body, html):
    client = str(uuid4())
    provider.call(operation, dict(client_id=client, recipient="review@example.test",
                                  subject=client, body=body), "format")
    api = "http://mail:8025/api/v1"
    search = httpx.get(f"{api}/search", params={"query": "subject:" + client}).raise_for_status()
    item, = search.json()["messages"]
    mail = httpx.get(f"{api}/message/{item['ID']}").raise_for_status().json()
    if html:
        assert mail["HTML"].strip() == body
        assert "North & South" in mail["Text"] and "<table>" not in mail["Text"]
    else:
        assert not mail["HTML"]
        assert mail["Text"].strip() == body


def test_sandbox_guard(provider, monkeypatch):
    from backend.app.providers import Provider, ProviderError
    monkeypatch.setenv("MICROSOFT_MODE", "connected")
    payload = {"client_id": str(uuid4()), "recipient": "outside@example.test"}
    with pytest.raises(ProviderError) as error:
        Provider().call("report.deliver", payload, "report")
    assert error.value.status_code == 503
    monkeypatch.setenv("MICROSOFT_TOKEN", "dummy")
    monkeypatch.setenv("TEST_RECIPIENTS", "inside@example.test")
    with pytest.raises(ProviderError) as error:
        Provider().call("report.deliver", dict(payload, confirmed=True), "report")
    assert error.value.status_code == 403
    with pytest.raises(ProviderError) as error:
        Provider().call("report.deliver", dict(payload, recipient="inside@example.test"), "report")
    assert error.value.status_code == 403
    assert provider.call("ledger", {"client_id": payload["client_id"]}, "inspect")["requests"] == []


def test_resources_and_recovery(provider):
    from backend.app.providers import ProviderError
    scope = {"client_id": str(uuid4())}
    def call(op, key, **data):
        return provider.call(op, scope | data, key)

    call("form.submit", "form", company="Example")
    folder = call("drive.folder", "folder", name="Example")
    sheet = call("sheet.create", "sheet", folder_id=folder["id"], name="Leads")
    call("sheet.row", "row", sheet_id=sheet["id"], row_id="1", values=["Example"])
    assert call("sheet.rows", "read", sheet_id=sheet["id"])["rows"][0]["values"] == ["Example"]
    campaign = call("campaign.create", "campaign", name="Example")
    assert campaign["status"] == "paused"
    target = dict(campaign_id=campaign["id"], email="demo@example.test")
    with pytest.raises(ProviderError) as error:
        call("campaign.enroll", "enroll", scenario="timeout_after_write", **target)
    assert error.value.status_code == 504
    enrolled = call("campaign.lookup", "lookup", **target)
    assert enrolled["id"] == call("campaign.enroll", "duplicate", **target)["id"]
    with pytest.raises(ProviderError) as error:
        call("campaign.enroll", "enroll", **(target | {"email": "other@example.test"}))
    assert error.value.status_code == 409
    call("activity.record", "sent", **target, event="sent")
    assert call("activity.feed", "feed", campaign_id=campaign["id"])["events"][0]["event"] == "sent"
    call("campaign.opt_out", "stop", **target)
    assert call("campaign.lookup", "lookup", **target)["status"] == "removed"
    with pytest.raises(ProviderError) as error:
        call("campaign.enroll", "again", **target)
    assert error.value.status_code == 403
    writes = call("ledger", "inspect")["writes"]
    assert sum(row["operation"] == "campaign.enroll" for row in writes) == 1


@pytest.mark.parametrize(("op", "fields"), [
    ("form.submit", {}),
    ("form.submit", {"company": "  "}),
    ("drive.folder", {"name": ["wrong"]}),
    ("campaign.create", {"name": "Unsafe", "status": "active"}),
    ("sheet.create", {"name": "Missing folder"}),
    ("sheet.row", {"sheet_id": "bad", "row_id": "", "values": []}),
    ("campaign.enroll", {"campaign_id": str(uuid4()), "email": "bad"}),
    ("activity.record", {"campaign_id": str(uuid4()), "email": "a@example.test"}),
    ("inbox.send", {"recipient": "invalid", "subject": "Hello", "body": "Test"}),
])
def test_invalid_requests_never_write(provider, op, fields):
    from backend.app.providers import ProviderError
    scope = {"client_id": str(uuid4())}
    with pytest.raises(ProviderError) as error:
        provider.call(op, scope | fields, "invalid")
    assert error.value.status_code == 422
    assert not provider.call("ledger", scope, "inspect")["writes"]


@pytest.mark.parametrize(("op", "field"), [
    ("form.submit", "company"), ("drive.folder", "name"), ("campaign.create", "name"),
])
def test_keys_bind_to_one_input(provider, op, field):
    from backend.app.providers import ProviderError
    payload = {"client_id": str(uuid4()), field: "Example"}
    first = provider.call(op, payload, "one")
    assert first == provider.call(op, payload, "one")
    with pytest.raises(ProviderError) as error:
        provider.call(op, payload | {field: "Changed"}, "one")
    assert error.value.status_code == 409


def test_malformed_provider_response_is_rejected(provider, monkeypatch):
    from backend.app.providers import ProviderError
    payload = {"client_id": str(uuid4()), "name": "Example"}
    malformed = payload | {"id": str(uuid4()), "status": "active", "simulated": True}
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: httpx.Response(200, json=malformed))
    with pytest.raises(ProviderError) as error:
        provider.call("campaign.create", payload, "one")
    assert error.value.status_code == 502


@pytest.mark.parametrize("op", ["campaign.enroll", "campaign.opt_out"])
def test_duplicate_reserves_fresh_key_without_second_write(provider, op):
    from backend.app.providers import ProviderError
    scope = {"client_id": str(uuid4())}
    campaign = provider.call("campaign.create", scope | {"name": "Example"}, "create")
    payload = scope | {"campaign_id": campaign["id"], "email": "one@example.test"}
    first = provider.call(op, payload, "first")
    assert provider.call(op, payload, "second") == first
    with pytest.raises(ProviderError) as error:
        provider.call(op, payload | {"email": "two@example.test"}, "second")
    assert error.value.status_code == 409
    ledger = provider.call("ledger", scope, "inspect")
    assert [r["key"] for r in ledger["writes"] if r["operation"] == op] == ["first"]


def test_malformed_ledger_entry_is_rejected(provider, monkeypatch):
    from backend.app.providers import ProviderError
    scope = {"client_id": str(uuid4())}
    malformed = {"simulated": True, "requests": [{}], "writes": []}
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: httpx.Response(200, json=malformed))
    with pytest.raises(ProviderError) as error:
        provider.call("ledger", scope, "inspect")
    assert error.value.status_code == 502
