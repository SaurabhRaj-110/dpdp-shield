import hmac
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.storage.models import Audit, Base, Cache, Consent, Vault

STORES = {"consent": Consent, "vault": Vault, "cache": Cache, "audit_links": Audit}


def counts(s: Session, uid: str) -> dict[str, int]:
    return {
        key: s.scalar(select(func.count()).select_from(model).where(model.user_id_hash == uid)) or 0
        for key, model in STORES.items()
    }


class Store:
    def __init__(self, cfg: Settings):
        self.secret = cfg.key()
        url = make_url(cfg.database_url)
        if url.drivername == "postgresql":
            url = url.set(drivername="postgresql+psycopg")
        self.sqlite = url.get_backend_name() == "sqlite"
        opts = {}
        if self.sqlite:
            if url.database and url.database != ":memory:":
                Path(url.database).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            else:
                opts["poolclass"] = StaticPool
            opts["connect_args"] = {"check_same_thread": False, "timeout": 30}
        self.engine = create_engine(url, hide_parameters=True, **opts)
        if self.sqlite:

            @event.listens_for(self.engine, "connect")
            def setup(dbapi, record) -> None:
                dbapi.execute("PRAGMA journal_mode=WAL")
                dbapi.execute("PRAGMA secure_delete=ON")

        Base.metadata.create_all(self.engine)

    def digest(self, domain: str, value: str) -> str:
        return hmac.digest(self.secret, (domain + "\0" + value).encode(), "sha256").hex()

    @contextmanager
    def transaction(self, uid: str) -> Iterator[Session]:
        # Consent check, handoff and audit share the erasure lock.
        with Session(self.engine, expire_on_commit=False) as session, session.begin():
            if self.sqlite:
                session.execute(text("BEGIN IMMEDIATE"))
            else:
                lock = int.from_bytes(bytes.fromhex(uid[:16]), signed=True)
                session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock})
            yield session
