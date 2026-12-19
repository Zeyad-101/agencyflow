"""Campaign reports for initial-send cohorts. Rates are percentage points."""
import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from html import escape
from zoneinfo import ZoneInfo

RATES = {"open_rate": "opened", "reply_rate": "replies",
         "interested_rate": "interested", "bounce_rate": "bounced"}
COUNTS = ("sent", "delivered", "opened", "replies", "automated", "interested", "bounced")


def activity_events(session, client_id):
    from sqlalchemy import select
    from .models import Activity, Enrollment, Operation

    query = (select(Activity, Enrollment, Operation.response)
             .join(Enrollment, Enrollment.id == Activity.enrollment_id)
             .outerjoin(Operation, (Operation.id == Activity.id) & (Operation.client_id == client_id))
             .where(Activity.client_id == client_id, Enrollment.client_id == client_id))
    return [dict(client_id=str(client_id), campaign_id=str(e.campaign_id), recipient=e.recipient,
                 occurred_at=a.occurred_at.isoformat(), kind=a.kind, provider_event_id=a.provider_event_id,
                 category=((response or {}).get("action") or {}).get("category", ""))
            for a, e, response in session.execute(query)]


def _cohorts(events):
    recipients = defaultdict(set)
    for event in events:
        timestamp = datetime.fromisoformat(event["occurred_at"])
        if timestamp.tzinfo is None:
            raise ValueError("Events require a timezone")
        key = str(event["client_id"]), str(event["campaign_id"]), event["recipient"].strip().casefold()
        recipients[key].add((timestamp.astimezone(timezone.utc).isoformat(), event["kind"],
                             event.get("provider_event_id", ""), event.get("category") or ""))

    groups = defaultdict(list)
    for (client, campaign, address), history in recipients.items():
        ordered = sorted(history)
        sent = next((t for t, kind, *_ in ordered if kind == "sent"), None)
        if sent:
            day = datetime.fromisoformat(sent).astimezone(ZoneInfo("Asia/Dubai")).date()
            monday = day - timedelta(days=day.weekday())
            groups[client, campaign, monday].append((address, [item for item in ordered if item[0] >= sent]))
    return groups


def _counts(group):
    counts = Counter(sent=len(group))
    for _, history in group:
        kinds = {item[1] for item in history}
        if "bounced" in kinds:
            counts["bounced"] += 1
            continue
        counts["delivered"] += 1
        counts["opened"] += "opened" in kinds
        if "reply" in kinds:
            category = next(item[3] for item in history if item[1] == "reply")
            counts["replies"] += 1
            counts["automated"] += category == "out_of_office"
            counts["interested"] += category == "interested"
    return {k: counts[k] for k in COUNTS}


def _rates(counts):
    rates = {}
    for key, field in RATES.items():
        base = counts["sent" if field == "bounced" else "delivered"]
        rates[key] = counts[field] * 100 / base if base else None
    return rates


def _metrics(counts):
    return dict(counts, **{k: round(v, 2) if v is not None else None
                           for k, v in _rates(counts).items()})


def render(rows):
    fields = ["client_id", "campaign_id", "week_start", "version", *COUNTS, *RATES,
              *(k + "_delta_pp" for k in RATES)]
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(fields)
    html = ["<table><tr>", *[f"<th>{field}</th>" for field in fields], "</tr>"]
    for row in rows:
        values = dict(row, **{k + "_delta_pp": v for k, v in (row["delta"] or {}).items()})
        cells = ["unavailable" if values.get(k) is None else str(values[k]) for k in fields]
        writer.writerow(["'" + v if i < 2 and v.lstrip().startswith(("=", "+", "-", "@")) else v
                         for i, v in enumerate(cells)])
        html.append("<tr>" + "".join(f"<td>{escape(v)}</td>" for v in cells) + "</tr>")
    return {"csv": output.getvalue(), "html": "".join(html) + "</table>"}


def build_report(events: list[dict], week_start, previous=()) -> dict:
    """Pass None for all weeks. Supply persisted rows to detect revisions."""
    groups = _cohorts(events)
    counts = {key: _counts(group) for key, group in groups.items()}
    latest = {(r["client_id"], r["campaign_id"], r["week_start"]): r
              for r in sorted(previous, key=lambda r: r["version"])}
    rows = []
    totals = Counter()
    for key in sorted(groups):
        client, campaign, monday = key
        if week_start and monday != week_start:
            continue
        totals.update(counts[key])
        prior = counts.get((client, campaign, monday - timedelta(weeks=1)))
        delta = None
        if prior:
            before = _rates(prior)
            delta = {k: round(v - before[k], 2) if v is not None and before[k] is not None else None
                     for k, v in _rates(counts[key]).items()}
        old = latest.get((client, campaign, monday.isoformat()))
        digest = hashlib.sha256(json.dumps(sorted(groups[key])).encode()).hexdigest()
        # A late event in the preceding cohort can change this comparison alone.
        changed = old and (digest != old["digest"] or delta != old.get("delta"))
        version = old["version"] + int(changed) if old else 1
        rows.append(dict(client_id=client, campaign_id=campaign, week_start=monday.isoformat(),
                         digest=digest, version=version, deliver=old is None, delta=delta,
                         **_metrics(counts[key])))
    return dict(rows=rows, totals=_metrics({k: totals[k] for k in COUNTS}), **render(rows))
