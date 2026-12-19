"""Validate the proposed trigger contract without connecting to a mailbox."""
from .providers import ProviderError


def call(operation, data, key):
    from .delivery import Delivery

    if operation != "report.deliver":
        raise ProviderError(403, "External messages disabled")
    if data.get("version") != 1 or data.get("simulated") is not False:
        raise ProviderError(403, "Only initial test drafts are eligible")
    Delivery.model_validate({k: v for k, v in data.items() if k != "confirmed"}, strict=False)
    raise ProviderError(503, "Power Automate solution unavailable")
