"""Reset only marked local demo storage. Never infer identity from a URL alone."""
import os
from pathlib import Path

from sqlalchemy import text

from backend.app.db import engine
from backend.app.models import Base
from backend.app.providers import Provider

SAMPLES = Path("/workspace/agencyflow-samples")
MARKER = "agencyflow-demo-v1"


def reset_demo(target: str) -> None:
    if target != "demo" or os.getenv("AGENCYFLOW_MODE", "demo") != "demo":
        raise ValueError("Demo mode required")
    if (SAMPLES.name != "agencyflow-samples" or SAMPLES.resolve() != SAMPLES
            or not SAMPLES.is_dir() or SAMPLES.is_mount()):
        raise ValueError("Unsafe sample directory")
    files = list(SAMPLES.iterdir())
    for path in files:
        if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError("Unsafe sample file")
    marker = SAMPLES / ".agencyflow-demo"
    if marker not in files or marker.read_text().strip() != MARKER:
        raise ValueError("Unmarked sample directory")
    if (engine.url.host, engine.url.database, engine.url.username) != ("db", "agencyflow", "agencyflow"):
        raise ValueError("Unexpected database target")
    with engine.begin() as connection:
        identity = connection.execute(text("""
            SELECT shobj_description(oid, 'pg_database') FROM pg_database
            WHERE datname = current_database() AND datname = 'agencyflow'
              AND current_user = 'agencyflow'
        """)).scalar_one_or_none()
        if identity != MARKER:
            raise ValueError("Unmarked database")
        for cid in connection.execute(text("SELECT id FROM public.clients")).scalars():
            Provider().reset_demo(cid)
        # No CASCADE. Unrelated tables and migration metadata must survive.
        tables = ", ".join(f'public."{t.name}"' for t in Base.metadata.sorted_tables)
        connection.execute(text("TRUNCATE TABLE " + tables))
        for path in files:
            if path != marker:
                path.unlink()
