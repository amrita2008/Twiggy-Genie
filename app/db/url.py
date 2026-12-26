"""PostgreSQL URL normalisation for the asyncpg SQLAlchemy driver."""

from __future__ import annotations

from sqlalchemy.engine import make_url

_SSLMODE_VALUES = frozenset({"disable", "allow", "prefer", "require", "verify-ca", "verify-full"})


def normalize_asyncpg_url(raw: str) -> str:
    """Return a URL that asyncpg accepts without changing its meaning.

    Neon connection strings commonly include libpq-style ``sslmode`` and
    ``channel_binding`` query parameters. asyncpg uses ``ssl`` instead and
    rejects unknown parameters. ``sslmode`` is mapped to ``ssl``; an
    unsupported value raises instead of silently removing TLS. Unknown
    parameters other than these two are left unchanged.
    """
    url = make_url(raw)
    if url.drivername != "postgresql+asyncpg":
        raise ValueError("database URL must use postgresql+asyncpg://")

    query = dict(url.query)
    changed = False

    if "channel_binding" in query:
        query.pop("channel_binding")
        changed = True

    if "sslmode" in query:
        raw_mode = query.pop("sslmode")
        changed = True
        mode = str(raw_mode).strip().lower()
        if mode not in _SSLMODE_VALUES:
            raise ValueError("unsupported sslmode value in database URL")
        if "ssl" not in query:
            query["ssl"] = mode

    if not changed:
        return raw
    return url.set(query=query).render_as_string(hide_password=False)
