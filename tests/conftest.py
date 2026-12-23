from pathlib import Path
from secrets import token_hex

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.config import Settings
from app.main import create_app
from app.services.upstream import Spy

USER = "/v1/users/demo"
PURPOSE = "customer_support"
HEADERS = {"X-User-Id": "demo", "X-Purpose": PURPOSE}
CHAT = "/v1/chat/completions"


def grant(c, restore=False):
    assert (
        c.post(USER + "/consent", json={"purpose": PURPOSE, "rehydrate": restore}).status_code
        == 200
    )


def body(text, **opts):
    return {"model": "demo", "messages": [{"role": "user", "content": text}], **opts}


@pytest.fixture
def client(tmp_path: Path):
    cfg = Settings(
        database_url=f"sqlite:///{tmp_path}/test.db",
        shield_secret=SecretStr(token_hex(32)),
        upstream_url=None,
        allowed_model="demo",
    )
    app = create_app(cfg, Spy())
    with TestClient(app) as c:
        yield c
    app.state.db.engine.dispose()
