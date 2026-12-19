"""Validate an intake JSON object from stdin against local demo evidence."""
import json
import re
import sys
from pathlib import Path

DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


class DemoLookups:
    def __init__(self):
        base = Path(__file__).resolve().parents[1] / "demo/fixtures"
        self.dns = json.loads((base / "dns.json").read_text())
        self.sites = json.loads((base / "sites.json").read_text())

    def mx(self, domain):
        return self.dns.get(domain, {}).get("mx")

    def site(self, domain):
        return self.sites.get(domain)


def validate_client(data: dict, lookups: object) -> dict:
    errors = {}
    transient = []

    def check(field, lookup, domain, message):
        try:
            if not lookup(domain):
                errors[field] = message
        except OSError:
            transient.append(field)
            errors[field] = "Lookup unavailable. Try again."

    def text(value):
        return value.strip() if isinstance(value, str) else ""

    for field in ("company", "icp", "offer"):
        if not text(data.get(field)):
            errors[field] = "Required"
    countries = data.get("target_countries")
    if not isinstance(countries, list) or not countries or not all(map(text, countries)):
        errors["target_countries"] = "Provide a list of countries"

    domain = text(data.get("domain")).lower()
    if not DOMAIN.fullmatch(domain):
        errors["domain"] = "Invalid domain"
    else:
        check("domain", lookups.site, domain, "Website unavailable")
    email = text(data.get("contact_email")).lower()
    local, _, host = email.partition("@")
    if (not DOMAIN.fullmatch(host) or len(email) > 254 or len(local) > 64
            or not re.fullmatch(r"[a-z0-9_%+'-]+(?:\.[a-z0-9_%+'-]+)*", local)):
        errors["contact_email"] = "Invalid email"
    else:
        check("contact_email", lookups.mx, host, "No mail records")

    if "lead_headers" in data:
        headers = data["lead_headers"]
        if not isinstance(headers, list) or not {"company", "email"} <= {
            text(h).lower() for h in headers
        }:
            errors["lead_headers"] = "Include company and email columns"
    return {"valid": not errors, "errors": errors, "retryable": bool(transient)}


if __name__ == "__main__":
    print(json.dumps(validate_client(json.load(sys.stdin), DemoLookups())))
