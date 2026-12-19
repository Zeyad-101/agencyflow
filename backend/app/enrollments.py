"""Claim one campaign membership per lead and reconcile uncertain writes."""
import os
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid5

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from . import db, drafts, operations, suppression
from .models import Approval, Campaign, Draft, Enrollment, Lead, Suppression, Workspace
from .providers import Provider, ProviderError
from .qualification import suppression_key

router = APIRouter()
path = "/v1/clients/{client_id}/campaigns/{campaign_id}/enrollments"


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    draft_id: UUID
    scenario: Literal["timeout_after_write"] | None = None


def require_demo():
    if any(os.getenv(name + "_MODE", "demo") != "demo" for name in ("AGENCYFLOW", "LEMLIST", "GOOGLE")):
        raise HTTPException(403, "Demo campaign required")


def checked(session, cid, campaign_id, draft_id):
    require_demo()
    campaign = session.get(Campaign, (cid, campaign_id), with_for_update={"read": True})
    workspace = session.scalar(select(Workspace))
    lead_id = session.scalar(select(Draft.lead_id).filter_by(id=draft_id, campaign_id=campaign_id))
    if not campaign or not lead_id:
        raise HTTPException(404, "Unknown campaign or draft")
    if (not campaign.paused or not campaign.provider_id or not workspace
            or workspace.resources.get("campaign_id") != campaign.provider_id
            or not workspace.resources.get("sheet_id")):
        raise HTTPException(409, "Paused, provisioned campaign required")
    lead = session.get(Lead, (cid, lead_id), with_for_update=True)
    draft = session.get(Draft, (cid, draft_id), with_for_update=True)
    approval = session.scalar(select(Approval).filter_by(draft_id=draft_id, draft_version=draft.version))
    suppression.lock_address(session, lead.email)
    if (not drafts.current_approval(draft, lead, approval) or not drafts.eligible(lead)
            or session.get(Suppression, suppression_key(lead.email))):
        raise HTTPException(409, "Enrollment requires review")
    return campaign, workspace.resources["sheet_id"], draft, lead, approval


def reconcile(cid, op_id, payload):
    return dispatch(cid, op_id, payload, lookup=True)


@operations.command("enrollment", reconcile=reconcile)
def dispatch(cid, op_id, payload, lookup=False):
    campaign_id, draft_id = UUID(payload["campaign_id"]), UUID(payload["draft_id"])
    provider = Provider()
    with db.session_for(cid) as session, session.begin():
        campaign, sheet, draft, lead, approval = checked(session, cid, campaign_id, draft_id)
        if str(approval.id) != payload["approval_id"] or campaign.provider_id != payload["provider_id"]:
            raise ProviderError(409, "Approval changed")
        row = session.scalar(select(Enrollment).filter_by(campaign_id=campaign_id, lead_id=lead.id))
        if not row or row.recipient != lead.normalized_email:
            raise ProviderError(409, "Enrollment target changed")
        if row.provider_id is None:
            target = dict(client_id=str(cid), campaign_id=campaign.provider_id, email=lead.normalized_email)
            if lookup:
                result = provider.call("campaign.lookup", target, str(op_id))
            else:
                data = dict(target, opening_line=draft.content)
                if payload["scenario"]:
                    data["scenario"] = payload["scenario"]
                result = provider.call("campaign.enroll", data, str(op_id))
            if (result["status"] != "enrolled" or result.get("opening_line") != draft.content
                    or any(result[k] != v for k, v in target.items())):
                raise ProviderError(409, "Membership requires review", uncertain=True)
            when = approval.approved_at if approval.source == "synthetic" else datetime.now(UTC)
            row.provider_id = result["id"]
            row.enrolled_at = when
        response = dict(id=str(row.id), provider_id=row.provider_id, enrolled_at=row.enrolled_at.isoformat())
        mirror = dict(client_id=str(cid), sheet_id=sheet, row_id=str(lead.id),
                      values=["enrolled", row.provider_id, response["enrolled_at"]])
    # Keep confirmed membership durable even when the spreadsheet is unavailable.
    provider.call("sheet.row", mirror, str(op_id) + ":sheet")
    return response


@router.post(path)
def enroll(client_id: UUID, campaign_id: UUID, data: Request):
    with db.session_for(client_id) as session, session.begin():
        campaign, _, draft, lead, approval = checked(session, client_id, campaign_id, data.draft_id)
        # The lead lock serializes claims. Commit the target before provider I/O
        # so a lost response cannot hide a membership from an opt-out.
        row = session.scalar(select(Enrollment).filter_by(campaign_id=campaign_id, lead_id=lead.id))
        if not row:
            session.add(Enrollment(client_id=client_id, campaign_id=campaign_id, lead_id=lead.id,
                                   recipient=lead.normalized_email))
        op_id = uuid5(client_id, f"enroll:{campaign_id}:{lead.id}")
        payload = dict(campaign_id=str(campaign_id), draft_id=str(draft.id), approval_id=str(approval.id),
                       provider_id=campaign.provider_id, scenario=data.scenario)
    return operations.execute(op_id, lambda: dispatch(client_id, op_id, payload), client_id=client_id,
                              workflow="enrollment", payload=payload,
                              reconcile=lambda: reconcile(client_id, op_id, payload))


@router.post(path + "/approved")
def batch(client_id: UUID, campaign_id: UUID):
    require_demo()
    with db.session_for(client_id) as session:
        if not session.get(Campaign, (client_id, campaign_id)):
            raise HTTPException(404, "Unknown campaign")
        ids = session.scalars(select(Draft.id).join(
            Approval, (Approval.draft_id == Draft.id) & (Approval.draft_version == Draft.version)
        ).where(Draft.campaign_id == campaign_id).order_by(Draft.id)).all()
        confirmed = set(session.scalars(select(Draft.id).join(
            Enrollment, (Enrollment.lead_id == Draft.lead_id) & (Enrollment.campaign_id == Draft.campaign_id)
        ).where(Draft.campaign_id == campaign_id, Enrollment.provider_id.is_not(None))))
    for draft_id in ids:
        if draft_id in confirmed:
            continue
        result = enroll(client_id, campaign_id, Request(draft_id=draft_id))
        if result.get("review"):
            raise HTTPException(409, result)
    return dict(enrolled=len(ids))
