"""Offline review of public files, Git objects and portfolio evidence."""
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit


# Exact generated campaign IDs from seed 4217. Other UUIDs require review.
DEMO_CAMPAIGNS = {
    "74b79178-7f91-5342-b06c-97418c1c0902",
    "a04de9f3-3a2c-5727-8f63-82ed88eb5610",
    "f43fa801-55c9-52ea-93a9-b28ffda86433",
}
PROVIDER_ID = re.compile(
    r'''["'](provider|campaign|folder|spreadsheet)_?id["']\s*:\s*["']([^"'\n]+)["']''',
    re.I,
)


def unsafe(name, data):
    if name == "history":
        data = re.sub(rb"<[0-9]+[+][A-Za-z0-9-]+@users[.]noreply[.]github[.]com>", b"<github-noreply>", data)
    path = Path(name)
    if re.search(r"(?i)(?:^|/)(?:\.env(?!\.example$)|private|secrets|volumes|executions?|exports|credentials)|brief|role[-_ ]builds|\.pem$|\.key$|\.dump$", name):
        return True
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return path.parent.as_posix() != "portfolio/assets" or b"eXIf" in data
    try:
        text = data.decode()
    except UnicodeDecodeError:
        return True
    for field, value in PROVIDER_ID.findall(text):
        if (field.lower() == "campaign" and value in DEMO_CAMPAIGNS
                and name in {"demo/fixtures/" + f + ".json" for f in ("approvals", "baseline", "intake", "stats")}):
            continue
        if (name, field.lower(), value) in {
            ("tests/test_connections.py", "folder", "child_test"),
            ("tests/fixtures/provider_contracts.json", "campaign", "cam_test"),
        }:
            continue
        return True
    for address in re.findall(r"[\w.+-]+@[\w.-]+\.\w+", text):
        if name in {"tests/test_imports.py", "tests/test_qualification.py"} and address.lower() == "test@" + "gmail.com":
            continue  # Existing free-mail validation fixture
        domain = address.split("@")[1]
        if domain.lower() != "example.com" and not domain.lower().endswith((".test", ".invalid", ".example", ".local", ".example.com")):
            return True
    if re.search(r"""(?ix)
        (?:gh[pousr]_|sk-|AKIA|AIza)[\w-]{16,}|-----BEGIN\ [A-Z\ ]*PRIVATE\ KEY
        |(?:Bearer\s+)[\w.-]{18,}|[A-Z]:[\\/]Users[\\/]
        |["']?(?:access_token|refresh_token|api[_-]?key|client_secret|password|secret|token)["']?\s*[:=]\s*["'](?!demo_|["'])[^"'\n]{4,}["']
        |["'](?:pinData|credentials|executionData|instanceId|connectionId|tenantId)["']\s*:
        |(?m:^\s*[\w-]*(?:_TOKEN|_API_KEY|_SECRET|PASSWORD)[ \t]*=[ \t]*[^\s#$"']+)
        |confidential\s+(?:employer|client)\s+brief
        |docs\.google\.com/(?:spreadsheets|document)/d/|drive\.google\.com/drive/folders/
        """, text):
        return True
    if name.startswith("workflows/n8n/"):
        try:
            obj = json.loads(text)
            return (not obj["id"].startswith("AgencyFlow") or not obj["nodes"]
                    or bool(re.search(r'https?://(?!api:8000/)', text)))
        except (KeyError, ValueError, TypeError, AttributeError):
            return True
    return False


def review(root):
    problems = []
    required = ["README.md", "docs/setup.md", "docs/architecture.md", "docs/workflows.md",
                "portfolio/case-study.md", "portfolio/walkthroughs.md"]
    for name in required:
        path = root / name
        if not path.is_file() or "simulat" not in path.read_text(encoding="utf8").lower():
            problems.append(name)
    scripts = root / required[-1]
    if scripts.exists() and len(re.findall(r"^## WF-", scripts.read_text(encoding="utf8"), re.M)) != 5:
        problems.append("walkthrough count")
    for stem in ["overview", *(f"wf-{n:02}" for n in range(1, 6))]:
        path = root / "portfolio/assets" / (stem + ".png")
        if not path.is_file() or not path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
            problems.append(path.name)
    for path in [root / "README.md", *(root / "docs").rglob("*.md"),
                 *(root / "portfolio").rglob("*.md"), *(root / "workflows").rglob("*.md")]:
        if path.is_file():
            for target in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf8")):
                url = urlsplit(target)
                if not url.scheme and url.path:
                    dest = (path.parent / unquote(url.path)).resolve()
                    if not dest.is_relative_to(root.resolve()) or not dest.is_file():
                        problems.append(str(path))
    return problems


def git(*args):
    return subprocess.check_output(["git", *args])


def audit():
    if git("rev-parse", "--is-shallow-repository").strip() != b"false":
        raise SystemExit("Full history required")
    problems = review(Path.cwd())
    for item in git("ls-files", "-z", "--cached", "--others", "--exclude-standard").split(b"\0"):
        if item:
            name = item.decode()
            if Path(name).is_symlink() or unsafe(name, Path(name).read_bytes()):
                problems.append(name)
    if unsafe("history", git("log", "--all", "--format=%an <%ae> %cn <%ce> %B")):
        problems.append("commit metadata")
    objects = {}
    for commit in git("rev-list", "--all").splitlines():
        for entry in git("ls-tree", "-rz", commit).split(b"\0"):
            if entry:
                meta, name = entry.split(b"\t", 1)
                objects.setdefault(meta.split()[-1], set()).add(name.decode())
    with subprocess.Popen(["git", "cat-file", "--batch"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as proc:
        for key, names in objects.items():
            proc.stdin.write(key + b"\n")
            proc.stdin.flush()
            size = int(proc.stdout.readline().split()[2])
            data = proc.stdout.read(size)
            assert proc.stdout.read(1) == b"\n"
            problems.extend("history " + n for n in names if unsafe(n, data))
        proc.stdin.close()
        if proc.wait():
            raise SystemExit("History unavailable")
    if problems:
        raise SystemExit("\n".join(sorted(set(problems))))
    print(f"Portfolio checks passed. Reviewed {len(objects)} historical objects.")


if __name__ == "__main__":
    audit()
