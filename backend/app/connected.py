"""Explicit sandbox bindings. Keep provider error bodies out of runs."""
import os
import re
from uuid import UUID

import httpx

from .providers import ProviderError

transport = None


def configured(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise ProviderError(503, f"Missing {name}")
    return value


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError
    return value


def request(method, url, **kwargs):
    writing = method != "GET"
    try:
        with httpx.Client(transport=transport, trust_env=False, timeout=10) as client:
            response = client.request(method, url, **kwargs)
        if not response.is_success:
            delay = response.headers.get("Retry-After", "")
            raise ProviderError(response.status_code, "Sandbox request failed",
                                int(delay) if delay.isdecimal() and len(delay) < 10 else 0,
                                uncertain=writing)
        return response.json()
    except (httpx.HTTPError, ValueError):
        raise ProviderError(502, "Sandbox response unavailable", uncertain=writing) from None


def call(service, operation, payload, key):
    from . import google, lemlist, microsoft

    adapters = {"google": google.call, "lemlist": lemlist.call, "microsoft": microsoft.call}
    if os.getenv("AGENCYFLOW_MODE") != "connected":
        raise ProviderError(503, "Connected mode required")
    if not payload.get("client_id") or payload["client_id"] != configured("CONNECTED_CLIENT_ID"):
        raise ProviderError(403, "Test client required")
    try:
        UUID(payload["client_id"])
        if not key.strip() or "scenario" in payload:
            raise ValueError
        return adapters[service](operation, payload, key) | {"simulated": False}
    except (ValueError, TypeError, KeyError, AttributeError, IndexError):
        raise ProviderError(502, "Invalid sandbox contract",
                            uncertain=operation in {"drive.folder", "sheet.create", "campaign.opt_out"}) from None
