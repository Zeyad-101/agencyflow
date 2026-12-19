"""Weekly cohort revisions and capture-only delivery."""
import json
from datetime import date, timedelta
from html import escape
from uuid import UUID, uuid4, uuid5
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select

from . import ai, db, events, operations, reports
from .models import Activity, Campaign, Report, Workspace
from .provider_contracts import Email
from .providers import Provider

router = APIRouter()


class Delivery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    report_id: UUID
    version: int = Field(ge=1)
    html: str = Field(min_length=1)
    recipient: Email
    simulated: StrictBool


class Period(BaseModel):
    model_config = ConfigDict(extra="forbid")
    week_start: date | None = None
    clock: AwareDatetime | None = None

    def monday(self):
        if bool(self.week_start) == bool(self.clock):
            raise HTTPException(422, "Specify a week or clock")
        if self.clock:
            day = self.clock.astimezone(ZoneInfo("Asia/Dubai")).date()
            return day - timedelta(days=day.weekday() + 7)
        if self.week_start.weekday():
            raise HTTPException(422, "Expected Monday")
        return self.week_start


def reconcile(cid, provider):
    with db.session_for(cid) as session:
        campaigns = session.execute(select(Campaign.id, Campaign.provider_id)).all()
        known = set(session.scalars(select(Activity.provider_event_id)))
    for campaign, remote in campaigns:
        if not remote:
            continue
        query = dict(client_id=str(cid), campaign_id=remote)
        for item in provider.call("activity.feed", query, "report-feed")["events"]:
            key = item["event_id"] or item["id"]
            if key in known:
                continue
            data = dict(client_id=str(cid), campaign_id=str(campaign), provider_event_id=key,
                        recipient=item["email"], kind=item["event"], occurred_at=item["occurred_at"])
            events.receive(data, "demo", events.sign_demo(data))


def publish(cid, provider, sheet, day, rows, version, initial):
    rid = uuid5(cid, day)
    html = "<p>SIMULATED</p>" + reports.render(rows)["html"]
    metrics = {name: sum(row[name] for row in rows) for name in ("delivered", "replies", "interested")}
    summary = ai.infer(cid, "summary", metrics)
    html += "".join(f"<p>{escape(line)}</p>" for line in summary.lines)
    message = Delivery(client_id=cid, report_id=rid, version=version, html=html,
                       recipient="reports@agencyflow.example", simulated=True)
    provider.call("sheet.row", dict(client_id=str(cid), sheet_id=sheet, row_id=str(rid),
                  values=[day, version, *metrics.values(), *summary.lines, "SIMULATED", json.dumps(rows)]),
                  f"{rid}:sheet:{version}")
    if initial:
        provider.call("report.deliver", dict(client_id=str(cid), recipient=message.recipient,
                      subject=f"SIMULATED weekly report {day}", body=message.html), str(rid))
    return message.model_dump(mode="json"), summary


@operations.command("reporting")
def generate(cid, operation_id, payload):
    provider = Provider()
    reconcile(cid, provider)
    target = payload["week_start"]
    result = dict(new_deliveries=0, observations=[], simulated=True)
    with db.session_for(cid) as session, session.begin():
        workspace = session.scalar(select(Workspace).with_for_update())
        if not workspace:
            return result
        previous = list(session.scalars(select(Report.metrics)))
        history = reports.activity_events(session, cid)
        rows = reports.build_report(history, None, previous)["rows"]
        # Revisit saved weeks for late activity, without releasing other unscheduled weeks.
        for day in sorted({target, *(r["week_start"] for r in previous)}):
            current = [r for r in rows if r["week_start"] == day]
            saved = [r for r in previous if r["week_start"] == day]
            versions = {(r["campaign_id"], r["version"]) for r in saved}
            changed = [r for r in current if (r["campaign_id"], r["version"]) not in versions]
            if not changed:
                continue
            version = 1 + max((r["delivery"]["version"] for r in saved), default=0)
            message, summary = publish(cid, provider, workspace.resources["sheet_id"],
                                       day, current, version, not saved)
            for row in changed:
                session.add(Report(client_id=cid, campaign_id=UUID(row["campaign_id"]),
                                   week_start=date.fromisoformat(day), version=row["version"],
                                   metrics=dict(row, delivery=message, observations=summary.lines)))
            if day == target:
                result.update(new_deliveries=int(not saved), observations=summary.lines,
                              used_template=summary.used_template, report_id=message["report_id"],
                              version=version)
    return result


@router.post("/v1/clients/{client_id}/reports/run")
def run(client_id: UUID, period: Period):
    payload = dict(week_start=period.monday().isoformat())
    op = uuid4()
    return operations.execute(op, lambda: generate(client_id, op, payload), client_id=client_id,
                              workflow="reporting", payload=payload)


@router.post("/v1/reports/scheduled")
def scheduled(period: Period):
    period.monday()
    with db.engine.connect() as conn:
        clients = conn.scalars(select(Workspace.client_id)).all()
    return {"results": [run(cid, period) for cid in clients]}
