"""Commit the agency block and durable removal jobs before any network I/O."""
import re
from uuid import uuid5

from sqlalchemy import and_, func, select

from . import db, operations
from .models import Campaign, Enrollment, Operation, Run, Suppression
from .providers import Provider, ProviderError
from .qualification import suppression_key


def explicit_stop(text):
    return bool(re.search(
        r"\b(unsubscribe|opt[ -]?out|remove me|take me off (?:your|the) (?:mailing |email )?list|stop (?:emailing|contacting|messaging|sending)"
        r"|(?:do not|don't|never) (?:email|contact|message|send))\b|^\s*(?:please[,\s]+)?stop[.!?\s]*$",
        text, re.I))


def lock_address(session, address):
    key = func.hashtextextended("outreach:" + suppression_key(address), 0)
    session.scalar(select(func.pg_advisory_xact_lock(key), Suppression.address_hash)
                   .select_from(select(func.now()).subquery())
                   .outerjoin(Suppression, Suppression.address_hash == suppression_key(address)))


def block(session, email, scenario):
    # This agency-wide query is internal. No membership data goes into the hook response.
    key = suppression_key(email)
    if not session.get(Suppression, key):
        session.add(Suppression(address_hash=key))
    jobs = []
    query = select(Enrollment, Campaign.provider_id).join(Campaign, and_(
        Enrollment.client_id == Campaign.client_id, Enrollment.campaign_id == Campaign.id
    )).where(Enrollment.recipient == email).with_for_update(of=Enrollment)
    for row, remote in session.execute(query):
        row.followups_stopped = True
        cid = row.client_id
        op_id = uuid5(cid, f"remove:{row.id}")
        op = session.get(Operation, (cid, op_id))
        if not op:
            payload = dict(campaign_id=remote, email=email, scenario=scenario)
            op = Operation(client_id=cid, id=op_id, key=f"workflow:{op_id}",
                           request=dict(workflow="removal", payload=payload))
            session.add(op)
        if op.response is None:
            jobs.append((cid, op_id, op.request["payload"]))
    return jobs


def target(cid, payload):
    return dict(client_id=str(cid), campaign_id=payload["campaign_id"], email=payload["email"])


def lookup(cid, op_id, payload):
    result = Provider().call("campaign.lookup", target(cid, payload), str(op_id))
    if result["status"] == "removed":
        return {"removed": True}


@operations.command("removal", reconcile=lookup)
def remove(cid, op_id, payload):
    data = target(cid, payload)
    if payload["scenario"]:
        with db.session_for(cid) as session:
            attempt = session.scalar(select(func.max(Run.attempt)).where(Run.operation_id == op_id))
        if attempt == 1:
            data["scenario"] = payload["scenario"]
    result = Provider().call("campaign.opt_out", data, str(op_id))
    if result["status"] != "removed":
        raise ProviderError(409, "Removal requires review")
    return {"removed": True}


def dispatch(cid, op_id, payload):
    return operations.execute(op_id, lambda: remove(cid, op_id, payload), client_id=cid,
                              workflow="removal", payload=payload,
                              reconcile=lambda: lookup(cid, op_id, payload))
