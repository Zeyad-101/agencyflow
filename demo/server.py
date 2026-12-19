"""Private demo provider. SQLite is provider state only, separate from application data."""
import json
import os
import re
import smtplib
import sqlite3
from contextlib import closing
from email.message import EmailMessage
from html import unescape
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import FastAPI, Header, HTTPException
from pydantic import ValidationError

from backend.app.provider_contracts import REQUESTS
from backend.app.providers import OPERATIONS

app = FastAPI()
SCENARIOS = json.loads(Path(__file__).with_name("scenarios.json").read_text())
DB = "/state/demo.sqlite"
with closing(sqlite3.connect(DB)) as db:
    db.executescript("""
        CREATE TABLE IF NOT EXISTS requests(client TEXT, operation TEXT, key TEXT, destination TEXT);
        CREATE TABLE IF NOT EXISTS writes(client TEXT, operation TEXT, key TEXT, payload TEXT,
            result TEXT, UNIQUE(client, operation, key));
        CREATE TABLE IF NOT EXISTS duplicates(client TEXT, operation TEXT, key TEXT, payload TEXT,
            result TEXT, UNIQUE(client, operation, key));
    """)


@app.get("/health")
def health():
    return {"simulated": True}


# Only the attribute-free markup emitted by delivery.publish and reports.render.
REPORT_TAG = re.compile(r"</?(?:p|table|tr|th|td)>")


def capture(payload, identifier, operation):
    message = EmailMessage()
    message["From"] = "demo@example.test"
    message["To"] = payload["recipient"]
    message["Subject"] = "[Simulation] " + payload["subject"]
    message["Message-ID"] = f"<{identifier}@agencyflow.test>"
    body = payload["body"]
    if operation == "report.deliver" and "<" not in REPORT_TAG.sub("", body):
        text = body.replace("</p>", "\n").replace("</tr>", "\n")
        text = text.replace("</th>", "\t").replace("</td>", "\t")
        message.set_content(unescape(REPORT_TAG.sub("", text)))
        message.add_alternative(body, subtype="html")
    else:
        message.set_content(body)
    try:
        with smtplib.SMTP("mail", 1025, timeout=5) as smtp:
            smtp.send_message(message, to_addrs=["capture@example.test"])
    except OSError as exc:
        raise HTTPException(503, "Local inbox unavailable") from exc


def perform(db, client, operation, data, key):
    def records(op):
        rows = db.execute("SELECT result FROM writes WHERE client=? AND operation=? ORDER BY rowid",
                          (client, op))
        return [json.loads(row[0]) for row in rows]

    def require(op, field):
        if not any(r["id"] == data[field] for r in records(op)):
            raise HTTPException(404, field)

    if operation == "ledger":
        requests = db.execute("SELECT operation,key,destination FROM requests WHERE client=?", (client,))
        writes = db.execute("SELECT operation,key,result FROM writes WHERE client=?", (client,))
        return {"requests": [dict(row) for row in requests],
                "writes": [dict(row) | {"result": json.loads(row["result"])} for row in writes]}

    scenario = data.pop("scenario", None)
    failure = SCENARIOS.get(scenario)
    if scenario and (not failure or failure["operation"] != operation):
        raise HTTPException(422, "Invalid scenario")
    previous = db.execute("""
        SELECT payload,result FROM writes WHERE client=?1 AND operation=?2 AND key=?3
        UNION ALL
        SELECT payload,result FROM duplicates WHERE client=?1 AND operation=?2 AND key=?3
    """, (client, operation, key)).fetchone()
    if previous:
        if json.loads(previous["payload"]) != data:
            raise HTTPException(409, "Key reused with different input")
        return json.loads(previous["result"])

    def duplicate(original):
        # Bind a new key to its exact request without counting a second provider write.
        db.execute("INSERT INTO duplicates VALUES (?,?,?,?,?)",
                   (client, operation, key, json.dumps(data), json.dumps(original)))
        return original

    result = data | {"id": str(uuid4()), "simulated": True}
    if operation == "sheet.create":
        require("drive.folder", "folder_id")
    elif operation in ("sheet.rows", "sheet.row"):
        require("sheet.create", "sheet_id")
        if operation == "sheet.rows":
            latest = {r["row_id"]: r for r in records("sheet.row") if r["sheet_id"] == data["sheet_id"]}
            return {"rows": list(latest.values())}
    elif operation == "campaign.create":
        result["status"] = "paused"
    elif operation.startswith(("campaign.", "activity.")):
        require("campaign.create", "campaign_id")
        campaign = data["campaign_id"]
        if operation == "activity.feed":
            return {"events": [r for r in records("activity.record") if r["campaign_id"] == campaign]}
        email = data["email"].strip().lower()
        result["email"] = email

        def match(op):
            return next((r for r in records(op) if r["campaign_id"] == campaign and r["email"] == email), None)

        enrollment = match("campaign.enroll")
        removed = match("campaign.opt_out")
        if operation == "campaign.lookup":
            if not enrollment:
                raise HTTPException(404, "Enrollment not found")
            return enrollment | {"status": "removed" if removed else "enrolled"}
        if operation == "campaign.enroll":
            if removed:
                raise HTTPException(403, "Opted out")
            if enrollment:
                return duplicate(enrollment)
            result["status"] = "enrolled"
        if operation == "campaign.opt_out":
            if removed:
                return duplicate(removed)
            if failure:
                raise HTTPException(failure["status"], scenario)
            result["status"] = "removed"
    elif OPERATIONS[operation] == "microsoft":
        capture(data, result["id"], operation)

    db.execute("INSERT INTO writes VALUES (?,?,?,?,?)",
               (client, operation, key, json.dumps(data), json.dumps(result)))
    if failure:
        raise HTTPException(failure["status"], scenario)
    return result


@app.post("/{operation}")
def dispatch(operation: str, payload: dict, idempotency_key: str = Header(pattern=r"^\S+$")):
    if operation not in REQUESTS:
        raise HTTPException(422, "Unknown operation")
    scenario = payload.pop("scenario", None)
    try:
        REQUESTS[operation].model_validate(payload)
    except ValidationError as exc:
        raise HTTPException(422, "Malformed provider input") from exc
    if scenario is not None:
        payload["scenario"] = scenario
    client = str(UUID(payload["client_id"]))
    with closing(sqlite3.connect(DB, timeout=8)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        if operation == "reset":
            if os.getenv("AGENCYFLOW_MODE", "demo") != "demo" or idempotency_key != "agencyflow-demo-v1":
                raise HTTPException(403, "Demo reset required")
            db.execute("DELETE FROM requests WHERE client=?", (client,))
            db.execute("DELETE FROM writes WHERE client=?", (client,))
            db.execute("DELETE FROM duplicates WHERE client=?", (client,))
            return {"simulated": True}
        if operation != "ledger":
            destination = "mail" if OPERATIONS[operation] == "microsoft" else "simulator"
            db.execute("INSERT INTO requests VALUES (?,?,?,?)", (client, operation, idempotency_key, destination))
        try:
            return perform(db, client, operation, payload, idempotency_key) | {"simulated": True}
        except HTTPException:
            # Preserve failed attempts and the provider write on an ambiguous timeout.
            db.commit()
            raise
        except (TypeError, ValueError, AttributeError, KeyError) as exc:
            raise HTTPException(422, "Malformed provider input") from exc
