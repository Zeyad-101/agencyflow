"""Build a deterministic bundle for the n8n startup CLI."""
import json
import os
import re
from pathlib import Path

files = sorted(Path("workflows").glob("*.json"))
if os.getenv("PROJECT") == "agencyflow-test":
    files.append(Path("probe.json"))
workflows = [json.loads(path.read_text()) for path in files]
ids = [flow["id"] for flow in workflows]
if len(ids) != len(set(ids)) or any(not re.fullmatch(r"[a-zA-Z0-9_-]+", i) for i in ids):
    raise ValueError("Provide unique stable workflow IDs")
for flow in workflows:
    flow["active"] = False
    settings = flow.setdefault("settings", {})
    if flow["id"] != "AgencyFlowError":
        settings["errorWorkflow"] = "AgencyFlowError"
Path("bundle").mkdir()
Path("bundle/all.json").write_text(json.dumps(workflows))
Path("bundle/ids").write_text(" ".join(ids))
