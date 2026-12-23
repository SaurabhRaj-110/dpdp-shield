import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from pydantic import AnyHttpUrl, SecretStr

from app.services.upstream import HTTP, Mock
from tests.conftest import CHAT, HEADERS, body, grant
from tests.test_core import values


def test_http_adapter(client, caplog):
    observed = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            observed.append((self.path, self.headers, data))
            self.send_response(200 if len(observed) == 1 else 500)
            self.end_headers()
            self.wfile.write(json.dumps(Mock().send(data)).encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            state = client.app.state
            state.cfg.upstream_url = AnyHttpUrl(
                f"http://127.0.0.1:{server.server_port}/v1/chat/completions"
            )
            state.cfg.upstream_api_key = SecretStr("local-only")
            state.upstream = HTTP(state.cfg)
            grant(client)
            value = values()[1]
            response = client.post(
                CHAT, json=body(value), headers={**HEADERS, "Authorization": "Bearer client-only"}
            )
            assert response.status_code == 200
            path, headers, payload = observed[0]
            assert path == CHAT and headers["Authorization"] == "Bearer local-only"
            assert "X-User-Id" not in headers and "X-Purpose" not in headers
            assert payload["messages"][0]["content"] == "<PAN_1>"
            assert value not in str(observed) + caplog.text
            assert client.post(CHAT, json=body(value), headers=HEADERS).status_code == 503
        finally:
            server.shutdown()
            thread.join()


def test_ui_matches_payload(client):
    grant(client)
    assert client.get("/").is_success
    cfg = client.get("/demo/config").json()
    data = client.post("/demo/run", json=body(cfg["samples"][0]), headers=HEADERS).json()
    assert data["outbound"] == client.app.state.upstream.sent[-1]
    assert len(data["counts"]) == 5
    assert client.get("/v1/eval/latest").json()["messages"] == 300
