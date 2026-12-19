"""Persist a review decision before mirroring it to demo providers."""
from datetime import date, timedelta
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import ai, db, operations, suppression
from .models import Activity, Enrollment, InboundEvent, Operation, Workspace
from .providers import Provider


class ReplyAction(BaseModel):
    category: str
    paused: bool = True
    review: bool = True
    review_on: date | None = None
    draft: str | None = None
    new_alerts: int = 0


def decide(cid, data, today):
    text = data.get("text", "")
    if data["kind"] == "unsubscribe" or suppression.explicit_stop(text):
        return ReplyAction(category="unsubscribe", paused=False, review=False)
    result = ai.infer(cid, "triage", {"text": text})
    action = ReplyAction(category=result.category or "ambiguous")
    if result.review:
        return action
    if result.category == "not_interested":
        action.paused = action.review = False
    elif result.category == "interested":
        action.draft = ai.infer(cid, "reply_draft", {"text": text}).draft
    elif result.category == "not_now":
        # The demo asks for a check-in next quarter.
        quarter = (today.month - 1) // 3 + 1
        action.review_on = date(today.year + quarter // 4, quarter % 4 * 3 + 1, 1)
    elif result.category == "out_of_office" and result.return_date and result.return_date >= today:
        action.review_on = result.return_date + timedelta(days=1)
    return action


@operations.command("triage")
def sync(cid, op_id, payload):
    provider = Provider()
    if payload["category"] == "interested":
        alert = dict(client_id=str(cid), recipient="owner@agencyflow.example",
                     subject="Interested reply for review",
                     body=f"Review reply {payload['event_id']} before responding.")
        provider.call("inbox.send", alert, str(op_id) + ":alert")
    mirror = dict(client_id=str(cid), sheet_id=payload["sheet_id"], row_id=payload["lead_id"],
                  values=[payload["category"], "paused" if payload["paused"] else "stopped",
                          payload["review_on"], payload["review"]])
    provider.call("sheet.row", mirror, str(op_id) + ":sheet")
    return {"synced": True}


def route_reply(event_id: UUID) -> ReplyAction:
    with Session(db.engine) as session:
        event = session.get(InboundEvent, event_id)
        if not event or event.quarantined or event.payload["kind"] not in ("reply", "unsubscribe"):
            raise HTTPException(404, "Unknown reply")
        cid, data = event.client_id, event.payload

    with db.session_for(cid) as session, session.begin():
        op = session.get(Operation, (cid, event_id), with_for_update=True)
        activity = session.get(Activity, (cid, event_id))
        if "action" in op.response:
            action = ReplyAction.model_validate(op.response["action"])
        else:
            today = activity.occurred_at.astimezone(ZoneInfo("Asia/Dubai")).date()
            action = decide(cid, data, today)
            op.response = dict(op.response, action=action.model_dump(mode="json"))
        membership = session.get(Enrollment, (cid, activity.enrollment_id))
        membership.followups_stopped = True
        sheet = session.scalar(select(Workspace)).resources["sheet_id"]
        payload = dict(event_id=str(event_id), lead_id=str(membership.lead_id), sheet_id=sheet,
                       **action.model_dump(mode="json", exclude={"draft", "new_alerts"}))

    op_id = uuid5(event_id, "triage")

    def dispatch():
        response = sync(cid, op_id, payload)
        action.new_alerts = int(action.category == "interested")
        return response

    operations.execute(op_id, dispatch, client_id=cid, workflow="triage", payload=payload)
    return action
