from collections.abc import Iterator
from contextlib import contextmanager
from threading import Timer
from time import monotonic, time

from sqlalchemy.orm import Session

from app.detection.pipeline import Masked
from app.storage.models import Cache, Vault, now


@contextmanager
def lease(s: Session, uid: str, rid: str, masked: Masked, restore: bool) -> Iterator[None]:
    remaining = masked.expires - monotonic()
    if remaining <= 0:
        raise TimeoutError
    row = Vault(
        request_id=rid,
        user_id_hash=uid,
        expires_at=time() + remaining,
        token_count=len(masked.mapping),
    )
    s.add(row)
    timer = Timer(remaining, masked.mapping.clear)
    timer.daemon = True
    if restore:
        timer.start()
    else:
        masked.mapping.clear()
    try:
        s.flush()
        yield
    finally:
        timer.cancel()
        masked.mapping.clear()
        s.delete(row)


def remember(s: Session, uid: str) -> None:
    cache = s.get(Cache, uid)
    if cache:
        cache.allowed_calls += 1
        cache.last_seen_utc = now()
    else:
        s.add(Cache(user_id_hash=uid, allowed_calls=1))
