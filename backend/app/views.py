"""Dashboard reads. All dates refer to Asia/Dubai and both endpoints are inclusive."""
import os
from collections import defaultdict
from datetime import date, datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import db
from .models import Activity, Campaign, Client, Enrollment, Lead, Run, Workspace
from .reports import COUNTS, activity_events, build_report

router = APIRouter(prefix="/v1/clients")
DUBAI = ZoneInfo("Asia/Dubai")


def window(start: date | None = Query(None, alias="from"), to: date | None = None):
    if start and to and to < start:
        raise HTTPException(422, "Invalid date range")
    return start or date.min, to or date.max


def dated_runs(bounds):
    day = func.date(func.timezone("Asia/Dubai", Run.started_at))
    return select(Run).where(day.between(*bounds)).order_by(Run.started_at.desc(), Run.id)


def dated_leads(bounds):
    # Unsent prospects have no send date and remain available for review.
    sends = (select(Enrollment.lead_id.label("lead"), func.min(Activity.occurred_at).label("first"))
             .join(Activity).where(Activity.kind == "sent").group_by(Enrollment.lead_id).subquery())
    day = func.date(func.timezone("Asia/Dubai", sends.c.first))
    return (select(Lead).outerjoin(sends, sends.c.lead == Lead.id)
            .where(sends.c.first.is_(None) | day.between(*bounds)).order_by(Lead.id))


@router.get("")
def clients():
    with Session(db.engine) as session:
        rows = session.execute(select(Client.id, Client.name).order_by(Client.name, Client.id))
        return dict(mode=os.getenv("AGENCYFLOW_MODE", "demo"),
                    clients=[dict(id=i, name=n) for i, n in rows])


def cohort_events(session, client_id, bounds):
    events = activity_events(session, client_id)
    # Preserve later opens and replies on each recipient's original send.
    first = {}
    for event in events:
        if event["kind"] == "sent":
            key = event["campaign_id"], event["recipient"]
            day = datetime.fromisoformat(event["occurred_at"]).astimezone(DUBAI).date()
            first[key] = min(day, first.get(key, date.max))
    allowed = {key for key, day in first.items() if bounds[0] <= day <= bounds[1]}
    return [e for e in events if (e["campaign_id"], e["recipient"]) in allowed]


@router.get("/{client_id}/overview")
def overview(client_id: UUID, bounds=Depends(window)):
    with db.session_for(client_id) as session:
        if not session.get(Client, client_id):
            raise HTTPException(404, "Unknown client")
        workspace = session.scalar(select(Workspace))
        resources = workspace.resources if workspace else {}
        intake = resources.get("intake", {})
        onboarding = dict(offer=intake.get("offer"), domain=intake.get("domain"), icp=intake.get("icp"),
                          steps=[s for s in ("folder", "sheet", "campaign", "tracker", "welcome")
                                 if resources.get(s + "_id")])
        report = build_report(cohort_events(session, client_id, bounds), None)
        weekly = defaultdict(lambda: dict.fromkeys(COUNTS, 0))
        for row in report["rows"]:
            for key in COUNTS:
                weekly[row["week_start"]][key] += row[key]
        return dict(totals=report["totals"], onboarding=onboarding,
                    weekly=[dict(week=k, **weekly[k]) for k in sorted(weekly)],
                    recent=session.scalars(dated_runs(bounds).limit(5)).all())


@router.get("/{client_id}/campaigns")
def campaigns(client_id: UUID, bounds=Depends(window)):
    with db.session_for(client_id) as session:
        if not session.get(Client, client_id):
            raise HTTPException(404, "Unknown client")
        groups = defaultdict(list)
        for event in cohort_events(session, client_id, bounds):
            groups[event["campaign_id"]].append(event)
        return [dict(id=c.id, provider_id=c.provider_id, paused=c.paused,
                     **build_report(groups[str(c.id)], None)["totals"])
                for c in session.scalars(select(Campaign).order_by(Campaign.id))]
