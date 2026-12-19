import json
from pathlib import Path
from uuid import uuid4

import httpx
from sqlalchemy import select

from backend.app import db
from backend.app.models import Campaign, Enrollment, Lead, Report, Run
from backend.app.providers import Provider
from test_enrollment import ledger, setup_campaign


def seed(api):
    cid, campaign, _ = setup_campaign(api)
    with db.session_for(cid) as session, session.begin():
        remote = session.get(Campaign, (cid, campaign)).provider_id
        for day in (2, 9, 16, 23):
            lead = Lead(client_id=cid, email=f"lead{day}@agencyflow.example")
            session.add(lead)
            session.flush()
            session.add(Enrollment(client_id=cid, campaign_id=campaign, lead_id=lead.id,
                                   recipient=lead.email))
            activity(cid, remote, day, "sent")
    return cid, remote


def activity(cid, remote, day, kind):
    key = str(uuid4())
    Provider().call("activity.record", dict(client_id=str(cid), campaign_id=remote,
        email=f"lead{day}@agencyflow.example", event=kind, event_id=key,
        occurred_at=f"2026-11-{day:02}T09:00:00Z"), key)


def test_reports_and_revisions(api):

    reports = deliveries = 0
    for _ in range(3):
        cid, remote = seed(api)
        url = f"/v1/clients/{cid}/reports/run"
        for day in (2, 9, 16, 23):
            body = dict(week_start=f"2026-11-{day:02}")
            result = api.post(url, json=body)
            assert result.status_code == 200, result.text
            assert result.json()["new_deliveries"] == 1
            assert len(result.json()["observations"]) == 3
            assert api.post(url, json=body).json()["new_deliveries"] == 0
        with db.session_for(cid) as session:
            reports += len(session.scalars(select(Report)).all())
        activity(cid, remote, 23, "opened")
        assert api.post(url, json=body).json()["new_deliveries"] == 0
        writes = ledger(cid)["writes"]
        mirrored = [w["result"] for w in writes if w["operation"] == "sheet.row"]
        latest = [m for m in mirrored if m["values"][0] == "2026-11-23"]
        assert len(mirrored) == 5 and len(latest) == 2
        assert len({m["row_id"] for m in latest}) == 1
        assert sorted(m["values"][1] for m in latest) == [1, 2]
        assert any('"opened": 1' in m["values"][-1] for m in latest)
        mail = [w["result"] for w in writes if w["operation"] == "report.deliver"]
        assert all("SIMULATED" in m["body"] and m["simulated"] for m in mail)
        deliveries += len(mail)
        with db.session_for(cid) as session:
            assert session.scalar(select(Report).filter_by(version=2)).metrics["opened"] == 1
        assert api.post(url, json=dict(body, confirmed=True)).status_code == 422
    assert (reports, deliveries) == (12, 12)


def test_manual_clock():
    with httpx.Client(base_url="http://api:8000", timeout=30) as api:
        cid, _ = seed(api)
        result = api.post("http://n8n:5678/webhook/reporting",
                          json=dict(client_id=str(cid), clock="2026-11-30T05:00:00Z"))
        assert result.is_success, result.text
        assert result.json()["new_deliveries"] == 1
    with db.session_for(cid) as session:
        assert session.scalars(select(Report)).one().week_start.isoformat() == "2026-11-23"
        assert session.scalar(select(Run).filter_by(workflow="reporting")).outcome == "success"


def test_schema():
    from backend.app.delivery import Delivery
    assert Delivery.model_json_schema() == json.loads(
        Path("workflows/power-automate/report.schema.json").read_text())


def test_capped_summary(api, monkeypatch):
    cid, _ = seed(api)
    url = f"/v1/clients/{cid}/reports/run"
    assert api.post(url, json=dict(week_start="2026-11-02")).json()["new_deliveries"] == 1
    monkeypatch.setenv("AI_MONTHLY_USD", json.dumps({str(cid): "0.000001"}))
    monkeypatch.setenv("AI_INPUT_PER_MILLION", "1")
    monkeypatch.setenv("AI_OUTPUT_PER_MILLION", "1")
    monkeypatch.setenv("AI_MODEL", "test")
    monkeypatch.setenv("OPENAI_MODE", "connected")
    monkeypatch.setenv("AGENCYFLOW_MODE", "connected")
    result = api.post(url, json=dict(week_start="2026-11-09")).json()
    assert result["used_template"] and len(result["observations"]) == 3
    monkeypatch.setenv("MICROSOFT_MODE", "connected")
    monkeypatch.setenv("MICROSOFT_TOKEN", "fixture")
    monkeypatch.setenv("TEST_RECIPIENTS", "reports@agencyflow.example")
    assert api.post(url, json=dict(week_start="2026-11-16")).json()["review"]
    assert len([w for w in ledger(cid)["writes"] if w["operation"] == "report.deliver"]) == 2


def test_late_open_revises_next_week_comparison_once(api):
    cid, remote = seed(api)
    url = f"/v1/clients/{cid}/reports/run"
    for week in ("2026-11-02", "2026-11-09"):
        assert api.post(url, json={"week_start": week}).json()["new_deliveries"] == 1

    activity(cid, remote, 2, "opened")
    for _ in range(2):
        assert api.post(url, json={"week_start": "2026-11-09"}).json()["new_deliveries"] == 0
    with db.session_for(cid) as session:
        revisions = session.scalars(select(Report).where(Report.version > 1)
                                    .order_by(Report.week_start)).all()
        assert [row.version for row in revisions] == [2, 2]
        assert revisions[0].metrics["opened"] == 1
        assert revisions[1].metrics["delta"]["open_rate"] == -100
    writes = ledger(cid)["writes"]
    assert sum(w["operation"] == "report.deliver" for w in writes) == 2
    mirrored = [w["result"]["values"] for w in writes if w["operation"] == "sheet.row"]
    assert len(mirrored) == 4
    second = next(values for values in mirrored if values[:2] == ["2026-11-09", 2])
    assert json.loads(second[-1])[0]["delta"]["open_rate"] == -100
