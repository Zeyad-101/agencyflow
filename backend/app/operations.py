"""Tenant-scoped checkpoints. Actions must use the operation ID for provider writes."""
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text

from . import db, views
from .models import Client, Operation, Run
from .providers import ProviderError

router = APIRouter()
commands = {}
DELAYS = (5, 30, 120)


def command(name, *, reconcile=None):
    def register(handler):
        commands[name] = (handler, reconcile)
        return handler
    return register


def execute(operation_id: UUID, action: Callable, *, client_id: UUID, workflow: str,
            payload=None, reconcile=None, sleep=time.sleep, retry=None) -> dict:
    request = {"workflow": workflow, "payload": payload or {}}
    # A nonblocking lock spans attempt commits. A process crash releases the
    # lock, leaving the unfinished attempt as evidence of an uncertain write.
    with db.engine.begin() as lock:
        key = func.hashtextextended(f"operation:{client_id}:{operation_id}", 0)
        if not lock.scalar(select(func.pg_try_advisory_xact_lock(key))):
            raise HTTPException(409, "Already running")
        with db.session_for(client_id) as session, session.begin():
            if not session.get(Client, client_id):
                raise HTTPException(404, "Unknown client")
            op = session.get(Operation, (client_id, operation_id))
            if op is None:
                op = Operation(client_id=client_id, id=operation_id, key=f"workflow:{operation_id}",
                               request=request)
                session.add(op)
            elif op.request != request:
                raise HTTPException(409, "Operation reused")
            last = session.scalar(select(Run).where(Run.operation_id == operation_id)
                                  .order_by(Run.attempt.desc()).limit(1))
            review = session.scalar(select(Run).where(
                Run.operation_id == operation_id, Run.outcome == "review"
            ).order_by(Run.attempt.desc()).limit(1))
            reservation = None
            if review:
                reservation = session.scalar(select(Operation).where(
                    Operation.request["retry"].as_string() == str(review.id),
                    Operation.response.is_(None)))
            if retry:
                run_id, token = retry
                token_lock = func.hashtextextended(f"{client_id}:{token}", 0)
                session.scalar(select(Client, func.pg_advisory_xact_lock(token_lock)))
                replay = session.scalar(select(Operation).where(Operation.key == token))
                if replay:
                    if replay.request != {"retry": str(run_id)}:
                        raise HTTPException(409, "Retry key reused")
                    if replay.response is not None:
                        return replay.response
                    if replay != reservation:
                        raise HTTPException(409, "Retry superseded")
                elif reservation or not last or last.id != run_id or last.outcome != "review":
                    raise HTTPException(409, "Only the latest failed run may be retried")
                else:
                    reservation = Operation(client_id=client_id, key=token, id=uuid4(),
                                            request={"retry": str(run_id)})
                    session.add(reservation)
            elif op.response is not None:
                return op.response
            elif last and last.outcome == "review":
                return {"review": True, "run_id": str(last.id)}

            reservation_id = reservation.id if reservation else None
            attempt = last.attempt if last else 0
            used = attempt - (review.attempt if review else 0)
            deadline = last.next_retry_at if last else None
            uncertain = bool(last and (not last.finished_at or last.failure_reason == "Uncertain write"))
            if last and not last.finished_at:
                last.finished_at = datetime.now(UTC)
                last.failure_reason = "Uncertain write"
                if used >= 4 or not reconcile:
                    last.outcome = "review"
                    result = {"review": True, "run_id": str(last.id)}
                    if reservation:
                        reservation.response = result
                    return result
                last.outcome = "interrupted"
                deadline = last.next_retry_at = last.finished_at + timedelta(seconds=DELAYS[used - 1])

        if deadline:
            remaining = (deadline - datetime.now(UTC)).total_seconds()
            if remaining > 0:
                sleep(remaining)

        for index in range(used, 4):
            rid = uuid4()
            with db.session_for(client_id) as session, session.begin():
                session.add(Run(client_id=client_id, id=rid, operation_id=operation_id,
                                workflow=workflow, attempt=attempt + index - used + 1,
                                started_at=datetime.now(UTC), outcome="running"))
            reason, delay, result = None, None, None
            try:
                if uncertain:
                    if reconcile is None:
                        raise ProviderError(504, "Unknown state")
                    result = reconcile()
                    uncertain = False
                if result is None:
                    result = action()
                if not isinstance(result, dict):
                    raise TypeError("Expected JSON object")
            except ProviderError as exc:
                status = exc.status_code
                if status in (408, 504) or uncertain or exc.uncertain:
                    uncertain = True
                    reason = "Uncertain write"
                else:
                    reason = f"Provider HTTP {int(status)}"
                transient = status in (408, 429, 500, 502, 503, 504)
                if index < len(DELAYS) and transient and (not uncertain or reconcile):
                    delay = max(DELAYS[index], exc.retry_after)
            except Exception:
                reason = "Uncertain write"

            with db.session_for(client_id) as session, session.begin():
                run = session.get(Run, (client_id, rid))
                run.finished_at, run.failure_reason = datetime.now(UTC), reason
                if delay:
                    run.next_retry_at = run.finished_at + timedelta(seconds=delay)
                run.outcome = "retry" if delay else "review" if reason else "success"
                if not reason:
                    session.get(Operation, (client_id, operation_id)).response = result
                elif not delay:
                    result = {"review": True, "run_id": str(rid)}
                if reservation_id and not delay:
                    session.get(Operation, (client_id, reservation_id)).response = result
            if not delay:
                return result
            sleep(delay)


@router.get("/v1/clients/{client_id}/runs")
def list_runs(client_id: UUID, bounds=Depends(views.window)):
    with db.session_for(client_id) as session:
        return session.scalars(views.dated_runs(bounds)).all()


@router.post("/v1/runs/{run_id}/retry")
def retry_run(run_id: UUID, client_id: UUID, idempotency_key: str = Header(min_length=1, max_length=255)):
    with db.session_for(client_id) as session:
        run = session.get(Run, (client_id, run_id))
        if not run:
            raise HTTPException(404, "Unknown run")
        workflow, op_id = run.workflow, run.operation_id

        if workflow not in commands or run.outcome != "review":
            raise HTTPException(409, "No safe retry registered")
        payload = session.get(Operation, (client_id, op_id)).request["payload"]
    handler, lookup = commands[workflow]
    reconcile = (lambda: lookup(client_id, op_id, payload)) if lookup else None
    return execute(op_id, lambda: handler(client_id, op_id, payload), client_id=client_id,
                   workflow=workflow, payload=payload, reconcile=reconcile,
                   retry=(run_id, idempotency_key))


class Incident(BaseModel):
    workflow: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,128}$")


@router.post("/v1/incidents")
def incident(data: Incident, idempotency_key: str = Header(pattern=r"^[0-9]{1,32}$")):
    # n8n error triggers lack tenant context. Never infer it from raw error text.
    with db.engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO workflow_incidents(execution_id, workflow) VALUES (:execution, :workflow)
            ON CONFLICT (execution_id) DO NOTHING
        """), {"execution": idempotency_key, "workflow": data.workflow})
    return {"review": True}
