from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid5

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from . import db, sheets
from .models import Client, Import, Lead, Operation, Run
from .validation import normalize_email

router = APIRouter(prefix="/v1/clients/{client_id}")
FREE_MAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "yahoo.com",
             "icloud.com", "proton.me", "protonmail.com", "live.com", "aol.com"}


class Batch(BaseModel):
    source: Literal["seed", "csv", "apollo", "manual", "sheets"]
    import_id: UUID
    rows: list[dict] = Field(min_length=1)
    client_id: UUID | None = None


class LeadInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    source_row_id: str = Field(min_length=1)
    email: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=254)
    company: str = Field(min_length=1)
    name: str = ""
    domain: str = ""
    role: str = ""
    country: str = ""


def map_row(source, row, fallback):
    if source == "apollo":
        website = row.get("Website", "")
        if not isinstance(website, str):
            raise ValueError("Expected a website string")
        row = dict(source_row_id=row.get("Apollo Contact Id"),
                   name=f"{row.get('First Name', '')} {row.get('Last Name', '')}",
                   email=row.get("Email"), company=row.get("Company"),
                   domain=urlsplit(website).hostname or "",
                   role=row.get("Title", ""), country=row.get("Country", ""))
    item = LeadInput(**{**row, "source_row_id": row.get("source_row_id") or fallback})
    email = normalize_email(item.email)
    host = email.split("@")[1]
    profile = item.model_dump(exclude={"email"})
    domain = item.domain.lower() or host
    address_review = host in FREE_MAIL or host != domain
    profile.update(domain=domain, review=address_review, address_review=address_review)
    return email, profile


def ingest(session, client_id, batch):
    session.add(Import(client_id=client_id, id=batch.import_id, source=batch.source))
    session.flush()
    existing = dict(session.execute(select(Lead.normalized_email, Lead.id)).all())
    rejected = []
    added = updated = duplicates = 0
    for index, row in enumerate(batch.rows, 1):
        if row.get("client_id", str(client_id)) != str(client_id):
            raise HTTPException(404, "Client mismatch")
        lead = None
        try:
            if batch.source == "sheets" and row.get("row_id"):
                lead, row = sheets.merge(session, client_id, row)
            fallback = str(uuid5(batch.import_id, str(index)))
            email, profile = map_row(batch.source, row, fallback)
            source_id = profile["source_row_id"]
            lead_id = UUID(source_id) if batch.source == "seed" else uuid5(
                client_id, f"{batch.source}:{source_id}"
            )
        except ValidationError as exc:
            rejected.append(dict(row=index, fields=[e["loc"][0] for e in exc.errors()]))
            continue
        except ValueError:
            rejected.append(dict(row=index, fields=["source_row_id" if batch.source == "seed" else "domain"]))
            continue
        if lead:
            if email in existing and existing[email] != lead.id:
                raise HTTPException(409, "Email belongs to another lead")
            existing.pop(lead.normalized_email)
            existing[email] = lead.id
            lead.import_id = batch.import_id
            lead.email, lead.profile = email, profile
            updated += 1
        elif email in existing:
            duplicates += 1
        else:
            session.add(Lead(client_id=client_id, id=lead_id, import_id=batch.import_id,
                             email=email, profile=profile))
            existing[email] = lead_id
            added += 1
    return dict(valid=added + updated, new_leads=added, updated=updated, duplicates=duplicates,
                invalid=len(rejected), rejections=rejected, import_id=str(batch.import_id))


@router.post("/imports")
def import_rows(client_id: UUID, batch: Batch, idempotency_key: str = Header(min_length=1, max_length=255)):
    started = datetime.now(UTC)
    request = dict(workflow="lead-import", payload=batch.model_dump(mode="json"))
    with db.session_for(client_id) as session, session.begin():
        if (batch.client_id and batch.client_id != client_id) or not session.get(
            Client, client_id, with_for_update=True
        ):
            raise HTTPException(404, "Unknown client")
        previous = session.scalar(select(Operation).where(Operation.key == idempotency_key))
        if previous:
            if previous.request != request:
                raise HTTPException(409, "Idempotency key reused")
            if previous.response.get("review"):
                return JSONResponse(previous.response, status_code=409)
            return dict(previous.response, new_leads=0, updated=0)
        if session.get(Operation, (client_id, batch.import_id)):
            raise HTTPException(409, "Import ID reused")
        op = Operation(client_id=client_id, id=batch.import_id, key=idempotency_key, request=request)
        session.add(op)
        session.flush()
        # Roll back the entire batch on conflict while keeping the review record.
        reason = None
        try:
            with session.begin_nested():
                result = ingest(session, client_id, batch)
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
            reason = exc.detail
        except IntegrityError as exc:
            if exc.orig.sqlstate != "23505":
                raise
            reason = "Duplicate source ID or email"
        if reason:
            result = dict(review=True, detail=reason)
        op.response = result
        session.add(Run(client_id=client_id, operation_id=op.id, workflow="lead-import",
                        attempt=1, started_at=started, finished_at=datetime.now(UTC),
                        outcome="review" if reason else "success", failure_reason=reason))
        return JSONResponse(result, status_code=409 if reason else 200)


@router.get("/sheets")
def export_rows(client_id: UUID, derived_only: bool = False):
    with db.session_for(client_id) as session:
        if not session.get(Client, client_id):
            raise HTTPException(404, "Unknown client")
        return list(sheets.export(session, derived_only))
