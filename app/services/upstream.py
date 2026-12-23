import copy
from typing import Any, Protocol

import httpx

from app.config import Settings


class Upstream(Protocol):
    def send(self, payload: dict[str, Any]) -> dict[str, Any]: ...


class Mock:
    def send(self, payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": "chatcmpl-local",
            "object": "chat.completion",
            "created": 0,
            "model": payload["model"],
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": payload["messages"][-1]["content"]},
                    "finish_reason": "stop",
                }
            ],
        }


class Spy(Mock):
    """Only for synthetic tests and benchmarking."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def send(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.sent.append(copy.deepcopy(payload))
        return super().send(payload)


class HTTP:
    def __init__(self, cfg: Settings):
        self.cfg = cfg

    def send(self, payload: dict[str, Any]) -> dict[str, Any]:
        headers = {}
        if key := self.cfg.upstream_api_key:
            headers["Authorization"] = "Bearer " + key.get_secret_value()
        with httpx.Client(
            timeout=self.cfg.upstream_timeout_s, trust_env=False, follow_redirects=False
        ) as client:
            r = client.post(str(self.cfg.upstream_url), headers=headers, json=payload)
            r.raise_for_status()
            data = r.json()
            if not data["choices"]:
                raise ValueError("Missing choice")
            for choice in data["choices"]:
                if not isinstance(choice["message"]["content"], str):
                    raise ValueError("Invalid reply")
            return data
