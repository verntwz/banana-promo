"""The app talks to a local model server (LM Studio and similar) through the OpenAI API.
This fake server rejects strict JSON schemas, like some local servers do, to check the fallback."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

CALLS = []


class FakeServer(BaseHTTPRequestHandler):
    def log_message(self, *a):  # keep test output quiet
        pass

    def _send(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(
            200, {"object": "list", "data": [{"id": "qwen2.5-7b-instruct", "object": "model"}]}
        )

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        fmt = (req.get("response_format") or {}).get("type")
        CALLS.append(fmt)
        if fmt == "json_schema":
            return self._send(400, {"error": {"message": "json_schema not supported"}})
        content = '{"route": "sql", "reason": "numbers"}' if fmt else "plain text"
        self._send(
            200,
            {
                "id": "x",
                "object": "chat.completion",
                "created": 0,
                "model": req["model"],
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": content},
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            },
        )


@pytest.fixture()
def local_llm(monkeypatch, tmp_path):
    srv = HTTPServer(("127.0.0.1", 0), FakeServer)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "auto")
    monkeypatch.setenv("OPENAI_BASE_URL", f"http://127.0.0.1:{srv.server_port}/v1")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("LLM_CACHE", "0")
    monkeypatch.setenv("BANANA_CACHE_DIR", str(tmp_path))
    from app import llm

    llm._resolved_openai_model.cache_clear()
    llm._JSON_MODE.clear()
    CALLS.clear()
    yield llm
    srv.shutdown()
    llm._resolved_openai_model.cache_clear()


def test_json_falls_back_and_is_remembered(local_llm):
    schema = {"type": "object", "properties": {"route": {"type": "string"}}, "required": ["route"]}
    out = local_llm.complete("How many units?", "Route it.", json_schema=schema)
    assert out["route"] == "sql"
    assert CALLS == ["json_schema", "json_object"]
    local_llm.complete("Again?", "Route it.", json_schema=schema)
    assert CALLS[-1] == "json_object"  # remembered: no second json_schema attempt
    assert local_llm.complete("Hi", "Say hi.") == "plain text"


def test_log_records_the_real_model_name(local_llm, tmp_path):
    local_llm.complete("Hi", "Say hi.")
    entry = json.loads((tmp_path / "llm_calls.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert entry["model"] == "qwen2.5-7b-instruct" and entry["provider"] == "openai"
