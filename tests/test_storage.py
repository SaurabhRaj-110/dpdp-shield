import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services import erasure_service
from app.storage.models import Audit, Base, Vault
from tests.conftest import CHAT, HEADERS, USER, body, grant
from tests.test_core import values


def dump(db):
    with db.engine.connect() as conn:
        return str([conn.execute(select(t)).all() for t in Base.metadata.sorted_tables])


def test_erase_and_verify(client):
    grant(client)
    db = client.app.state.db
    uid = db.digest("user", "demo")
    assert client.post(CHAT, json=body(values()[0]), headers=HEADERS).is_success
    with db.transaction(uid) as s:
        s.add(
            Vault(request_id="lease", user_id_hash=uid, expires_at=time.time() + 5, token_count=1)
        )
    receipt = client.delete(USER + "/data").json()
    assert receipt["deleted_counts"] == dict(vault=1, cache=1, consent=1, audit_links=1)
    assert not any(receipt["remaining"].values()) and not receipt["already_erased"]
    assert uid not in dump(db)
    assert client.post("/v1/erasures/verify", json=receipt).json() == {"valid": True}
    receipt["deleted_counts"]["vault"] = 0
    assert not client.post("/v1/erasures/verify", json=receipt).json()["valid"]
    assert client.delete(USER + "/data").json()["already_erased"]
    assert client.post(CHAT, json=body("hi"), headers=HEADERS).status_code == 403


def test_rollback(client, monkeypatch):
    grant(client)
    db = client.app.state.db
    before = dump(db)
    orig = erasure_service.counts

    def broken(s, uid):
        result = orig(s, uid)
        if not any(result.values()):
            raise RuntimeError
        return result

    monkeypatch.setattr(erasure_service, "counts", broken)
    assert client.delete(USER + "/data").status_code == 503
    assert dump(db) == before


def test_ledger_and_logs(client, caplog, capsys):
    caplog.set_level("DEBUG")
    secret = values()[0]
    user = "u" + secret
    path = "/v1/users/" + user + "/consent"
    headers = {**HEADERS, "X-User-Id": user}
    client.post(CHAT, headers=headers, json=body(secret))
    client.post(path, json={"purpose": HEADERS["X-Purpose"]})
    client.post(CHAT, headers={**headers, "X-Purpose": secret}, json=body(secret))
    client.post(CHAT, headers=headers, json=body(secret))

    def crash(text):
        raise ValueError(text)

    client.app.state.detector = crash
    resp = client.post(CHAT, headers=headers, json=body(secret))
    bad = client.post(
        CHAT, headers={**headers, "content-type": "application/json"}, content="{" + secret
    )
    assert secret not in resp.text + bad.text
    db = client.app.state.db
    with Session(db.engine) as s:
        rows = s.scalars(select(Audit).order_by(Audit.timestamp_utc)).all()
        assert [row.decision for row in rows] == [
            "BLOCKED_CONSENT",
            "BLOCKED_PURPOSE",
            "ALLOWED",
            "BLOCKED_FAIL_CLOSED",
            "BLOCKED_FAIL_CLOSED",
        ]
        assert rows[2].pii_types_detected == {"AADHAAR": 1} and rows[2].upstream_latency_ms > 0
    assert secret not in dump(db) + caplog.text + "".join(capsys.readouterr())


def test_delete_waits_for_active_call(client):
    grant(client)
    spy = client.app.state.upstream
    send = spy.send
    entered, released = Event(), Event()

    def slow(payload):
        entered.set()
        assert released.wait(3)
        return send(payload)

    spy.send = slow
    with ThreadPoolExecutor(max_workers=2) as pool:
        chat = pool.submit(client.post, CHAT, json=body(values()[0]), headers=HEADERS)
        assert entered.wait(3)
        deletion = pool.submit(client.delete, USER + "/data")
        time.sleep(0.03)
        assert not deletion.done()
        released.set()
        assert chat.result().status_code == 200
        assert deletion.result().json()["deleted_counts"]["audit_links"] == 1
    assert not any(client.get(USER + "/consent").json()["counts"].values())
