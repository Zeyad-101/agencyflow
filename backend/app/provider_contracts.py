"""Shared simulator wire contracts. The workflow remains responsible for intake review."""
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, create_model


Text = Annotated[str, Field(pattern=r"\S")]
Email = Annotated[str, Field(pattern=r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")]


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID


class Form(Scope):
    company: Text
    domain: str | None = None
    contact_email: str | None = None
    icp: str | None = None
    offer: str | None = None
    target_countries: list[str] | None = None


class Named(Scope):
    name: Text


class Sheet(Named):
    folder_id: UUID


class SheetQuery(Scope):
    sheet_id: UUID


class Row(SheetQuery):
    row_id: Text
    values: list[str | int | float | StrictBool | None] = Field(min_length=1)


class CampaignQuery(Scope):
    campaign_id: UUID


class Target(CampaignQuery):
    email: Email


class Enrollment(Target):
    confirmed: StrictBool = False
    opening_line: Text | None = None


class Activity(Target):
    event: Text
    event_id: Text | None = None
    occurred_at: Text | None = None


class Message(Scope):
    recipient: Email
    subject: Annotated[str, Field(pattern=r"^[^\r\n]*\S[^\r\n]*$")]
    body: Text
    confirmed: StrictBool = False


REQUESTS = {
    "form.submit": Form, "drive.folder": Named, "sheet.create": Sheet,
    "sheet.row": Row, "sheet.rows": SheetQuery, "campaign.create": Named,
    "campaign.enroll": Enrollment, "campaign.lookup": Target, "campaign.opt_out": Target,
    "activity.record": Activity, "activity.feed": CampaignQuery, "inbox.send": Message,
    "report.deliver": Message, "ledger": Scope, "reset": Scope,
}


class Simulated(BaseModel):
    model_config = ConfigDict(extra="forbid")
    simulated: Literal[True]


class LedgerEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Literal[tuple(set(REQUESTS) - {"ledger", "reset"})]
    key: Text


class Attempt(LedgerEntry):
    destination: Literal["mail", "simulator"]


class Write(LedgerEntry):
    result: dict


class Ledger(Simulated):
    requests: list[Attempt]
    writes: list[Write]


# Writes return the validated input plus the generated resource ID and any status.
STATUSES = {
    "campaign.create": Literal["paused"],
    "campaign.enroll": Literal["enrolled"],
    "campaign.lookup": Literal["enrolled", "removed"],
    "campaign.opt_out": Literal["removed"],
}
RESPONSES = {"ledger": Ledger, "reset": Simulated}
for operation, schema in REQUESTS.items():
    if operation in (*RESPONSES, "sheet.rows", "activity.feed"):
        continue
    status = {"status": (STATUSES[operation], ...)} if operation in STATUSES else {}
    RESPONSES[operation] = create_model(
        operation, __base__=(Enrollment if operation == "campaign.lookup" else schema, Simulated),
        id=(UUID, ...), **status,
    )


class Rows(Simulated):
    rows: list[RESPONSES["sheet.row"]]


class Events(Simulated):
    events: list[RESPONSES["activity.record"]]


RESPONSES.update({"sheet.rows": Rows, "activity.feed": Events})
