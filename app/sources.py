"""Scheduled import from job sources that have an API key configured (currently Rocketpunch).

Each run adds postings it has not seen (matched by source URL) and refreshes the deadline of ones
it has. Failures are logged and retried on the next run; they never stop the web app.
"""
import logging
import threading
import httpx
from sqlalchemy import select
from .config import settings
from .db import SessionLocal
from .models import Opportunity
from . import rocketpunch

log = logging.getLogger('makejob.sources')
_lock = threading.Lock()


def configured() -> list[str]:
    return ['rocketpunch'] if settings.rocketpunch_api_key else []


def store(db, rows: list[Opportunity]) -> dict:
    added = updated = 0
    for row in rows:
        existing = db.scalar(select(Opportunity).where(Opportunity.source_url == row.source_url, Opportunity.owner_user_id.is_(None)))
        if existing:
            if row.deadline and existing.deadline != row.deadline:
                existing.deadline = row.deadline
                updated += 1
            continue
        db.add(row)
        added += 1
    db.commit()
    return {'added': added, 'updated': updated}


def sync_all(keyword: str = '') -> dict:
    """Run every configured source once. Only one sync runs at a time."""
    if not _lock.acquire(blocking=False):
        return {'skipped': 'another sync is running'}
    try:
        report = {}
        if settings.rocketpunch_api_key:
            totals = {'added': 0, 'updated': 0}
            try:
                with SessionLocal() as db:
                    for page in range(1, max(1, settings.rocketpunch_sync_pages) + 1):
                        rows = rocketpunch.fetch_jobs(settings.rocketpunch_api_key, keyword=keyword, page=page)
                        result = store(db, rows)
                        totals = {k: totals[k] + result[k] for k in totals}
                        if not rows:
                            break
                report['rocketpunch'] = totals
            except (httpx.HTTPError, ValueError) as e:
                log.warning('rocketpunch sync failed: %s', e)
                report['rocketpunch'] = {'error': type(e).__name__}
        return report
    finally:
        _lock.release()


def start_scheduler() -> threading.Event | None:
    """Daemon thread that syncs every SOURCE_SYNC_INTERVAL_HOURS. Returns the stop event."""
    if not configured() or settings.source_sync_interval_hours <= 0:
        return None
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            report = sync_all()
            log.info('source sync: %s', report)
            stop.wait(settings.source_sync_interval_hours * 3600)

    threading.Thread(target=loop, name='makejob-source-sync', daemon=True).start()
    return stop
