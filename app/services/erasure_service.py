import hmac
import json
from typing import Any
from uuid import uuid4

from sqlalchemy import delete, update

from app.storage.db import Store, counts
from app.storage.models import Audit, Cache, Consent, Receipt, Vault, now


def sign(db: Store, fields: dict[str, Any]) -> str:
    return db.digest("receipt", json.dumps(fields, sort_keys=True, separators=(",", ":")))


def erase(db: Store, uid: str) -> dict:
    with db.transaction(uid) as s:
        before = counts(s, uid)
        for model in (Vault, Cache, Consent):
            s.execute(delete(model).where(model.user_id_hash == uid))
        s.execute(update(Audit).where(Audit.user_id_hash == uid).values(user_id_hash=None))
        receipt = dict(erasure_id=uuid4().hex, deleted_counts=before, timestamp_utc=now())
        s.add(Receipt(**receipt))
        s.flush()
        remaining = counts(s, uid)
        if any(remaining.values()):
            raise RuntimeError("Erasure verification failed")
        fields = {**receipt, "remaining": remaining, "already_erased": not any(before.values())}
        return {**fields, "signature": sign(db, fields)}


def verify(db: Store, data: dict) -> bool:
    fields = data.copy()
    signature = fields.pop("signature", None)
    if not isinstance(signature, str) or not signature.isascii():
        return False
    return hmac.compare_digest(sign(db, fields), signature)
