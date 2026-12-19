import csv
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from sqlalchemy.orm import Session

from backend.app import db
from backend.app.models import Client
from demo.generate import generate


def submit(api, client, rows, source, key=None):
    key = key or str(uuid4())
    return api.post(f"/v1/clients/{client}/imports", headers={"Idempotency-Key": key},
                    json=dict(source=source, import_id=key, rows=rows))


def test_baseline_and_replay(api):
    data = generate(4217)
    with Session(db.engine) as session:
        session.add_all(Client(id=UUID(c["id"]), name=c["company"]) for c in data["clients"])
        session.commit()
    results = []
    for client in data["clients"]:
        cid = client["id"]
        rows = [row for row in data["rows"] if row["client_id"] == cid]
        key = str(uuid4())
        response = submit(api, cid, rows, "seed", key)
        assert response.status_code == 200, response.text
        result = response.json()
        results.append(result)
        assert result["new_leads"] == result["valid"]
        assert len(result["rejections"]) == result["invalid"]
        assert submit(api, cid, rows, "seed", key).json()["new_leads"] == 0
        assert submit(api, cid, rows, "seed").json()["new_leads"] == 0
        assert submit(api, cid, rows[:1], "seed", key).status_code == 409
        leads = api.get(f"/v1/clients/{cid}/leads").json()
        assert len(leads) == result["valid"]
        assert rows[0]["source_row_id"] in {lead["id"] for lead in leads}
    assert [sum(r[k] for r in results) for k in ("valid", "duplicates", "invalid")] == [468, 20, 12]


def test_csv_and_apollo(api, clients):
    for source, filename in [("csv", "leads"), ("apollo", "apollo")]:
        with Path(f"demo/fixtures/{filename}.csv").open() as handle:
            result = submit(api, clients[0], list(csv.DictReader(handle)), source)
        assert result.status_code == 200 and result.json()["new_leads"] == 1
    leads = api.get(f"/v1/clients/{clients[0]}/leads").json()
    assert len(leads) == 2
    assert {lead["domain"] for lead in leads} == {"grove.example"}
    assert {lead["name"] for lead in leads} == {"Mira Bell", "Jude Wei"}


def test_sheet_edit_and_conflict(api, clients):
    cid = clients[0]
    path = f"/v1/clients/{cid}"
    first = dict(name="=1+2", email=" Test@Gmail.com ", company="Grove")
    result = submit(api, cid, [first], "manual")
    assert result.status_code == 200
    sheet = api.get(path + "/sheets").json()[0]
    assert sheet["name"] == "'=1+2" and sheet["review"] and sheet["version"] == 1
    edit = dict(row_id=sheet["row_id"], version=1, company="Updated", review=False)
    assert submit(api, cid, [edit], "sheets").json()["updated"] == 1
    assert submit(api, cid, [dict(edit, company="Old")], "sheets").status_code == 409
    lead = api.get(path + "/leads").json()[0]
    assert lead["company"] == "Updated" and lead["name"] == "=1+2" and lead["review"]
    assert api.get(path + "/runs").json()[0]["outcome"] == "review"
    derived = api.get(path + "/sheets?derived_only=true").json()[0]
    assert derived["version"] == 2 and "company" not in derived


def test_leads_webhook():
    cid = uuid4()
    with Session(db.engine) as session:
        session.add(Client(id=cid, name="Demo"))
        session.commit()
    row = dict(generate(4217)["rows"][0], client_id=str(cid))
    body = dict(client_id=str(cid), import_id=str(uuid4()), source="seed", rows=[row])
    result = httpx.post("http://n8n:5678/webhook/leads", json=body, timeout=30)
    assert result.status_code == 200 and result.json()["new_leads"] == 1
    path = f"http://api:8000/v1/clients/{cid}"
    assert httpx.get(path + "/leads").json()[0]["email"] == row["email"]
    run = httpx.get(path + "/runs").json()[0]
    assert run["workflow"] == "lead-import" and run["outcome"] == "success"
    edit = dict(row_id=row["source_row_id"], version=1, company="Updated")
    body = dict(client_id=str(cid), import_id=str(uuid4()), source="sheets", rows=[edit])
    url = "http://n8n:5678/webhook/leads"
    assert httpx.post(url, json=body, timeout=30).json()["updated"] == 1
    stale = httpx.post(url, json=dict(body, import_id=str(uuid4())), timeout=30)
    assert stale.status_code == 409 and stale.json()["review"]


def test_invalid_apollo_website_does_not_abort_batch(api, clients):
    good = dict(Email="jude@grove.example", Company="Grove", Website="https://grove.example")
    rows = [dict(good, Website=42), good]
    result = submit(api, clients[0], rows, "apollo")
    assert result.status_code == 200 and result.json()["new_leads"] == 1
    assert result.json()["rejections"] == [{"row": 1, "fields": ["domain"]}]
