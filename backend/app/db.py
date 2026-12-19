import os
from uuid import UUID

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import Session, with_loader_criteria

from .models import Client, Scoped

engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)


class ClientSession(Session):
    # These methods bypass ORM loader criteria or the before_flush owner check.
    def _reject_unscoped(self, *args, **kwargs):
        raise ValueError("Use scoped ORM reads and object writes")

    connection = _reject_unscoped
    bulk_insert_mappings = _reject_unscoped
    bulk_update_mappings = _reject_unscoped
    bulk_save_objects = _reject_unscoped


def session_for(client_id: UUID) -> Session:
    session = ClientSession(engine)

    @event.listens_for(session, "do_orm_execute")
    def scope(state):
        if not state.is_orm_statement or not state.is_select or state.is_from_statement:
            raise ValueError("Use scoped ORM reads and object writes")
        state.statement = state.statement.options(
            with_loader_criteria(Scoped, lambda row: row.client_id == client_id, include_aliases=True),
            with_loader_criteria(Client, lambda row: row.id == client_id, include_aliases=True),
        )

    @event.listens_for(session, "before_flush")
    def check_owner(session, context, instances):
        for row in session.new | session.dirty | session.deleted:
            if isinstance(row, (Client, Scoped)):
                column = "id" if isinstance(row, Client) else "client_id"
                attr = inspect(row).attrs[column]
                if attr.value != client_id or attr.history.deleted:
                    raise ValueError("Client mismatch")

    return session
