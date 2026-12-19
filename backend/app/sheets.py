"""Spreadsheet projection. Only input fields may be merged into a lead."""
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from .models import Lead

INPUTS = ("name", "email", "company", "domain", "role", "country")


class Edit(BaseModel):
    row_id: UUID
    version: int = Field(ge=1)


def merge(session, client_id, row):
    edit = Edit.model_validate(row)
    lead = session.get(Lead, (client_id, edit.row_id), with_for_update=True)
    if not lead:
        raise HTTPException(404, "Unknown sheet row")
    if edit.version != lead.version:
        raise HTTPException(409, "Stale sheet version")
    values = {**lead.profile, "email": lead.email}
    for field in INPUTS:
        if field in row and row[field] != escape(values.get(field, "")):
            values[field] = row[field]
    return lead, values


def escape(value):
    if value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def export(session, derived_only):
    for lead in session.scalars(select(Lead).order_by(Lead.id)):
        row = dict(row_id=str(lead.id), version=lead.version, review=lead.profile.get("review", False))
        if not derived_only:
            values = {**lead.profile, "email": lead.email}
            row.update({key: escape(values.get(key, "")) for key in INPUTS})
        yield row
