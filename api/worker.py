"""Polls every opted-in user's inbox. Run: python -m api.worker"""
import logging
from datetime import datetime
from apscheduler.schedulers.blocking import BlockingScheduler
from sqlalchemy import select
from api import config
from api.db import session_scope
from api.gmail_auth import ReconnectNeeded
from api.models import GmailCredentials, Settings, User
import triage_service as ts

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("worker")


def poll_all():
    with session_scope() as db:
        ids = db.scalars(
            select(User.id).join(Settings, Settings.user_id == User.id)
            .join(GmailCredentials, GmailCredentials.user_id == User.id)
            .where(Settings.poll_enabled, GmailCredentials.needs_reconnect.is_(False))
        ).all()
    for uid in ids:
        try:
            with session_scope() as db:
                n = ts.ingest_for_user(db, db.get(User, uid))
            if n:
                log.info("user %s: %s new", uid, n)
        except ReconnectNeeded:
            log.warning("user %s needs to reconnect Gmail", uid)
        except Exception:
            log.exception("user %s: poll failed", uid)  # one user's failure never stops the rest


if __name__ == "__main__":
    sched = BlockingScheduler()
    sched.add_job(poll_all, "interval", minutes=config.POLL_MINUTES, max_instances=1,
                  coalesce=True, next_run_time=datetime.now())
    log.info("polling every %s min", config.POLL_MINUTES)
    sched.start()
