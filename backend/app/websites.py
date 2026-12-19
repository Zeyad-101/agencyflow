"""Read synthetic excerpts locally or a permitted HTTPS homepage on a pinned address."""
import json
import os
import re
import socket
from ipaddress import ip_address
from pathlib import Path

import httpx

SITES = json.loads((Path(__file__).resolve().parents[2] / "demo/fixtures/sites.json").read_text())
LIMIT = 65536



def excerpt(host: str) -> str | None:
    mode = os.getenv("AGENCYFLOW_MODE", "demo")
    if mode == "demo":
        return SITES.get(host)
    approved = {h.strip().lower() for h in os.getenv("APPROVED_WEBSITE_HOSTS", "").split(",")}
    if mode != "connected" or host not in approved or not re.fullmatch(
        r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}", host
    ):
        return None
    try:
        answers = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        addresses = [ip_address(a[4][0]) for a in answers]
        if not addresses or any(not ip.is_global or ip.is_multicast or ip.is_reserved
                                for ip in addresses):
            return None
        # Preserve certificate verification and Host while avoiding a second DNS lookup.
        address = next((ip for ip in addresses if ip.version == 4), None)
        if not address:
            return None
        with httpx.Client(timeout=5, follow_redirects=False, trust_env=False) as client:
            with client.stream("GET", f"https://{address}/", headers={
                "Host": host, "Accept-Encoding": "identity"
            }, extensions={"sni_hostname": host}) as response:
                if response.status_code != 200 or response.headers.get("content-encoding", "identity") != "identity":
                    return None
                body = bytearray()
                for chunk in response.iter_raw(chunk_size=8192):
                    if len(body) + len(chunk) > LIMIT:
                        return None
                    body.extend(chunk)
                text = re.sub("<[^<>]*>", " ", body.decode("utf-8", errors="replace"))
                return " ".join(text.split())[:1000] or None
    except (OSError, ValueError, httpx.HTTPError):
        return None
