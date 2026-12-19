"""Create or recover one Drive resource under an approved test folder."""
import hashlib
import json

from .connected import configured, identifier, request
from .providers import ProviderError, allowed

FILES = "https://www.googleapis.com/drive/v3/files"


def call(operation, data, key):
    headers = {"Authorization": "Bearer " + configured("GOOGLE_TOKEN")}
    if operation not in ("drive.folder", "sheet.create"):
        raise ProviderError(403, "Live row edits, imports and forms disabled")
    root = configured("TEST_FOLDERS").split(",")[0].strip()
    folder = operation == "drive.folder"
    parent = root if folder else data["folder_id"]
    if not allowed("TEST_FOLDERS", parent):
        raise ProviderError(403, "Test folder required")
    identifier(parent)
    if not data["name"].strip():
        raise ValueError
    marker = hashlib.sha256(json.dumps([data["client_id"], operation, key]).encode()).hexdigest()
    metadata = dict(name=data["name"], parents=[parent], appProperties={"operation": marker},
                    mimeType="application/vnd.google-apps." + ("folder" if folder else "spreadsheet"))
    query = f"trashed=false and appProperties has {{ key='operation' and value='{marker}' }}"
    page = request("GET", FILES, headers=headers, params=dict(
        q=query, fields="nextPageToken,incompleteSearch,files(id,name,parents,appProperties,mimeType)"))
    files = page["files"]
    if (not isinstance(files, list) or page.get("nextPageToken") or page.get("incompleteSearch")
            or len(files) > 1 or files and any(files[0][k] != v for k, v in metadata.items())):
        raise ProviderError(409, "Inspect ambiguous Drive operation", uncertain=True)
    file = files[0] if files else request("POST", FILES, headers=headers, json=metadata)
    return dict(data, id=identifier(file["id"]))
