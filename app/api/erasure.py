from fastapi import APIRouter, Request

from app.api.consent import identity
from app.services.erasure_service import erase, verify

router = APIRouter()


@router.delete("/v1/users/{user_id}/data")
def delete_data(user_id: str, request: Request) -> dict:
    db = request.app.state.db
    return erase(db, identity(db, user_id))


@router.post("/v1/erasures/verify")
def verify_receipt(data: dict, request: Request) -> dict:
    return {"valid": verify(request.app.state.db, data)}
