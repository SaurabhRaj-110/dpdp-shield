from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore
from time import monotonic, perf_counter
from typing import Annotated, Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select

from app.api.consent import scope
from app.detection.pipeline import Masked, mask
from app.services.cost import cost, tokens
from app.services.vault import lease, remember
from app.storage.models import Audit, Consent

router = APIRouter()
workers = ThreadPoolExecutor(max_workers=4)
slots = BoundedSemaphore(4)


class Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class Message(Strict):
    role: Literal["user", "system", "assistant", "developer"]
    content: str = Field(max_length=16000)


class Chat(Strict):
    model: str = Field(min_length=1, max_length=120)
    messages: list[Message] = Field(min_length=1, max_length=64)
    temperature: float | None = Field(None, ge=0, le=2)
    max_tokens: int | None = Field(None, ge=1, le=128000)
    top_p: float | None = Field(None, ge=0, le=1)
    stream: Literal[False] = False
    rehydrate_response: bool = False


def elapsed(start: float) -> float:
    return (perf_counter() - start) * 1000


def protected_mask(state: Any, texts: list[str]) -> Masked:
    if not slots.acquire(blocking=False):
        raise TimeoutError
    try:
        job = workers.submit(mask, texts, state.detector, state.cfg.vault_ttl_s)
    except Exception:
        slots.release()
        raise
    job.add_done_callback(lambda _: slots.release())
    return job.result(timeout=state.cfg.detector_timeout_ms / 1000)


def failure(status: int, message: str) -> JSONResponse:
    return JSONResponse(
        {"error": {"message": message, "type": "privacy_proxy"}}, status_code=status
    )


def process(request: Request, body: Any, invalid: bool = False, demo: bool = False) -> JSONResponse:
    state = request.app.state
    uid, purpose = scope(request)
    with state.db.transaction(uid or "0" * 64) as s:
        row = Audit(
            request_id=uuid4().hex,
            user_id_hash=uid,
            purpose=purpose,
            decision="BLOCKED_FAIL_CLOSED",
        )
        s.add(row)
        if invalid:
            return failure(422, "Use a JSON object with text messages.")
        if not uid:
            row.decision = "BLOCKED_CONSENT"
            return failure(403, "Provide X-User-Id and grant consent.")
        consent = s.get(Consent, (uid, purpose))
        row.consent_version = consent.version if consent else None
        if not consent or not consent.active:
            active = s.scalar(select(Consent).filter_by(user_id_hash=uid, active=True).limit(1))
            if purpose == "invalid" or (active and not consent):
                row.decision = "BLOCKED_PURPOSE"
                return failure(403, "Set X-Purpose to an explicitly granted purpose.")
            row.decision = "BLOCKED_CONSENT"
            return failure(403, "Grant or renew consent for this purpose.")
        try:
            chat = Chat.model_validate(body)
        except ValidationError:
            return failure(422, "Use non-streaming text messages and supported parameters.")
        if chat.rehydrate_response and not consent.rehydrate:
            row.decision = "BLOCKED_CONSENT"
            return failure(403, "Grant rehydration for this purpose first.")
        texts = [m.content for m in chat.messages]
        if chat.model != state.cfg.allowed_model or sum(map(len, texts)) > 32000:
            return failure(422, "Check the configured model and request size.")
        masked = None
        try:
            started = perf_counter()
            try:
                masked = protected_mask(state, texts)
            finally:
                row.detector_latency_ms = elapsed(started)
            if (
                row.detector_latency_ms > state.cfg.detector_timeout_ms
                or monotonic() >= masked.expires
            ):
                raise TimeoutError
            row.pii_types_detected = dict(Counter(h.kind for hits in masked.spans for h in hits))
            row.prompt_tokens_before = tokens(texts)
            row.prompt_tokens_after = tokens(masked.texts)
            row.estimated_cost_usd_per_1k = cost(row.prompt_tokens_after, row.detector_latency_ms)
            payload = chat.model_dump(exclude={"rehydrate_response"}, exclude_none=True)
            for message, safe in zip(payload["messages"], masked.texts, strict=True):
                message["content"] = safe
            with lease(s, uid, row.request_id, masked, chat.rehydrate_response):
                start = perf_counter()
                try:
                    reply = state.upstream.send(payload)
                finally:
                    row.upstream_latency_ms = elapsed(start)
                if chat.rehydrate_response:
                    for choice in reply["choices"]:
                        msg = choice["message"]
                        msg["content"] = masked.restore(msg["content"])
                if demo:
                    reply = {
                        "outbound": payload,
                        "reply": reply,
                        "counts": row.pii_types_detected,
                        "ms": row.detector_latency_ms,
                    }
                response = JSONResponse(reply, headers={"X-Request-Id": row.request_id})
            remember(s, uid)
            row.decision = "ALLOWED"
            return response
        except Exception:
            return failure(503, "Privacy processing or upstream failed. Retry later.")
        finally:
            if masked is not None:
                masked.mapping.clear()


@router.post("/v1/chat/completions")
def chat_completions(request: Request, body: Annotated[Any, Body()]) -> JSONResponse:
    return process(request, body)
