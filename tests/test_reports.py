import csv
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

from backend.app import db
from test_triage import enroll, post, reply, setup_campaign

WEEK = date(2026, 11, 2)
FIXTURES = Path("demo/fixtures")


def test_full_replay():
    from backend.app.reports import build_report

    baseline = json.loads((FIXTURES / "baseline.json").read_text())
    labels = json.loads((FIXTURES / "ai.json").read_text())["v1.triage"]
    events = baseline["activities"] + [dict(r, category=labels[r["text"]]) for r in baseline["replies"]]
    full = build_report(events, None)
    assert len(full["rows"]) == 12
    totals = full["totals"]
    assert [totals[k] for k in ("open_rate", "reply_rate", "interested_rate", "bounce_rate")] == [
        42.47, 13.44, 2.69, 2.11]
    assert totals["automated"] == 8


def event(recipient, kind="sent", when="2026-11-08T19:59Z", category=""):
    return dict(client_id="a", campaign_id="<b>", recipient=recipient, kind=kind,
                occurred_at=when, category=category)


def test_dubai_boundary_and_unrounded_delta():
    from backend.app.reports import build_report

    monday = "2026-11-08T20:00Z"
    events = [event(r) for r in "abc"] + [event("a", "opened")]
    events += [event(r, when=monday) for r in "def"] + [event(r, "opened", monday) for r in "de"]
    first, second = build_report(events * 2, None)["rows"]
    assert first["delta"] is None and first["open_rate"] == 33.33
    assert second["week_start"] == "2026-11-09" and second["delta"]["open_rate"] == 33.33


def test_no_delivery():
    from backend.app.reports import build_report

    result = build_report([event("a"), event("a", "bounced")], WEEK)
    assert result["rows"][0]["reply_rate"] is None
    assert "unavailable" in result["html"] and "&lt;b&gt;" in result["html"]


def test_revision_preserves_first_reply_and_skips_delivery():
    from backend.app.reports import build_report

    events = [event("a")]
    initial = build_report(events, WEEK)["rows"]
    assert initial[0]["deliver"]
    events.extend([event("a", "reply", "2026-11-11T12:00Z", "interested"),
                   event("a", "reply", "2026-11-10T12:00Z", "out_of_office")])
    late = build_report(events, WEEK, initial)["rows"]
    row = late[0]
    assert row["version"] == 2 and not row["deliver"] and row["week_start"] == "2026-11-02"
    assert row["replies"] == row["automated"] == 1 and row["interested"] == 0
    assert build_report(events[::-1], WEEK, late)["rows"] == late


def test_activity_categories(api):
    from backend.app.reports import activity_events

    target = setup_campaign(api)
    assert enroll(api, *target).is_success
    post(api, dict(reply(*target), text="I'm interested. Can we schedule a call?"))
    with db.session_for(target[0]) as session:
        assert activity_events(session, target[0])[0]["category"] == "interested"


def test_cli_formats(tmp_path):
    outputs = []
    for ext in ("csv", "json"):
        dest = tmp_path / ext
        subprocess.run([sys.executable, "scripts/build_report.py", FIXTURES / f"stats.{ext}",
                        "--week-start", str(WEEK), "--output", dest], check=True)
        outputs.append(((dest / "report.csv").read_text(), (dest / "report.html").read_text()))
    assert outputs[0] == outputs[1]
    rows = list(csv.DictReader(outputs[0][0].splitlines()))
    assert len(rows) == 3 and sum(int(r["sent"]) for r in rows) == 75
