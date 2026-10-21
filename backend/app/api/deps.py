"""FastAPI dependencies: a request-scoped DB session, the startup-loaded
``AppData``, and the rep-token guard (SEC-03)."""

from __future__ import annotations

import secrets
from collections.abc import Iterator

from fastapi import Header, Request
from sqlalchemy.orm import Session, sessionmaker

from app.api.errors import ApiError
from app.app_data import AppData
from app.settings import settings


def get_db(request: Request) -> Iterator[Session]:
    session: Session = request.app.state.session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_app_data(request: Request) -> AppData:
    return request.app.state.data  # type: ignore[no-any-return]


def get_session_factory(request: Request) -> sessionmaker[Session]:
    """Used only where a handler must open a *second*, independent session -
    the continuation background task (PER-05 §5.5 step 5), which must not
    share the request's own session (that one is closed once the response is
    sent, before the background task runs)."""
    return request.app.state.session_factory  # type: ignore[no-any-return]


def require_rep_token(x_rep_token: str | None = Header(default=None)) -> None:
    """SEC-03: a shared token from env, sent as a header. Not full auth/RBAC -
    documented as a pilot gap (PLAN.md A19). Compared in constant time; an
    empty configured token is refused at startup (app.startup_diagnostics)."""
    expected = settings.rep_access_token
    if not x_rep_token or not expected or not secrets.compare_digest(
        x_rep_token.encode(), expected.encode()
    ):
        raise ApiError(401, "UNAUTHORIZED", "קוד הגישה לנציג חסר או שגוי")
