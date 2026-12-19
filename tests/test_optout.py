import hashlib
import hmac
import json
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app import db, enrollments, operations
from backend.app.models import Activity, AIUsage, Enrollment, Run, Suppression
from backend.app.providers import ProviderError
from backend.app.qualification import suppression_key
from test_enrollment import ledger, setup_campaign


def signed(data):
    body = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    return {"X-Demo-Signature": hmac.new(b"agencyflow-public-fixture-v1", body, hashlib.sha256).hexdigest()}


def reply(cid, campaign, draft):
    return dict(provider_event_id=str(uuid4()), kind="reply", recipient=draft["recipient"],
                occurred_at="2026-11-02T08:00:00+00:00", text="Please unsubscribe me.",
                campaign_id=str(campaign), client_id=str(cid))


def enroll(api, cid, campaign, draft):
    path = f"/v1/clients/{cid}/campaigns/{campaign}/enrollments"
    return api.post(path, json={"draft_id": draft["id"]})


def test_authenticate_before_quarantine(api, monkeypatch):
    event = reply(uuid4(), uuid4(), {"recipient": "a@example.test"})
    path = "/v1/hooks/demo"
    assert api.post(path, json=event, headers=signed(dict(event, text="changed"))).status_code == 401
    assert api.post("/v1/hooks/other", json=event, headers=signed(event)).status_code == 401
    from backend.app.models import InboundEvent
    with Session(db.engine) as session:
        assert not session.scalar(select(InboundEvent))
    assert api.post(path, json=event, headers=signed(event)).json()["quarantined"]
    with Session(db.engine) as session:
        assert session.scalars(select(InboundEvent)).one().quarantined
        assert not session.scalar(select(Suppression))
    with db.session_for(uuid4()) as session:
        assert not session.scalar(select(InboundEvent))
    monkeypatch.setenv("LEMLIST_MODE", "connected")
    assert api.post(path, json=event, headers=signed(event)).status_code == 401


def test_unsubscribe_during_retry(api):
    cid, campaign, draft = setup_campaign(api)
    assert enroll(api, cid, campaign, draft).is_success
    other, target, pending = setup_campaign(api)
    assert pending["recipient"] == draft["recipient"]
    event = dict(reply(cid, campaign, draft), scenario="removal_failed")
    path = "/v1/hooks/demo"
    with db.session_for(other) as session:
        remote, _, _, _, approval = enrollments.checked(session, other, target, UUID(pending["id"]))
        payload = dict(campaign_id=str(target), draft_id=pending["id"], approval_id=str(approval.id),
                       provider_id=remote.provider_id, scenario=None)
    op = uuid4()
    attempts = []

    def delayed():
        if not attempts:
            attempts.append(True)
            raise ProviderError(503, "Unavailable")
        return enrollments.dispatch(other, op, payload)

    def opt_out(_):
        result = api.post(path, json=event, headers=signed(event))
        assert result.is_success
        assert api.post(path, json=event, headers=signed(event)).json() == result.json()

    assert operations.execute(op, delayed, client_id=other, workflow="enrollment",
                              payload=payload, sleep=opt_out)["review"]
    assert enroll(api, other, target, pending).status_code == 409
    assert not any(r["operation"] == "campaign.enroll" for r in ledger(other)["requests"])
    with db.session_for(cid) as session:
        assert session.get(Suppression, suppression_key(draft["recipient"]))
        assert session.scalars(select(Enrollment)).one().followups_stopped
        assert session.scalars(select(Activity)).one().kind == "reply"
        assert not session.scalar(select(AIUsage).filter_by(task="reply"))
        jobs = session.scalars(select(Run).filter_by(workflow="removal").order_by(Run.attempt)).all()
        assert [r.outcome for r in jobs] == ["retry", "success"]
        assert len({r.operation_id for r in jobs}) == 1
    assert sum(w["operation"] == "campaign.opt_out" for w in ledger(cid)["writes"]) == 1


def test_all_memberships_and_reused_id(api):
    first, second = setup_campaign(api), setup_campaign(api)
    for target in first, second:
        assert enroll(api, *target).is_success
    event = dict(reply(*first), text="Please stop contacting me.")
    path = "/v1/hooks/demo"
    forged = dict(event, client_id=str(second[0]), provider_event_id=str(uuid4()))
    assert api.post(path, json=forged, headers=signed(forged)).json()["quarantined"]
    assert api.post(path, json=event, headers=signed(event)).json()["suppressed"]
    changed = dict(event, text="Changed")
    assert api.post(path, json=changed, headers=signed(changed)).status_code == 409
    for cid, campaign, draft in first, second:
        with db.session_for(cid) as session:
            assert session.scalars(select(Enrollment)).one().followups_stopped
        assert sum(w["operation"] == "campaign.opt_out" for w in ledger(cid)["writes"]) == 1
        replay = api.post(f"/v1/clients/{cid}/campaigns/{campaign}/enrollments/approved")
        assert replay.json()["enrolled"] == 1
        assert sum(w["operation"] == "campaign.enroll" for w in ledger(cid)["requests"]) == 1


def test_n8n_signed_activity():
    with httpx.Client(base_url="http://api:8000", timeout=30) as api:
        cid, campaign, draft = setup_campaign(api)
        assert enroll(api, cid, campaign, draft).is_success
        event = reply(cid, campaign, draft)
        event.pop("text")
        event["kind"] = "sent"
        path = "http://n8n:5678/webhook/replies"
        assert api.post(path, json=event).status_code == 401
        response = api.post(path, json=event, headers=signed(event))
        assert response.is_success
        with db.session_for(cid) as session:
            row = session.get(Activity, (cid, UUID(response.json()["event_id"])))
            assert row.kind == "sent" and row.provider_event_id == event["provider_event_id"]
            assert session.scalars(select(Run).filter_by(workflow="events")).one().outcome == "success"


def test_stop_phrases():
    from backend.app.suppression import explicit_stop
    assert explicit_stop("Please stop.")
    assert explicit_stop("Take me off your list")
    assert not explicit_stop("Please stop by our office.")


@pytest.mark.parametrize("from_pending", [True, False])
def test_opt_out_before_timeout_reconciliation(api, monkeypatch, from_pending):
    cid, campaign, draft = setup_campaign(api)
    other = setup_campaign(api)
    assert enroll(api, *other).is_success
    original = enrollments.reconcile
    results = []

    def reconcile(*args):
        source = (cid, campaign, draft) if from_pending else other
        event = dict(reply(*source), kind="unsubscribe", text="")
        results.append(api.post("/v1/hooks/demo", json=event, headers=signed(event)).json())
        return original(*args)

    monkeypatch.setattr(enrollments, "reconcile", reconcile)
    path = f"/v1/clients/{cid}/campaigns/{campaign}/enrollments"
    response = api.post(path, json=dict(draft_id=draft["id"], scenario="timeout_after_write"))
    assert results[0]["suppressed"] and not results[0]["quarantined"]
    assert response.json()["review"]
    assert enroll(api, cid, campaign, draft).status_code == 409
    for client in cid, other[0]:
        with db.session_for(client) as session:
            assert session.scalars(select(Enrollment)).one().followups_stopped
        writes = [w["operation"] for w in ledger(client)["writes"]]
        assert writes.count("campaign.enroll") == writes.count("campaign.opt_out") == 1
