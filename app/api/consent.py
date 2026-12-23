import re
from typing import get_args

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.config import Purpose
from app.storage.db import Store, counts
from app.storage.models import Consent, now

router = APIRouter()


class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    purpose: Purpose
    rehydrate: bool = False


def identity(db: Store, user: str | None) -> str:
    if not user or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", user) or user in {".", ".."}:
        raise HTTPException(403, "Supply a valid opaque user ID.")
    return db.digest("user", user)


def scope(request: Request) -> tuple[str | None, str]:
    users = request.headers.getlist("x-user-id")
    purposes = request.headers.getlist("x-purpose")
    try:
        uid = identity(request.app.state.db, users[0] if len(users) == 1 else None)
    except HTTPException:
        uid = None
    purpose = purposes[0] if len(purposes) == 1 and purposes[0] in get_args(Purpose) else "invalid"
    return uid, purpose


@router.post("/v1/users/{user_id}/consent")
def grant(user_id: str, data: Grant, request: Request) -> dict:
    db = request.app.state.db
    uid = identity(db, user_id)
    with db.transaction(uid) as s:
        row = s.get(Consent, (uid, data.purpose))
        version = row.version + 1 if row else 1
        s.merge(
            Consent(
                user_id_hash=uid,
                purpose=data.purpose,
                version=version,
                active=True,
                rehydrate=data.rehydrate,
                updated_utc=now(),
            )
        )
        return {"active": True, "version": version, "purpose": data.purpose}


@router.delete("/v1/users/{user_id}/consent/{purpose}")
def revoke(user_id: str, purpose: Purpose, request: Request) -> dict:
    db = request.app.state.db
    uid = identity(db, user_id)
    with db.transaction(uid) as s:
        row = s.get(Consent, (uid, purpose))
        if row and row.active:
            row.version += 1
            row.active = False
            row.updated_utc = now()
        return {"active": False, "version": row.version if row else None}


@router.get("/v1/users/{user_id}/consent")
def inspect(user_id: str, request: Request) -> dict:
    db = request.app.state.db
    uid = identity(db, user_id)
    with db.transaction(uid) as s:
        rows = s.scalars(select(Consent).filter_by(user_id_hash=uid))
        return {
            "consents": [
                {
                    "purpose": row.purpose,
                    "version": row.version,
                    "active": row.active,
                    "rehydrate": row.rehydrate,
                }
                for row in rows
            ],
            "counts": counts(s, uid),
        }
