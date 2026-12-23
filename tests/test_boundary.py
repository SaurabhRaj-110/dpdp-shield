from fastapi.testclient import TestClient

from app.detection.pipeline import mask
from tests.conftest import CHAT, HEADERS, USER, body, grant
from tests.test_core import digits, values


def test_compact_labels_at_boundary(client: TestClient) -> None:
    grant(client)
    _, pan, _, _, _, ifsc = values()
    content = f"PAN{pan}, IFSC{ifsc}"
    assert client.post(CHAT, json=body(content), headers=HEADERS).is_success
    outgoing = client.app.state.upstream.sent[-1]["messages"][0]["content"]
    assert outgoing == "PAN<PAN_1>, IFSC<BANK_1>"


def test_digit_groups_at_boundary(client: TestClient) -> None:
    grant(client, True)
    a, _, phone, *_ = values()
    grouped = a[:4] + " " + a[4:8] + " " + a[8:]
    for source, expected in [
        (f"phone {phone} 2 din se", "phone <PHONE_1> 2 din se"),
        (f"phone {phone}. 100 rupees", "phone <PHONE_1>. 100 rupees"),
        (f"Aadhaar {grouped} 1 baar", "Aadhaar <AADHAAR_1> 1 baar"),
        (f"phone {phone} {grouped}", "phone <PHONE_1> <AADHAAR_1>"),
        (f"call +91-{phone} 3 baar", "call <PHONE_1> 3 baar"),
    ]:
        reply = client.post(CHAT, json=body(source, rehydrate_response=True), headers=HEADERS)
        assert reply.json()["choices"][0]["message"]["content"] == source
        assert client.app.state.upstream.sent[-1]["messages"][0]["content"] == expected


def test_split_account_and_long_reference() -> None:
    account = digits(8) + " " + digits(8)
    assert mask(["khaata " + account]).texts == ["khaata <BANK_1>"]
    unbroken = "9" + digits(19)
    assert mask(["tracking " + unbroken]).mapping == {}


def test_duplicate_and_rejected_fields(client: TestClient) -> None:
    grant(client)
    text = values()[0]
    for key in HEADERS:
        headers = [*HEADERS.items(), (key, HEADERS[key])]
        assert client.post(CHAT, json=body(text), headers=headers).status_code == 403
    for extra in ({"stream": True}, {"tools": [{"name": text}]}, {"model": text}):
        response = client.post(CHAT, json=body(text, **extra), headers=HEADERS)
        assert response.status_code == 422 and text not in response.text
    assert not client.app.state.upstream.sent


def test_erasure_isolates_users(client: TestClient) -> None:
    grant(client)
    peer = USER + "-peer"
    headers = {**HEADERS, "X-User-Id": "demo-peer"}
    client.post(peer + "/consent", json={"purpose": HEADERS["X-Purpose"]}).raise_for_status()
    for h in [HEADERS, headers]:
        client.post(CHAT, json=body(values()[0]), headers=h).raise_for_status()
    before = client.get(peer + "/consent").json()
    client.delete(USER + "/data").raise_for_status()
    assert client.get(peer + "/consent").json() == before
    assert not any(client.get(USER + "/consent").json()["counts"].values())
    assert client.post(CHAT, json=body("hey"), headers=headers).is_success
