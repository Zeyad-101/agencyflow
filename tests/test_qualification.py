from hashlib import sha256
from uuid import UUID, uuid4

import httpx
from sqlalchemy.orm import Session

from backend.app import db
from backend.app.models import Client, Lead, Suppression, Workspace
from demo.generate import generate


def setup_workspace(cid, intake):
    with Session(db.engine) as session:
        session.add(Client(id=cid, name=intake["company"]))
        session.flush()
        session.add(Workspace(client_id=cid, resources={"intake": intake}))
        session.commit()


def test_qualification_baseline(api):
    data = generate(4217)
    qualified = nonmatches = 0
    for client, expected in zip(data["clients"], (162, 139, 109)):
        cid = client["id"]
        setup_workspace(UUID(cid), client)
        path = f"/v1/clients/{cid}"
        rows = [row for row in data["rows"] if row["client_id"] == cid]
        key = str(uuid4())
        body = dict(source="seed", import_id=key, rows=rows)
        assert api.post(path + "/imports", json=body, headers={"Idempotency-Key": key}).is_success
        response = api.post(path + f"/imports/{key}/qualify", headers={"Idempotency-Key": "fit-" + key})
        assert response.status_code == 200, response.text
        leads = api.get(path + "/leads").json()
        matches = {lead["id"] for lead in leads if lead["fit"] and not lead["review"]}
        assert matches == set(response.json()["qualified_ids"])
        assert len(matches) == expected
        assert all(lead["reason"] and lead["excerpt"] and 0 <= lead["score"] <= 100 for lead in leads)
        qualified += len(matches)
        nonmatches += sum(lead["fit"] is False for lead in leads)
    assert (qualified, nonmatches) == (410, 58)


def test_missing_and_suppressed(clients, monkeypatch):
    from backend.app import qualification, websites

    cid = clients[0]
    row = generate(4217)["rows"][0]
    blocked, unknown = uuid4(), uuid4()
    with db.session_for(cid) as session, session.begin():
        session.add(Workspace(client_id=cid, resources={"intake": generate(4217)["clients"][0]}))
        session.add(Suppression(address_hash=sha256(row["email"].encode()).hexdigest()))
        session.add(Lead(client_id=cid, id=blocked, email=row["email"], profile=row))
        session.add(Lead(client_id=cid, id=unknown, email="a@missing.example",
                         profile=dict(row, domain="missing.example")))
    calls = []
    lookup = websites.excerpt
    monkeypatch.setattr(websites, "excerpt", lambda host: calls.append(host) or lookup(host))
    suppressed = qualification.qualify(cid, blocked)
    assert not calls and suppressed.fit is not True
    missing_evidence = qualification.qualify(cid, unknown)
    assert missing_evidence.review and missing_evidence.industry is None


def test_private_redirect(monkeypatch):
    from backend.app import websites

    monkeypatch.setenv("AGENCYFLOW_MODE", "connected")
    monkeypatch.setenv("APPROVED_WEBSITE_HOSTS", "grove.example")
    calls = []

    def redirect(request):
        calls.append(request.url.host)
        return httpx.Response(302, headers={"Location": "https://127.0.0.1/"})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda self, req: redirect(req))
    monkeypatch.setattr(websites.socket, "getaddrinfo", lambda *a, **kw: [(0, 0, 0, "", ("8.8.8.8", 443))])
    assert websites.excerpt("other.example") is None
    assert websites.excerpt("grove.example") is None
    monkeypatch.setattr(websites.socket, "getaddrinfo", lambda *a, **kw: [(0, 0, 0, "", ("10.0.0.1", 443))])
    assert websites.excerpt("grove.example") is None
    assert calls == ["8.8.8.8"]


def test_leads_qualification_webhook():
    cid = uuid4()
    data = generate(4217)
    setup_workspace(cid, data["clients"][0])
    row = dict(data["rows"][0], client_id=str(cid))
    body = dict(client_id=str(cid), import_id=str(uuid4()), source="seed", rows=[row])
    url = "http://n8n:5678/webhook/leads"
    for _ in range(2):
        response = httpx.post(url, json=body, timeout=30)
        assert response.status_code == 200 and response.json().get("qualified_ids") == [row["source_row_id"]]
    path = f"http://api:8000/v1/clients/{cid}"
    lead = httpx.get(path + "/leads").json()[0]
    assert lead["fit"] and lead["excerpt"] == data["sites"][row["domain"]]
    runs = httpx.get(path + "/runs").json()
    assert [run["workflow"] for run in runs].count("qualification") == 1


def test_free_mail_remains_in_review_on_requalification(api):
    from backend.app.qualification import qualify

    cid = uuid4()
    data = generate(4217)
    setup_workspace(cid, data["clients"][0])
    row = dict(data["rows"][0], client_id=str(cid), email="test@gmail.com")
    key = str(uuid4())
    body = dict(source="seed", import_id=key, rows=[row])
    path = f"/v1/clients/{cid}"
    assert api.post(path + "/imports", json=body, headers={"Idempotency-Key": key}).is_success
    for _ in range(2):
        result = qualify(cid, UUID(row["source_row_id"]))
        assert result.review and result.fit is None
