"""Engine/session construction (PER-01). One sync engine per process; FastAPI
runs sync request handlers in a threadpool, so a plain ``sessionmaker`` is
enough - no async driver complexity is needed for this scope.
"""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker


def make_engine(database_url: str) -> Engine:
    return create_engine(database_url, pool_pre_ping=True, future=True)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    """A request-scoped session: commits on success, rolls back on any
    exception. Used as a FastAPI dependency (``app.api.deps``)."""
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
