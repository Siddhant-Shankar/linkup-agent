"""DATABASE_URL as SQLAlchemy wants it: Neon and Heroku style URLs name no driver; we use psycopg 3."""
from __future__ import annotations


def sqlalchemy_url(url: str) -> str:
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url
