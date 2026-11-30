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


def checkpointer() -> PostgresSaver:
    """One PostgresSaver per process, backed by a psycopg pool (thread-safe)."""
    global _pool, _saver
    if _saver is None:
        _pool = ConnectionPool(
            DATABASE_URL.replace("postgresql+psycopg://", "postgresql://"),
            max_size=10,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
            open=True,
        )
        _saver = PostgresSaver(_pool)
        _saver.setup()
    return _saver
