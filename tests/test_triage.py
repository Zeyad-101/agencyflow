import json
from collections import Counter
from pathlib import Path
from uuid import UUID

import httpx
from sqlalchemy import select

from backend.app import db, events
from backend.app.models import Enrollment, Lead
from demo.generate import generate
from test_enrollment import ledger, setup_campaign
from test_optout import enroll, reply


def post(api, event, path="/v1/hooks/demo"):
    result = api.post(path, json=event, headers={"X-Demo-Signature": events.sign_demo(event)})
    assert result.is_success, result.text
    assert "action" in result.json()
    return result.json()


def test_seed_routing(api):
    cid, campaign, _ = setup_campaign(api)
    replies = generate(4217)["replies"]
    with db.session_for(cid) as session, session.begin():
        for event in replies:
            lead = Lead(client_id=cid, email=event["recipient"])
            session.add(lead)
            session.flush()
            session.add(Enrollment(client_id=cid, campaign_id=campaign, lead_id=lead.id,
                                   recipient=lead.email))
    counts = Counter()
    for event in replies:
        data = dict(reply(cid, campaign, event), text=event["text"], occurred_at=event["occurred_at"])
        action = post(api, data)["action"]
        label = action["category"]
        counts[label] += 1
        if label == "interested":
            assert action["draft"] and action["review"]
        if label == "not_now":
            assert action["review_on"] == "2027-01-01"
        if label == "out_of_office":
            assert action["review_on"] == "2026-12-02"
        if label == "referral":
            assert action["review"] and action["paused"]
    labels = ["interested", "not_now", "not_interested", "out_of_office", "unsubscribe", "referral"]
    assert [counts[k] for k in labels] == [10, 12, 14, 8, 4, 2]
    writes = ledger(cid)["writes"]
    alerts = [w["result"] for w in writes if w["operation"] == "inbox.send"]
    assert len(alerts) == 10 and all(a["recipient"] == "owner@agencyflow.example" for a in alerts)
    rows = [w["result"]["values"] for w in writes if w["operation"] == "sheet.row"]
    assert Counter(row[0] for row in rows) == counts
    assert sum(row[1] == "stopped" for row in rows) == 18
    with db.session_for(cid) as session:
        assert all(e.followups_stopped for e in session.scalars(select(Enrollment)))


def test_review_cases(api):
    target = setup_campaign(api)
    assert enroll(api, *target).is_success
    cases = json.loads(Path("demo/fixtures/replies.json").read_text())
    for name, text in cases.items():
        action = post(api, dict(reply(*target), text=text))["action"]
        assert action["paused"] and action["review"] and not action["review_on"], name
    assert not any(w["operation"] == "inbox.send" for w in ledger(target[0])["writes"])


def test_n8n_interested_replay():
    with httpx.Client(base_url="http://api:8000", timeout=30) as api:
        target = setup_campaign(api)
        assert enroll(api, *target).is_success
        data = dict(reply(*target), text="I'm interested. Can we schedule a call?")
        path = "http://n8n:5678/webhook/replies"
        result = post(api, data, path)
        assert result["action"]["new_alerts"] == 1
        assert post(api, data, path)["action"]["new_alerts"] == 0
        from backend.app.triage import route_reply
        duplicate = route_reply(UUID(result["event_id"]))
        assert duplicate.new_alerts == 0 and duplicate.draft
        assert sum(w["operation"] == "inbox.send" for w in ledger(target[0])["writes"]) == 1
