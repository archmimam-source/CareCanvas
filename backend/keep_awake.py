"""Keeps a free Render instance and its free Atlas database awake.

Render stops a free web service after 15 minutes without inbound requests. With
KEEP_AWAKE=1 the service calls its own public address every 10 minutes. One service
running all month uses at most 744 of the workspace's 750 free hours, so turn this on
for ONE free service per Render workspace: a second one would exhaust the hours and
Render would suspend them all until the next month.

Atlas pauses a free cluster after a long period of inactivity, which stops the API from
starting. Each round therefore also reads one document from the database.
"""
import asyncio
import logging
import os

import httpx

log = logging.getLogger(__name__)
INTERVAL_SECONDS = 600


async def _loop(url: str, db) -> None:
    async with httpx.AsyncClient(timeout=60) as client:
        while True:
            await asyncio.sleep(INTERVAL_SECONDS)
            try:
                await client.get(url)
            except Exception as e:  # noqa — a missed ping must never affect the app
                log.warning("keep-awake ping failed: %s", e)
            try:
                await db.users.find_one({}, {"_id": 1})
            except Exception as e:  # noqa
                log.warning("keep-awake database read failed: %s", e)


def start(db):
    """Start the ping task when enabled. The caller keeps the returned task alive."""
    base = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    if os.environ.get("KEEP_AWAKE") != "1" or not base:
        return None
    return asyncio.create_task(_loop(f"{base}/api/", db))
