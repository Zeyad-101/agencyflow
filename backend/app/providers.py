"""Provider boundary. Default to the private simulator."""
import os
from uuid import UUID

import httpx

from .provider_contracts import RESPONSES


SERVICES = {
    "google": ("form.submit", "drive.folder", "sheet.create", "sheet.row", "sheet.rows"),
    "lemlist": ("campaign.create", "campaign.enroll", "campaign.lookup", "campaign.opt_out",
                "activity.record", "activity.feed"),
    "microsoft": ("inbox.send", "report.deliver"),
    "local": ("ledger",),
}
OPERATIONS = {op: service for service, ops in SERVICES.items() for op in ops}


class ProviderError(Exception):
    def __init__(self, status_code, detail, retry_after=0, *, uncertain=False):
        self.uncertain = uncertain
        self.retry_after = retry_after
        self.status_code = status_code
        super().__init__(detail)


def allowed(name, value):
    return value in {item.strip() for item in os.getenv(name, "").split(",") if item.strip()}


def check_connected(service, operation, payload):
    token = {"google": "GOOGLE_TOKEN", "lemlist": "LEMLIST_API_KEY",
             "microsoft": "MICROSOFT_TOKEN"}[service]
    if not os.getenv(token, "").strip():
        raise ProviderError(503, f"Missing {service} credentials")
    if operation == "sheet.create" and not allowed("TEST_FOLDERS", payload.get("folder_id")):
        raise ProviderError(403, "Test folder required")
    if service == "lemlist" and operation != "campaign.create" and not allowed("TEST_CAMPAIGNS", payload.get("campaign_id")):
        raise ProviderError(403, "Test campaign required")
    if service == "microsoft" or operation == "campaign.enroll":
        recipient = payload.get("recipient") if service == "microsoft" else payload.get("email")
        if not allowed("TEST_RECIPIENTS", recipient) or payload.get("confirmed") is not True:
            raise ProviderError(403, "Test recipient and operator confirmation required")


class Provider:
    def call(self, operation: str, payload: dict, key: str) -> dict:
        service = OPERATIONS.get(operation)
        if not service:
            raise ProviderError(422, "Unknown operation")
        if service != "local":
            mode = os.getenv(service.upper() + "_MODE", "demo")
            if mode == "connected":
                from .connected import call
                check_connected(service, operation, payload)
                return call(service, operation, payload, key)
            if mode != "demo":
                raise ProviderError(503, "Invalid provider mode")
        return self._post(operation, payload, key)

    def reset_demo(self, client_id):
        if any(os.getenv(name + "_MODE", "demo") != "demo"
               for name in ("AGENCYFLOW", "GOOGLE", "LEMLIST", "MICROSOFT", "OPENAI")):
            raise ValueError("Demo mode required")
        self._post("reset", {"client_id": str(UUID(str(client_id)))}, "agencyflow-demo-v1")

    @staticmethod
    def _post(operation, payload, key):
        writing = operation not in {"sheet.rows", "campaign.lookup", "activity.feed", "ledger"}
        try:
            response = httpx.post(f"http://simulator:8000/{operation}", json=payload,
                                  headers={"Idempotency-Key": key}, trust_env=False, timeout=10)
        except httpx.TimeoutException as exc:
            raise ProviderError(504, "Simulator timeout, reconcile before retry") from exc
        except httpx.RequestError as exc:
            raise ProviderError(503, "Simulator unavailable", uncertain=writing) from exc
        if response.is_error:
            delay = response.headers.get("Retry-After", "")
            raise ProviderError(response.status_code, response.text, int(delay) if delay.isdecimal() else 0)
        try:
            result = response.json()
            RESPONSES[operation].model_validate(result)
            for write in result.get("writes", []):
                resource = write["result"]
                RESPONSES[write["operation"]].model_validate(resource)
                if resource.get("client_id") != payload["client_id"]:
                    raise ValueError("Unexpected ledger client")
            for row in [result, *result.get("rows", []), *result.get("events", [])]:
                if "client_id" in row and row["client_id"] != payload["client_id"]:
                    raise ValueError("Unexpected client")
            return result
        except ValueError as exc:
            raise ProviderError(502, "Invalid simulator response", uncertain=writing) from exc
