"""Poll trigger for hosts without an always-on worker (e.g. Render's free tier).

A scheduler (GitHub Actions, see .github/workflows/poll.yml) calls this every few minutes.
The call also wakes a sleeping free instance. Polling runs in a background thread, so the
request returns at once.
"""
import hmac
import threading
from fastapi import APIRouter, Header, HTTPException
from api import config
from api.worker import poll_all

router = APIRouter(prefix="/internal")
_lock = threading.Lock()


def _run():
    if not _lock.acquire(blocking=False):
        return  # a poll is already running
    try:
        poll_all()
    finally:
        _lock.release()


@router.post("/poll", status_code=202)
def poll(authorization: str = Header(default="")):
    expected = f"Bearer {config.CRON_SECRET}"
    if not config.CRON_SECRET or not hmac.compare_digest(authorization, expected):
        raise HTTPException(401)
    threading.Thread(target=_run, daemon=True).start()
    return {"started": True}
