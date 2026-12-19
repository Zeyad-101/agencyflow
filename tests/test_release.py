"""Release checks use the real containers and their independent storage."""
import json
import os
from collections import Counter
from pathlib import Path

import httpx
import psycopg

from backend.app.providers import Provider
from backend.app.reports import COUNTS, build_report
from test_ai import FIT, configure


def reconcile(db, seed, expected):
    counts = db.execute("""
        select (select count(*) from workspaces), (select count(*) from leads),
               (select count(*) from enrollments), (select count(*) from reports),
               (select count(*) from activities where kind='reply')
    """).fetchone()
    assert counts == (3, 468, 380, 12, 50)
    events = db.execute("select provider_event_id, kind from activities")
    assert dict(events) == {e["provider_event_id"]: e["kind"] for e in seed["activities"] + seed["replies"]}
    actual = db.execute("select client_id, campaign_id, week_start, metrics from reports")
    assert {(str(cid), str(campaign), day.isoformat()): tuple(row[k] for k in COUNTS)
            for cid, campaign, day, row in actual} == expected
    for client, size in zip(seed["clients"], (186, 159, 123), strict=True):
        scope = {"client_id": client["id"]}
        assert db.execute("select count(*) from leads where client_id=%s", (client["id"],)).fetchone() == (size,)
        ledger = Provider().call("ledger", scope, "inspect")
        assert ledger["requests"] and all(r["destination"] in ("simulator", "mail") for r in ledger["requests"])
        assert sum(r["operation"] == "report.deliver" for r in ledger["writes"]) == 4

    inbox = httpx.get("http://mail:8025/api/v1/messages").raise_for_status().json()
    messages = inbox["messages"]
    assert inbox["total"] == len(messages) == len({m["MessageID"] for m in messages}) == 25
    assert Counter(m["Subject"] for m in messages) == {
        "[Simulation] Welcome checklist": 3,
        "[Simulation] Interested reply for review": 10,
        **{f"[Simulation] SIMULATED weekly report {day}": 3 for _, _, day in expected},
    }
    return {m["ID"] for m in messages}


def test_clean_install(stack):
    assert stack.ready("db", "n8n", "mail", "api", "dashboard", "simulator", "proxy", "runner")
    assert stack.public_hosts == {"127.0.0.1"} and not stack.external_routes
    assert os.environ.get("RELEASE_PROJECT", "").startswith("agencyflow-release-")
    seed = json.loads(Path("demo/fixtures/baseline.json").read_text())
    labels = json.loads(Path("demo/fixtures/ai.json").read_text())["v1.triage"]
    events = seed["activities"] + [dict(r, category=labels[r["text"]]) for r in seed["replies"]]
    expected = {(r["client_id"], r["campaign_id"], r["week_start"]): tuple(r[k] for k in COUNTS)
                for r in build_report(events, None)["rows"]}
    flows = {"AgencyFlow" + name for name in ("Intake", "Leads", "Campaign", "Replies", "Reporting")}
    with (psycopg.connect(host="db", user="agencyflow", password="demo_app", autocommit=True) as db,
          psycopg.connect(host="db", user="n8n", password="demo_workflows", autocommit=True) as history,
          httpx.Client(base_url="http://api:8000/v1/demo/", timeout=900) as api):
        assert db.execute("select count(*) from clients").fetchone() == (0,)
        assert {r[0] for r in history.execute("select id from workflow_entity")} == flows | {"AgencyFlowError"}
        for deliveries in (12, 0):
            start = history.execute("select coalesce(max(id),0) from execution_entity").fetchone()[0]
            result = api.post("replay", json={"mode": "full"}).raise_for_status().json()
            assert result["new_deliveries"] == deliveries
            rows = history.execute('select distinct "workflowId", status from execution_entity where id>%s', (start,))
            assert set(rows) == {(flow, "success") for flow in flows}
            captures = reconcile(db, seed, expected)
            if deliveries:
                original = captures
            else:
                assert captures == original
        assert api.post("reset", json={}).raise_for_status().json()["reset"]
        assert db.execute("select count(*) from clients").fetchone() == (0,)


def test_ai_outage(clients, monkeypatch):
    def offline(**request):
        attempts.append(request["model"])
        raise TimeoutError

    attempts = []
    infer = configure(monkeypatch, clients[0], offline)
    assert infer(clients[0], "fit", FIT).review
    assert attempts == ["sandbox"]
