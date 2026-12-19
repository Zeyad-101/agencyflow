from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID, uuid5

from fastapi import APIRouter, Header, HTTPException
from sqlalchemy import select

from . import ai, db, websites
from .imports import FREE_MAIL
from .models import Import, Lead, Operation, Run, Suppression, Workspace
from .schemas import Fit
from .validation import normalize_email

router = APIRouter(prefix="/v1/clients/{client_id}")


def suppression_key(email: str) -> str:
    return sha256(normalize_email(email).encode()).hexdigest()


class FitDecision(Fit):
    excerpt: str | None
    industry: str | None


def decide(session, lead, intake):
    profile = lead.profile
    withheld = FitDecision(fit=None, score=None, review=True, reason="Insufficient evidence",
                           evidence_refs=[], industry=None, excerpt=None)
    if session.get(Suppression, suppression_key(lead.email)):
        return withheld.model_copy(update={"reason": "Suppressed"})
    host = lead.normalized_email.rpartition("@")[2]
    if host in FREE_MAIL or profile.get("address_review") or host != profile.get("domain"):
        return withheld.model_copy(update={"reason": "Address needs review"})
    excerpt = websites.excerpt(profile.get("domain", ""))
    industry = intake.get("industry")
    company = profile.get("company")
    if not excerpt or not isinstance(industry, str) or not industry or industry not in excerpt:
        return withheld
    if not company or company not in excerpt:
        return withheld
    evidence = dict(role=profile.get("role"), country=profile.get("country"),
                    industry=industry, target_role=intake.get("target_role"),
                    target_countries=intake.get("target_countries"), excerpt=excerpt)
    result = ai.infer(lead.client_id, "fit", evidence)
    return FitDecision(**result.model_dump(), excerpt=excerpt, industry=industry)


def evaluate(session, lead, intake):
    result = decide(session, lead, intake)
    lead.profile = lead.profile | result.model_dump()
    return result


def qualify(client_id: UUID, lead_id: UUID) -> FitDecision:
    with db.session_for(client_id) as session, session.begin():
        lead = session.get(Lead, (client_id, lead_id), with_for_update=True)
        if not lead:
            raise HTTPException(404, "Unknown lead")
        workspace = session.scalar(select(Workspace))
        return evaluate(session, lead, workspace.resources.get("intake", {}) if workspace else {})


@router.post("/imports/{import_id}/qualify")
def qualify_batch(client_id: UUID, import_id: UUID, idempotency_key: str = Header(min_length=1, max_length=255)):
    started = datetime.now(UTC)
    request = dict(workflow="qualification", import_id=str(import_id))
    with db.session_for(client_id) as session, session.begin():
        if not session.get(Import, (client_id, import_id), with_for_update=True):
            raise HTTPException(404, "Unknown import")
        previous = session.scalar(select(Operation).where(Operation.key == idempotency_key))
        if previous:
            if previous.request != request:
                raise HTTPException(409, "Idempotency key reused")
            return previous.response
        workspace = session.scalar(select(Workspace))
        if not workspace:
            return dict(qualified_ids=[], qualified=0, nonmatches=0, pending_setup=True)
        matches = []
        misses = reviews = 0
        rows = select(Lead).where(Lead.import_id == import_id).order_by(Lead.id).with_for_update()
        for lead in session.scalars(rows):
            result = evaluate(session, lead, workspace.resources.get("intake", {}))
            if result.review:
                reviews += 1
            elif result.fit:
                matches.append(str(lead.id))
            else:
                misses += 1
        response = dict(qualified_ids=matches, qualified=len(matches), nonmatches=misses, reviews=reviews)
        op_id = uuid5(client_id, "qualification:" + idempotency_key)
        session.add(Operation(client_id=client_id, id=op_id, request=request,
                              key=idempotency_key, response=response))
        session.flush()
        session.add(Run(client_id=client_id, operation_id=op_id, workflow="qualification",
                        attempt=1, started_at=started, finished_at=datetime.now(UTC),
                        outcome="review" if reviews else "success"))
        return response
