import json
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from backend.app.providers import Provider, ProviderError

DATA = json.loads((Path(__file__).parent / "fixtures/provider_contracts.json").read_text())
CID = str(uuid4())
TARGET = dict(campaign_id="cam_test", email="a@example.test")


@pytest.fixture
def wire(monkeypatch):
    from backend.app import connected

    requests, replies = [], []

    def send(request):
        requests.append(request)
        reply = replies.pop(0)
        return reply if isinstance(reply, httpx.Response) else httpx.Response(200, json=reply)

    monkeypatch.setattr(connected, "transport", httpx.MockTransport(send))
    for name in ("AGENCYFLOW", "LEMLIST", "GOOGLE", "MICROSOFT", "OPENAI"):
        monkeypatch.setenv(name + "_MODE", "connected")
    for name in ("GOOGLE_TOKEN", "OPENAI_API_KEY", "LEMLIST_API_KEY", "MICROSOFT_TOKEN"):
        monkeypatch.setenv(name, "dummy")
    monkeypatch.setenv("CONNECTED_CLIENT_ID", CID)
    monkeypatch.setenv("TEST_FOLDERS", "root_test,child_test")
    monkeypatch.setenv("TEST_CAMPAIGNS", "cam_test")
    monkeypatch.setenv("TEST_RECIPIENTS", TARGET["email"])
    return requests, replies


def call(op, **data):
    return Provider().call(op, {"client_id": CID, **data}, "stable")


def test_denied_before_io(wire, monkeypatch):
    for op, payload in [
        ("campaign.lookup", dict(TARGET, campaign_id="production")),
        ("campaign.lookup", dict(TARGET, client_id=str(uuid4()))),
        ("campaign.enroll", dict(TARGET, confirmed=True)),
        ("activity.record", TARGET),
        ("report.deliver", dict(recipient=TARGET["email"], confirmed=True)),
        ("sheet.create", dict(folder_id="other", name="test")),
    ]:
        with pytest.raises(ProviderError):
            call(op, **payload)
    monkeypatch.delenv("LEMLIST_API_KEY")
    with pytest.raises(ProviderError):
        call("campaign.lookup", **TARGET)
    assert not wire[0]


@pytest.mark.parametrize("op,extra,mime", [
    ("drive.folder", {}, "folder"),
    ("sheet.create", {"folder_id": "child_test"}, "spreadsheet"),
])
def test_provision_and_reconcile(wire, op, extra, mime):
    requests, replies = wire
    replies.extend([{"files": []}, {"id": "new"}])
    assert call(op, name="Test", **extra)["id"] == "new"
    body = json.loads(requests[1].content)
    assert body["mimeType"] == "application/vnd.google-apps." + mime
    assert body["parents"] == [extra.get("folder_id", "root_test")]
    replies.append({"files": [dict(body, id="new")]})
    assert call(op, name="Test", **extra)["id"] == "new"
    assert [r.method for r in requests] == ["GET", "POST", "GET"]
    assert body["appProperties"]["operation"] in requests[-1].url.params["q"]


def test_paused_only_and_scoped_leads(wire):
    requests, replies = wire
    replies.extend([dict(DATA["campaign"], status="running"), DATA["campaign"],
                    DATA["lead"], DATA["events"], DATA["lead"]])
    with pytest.raises(ProviderError):
        call("campaign.create", name="Trial")
    assert call("campaign.create", name="Trial")["status"] == "paused"
    assert call("campaign.lookup", **TARGET)["id"] == "lea_test"
    feed = call("activity.feed", campaign_id="cam_test")
    assert feed["events"][0]["event"] == "sent"
    assert call("campaign.opt_out", **TARGET)["status"] == "removed"
    assert requests[2].url.params["email"] == TARGET["email"]
    assert requests[3].url.params["campaignId"] == "cam_test"
    assert requests[-1].method == "DELETE"
    assert requests[-1].url.path == "/api/campaigns/cam_test/leads/a@example.test"


def test_no_sample_on_error(wire):
    wire[1].append(httpx.Response(503, text="private"))
    with pytest.raises(ProviderError) as error:
        call("campaign.opt_out", **TARGET)
    assert error.value.uncertain and "private" not in str(error.value)
    assert len(wire[0]) == 1


def test_structured_response(wire):
    from backend.app import ai
    wire[1].append(DATA["ai"])
    evidence = {"excerpt": "A hospitality studio in Dubai."}
    result = ai.complete(instructions="Assess fit for hospitality", evidence=json.dumps(evidence),
                         schema=ai.Fit.model_json_schema(),
                         model="test", max_input_tokens=20000, max_output_tokens=300)
    fit = ai.validate("fit", evidence, result[0])
    assert fit.review and fit.fit is True and fit.score == 85
    assert fit.evidence_refs == ["excerpt"] and fit.reason == "Hospitality studio"
    assert result[1:] == (91, 46)
    body = json.loads(wire[0][0].content)
    assert body["text"]["format"]["strict"] and body["store"] is False
    assert body["max_output_tokens"] == 300


def test_draft_contract_only(wire):
    report = dict(report_id=str(uuid4()), recipient=TARGET["email"], simulated=False,
                  html="<p>Test</p>", version=1, confirmed=True)
    with pytest.raises(ProviderError) as error:
        call("report.deliver", **dict(report, version=2))
    assert error.value.status_code == 403
    with pytest.raises(ProviderError) as error:
        call("report.deliver", **report)
    assert error.value.status_code == 503
    assert not wire[0]
