from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    type_annotation_map = {datetime: sa.DateTime(timezone=True), dict: sa.JSON}


class Client(Base):
    __tablename__ = "clients"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str]


class Scoped:
    client_id: Mapped[UUID] = mapped_column(sa.ForeignKey("clients.id"), primary_key=True)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)


def belongs_to(table, column):
    return sa.ForeignKeyConstraint(["client_id", column], [table + ".client_id", table + ".id"])


class Workspace(Scoped, Base):
    __tablename__ = "workspaces"
    __table_args__ = (sa.UniqueConstraint("client_id"),)
    resources: Mapped[dict] = mapped_column(default=dict)


class Campaign(Scoped, Base):
    __tablename__ = "campaigns"
    provider_id: Mapped[str | None]
    paused: Mapped[bool] = mapped_column(server_default=sa.true())


class Import(Scoped, Base):
    __tablename__ = "imports"
    source: Mapped[str]


class Lead(Scoped, Base):
    __tablename__ = "leads"
    __table_args__ = (
        belongs_to("imports", "import_id"),
        sa.UniqueConstraint("client_id", "normalized_email"),
    )
    import_id: Mapped[UUID | None]
    email: Mapped[str]
    profile: Mapped[dict] = mapped_column(default=dict)
    normalized_email: Mapped[str] = mapped_column(sa.Computed("lower(btrim(email))", persisted=True))
    version: Mapped[int] = mapped_column(server_default="1")
    __mapper_args__ = {"version_id_col": version}


class Draft(Scoped, Base):
    __tablename__ = "drafts"
    __table_args__ = (belongs_to("campaigns", "campaign_id"), belongs_to("leads", "lead_id"))
    campaign_id: Mapped[UUID]
    lead_id: Mapped[UUID]
    version: Mapped[int]
    content: Mapped[str]
    lead_version: Mapped[int]


class Approval(Scoped, Base):
    __tablename__ = "approvals"
    __table_args__ = (
        belongs_to("drafts", "draft_id"),
        belongs_to("campaigns", "campaign_id"),
        sa.UniqueConstraint("client_id", "draft_id", "draft_version"),
    )
    draft_id: Mapped[UUID]
    draft_version: Mapped[int]
    recipient: Mapped[str]
    campaign_id: Mapped[UUID]
    actor: Mapped[str]
    source: Mapped[str]
    approved_at: Mapped[datetime]


class Enrollment(Scoped, Base):
    __tablename__ = "enrollments"
    __table_args__ = (
        belongs_to("campaigns", "campaign_id"),
        belongs_to("leads", "lead_id"),
        sa.UniqueConstraint("client_id", "campaign_id", "lead_id"),
    )
    campaign_id: Mapped[UUID]
    lead_id: Mapped[UUID]
    provider_id: Mapped[str | None]
    enrolled_at: Mapped[datetime | None]
    recipient: Mapped[str | None]
    followups_stopped: Mapped[bool] = mapped_column(server_default=sa.false())


class InboundEvent(Scoped, Base):
    __tablename__ = "inbound_events"
    __table_args__ = (sa.UniqueConstraint("provider", "provider_event_id"),)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    provider: Mapped[str]
    provider_event_id: Mapped[str]
    client_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("clients.id"))
    quarantined: Mapped[bool]
    payload: Mapped[dict]


class Activity(Scoped, Base):
    __tablename__ = "activities"
    __table_args__ = (belongs_to("enrollments", "enrollment_id"),)
    enrollment_id: Mapped[UUID]
    provider_event_id: Mapped[str] = mapped_column(unique=True)
    kind: Mapped[str]
    occurred_at: Mapped[datetime]


class Report(Scoped, Base):
    __tablename__ = "reports"
    __table_args__ = (
        belongs_to("campaigns", "campaign_id"),
        sa.UniqueConstraint("client_id", "campaign_id", "week_start", "version"),
    )
    campaign_id: Mapped[UUID]
    week_start: Mapped[date]
    version: Mapped[int]
    metrics: Mapped[dict]


class Operation(Scoped, Base):
    __tablename__ = "operations"
    __table_args__ = (sa.UniqueConstraint("client_id", "key"),)
    key: Mapped[str]
    request: Mapped[dict]
    response: Mapped[dict | None]


class Run(Scoped, Base):
    __tablename__ = "runs"
    __table_args__ = (belongs_to("operations", "operation_id"),)
    operation_id: Mapped[UUID]
    workflow: Mapped[str]
    attempt: Mapped[int]
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]
    next_retry_at: Mapped[datetime | None]
    outcome: Mapped[str | None]
    failure_reason: Mapped[str | None]


class Suppression(Base):
    __tablename__ = "suppressions"
    address_hash: Mapped[str] = mapped_column(primary_key=True)


class AIUsage(Scoped, Base):
    __tablename__ = "ai_usage"
    task: Mapped[str]
    model: Mapped[str]
    cache_key: Mapped[str]
    month: Mapped[date]
    cost: Mapped[Decimal]
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    response: Mapped[dict | None] = mapped_column(sa.JSON(none_as_null=True))
