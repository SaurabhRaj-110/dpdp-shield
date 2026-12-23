from random import Random
from string import ascii_uppercase as ABC
from time import sleep

from app.detection.pipeline import mask
from app.detection.validators import verhoeff
from tests.conftest import CHAT, HEADERS, PURPOSE, USER, body, grant

rng = Random(19)


def digits(n):
    return "".join(rng.choices("0123456789", k=n))


def values():
    a = "3" + digits(10)
    a += next(str(i) for i in range(10) if verhoeff(a + str(i)))
    p = "".join(rng.choices(ABC, k=3)) + "PX" + digits(4) + "Z"
    return [a, p, "9" + digits(9), "test" + digits(4) + "@ybl", digits(14), "TEST0" + digits(6)]


def test_checksums():
    assert verhoeff("2363")
    for _ in range(100):
        a, p, *_ = values()
        bad = a[:-1] + str((int(a[-1]) + 1) % 10)
        assert not verhoeff(bad)
        assert mask([bad + " " + p[:3] + "Z" + p[4:]]).mapping == {}
        assert mask([a]).texts == ["<AADHAAR_1>"]


def test_offsets_and_obfuscation():
    for _ in range(60):
        a, p, t, u, b, i = values()
        for zero in ("०", "０", "0"):
            messy = rng.choice([" . ", "\u200d", "-", " "]).join(
                chr(ord(zero) + int(ch)) for ch in a
            )
            assert mask(["🙂 नंबर " + messy + " है!"]).texts == ["🙂 नंबर <AADHAAR_1> है!"]
        result = mask([p.lower() + " " + u + " khata " + b + " IFSC " + i, "+91-" + t])
        assert result.texts == ["<PAN_1> <UPI_1> khata <BANK_1> IFSC <BANK_2>", "<PHONE_1>"]
        assert mask(["0" + t]).texts == ["<PHONE_1>"]
        assert mask(["upi " + u + ".example.org"]).mapping == {}


def test_scope_and_boundary(client):
    spy = client.app.state.upstream
    a, p, t, u, b, i = values()
    data = body(f"{a}, {p}, {t}, {u}, account: {b}, {i}")
    data["messages"].insert(0, {"role": "system", "content": p})
    for headers in ({}, HEADERS):
        assert client.post(CHAT, json=data, headers=headers).status_code == 403
    grant(client)
    for h in ({"X-User-Id": "demo"}, {**HEADERS, "X-Purpose": "billing_help"}):
        assert client.post(CHAT, json=data, headers=h).status_code == 403
    assert client.post(CHAT, json={**data, "user": a}, headers=HEADERS).status_code == 422
    assert (
        client.post(CHAT, json={**data, "rehydrate_response": True}, headers=HEADERS).status_code
        == 403
    )
    assert not spy.sent
    assert client.post(CHAT, json=data, headers=HEADERS).status_code == 200
    assert all(v not in str(spy.sent) for v in (a, p, t, u, b, i))
    assert str(spy.sent).count("<PAN_1>") == 2
    grant(client, True)
    reply = client.post(CHAT, json={**data, "rehydrate_response": True}, headers=HEADERS)
    assert reply.json()["choices"][0]["message"]["content"] == data["messages"][-1]["content"]
    client.delete(USER + "/consent/" + PURPOSE)
    assert client.post(CHAT, json=data, headers=HEADERS).status_code == 403
    assert len(spy.sent) == 2


def test_fail_closed(client):
    grant(client)

    def crash(text):
        raise RuntimeError(text)

    def timeout(text):
        sleep(0.08)
        return []

    for fn in (crash, timeout):
        client.app.state.detector = fn
        client.app.state.cfg.detector_timeout_ms = 5
        assert client.post(CHAT, json=body(values()[0]), headers=HEADERS).status_code == 503
    assert not client.app.state.upstream.sent


def test_context_rules():
    _, _, t, _, b, _ = values()
    assert mask(["acnt number " + b]).texts == ["acnt number <BANK_1>"]
    assert mask(["paise bhejo demo@unlisted"]).texts == ["paise bhejo <UPI_1>"]
    assert mask(["pay demo@unlisted.com"]).mapping == {}
    assert mask(["Shipment ref: " + t]).mapping == {}
    assert mask(["Order ke liye phone " + t]).texts == ["Order ke liye phone <PHONE_1>"]
    assert mask([t + " " + t]).texts == ["<PHONE_1> <PHONE_1>"]


def test_placeholder_collision_and_ttl():
    import pytest

    t = values()[2]
    out = mask(["<PHONE_1> " + t], ttl=0.01)
    assert out.texts == ["<PHONE_1> <PHONE_2>"]
    sleep(0.02)
    with pytest.raises(TimeoutError):
        out.restore(out.texts[0])
    assert not out.mapping


def test_conversational_digits():
    t = values()[2]
    assert mask(["call kar do " + t]).texts == ["call kar do <PHONE_1>"]


def test_ner_interface():
    import pytest

    from app.detection.pipeline import Span, dpdp_shield_hybrid

    assert dpdp_shield_hybrid("token", ner=lambda _: [Span(0, 5, "BANK")])[0].kind == "BANK"
    with pytest.raises(ValueError):
        dpdp_shield_hybrid("token", ner=lambda _: [Span(0, 6, "BANK")])
