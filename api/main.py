import logging
from urllib.parse import urlparse
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from api import config
from api.routes import auth, emails, internal, settings

from contextlib import asynccontextmanager
from api.db import warm_checkpointer

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(_app):
    warm_checkpointer()
    yield


app = FastAPI(title="InboxIQ", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[config.FRONTEND_URL], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])

_frontend = urlparse(config.FRONTEND_URL)


@app.middleware("http")
async def origin_check(request: Request, call_next):
    """CSRF guard: state-changing requests must come from our own frontend."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("origin")
        if origin and urlparse(origin)[:2] != _frontend[:2]:
            return JSONResponse({"detail": "bad origin"}, status_code=403)
    return await call_next(request)


app.include_router(auth.router)
app.include_router(emails.router)
app.include_router(settings.router)
app.include_router(internal.router)


@app.get("/healthz")
def healthz():
    return {"ok": True}
