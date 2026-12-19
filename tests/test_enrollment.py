from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app import db
from backend.app.models import Activity, Campaign, Client, Enrollment, Lead, Suppression, Workspace
from backend.app.providers import Provider
from backend.app.qualification import suppression_key


def setup_campaign(api):
    cid, campaign = uuid4(), uuid4()
    scope = dict(client_id=str(cid))
    named = dict(scope, name="Test")
    provider = Provider()
    folder = provider.call("drive.folder", named, "folder")
    sheet = provider.call("sheet.create", dict(named, folder_id=folder["id"]), "sheet")
    remote = provider.call("campaign.create", named, "campaign")
    with Session(db.engine) as session, session.begin():
        session.add(Client(id=cid, name="Test"))
        session.flush()
        session.add(Workspace(client_id=cid, resources=dict(sheet_id=sheet["id"], campaign_id=remote["id"])))
        session.add(Campaign(id=campaign, client_id=cid, provider_id=remote["id"]))
        for email in ("a@example.test", "b@example.test"):
            session.add(Lead(client_id=cid, email=email, profile=dict(
                fit=True, review=False, company="Test", excerpt="Test makes widgets.")))
    base = f"/v1/clients/{cid}"
    target = dict(campaign_id=str(campaign))
    draft = min(api.post(base + "/drafts", json=target).json()["drafts"], key=lambda row: row["recipient"])
    decision = dict(target, version=1, recipient=draft["recipient"], actor="Reviewer")
    assert api.post(base + "/drafts/" + draft["id"] + "/approve", json=decision).is_success
    return cid, campaign, draft


def ledger(cid):
    return Provider().call("ledger", dict(client_id=str(cid)), "check")


@pytest.mark.parametrize("scenario", [None, "timeout_after_write"])
def test_enroll_once(api, scenario):
    cid, campaign, draft = setup_campaign(api)
    path = f"/v1/clients/{cid}/campaigns/{campaign}/enrollments"
    body = dict(draft_id=draft["id"], scenario=scenario)
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda _: api.post(path, json=body), range(2)))
    assert 200 in [r.status_code for r in responses]
    assert all(r.status_code in (200, 409) for r in responses)
    result = api.post(path, json=body).json()
    state = ledger(cid)
    ops = [r["operation"] for r in state["requests"]]
    assert ops.count("campaign.enroll") == 1
    if scenario:
        assert ops.index("campaign.lookup") > ops.index("campaign.enroll")
    writes = [w["result"] for w in state["writes"] if w["operation"] == "campaign.enroll"]
    assert len(writes) == 1 and writes[0]["opening_line"] == draft["content"]
    with db.session_for(cid) as session:
        row = session.scalars(select(Enrollment)).one()
        assert row.provider_id == result["provider_id"] == writes[0]["id"]
        assert row.enrolled_at and not session.scalar(select(Activity))
    mirror = [w["result"] for w in state["writes"] if w["operation"] == "sheet.row"]
    assert len(mirror) == 1 and mirror[0]["row_id"] == draft["lead_id"]
    assert "enrolled" in mirror[0]["values"]


@pytest.mark.parametrize("block", ["suppressed", "edited", "active"])
def test_dispatch_checks(api, block):
    cid, campaign, draft = setup_campaign(api)
    base = f"/v1/clients/{cid}"
    if block == "edited":
        assert api.patch(base + "/drafts/" + draft["id"], json=dict(version=1, content="Changed")).is_success
    with db.session_for(cid) as session, session.begin():
        if block == "suppressed":
            session.add(Suppression(address_hash=suppression_key(draft["recipient"])))
        if block == "active":
            session.get(Campaign, (cid, campaign)).paused = False
    response = api.post(base + f"/campaigns/{campaign}/enrollments", json=dict(draft_id=draft["id"]))
    assert response.status_code == 409
    assert "campaign.enroll" not in [w["operation"] for w in ledger(cid)["requests"]]


def test_approved_webhook():
    with httpx.Client(base_url="http://api:8000", timeout=30) as api:
        cid, campaign, draft = setup_campaign(api)
        target = dict(client_id=str(cid), campaign_id=str(campaign))
        path = "http://n8n:5678/webhook/campaign"
        response = api.post(path, json=dict(target, action="enroll-approved"))
        assert response.json()["enrolled"] == 1
        assert api.post(path, json=dict(target, draft_id=draft["id"])).json()["provider_id"]
        assert [w["operation"] for w in ledger(cid)["requests"]].count("campaign.enroll") == 1
