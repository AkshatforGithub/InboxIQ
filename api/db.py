import logging
import threading
from contextlib import contextmanager
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from langgraph.checkpoint.postgres import PostgresSaver
from api.config import DATABASE_URL

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Session:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


_pool = None
_saver = None
_lock = threading.Lock()
log = logging.getLogger("db")


def checkpointer() -> PostgresSaver:
    """One PostgresSaver per process, backed by a psycopg pool (thread-safe)."""
    global _pool, _saver
    if _saver is None:
        with _lock:
            if _saver is None:
                pool = ConnectionPool(
                    DATABASE_URL.replace("postgresql+psycopg://", "postgresql://"),
                    min_size=1,
                    max_size=10,
                    timeout=15,
                    kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
                    open=True,
                )
                saver = PostgresSaver(pool)
                saver.setup()
                _pool, _saver = pool, saver
    return _saver


def warm_checkpointer() -> None:
    """Connect and create the checkpoint tables at startup, so problems show in the boot log."""
    try:
        checkpointer()
        log.info("checkpointer ready")
    except Exception:
        log.exception("checkpointer setup failed; drafting will not work until this is fixed")
