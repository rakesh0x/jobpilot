from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import text

from alembic import command
from app.core.db import get_direct_engine

log = logging.getLogger("jobpilot.migrate")
MIGRATION_LOCK_KEY = 726_002
API_DIR = Path(__file__).resolve().parent.parent


def _config() -> Config:
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "alembic"))
    return cfg


async def schema_is_current() -> bool:
    head = ScriptDirectory.from_config(_config()).get_current_head()
    async with get_direct_engine().connect() as conn:
        current = await conn.run_sync(lambda c: MigrationContext.configure(c).get_current_revision())
    return current == head


async def migrate_on_startup() -> None:
    """Upgrade to head while holding an advisory lock so concurrent boots can't race."""
    async with get_direct_engine().connect() as lock_conn:
        await lock_conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": MIGRATION_LOCK_KEY})
        try:
            # alembic's env.py runs its own event loop, so run it off-thread.
            await asyncio.to_thread(command.upgrade, _config(), "head")
        finally:
            await lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": MIGRATION_LOCK_KEY})
    log.info("database schema is at head")
