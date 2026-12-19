from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from . import db, delivery, drafts, enrollments, events, imports, onboarding, operations, qualification
from . import views, replay
from .models import Client, Lead, Operation


class NewLead(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    email: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=254)


class EditLead(NewLead):
    version: int = Field(ge=1)


def serialize(row):
    return {**row.profile, "id": str(row.id), "email": row.email, "version": row.version}


def require(row):
    if row is None:
        raise HTTPException(404, "Resource not found")
    return row


def save(client_id, key, data, lead_id=None):
    request = {"lead_id": str(lead_id) if lead_id else None, **data.model_dump()}
    try:
        with db.session_for(client_id) as session, session.begin():
            # Serialize matching keys only, including the first insert.
            lock_key = func.hashtextextended(f"{client_id}:{key}", 0)
            require(session.scalar(
                select(Client, func.pg_advisory_xact_lock(lock_key)).where(Client.id == client_id)
            ))
            previous = session.scalar(select(Operation).where(Operation.key == key))
            if previous:
                if previous.request != request:
                    raise HTTPException(409, "Idempotency key reused")
                return previous.response

            if lead_id is None:
                lead = Lead(client_id=client_id, email=data.email)
                session.add(lead)
            else:
                lead = require(session.get(Lead, (client_id, lead_id), with_for_update=True))
                if lead.version != data.version:
                    raise HTTPException(409, "Stale version")
                if lead.email != data.email and lead.profile:
                    lead.profile = {k: v for k, v in lead.profile.items()
                                    if k not in qualification.FitDecision.model_fields} | {"review": True, "address_review": True}
                lead.email = data.email
            session.flush()
            response = serialize(lead)
            session.add(Operation(client_id=client_id, key=key, request=request, response=response))
            return response
    except IntegrityError as exc:
        if exc.orig.sqlstate == "23505":
            raise HTTPException(409, "Duplicate record") from exc
        raise


def create_app() -> FastAPI:
    app = FastAPI()
    app.include_router(views.router)
    app.include_router(replay.router)
    app.include_router(operations.router)
    app.include_router(onboarding.router)
    app.include_router(imports.router)
    app.include_router(qualification.router)
    app.include_router(drafts.router)
    app.include_router(enrollments.router)
    app.include_router(events.router)
    app.include_router(delivery.router)
    path = "/v1/clients/{client_id}/leads"

    @app.get("/health")
    def health():
        with db.engine.connect() as conn:
            conn.execute(text("SELECT 1 FROM clients LIMIT 1"))
        return {"ready": True}

    @app.get(path)
    def leads(client_id: UUID, bounds=Depends(views.window)):
        with db.session_for(client_id) as session:
            require(session.get(Client, client_id))
            return [serialize(row) for row in session.scalars(views.dated_leads(bounds))]

    @app.get(path + "/{lead_id}")
    def lead(client_id: UUID, lead_id: UUID):
        with db.session_for(client_id) as session:
            return serialize(require(session.get(Lead, (client_id, lead_id))))

    @app.post(path, status_code=201)
    def create(client_id: UUID, data: NewLead, idempotency_key: str = Header(min_length=1, max_length=255)):
        return save(client_id, idempotency_key, data)

    @app.patch(path + "/{lead_id}")
    def edit(client_id: UUID, lead_id: UUID, data: EditLead,
             idempotency_key: str = Header(min_length=1, max_length=255)):
        return save(client_id, idempotency_key, data, lead_id)

    return app
