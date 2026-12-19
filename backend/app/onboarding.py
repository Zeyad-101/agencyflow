"""WF-01. Save each provider response before exposing the next step."""
import os
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select

from scripts.validate_client import DemoLookups, validate_client

from . import db, operations
from .models import Campaign, Client, Workspace
from .providers import Provider

router = APIRouter()
lookups = DemoLookups()
steps = {"folder": "drive.folder", "sheet": "sheet.create", "campaign": "campaign.create",
         "tracker": "sheet.row", "welcome": "inbox.send"}


def reconcile(client_id, operation_id, payload):
    ledger = Provider().call("ledger", {"client_id": str(client_id)}, str(operation_id))
    return next((w["result"] for w in ledger["writes"]
                 if w["key"] == str(operation_id) and w["operation"] == payload["operation"]), None)


def provision(client_id, operation_id, payload):
    return Provider().call(payload["operation"], payload["data"], str(operation_id))


for step in steps:
    operations.command("onboarding." + step, reconcile=reconcile)(provision)


def parameters(step, intake, resources):
    if step == "folder":
        return {"name": intake["company"]}
    if step == "sheet":
        return {"name": "Leads and reporting", "folder_id": resources["folder_id"]}
    if step == "campaign":
        return {"name": intake["offer"]}
    if step == "tracker":
        return {"sheet_id": resources["sheet_id"], "row_id": "onboarding",
                "values": [intake["company"], resources["campaign_id"], "paused"]}
    return {"recipient": intake["contact_email"], "subject": "Welcome checklist",
            "body": "Review the offer and target countries. Upload leads. Approve drafts before launch."}


def start(client_id, intake):
    with db.session_for(client_id) as session, session.begin():
        if not session.get(Client, client_id):
            session.add(Client(id=client_id, name=intake["company"]))
            session.flush()
        workspace = session.scalar(select(Workspace))
        if not workspace:
            workspace = Workspace(client_id=client_id, resources={"intake": intake})
            session.add(workspace)
        elif workspace.resources.get("intake") != intake:
            raise HTTPException(409, "Workspace already bound to a different intake")
        return workspace.resources


@router.post("/v1/intakes")
def onboard(data: dict, stage: str = "all"):
    if any(os.getenv(service + "_MODE", "demo") != "demo"
           for service in ("AGENCYFLOW", "GOOGLE", "MICROSOFT", "LEMLIST")):
        raise HTTPException(503, "Connected onboarding unavailable")
    result = validate_client(data, lookups) | {"simulated": True}
    if result["retryable"]:
        return result | {"review": True}
    if not result["valid"]:
        result["correction_draft"] = "Please review " + ", ".join(result["errors"]) + "."
        return result
    if stage == "validate":
        return result
    if stage != "all" and stage not in steps:
        raise HTTPException(422, "Unknown onboarding stage")

    submission = data.get("submission_id") or data.get("id")
    if not isinstance(submission, str) or not submission.strip():
        raise HTTPException(422, "Missing submission_id")
    submission = submission.strip()
    intake = {key: value.strip() if isinstance(value, str) else value
              for key, value in data.items() if key in (
                  "company", "domain", "contact_email", "offer", "icp", "target_countries",
                  "target_role", "industry")}
    # Resolve only the owner before opening a tenant session. Hold the submission
    # lock through the workspace commit so a concurrent replay sees that binding.
    with db.engine.begin() as lock:
        lock.scalar(select(func.pg_advisory_xact_lock(func.hashtextextended("intake:" + submission, 0))))
        owners = lock.scalars(select(Workspace.client_id).where(
            Workspace.resources["intake"]["submission_id"].as_string() == submission
        )).all()
        try:
            ids = {UUID(data[key]) for key in ("id", "client_id") if data.get(key)}
            ids.update(owners)
            if len(ids) > 1:
                raise HTTPException(409, "Conflicting submission owner")
            client_id = ids.pop() if ids else uuid5(NAMESPACE_URL, submission)
            campaign_id = UUID(data.get("campaign_id") or str(uuid5(client_id, "campaign")))
        except (ValueError, TypeError, AttributeError):
            raise HTTPException(422, "Invalid client or campaign ID") from None
        intake.update(submission_id=submission, campaign_id=str(campaign_id))
        lock.scalar(select(func.pg_advisory_xact_lock(func.hashtextextended(str(client_id), 0))))
        resources = start(client_id, intake)
    result.update(client_id=str(client_id), campaign_id=str(campaign_id))
    for name, operation in steps.items():
        field = name + "_id"
        if field in resources:
            continue
        if stage not in ("all", name):
            if stage + "_id" in resources:
                break
            raise HTTPException(409, "Complete preceding onboarding steps first")
        params = parameters(name, intake, resources) | {"client_id": str(client_id)}
        if name == "folder" and data.get("scenario") == "folder_timeout":
            params["scenario"] = "folder_timeout"
        payload = {"operation": operation, "data": params}
        op_id = uuid5(client_id, f"onboarding:{submission}:{name}")
        response = operations.execute(
            op_id, lambda: provision(client_id, op_id, payload), client_id=client_id,
            workflow="onboarding." + name, payload=payload,
            reconcile=lambda: reconcile(client_id, op_id, payload))
        if response.get("review"):
            return result | response
        with db.session_for(client_id) as session, session.begin():
            workspace = session.scalar(select(Workspace).with_for_update())
            if name == "campaign" and field not in workspace.resources:
                session.add(Campaign(client_id=client_id, id=campaign_id, provider_id=response["id"]))
            resources = workspace.resources = workspace.resources | {field: response["id"]}
        if stage != "all":
            break
    return result | {"resources": resources}
