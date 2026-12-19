import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session

from backend.app import db
from backend.app.models import Activity, Campaign, Client, Enrollment, Lead, Operation, Run, Workspace
from demo.generate import generate

BASE = "http://proxy:5173"


@pytest.fixture
def accounts():
    # Seed only test-owned clients, leaving the rest of the stack untouched.
    sample = generate(4217)
    categories = json.loads(Path("demo/fixtures/ai.json").read_text())["v1.triage"]
    ids = [uuid4(), uuid4()]
    with Session(db.engine) as session, session.begin():
        for cid, account in zip(ids, sample["clients"]):
            session.add(Client(id=cid, name=account["company"]))
            session.flush()
            session.add(Workspace(client_id=cid, resources={"welcome_id": "demo", "intake": account}))
            campaign = Campaign(client_id=cid, provider_id=account["domain"])
            session.add(campaign)
            leads = {}
            for row in sample["rows"]:
                if row["client_id"] == account["id"] and row["email"] and row["company"]:
                    leads.setdefault(row["email"].strip().lower(), Lead(
                        client_id=cid, email=row["email"], profile={"company": row["company"], "name": row["name"]}))
            session.add_all(leads.values())
            session.flush()
            contacts = {a["recipient"]: Enrollment(client_id=cid, campaign_id=campaign.id,
                        lead_id=leads[a["recipient"]].id, recipient=a["recipient"])
                        for a in sample["approvals"] if a["client_id"] == account["id"]}
            session.add_all(contacts.values())
            session.flush()
            for event in sample["activities"] + sample["replies"]:
                if event["client_id"] == account["id"]:
                    event_id = uuid4()
                    if event["kind"] == "reply":
                        category = categories[event["text"]]
                        session.add(Operation(client_id=cid, id=event_id, key=str(event_id), request={},
                                              response={"action": {"category": category}}))
                    session.add(Activity(client_id=cid, id=event_id, enrollment_id=contacts[event["recipient"]].id,
                        provider_event_id=str(uuid4()), kind=event["kind"],
                        occurred_at=datetime.fromisoformat(event["occurred_at"])))
            for day in [2, 9, 16, 23]:
                op = Operation(client_id=cid, key=str(day), request={})
                session.add(op)
                session.flush()
                session.add(Run(client_id=cid, operation_id=op.id, workflow="Weekly reporting",
                    started_at=datetime.fromisoformat(f"2026-11-{day:02}T05:00Z"), attempt=1, outcome="success"))
    try:
        yield ids
    finally:
        with Session(db.engine) as session, session.begin():
            for model in (Run, Operation, Activity, Enrollment, Lead, Campaign, Workspace):
                session.execute(delete(model).where(model.client_id.in_(ids)))
            session.execute(delete(Client).where(Client.id.in_(ids)))


def test_filters(accounts):
    with httpx.Client(base_url="http://api:8000") as api:
        base = f"/v1/clients/{accounts[0]}"
        assert api.get("/v1/clients").is_success
        window = "?from=2026-11-02&to=2026-11-08"
        assert api.get(base + "/overview" + window).json()["totals"]["sent"] == 30
        campaign = api.get(base + "/campaigns" + window).json()[0]
        assert campaign["replies"] == 3 and campaign["interested"] == 1
        assert len(api.get(base + "/runs" + window).json()) == 1
        assert len(api.get(base + "/leads" + window).json()) == 30 + 36
        assert api.get(base + "/overview?from=2026-11-12&to=2026-11-01").status_code == 422
        assert api.get(f"/v1/clients/{uuid4()}/overview").status_code == 404


def test_dashboard(accounts, stack):
    assert stack.ready("dashboard")
    from playwright.sync_api import expect, sync_playwright

    assert httpx.post(BASE + "/v1/clients").status_code in (403, 405)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1366, "height": 960})
        page.goto(BASE)
        nav = page.get_by_role("navigation").get_by_role("link")
        names = ["Overview", "Clients", "Leads", "Campaigns", "Executions"]
        expect(nav).to_have_text(names)
        client = page.get_by_label("Select client")
        client.select_option(str(accounts[1]))
        expect(page.get_by_label("Contacted", exact=True)).to_have_text("130")
        client.select_option(str(accounts[0]))
        total = page.get_by_label("Contacted", exact=True)
        expect(total).to_have_text("150")
        expect(page.get_by_text("18", exact=True).first).to_be_visible()
        expect(page.locator(".recharts-surface").first).to_be_visible()
        page.evaluate("document.fonts.ready")
        page.screenshot(path="/tmp/desktop.png", full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        for name, text in zip(names, ["150", "Hotel launch campaigns", "Cedar Grove", "18", "Weekly reporting"]):
            nav.filter(has_text=name).click()
            expect(page.locator("main")).to_contain_text(text)
            expect(page.locator("main")).not_to_contain_text("Juniper Grove")
            expect(page.get_by_text("Simulation", exact=True)).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth") == 390
            if name == "Overview":
                expect(page.locator(".recharts-surface").first).to_be_visible()
                page.screenshot(path="/tmp/phone.png", full_page=True)
        nav.filter(has_text="Overview").click()
        page.get_by_label("Date range").select_option("2026-11-02")
        expect(total).to_have_text("30")
        page.route("**/overview*", lambda route: route.abort())
        page.get_by_role("button", name="Refresh").click()
        retry = page.get_by_role("button", name="Records unavailable. Try again")
        expect(retry).to_be_visible()
        page.unroute("**/overview*")
        retry.click()
        expect(total).to_have_text("30")
        browser.close()
