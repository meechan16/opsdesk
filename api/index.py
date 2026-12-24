"""Vercel Python function: serves the Django API (all /api/* routes are rewritten here)."""
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
# Neon (Vercel Marketplace) sets DATABASE_URL to its PgBouncer pooler, which runs in
# transaction mode: session advisory locks and server-side cursors (used by the bootstrap
# lock and the streamed CSV export) are unsafe there, so use the direct connection.
if os.environ.get("DATABASE_URL_UNPOOLED"):
    os.environ["DATABASE_URL"] = os.environ["DATABASE_URL_UNPOOLED"]

# No Postgres configured: copy the pre-seeded demo SQLite DB into /tmp so every instance
# starts from identical data (same ids and login tokens). Writes stay per-instance.
if not os.environ.get("DATABASE_URL"):
    import shutil

    _db = Path("/tmp/opsdesk.sqlite3")
    if not _db.exists():
        shutil.copy(ROOT / "backend" / "opsdesk_seed.sqlite3", _db)
    os.environ["DATABASE_URL"] = f"sqlite:///{_db}"
    os.environ["OPSDESK_STATIC_DEMO_DB"] = "1"

import django  # noqa: E402

django.setup()


# One-off demo refresh: data seeded before this moment is replaced with a fresh seed.
# Once reseeded, nothing is older than the cutoff, so later cold starts leave it alone.
SEED_REFRESH_CUTOFF = datetime(2026, 12, 24, 13, 0, tzinfo=timezone.utc)


def _refresh_stale_seed():
    from django.core.management import call_command
    from directory.models import Agency

    if Agency.objects.filter(created_at__lt=SEED_REFRESH_CUTOFF).exists():
        call_command("seed_demo", reset=True, verbosity=0)


def _bootstrap():
    """Migrate and seed demo data once per cold start (both are no-ops when already done)."""
    from django.core.management import call_command
    from django.db import connection

    lock = connection.vendor == "postgresql"
    with connection.cursor() as c:
        if lock:
            c.execute("SELECT pg_advisory_lock(424242)")
        try:
            call_command("migrate", interactive=False, verbosity=0)
            call_command("seed_demo", if_empty=True, verbosity=0)
            _refresh_stale_seed()
        finally:
            if lock:
                c.execute("SELECT pg_advisory_unlock(424242)")


_bootstrap()

from django.core.wsgi import get_wsgi_application  # noqa: E402

app = get_wsgi_application()
