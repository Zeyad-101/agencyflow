"""Run the imported workflows against the immutable November scenario."""
import json
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid5

import httpx
from fastapi import HTTPException

from backend.app import drafts, events
from demo.generate import START

SEED = json.loads(Path("demo/fixtures/baseline.json").read_text())


def invoke(client, workflow, body):
    headers = {"X-Demo-Signature": events.sign_demo(body)} if workflow == "replies" else {}
    response = client.post(workflow, json=body, headers=headers)
    response.raise_for_status()
    result = response.json()
    if result.get("review") or result.get("quarantined"):
        raise HTTPException(409, f"{workflow} requires review")
    return result


def period(client, cid, week):
    clock = START + timedelta(weeks=week + 1)
    return invoke(client, "reporting", dict(client_id=cid, clock=clock.isoformat()))


def batch(account, walkthrough=False):
    cid = account["id"]
    rows = [r for r in SEED["rows"] if r["client_id"] == cid]
    if walkthrough:
        rows = [rows[0], rows[-1]]
    key = uuid5(UUID(cid), "walkthrough" if walkthrough else "full")
    return dict(client_id=cid, source="seed", import_id=str(key), rows=rows)


def full(client):
    campaigns = []
    for account in SEED["clients"]:
        result = invoke(client, "onboarding", account)
        if not result.get("resources", {}).get("welcome_id"):
            raise HTTPException(409, "Incomplete onboarding")
        campaigns.append(dict(client_id=account["id"], campaign_id=account["campaign_id"]))
    for account in SEED["clients"]:
        invoke(client, "leads", batch(account))
    for target in campaigns:
        invoke(client, "campaign", target)
    decisions = drafts.replay()
    total = sum(invoke(client, "campaign", dict(target, action="enroll-approved"))["enrolled"]
                for target in campaigns)
    for event in sorted(SEED["activities"] + SEED["replies"], key=lambda e: e["occurred_at"]):
        invoke(client, "replies", event)
    deliveries = sum(period(client, c["client_id"], w)["new_deliveries"]
                     for w in range(4) for c in campaigns)
    return dict(decisions, enrollments=total, new_deliveries=deliveries, paused_for_approval=False)


def walkthrough(client, request):
    account = SEED["clients"][0]
    cid = account["id"]
    target = dict(client_id=cid, campaign_id=account["campaign_id"])
    if request.step == "start":
        result = invoke(client, "onboarding", dict(account, offer=""))
        return dict(correction=result["correction_draft"], offer=account["offer"], company=account["company"])
    if request.step == "correct":
        if request.offer != account["offer"]:
            raise HTTPException(422, "Use the recorded offer")
        return invoke(client, "onboarding", account)
    sample = batch(account, True)
    row = sample["rows"][0]
    if request.step == "prepare":
        invoke(client, "onboarding", account)
    if request.step in ("prepare", "import"):
        imported = invoke(client, "leads", sample)
        repeated = invoke(client, "leads", sample)
        result = invoke(client, "campaign", dict(target, lead_ids=[row["source_row_id"]]))
        if not result["drafts"]:
            raise HTTPException(409, "Contact suppressed. Reset to restart the walkthrough.")
        return dict(target, draft=result["drafts"][0], paused_for_approval=bool(result["pending"]),
                    rejections=imported["rejections"], repeat_added=repeated["new_leads"])
    draft = next((d for d in drafts.listing(UUID(cid)) if str(d["lead_id"]) == row["source_row_id"]
                  and d["source"] == "operator" and str(d["campaign_id"]) == target["campaign_id"]), None)
    if not draft:
        raise HTTPException(409, "Operator approval required")
    enrollment = dict(target, draft_id=str(draft["id"]))
    if request.step == "enroll":
        invoke(client, "campaign", enrollment)
        return dict(enrollments=1)
    for event in SEED["activities"] + SEED["replies"]:
        if event["recipient"] == row["email"]:
            invoke(client, "replies", event)
    stop = dict(target, recipient=row["email"], kind="unsubscribe", provider_event_id="walkthrough-stop",
                occurred_at=(START + timedelta(hours=2)).isoformat())
    if not invoke(client, "replies", stop)["suppressed"]:
        raise HTTPException(409, "Expected suppression")
    attempt = client.post("campaign", json=enrollment)
    if attempt.status_code != 409 or attempt.json().get("detail") != "Enrollment requires review":
        raise HTTPException(409, "Expected enrollment block")
    return dict(blocked=True, report=period(client, cid, 0))


def run(request):
    with httpx.Client(base_url="http://n8n:5678/webhook/", timeout=300, trust_env=False) as client:
        return full(client) if request.mode == "full" else walkthrough(client, request)
