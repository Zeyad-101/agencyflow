import os
from threading import Lock
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from demo import replay, reset
from .providers import ProviderError

lock = Lock()


def exclusive_demo():
    if any(os.getenv(k + "_MODE", "demo") != "demo"
           for k in ("AGENCYFLOW", "GOOGLE", "LEMLIST", "MICROSOFT", "OPENAI")):
        raise HTTPException(403, "Demo only")
    if not lock.acquire(blocking=False):
        raise HTTPException(409, "Another demo action is running")
    try:
        yield
    finally:
        lock.release()


router = APIRouter(prefix="/v1/demo", dependencies=[Depends(exclusive_demo)])


class Replay(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["walkthrough", "full"]
    step: Literal["start", "correct", "import", "prepare", "enroll", "finish"] = "prepare"
    offer: str = ""


@router.post("/replay")
def execute(data: Replay):
    try:
        return replay.run(data)
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "Workflow failed. Check executions before retrying.") from exc


@router.post("/reset")
def clear():
    try:
        reset.reset_demo("demo")
    except (ValueError, ProviderError) as exc:
        raise HTTPException(409, "Demo storage could not be reset") from exc
    return {"reset": True}
