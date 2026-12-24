"""Tracks Render free hours across every app in the workspace.

Render gives a workspace 750 free hours a month and suspends all its free web services
when they run out. Each app adds its own running time to one shared document per month
(database `hosting`, collection `hours`). GET /api/hosting-hours reports the total and how
many hours are spare once the always-awake app is counted to the end of the month.
The figures are estimates; Render's Billing page has the exact number.

This file is identical in the CareCanvas and Resource-Circularity-Engine repositories.
"""
import asyncio
import calendar
import logging
import os
from datetime import datetime, timedelta, timezone

log = logging.getLogger(__name__)
FREE_HOURS = 750
WARN_BELOW_HOURS = 3
TICK_MINUTES = 5


def _collection(client):
    return client["hosting"]["hours"]


async def _add(client, service: str, minutes: int) -> None:
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    await _collection(client).update_one({"_id": month}, {"$inc": {f"minutes.{service}": minutes}}, upsert=True)


async def _loop(client, service: str) -> None:
    while True:
        # Counted at the start of each interval, so a stop mid-interval rounds up, not down.
        try:
            await _add(client, service, TICK_MINUTES)
        except Exception as e:  # noqa — tracking must never affect the app
            log.warning("hosting-hours update failed: %s", e)
        await asyncio.sleep(TICK_MINUTES * 60)


def start(client, service: str):
    """Start counting when running on Render. The caller keeps the returned task alive."""
    if not os.environ.get("RENDER_EXTERNAL_URL"):
        return None
    return asyncio.create_task(_loop(client, service))


def summarise(minutes: dict, now: datetime) -> dict:
    days = calendar.monthrange(now.year, now.month)[1]
    month_end = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0) + timedelta(days=days)
    left = (month_end - now).total_seconds() / 3600
    used = sum(minutes.values()) / 60
    spare = FREE_HOURS - used - left  # one app stays awake for every hour left
    status = "ok" if spare >= WARN_BELOW_HOURS else "close" if spare >= 0 else "over"
    return {
        "month": now.strftime("%Y-%m"),
        "status": status,
        "used_hours": round(used, 1),
        "free_hours": FREE_HOURS,
        "spare_hours": round(spare, 1),
        "runs_out": (now + timedelta(hours=max(FREE_HOURS - used, 0))).strftime("%Y-%m-%d %H:%M UTC")
        if status == "over" else None,
        "by_app": {k: round(v / 60, 1) for k, v in sorted(minutes.items())},
    }


async def report(client) -> dict:
    now = datetime.now(timezone.utc)
    doc = await _collection(client).find_one({"_id": now.strftime("%Y-%m")}) or {}
    return summarise(doc.get("minutes", {}), now)
