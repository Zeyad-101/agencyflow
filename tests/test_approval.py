from uuid import UUID, uuid4

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app import db
from backend.app.models import Approval, Campaign, Client, Lead
from demo.generate import generate


def prepare(cid, campaign, rows):
    data = generate(4217)
    with Session(db.engine) as session, session.begin():
        session.add(Client(id=cid, name="Test"))
        session.flush()
        session.add(Campaign(client_id=cid, id=campaign))
        for row in rows:
            profile = dict(row, fit=True, review=False, excerpt=data["sites"][row["domain"]])
            session.add(Lead(client_id=cid, id=UUID(row["source_row_id"]), email=row["email"], profile=profile))


def test_manual_review_and_edits(api):
    cid, campaign = uuid4(), uuid4()
    row = generate(4217)["rows"][0]
    prepare(cid, campaign, [row])
    base = f"/v1/clients/{cid}"
    body = dict(campaign_id=str(campaign))
    response = api.post(base + "/drafts", json=body)
    assert response.status_code == 200, response.text
    draft = response.json()["drafts"][0]
    assert draft["requires_approval"] and row["company"] in draft["content"]
    assert draft["pain_point"] is None
    path = base + "/drafts/" + draft["id"]
    action = dict(body, recipient=row["email"], actor="Reviewer", version=1)
    for change in [dict(campaign_id=str(uuid4())), dict(recipient="x@example.com")]:
        assert api.post(path + "/approve", json=action | change).status_code == 409
    for _ in range(2):
        assert not api.post(path + "/approve", json=action).json()["requires_approval"]
    edited = api.patch(path, json=dict(version=1, content="Edited opening.")).json()
    assert edited["requires_approval"] and edited["version"] == 2
    assert api.post(path + "/approve", json=action).status_code == 409
    action.update(version=2)
    assert api.post(path + "/approve", json=action).is_success
    key = str(uuid4())
    edit = dict(row_id=row["source_row_id"], version=1, name="Updated")
    result = api.post(base + "/imports", json=dict(import_id=key, source="sheets", rows=[edit]),
                      headers={"Idempotency-Key": key})
    assert result.json()["updated"] == 1
    assert api.get(base + "/drafts").json()[0]["requires_approval"]
    assert api.post(path + "/approve", json=action).status_code == 409


def test_recorded_replay_only(api, monkeypatch):
    path = "/v1/demo/replay/drafts"
    assert api.post(path).status_code == 409
    data = generate(4217)
    for account, count in zip(data["clients"], [162, 139, 109]):
        rows = [r for r in data["rows"] if r["client_id"] == account["id"]]
        prepare(UUID(account["id"]), UUID(account["campaign_id"]), rows[:count])
    row = data["rows"][0]
    cid, lid = UUID(row["client_id"]), UUID(row["source_row_id"])
    with db.session_for(cid) as session, session.begin():
        lead = session.get(Lead, (cid, lid))
        lead.profile = dict(lead.profile, name="Different person")
    assert api.post(path).status_code == 409
    with db.session_for(cid) as session, session.begin():
        lead = session.get(Lead, (cid, lid))
        lead.profile = dict(lead.profile, name=row["name"])
    for _ in range(2):
        result = api.post(path)
        assert result.status_code == 200, result.text
        assert (result.json()["approved"], result.json()["pending"]) == (380, 30)
    with Session(db.engine) as session:
        records = session.scalars(select(Approval)).all()
        assert len(records) == 380
        assert all(a.source == "synthetic" and a.actor == "Demo reviewer" and a.approved_at for a in records)
    monkeypatch.setenv("AGENCYFLOW_MODE", "connected")
    assert api.post(path).status_code == 403
    drafts = f"/v1/clients/{cid}/drafts"
    draft = next(d for d in api.get(drafts).json() if d["lead_id"] == str(lid))
    assert draft["requires_approval"]
    action = dict(recipient=row["email"], actor="Reviewer", campaign_id=draft["campaign_id"], version=1)
    result = api.post(f"{drafts}/{draft['id']}/approve", json=action).json()
    assert result["source"] == "operator" and not result["requires_approval"]
    assert result["content"] == draft["content"] and result["version"] == 2
    with db.session_for(cid) as session:
        records = session.scalars(select(Approval).filter_by(draft_id=UUID(draft["id"])))
        assert {(a.actor, a.source) for a in records} == {("Demo reviewer", "synthetic"), ("Reviewer", "operator")}


def test_long_evidence_requires_review(api):
    cid, campaign = uuid4(), uuid4()
    row = generate(4217)["rows"][0]
    prepare(cid, campaign, [row])
    with db.session_for(cid) as session, session.begin():
        lead = session.scalar(select(Lead))
        lead.profile = dict(lead.profile, excerpt="Introduction " * 25 + row["company"])
    result = api.post(f"/v1/clients/{cid}/drafts", json=dict(campaign_id=str(campaign))).json()
    assert result["drafts"] == []
    assert result["review_ids"] == [row["source_row_id"]]


def test_campaign_webhook_pauses_for_review():
    cid, campaign = uuid4(), uuid4()
    row = generate(4217)["rows"][0]
    prepare(cid, campaign, [row])
    body = dict(client_id=str(cid), campaign_id=str(campaign), lead_ids=[row["source_row_id"]])
    for _ in range(2):
        result = httpx.post("http://n8n:5678/webhook/campaign", json=body, timeout=30)
        assert result.status_code == 200, result.text
        assert result.json()["pending"] == 1 and result.json()["approved"] == 0
