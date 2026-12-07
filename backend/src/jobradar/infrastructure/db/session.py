"""Engine and session factory."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from jobradar.infrastructure.db.scope import install_scope


@lru_cache(maxsize=4)
def get_engine(url: str) -> Engine:
    engine = create_engine(url, pool_pre_ping=True, future=True)
    install_scope(engine)  # every transaction carries the user scope (ADR-V2-008)
    return engine


def session_factory(url: str) -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(url), expire_on_commit=False)


@contextmanager
def transaction(factory: sessionmaker[Session]) -> Iterator[Session]:
    with factory() as session, session.begin():
        yield session
