"""Signed synthetic activity intake. Campaign ownership is resolved server-side."""
import hashlib
import hmac
import json
import os
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, NAMESPACE_URL, uuid5

from fastapi import APIRouter, Header, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import db, suppression, triage
from .models import Activity, Campaign, Enrollment, InboundEvent, Operation, Run
from .provider_contracts import Email
from .validation import normalize_email

router = APIRouter()


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider_event_id: str = Field(min_length=1, max_length=255)
    client_id: UUID | None = None
    campaign_id: UUID
    kind: Literal["sent", "bounced", "opened", "reply", "unsubscribe"]
    occurred_at: AwareDatetime
    recipient: Email
    text: str = Field(default="", max_length=8192)
    scenario: Literal["removal_failed"] | None = None


def sign_demo(data):
    # Public fixture key only. This signature has no authority outside the demo.
    body = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    return hmac.new(b"agencyflow-public-fixture-v1", body, hashlib.sha256).hexdigest()


def resolve(session, event, email):
    matches = session.scalars(select(Campaign).where(Campaign.id == event.campaign_id)).all()
    if len(matches) != 1:
        return None
    campaign = matches[0]
    if event.client_id and event.client_id != campaign.client_id:
        return None
    return session.scalar(select(Enrollment).filter_by(
        client_id=campaign.client_id, campaign_id=campaign.id, recipient=email))


def record(session, data, event, provider):
    event_id = uuid5(NAMESPACE_URL, f"agencyflow:{provider}:{event.provider_event_id}")
    email = normalize_email(event.recipient)
    session.scalar(select(func.pg_advisory_xact_lock(func.hashtextextended(str(event_id), 0))))
    previous = session.get(InboundEvent, event_id)
    if previous and previous.payload != data:
        raise HTTPException(409, "Event ID reused")
    stop = event.kind == "unsubscribe" or event.kind == "reply" and suppression.explicit_stop(event.text)
    if stop:
        suppression.lock_address(session, email)
    membership = resolve(session, event, email)
    quarantined = previous.quarantined if previous else membership is None
    result = dict(event_id=str(event_id), quarantined=quarantined, suppressed=stop and not quarantined)
    if not previous:
        cid = membership.client_id if membership else None
        session.add(InboundEvent(id=event_id, provider=provider, provider_event_id=event.provider_event_id,
                                 client_id=cid, payload=data, quarantined=quarantined))
        if membership:
            now = datetime.now(UTC)
            session.add(Activity(client_id=cid, id=event_id, enrollment_id=membership.id,
                                 provider_event_id=event.provider_event_id, kind=event.kind,
                                 occurred_at=event.occurred_at))
            session.add(Operation(client_id=cid, id=event_id, key=f"workflow:{event_id}",
                                  request=dict(workflow="events", payload=dict(event_id=str(event_id))),
                                  response=result))
            session.flush()
            session.add(Run(client_id=cid, operation_id=event_id, workflow="events", attempt=1,
                            started_at=now, finished_at=now, outcome="success"))
    jobs = suppression.block(session, email, event.scenario) if result["suppressed"] else []
    return result, jobs


@router.post("/v1/hooks/{provider}")
def receive(data: dict, provider: str, signature: str = Header("", alias="X-Demo-Signature")):
    if (provider != "demo" or any(os.getenv(k + "_MODE", "demo") != "demo"
                                 for k in ("AGENCYFLOW", "LEMLIST"))
            or not signature.isascii() or not hmac.compare_digest(signature, sign_demo(data))):
        raise HTTPException(401, "Invalid event source")
    try:
        event = Event.model_validate(data)
    except ValidationError as exc:
        raise HTTPException(422, "Malformed activity") from exc
    with Session(db.engine) as session, session.begin():
        result, jobs = record(session, data, event, provider)
    for job in jobs:
        suppression.dispatch(*job)
    if not result["quarantined"] and event.kind in ("reply", "unsubscribe"):
        result["action"] = triage.route_reply(UUID(result["event_id"])).model_dump(mode="json")
    return result
