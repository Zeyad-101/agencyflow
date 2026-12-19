"""Versioned draft review. Prior decisions remain available for audit."""
import json
import os
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from . import db
from .models import Approval, Campaign, Draft, Lead, Operation, Run, Suppression
from .qualification import suppression_key

router = APIRouter()
path = "/v1/clients/{client_id}/drafts"


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    campaign_id: UUID
    lead_ids: list[UUID] | None = None


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    version: int
    content: str = Field(min_length=1, max_length=500)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int
    campaign_id: UUID
    recipient: str
    actor: str = Field(pattern=r"\S", max_length=100)


def eligible(lead):
    p = lead.profile
    return (p.get("fit") is True and p.get("review") is False
            and p.get("company") and p["company"] in (p.get("excerpt") or ""))


def current_approval(draft, lead, approval):
    return bool(approval and draft.lead_version == lead.version
                and approval.draft_id == draft.id and approval.draft_version == draft.version
                and approval.recipient == lead.email and approval.campaign_id == draft.campaign_id
                and (approval.source == "operator" or
                     (approval.source == "synthetic" and os.getenv("AGENCYFLOW_MODE", "demo") == "demo")))


def view(draft, lead, approval):
    valid = current_approval(draft, lead, approval)
    return dict(id=draft.id, campaign_id=draft.campaign_id, lead_id=lead.id, version=draft.version,
                recipient=lead.email, evidence=lead.profile.get("excerpt"), content=draft.content, pain_point=None,
                requires_approval=not valid, source=approval.source if valid else None)


def prepare(session, client_id, batch, *, historical=False):
    if not session.get(Campaign, (client_id, batch.campaign_id), with_for_update=True):
        raise HTTPException(404, "Unknown campaign")
    query = select(Lead).order_by(Lead.id).with_for_update()
    if batch.lead_ids is not None:
        query = query.where(Lead.id.in_(batch.lead_ids))
    leads = list(session.scalars(query))
    hashes = [suppression_key(lead.email) for lead in leads]
    blocked = set(session.scalars(select(Suppression.address_hash).where(Suppression.address_hash.in_(hashes))))
    drafts = {d.lead_id: d for d in session.scalars(
        select(Draft).where(Draft.campaign_id == batch.campaign_id).with_for_update())}
    approvals = {(a.draft_id, a.draft_version): a for a in session.scalars(
        select(Approval).where(Approval.campaign_id == batch.campaign_id))}
    rows, review_ids = [], []
    for lead, key in zip(leads, hashes):
        if historical and key in blocked:
            # Verify the prior decision only. Never create or refresh a suppressed draft.
            draft = drafts.get(lead.id)
            if draft and (approval := approvals.get((draft.id, draft.version))):
                rows.append((draft, lead, approval))
            continue
        if key in blocked or not eligible(lead):
            continue
        if len(lead.profile["excerpt"]) > 220:
            review_ids.append(lead.id)
            continue
        draft = drafts.get(lead.id)
        if not draft:
            draft = Draft(client_id=client_id, id=uuid4(), campaign_id=batch.campaign_id,
                          lead_id=lead.id, version=0)
            session.add(draft)
        if draft.lead_version != lead.version:
            # Quote the supplied evidence without inferring any pain points.
            draft.content = "I noticed that " + lead.profile["excerpt"]
            draft.version += 1
            draft.lead_version = lead.version
        rows.append((draft, lead, approvals.get((draft.id, draft.version))))
    session.flush()
    return rows, review_ids


@router.post(path)
def create(client_id: UUID, batch: Batch):
    with db.session_for(client_id) as session, session.begin():
        rows, review_ids = prepare(session, client_id, batch)
        drafts = [view(*row) for row in rows]
        pending = sum(d["requires_approval"] for d in drafts)
        return dict(drafts=drafts, review_ids=review_ids, pending=pending, approved=len(drafts) - pending)


@router.get(path)
def listing(client_id: UUID):
    with db.session_for(client_id) as session:
        query = select(Draft, Lead, Approval).select_from(Draft).join(Lead).outerjoin(
            Approval, (Approval.draft_id == Draft.id) & (Approval.draft_version == Draft.version))
        return [view(*row) for row in session.execute(query.order_by(Draft.id))]


def locked(session, client_id, draft_id, version):
    lead_id = session.scalar(select(Draft.lead_id).where(Draft.id == draft_id))
    if not lead_id:
        raise HTTPException(404, "Unknown draft")
    lead = session.get(Lead, (client_id, lead_id), with_for_update=True)
    draft = session.get(Draft, (client_id, draft_id), with_for_update=True)
    if (draft.version != version or draft.lead_version != lead.version or not eligible(lead)
            or session.get(Suppression, suppression_key(lead.email))):
        raise HTTPException(409, "Draft requires fresh review")
    return draft, lead


@router.patch(path + "/{draft_id}")
def edit(client_id: UUID, draft_id: UUID, data: Edit):
    with db.session_for(client_id) as session, session.begin():
        draft, lead = locked(session, client_id, draft_id, data.version)
        draft.content = data.content
        draft.version += 1
        return view(draft, lead, None)


@router.post(path + "/{draft_id}/approve")
def approve(client_id: UUID, draft_id: UUID, data: Decision):
    """Return the approved draft. Use its returned version for future edits.

    Replacing a demo-only decision in connected mode advances the version
    with identical text, preserving the original approval for audit.
    """
    with db.session_for(client_id) as session, session.begin():
        draft, lead = locked(session, client_id, draft_id, data.version)
        if data.recipient != lead.email or data.campaign_id != draft.campaign_id:
            raise HTTPException(409, "Approval target changed")
        approval = session.scalar(select(Approval).filter_by(draft_id=draft_id, draft_version=data.version))
        if approval and not current_approval(draft, lead, approval):
            draft.version += 1
            approval = None
        if not approval:
            approval = Approval(client_id=client_id, draft_id=draft_id, draft_version=draft.version,
                                recipient=data.recipient, campaign_id=data.campaign_id, actor=data.actor,
                                source="operator", approved_at=datetime.now(UTC))
            session.add(approval)
        return view(draft, lead, approval)


@router.post("/v1/demo/replay/drafts")
def replay():
    if os.getenv("AGENCYFLOW_MODE", "demo") != "demo":
        raise HTTPException(403, "Demo only")
    records = json.loads(Path("demo/fixtures/approvals.json").read_text())
    approved = 0
    started = datetime.now(UTC)
    with ExitStack() as stack:
        for owner in sorted({r["client_id"] for r in records}):
            cid = UUID(owner)
            session = stack.enter_context(db.session_for(cid))
            stack.enter_context(session.begin())
            expected = {UUID(r["lead_id"]): r for r in records if r["client_id"] == owner}
            campaign = UUID(next(iter(expected.values()))["campaign_id"])
            if not session.get(Campaign, (cid, campaign)):
                raise HTTPException(409, "Prepare all demo campaigns first")
            rows, _ = prepare(session, cid, Batch(campaign_id=campaign, lead_ids=list(expected)), historical=True)
            if len(rows) != len(expected):
                raise HTTPException(409, "Incomplete demo cohort")
            for draft, lead, existing in rows:
                record = expected[lead.id]
                if (draft.content != record["content"] or draft.version != 1
                        or any(lead.profile.get(k) != v for k, v in record["profile"].items())
                        or lead.email != record["recipient"] or record["campaign_id"] != str(campaign)):
                    raise HTTPException(409, "Demo draft changed")
                decision = record["decision"]
                if existing and (not decision or not current_approval(draft, lead, existing)):
                    raise HTTPException(409, "Unexpected decision")
                if decision:
                    approved += 1
                    if not existing:
                        session.add(Approval(client_id=cid, draft_id=draft.id, draft_version=draft.version,
                                             campaign_id=campaign, recipient=lead.email, source="synthetic",
                                             actor=decision["actor"],
                                             approved_at=datetime.fromisoformat(decision["approved_at"])))
            key = "demo:synthetic-approvals:4217"
            if not session.scalar(select(Operation).filter_by(key=key)):
                op = Operation(client_id=cid, key=key, request=dict(source="synthetic"), response=dict(ok=True))
                session.add(op)
                session.flush()
                session.add(Run(client_id=cid, operation_id=op.id, workflow="synthetic-approvals",
                                started_at=started, finished_at=datetime.now(UTC), attempt=1, outcome="success"))
    return dict(approved=approved, pending=len(records) - approved, source="synthetic")
