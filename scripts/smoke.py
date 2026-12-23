"""Exercise the running local mock from outside its process with synthetic data."""

from uuid import uuid4

import httpx


def main() -> None:
    uid = "smoke-" + uuid4().hex
    path = f"/v1/users/{uid}"
    purpose = "customer_support"
    headers = {"X-User-Id": uid, "X-Purpose": purpose}
    with httpx.Client(base_url="http://127.0.0.1:8000", trust_env=False, timeout=10) as client:
        client.get("/").raise_for_status()
        config = client.get("/demo/config").raise_for_status().json()
        if not config["mock"]:
            raise RuntimeError("Use a local mock instance for this check")
        assert client.get("/v1/eval/latest").raise_for_status().json()["messages"] == 300
        chat = "/v1/chat/completions"
        data = {
            "model": config["model"],
            "messages": [{"role": "user", "content": config["samples"][0]}],
        }
        try:
            assert client.post(chat, headers=headers, json=data).status_code == 403
            client.post(path + "/consent", json={"purpose": purpose}).raise_for_status()
            response = client.post(chat, headers=headers, json=data).raise_for_status().json()
            masked = response["choices"][0]["message"]["content"]
            for kind in ("AADHAAR", "PAN", "PHONE", "UPI", "BANK"):
                assert f"<{kind}_1>" in masked
            client.delete(path + "/consent/" + purpose).raise_for_status()
            assert client.post(chat, headers=headers, json=data).status_code == 403
        finally:
            receipt = client.delete(path + "/data").raise_for_status().json()
        assert not any(receipt["remaining"].values())
        assert client.post("/v1/erasures/verify", json=receipt).raise_for_status().json()["valid"]
        assert client.delete(path + "/data").raise_for_status().json()["already_erased"]
    print("Local HTTP smoke test passed")


if __name__ == "__main__":
    main()
