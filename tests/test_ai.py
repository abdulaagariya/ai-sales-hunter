"""Local AI client: unit tests with a fake Ollama server (always run)."""
import json

import httpx
import pytest

from app.routers.ai import get_ai_client
from app.services import ai


def fake_ollama(models=("qwen2.5:7b",), reply="Hello from Demo Electronics.", chat_status=200,
                seen=None):
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/version":
            return httpx.Response(200, json={"version": "0.40.16"})
        if path == "/api/tags":
            return httpx.Response(200, json={"models": [
                {"name": m, "size": 4_700_000_000,
                 "details": {"parameter_size": "7.6B", "quantization_level": "Q4_K_M"}}
                for m in models]})
        if path == "/api/ps":
            return httpx.Response(200, json={"models": [
                {"name": models[0], "size": 6_000_000_000, "size_vram": 3_000_000_000}]}
                if models else {"models": []})
        if path == "/api/chat":
            body = json.loads(request.content)
            if seen is not None:
                seen.append(body)
            if chat_status != 200:
                return httpx.Response(chat_status, text="boom")
            return httpx.Response(200, json={"message": {"role": "assistant", "content": reply},
                                             "prompt_eval_count": 20, "eval_count": 12})
        return httpx.Response(404)
    return httpx.MockTransport(handler)


def make_client(**kw) -> ai.OllamaClient:
    return ai.OllamaClient("http://localhost:11434", transport=fake_ollama(**kw))


def down_client() -> ai.OllamaClient:
    def handler(request):
        raise httpx.ConnectError("refused", request=request)
    return ai.OllamaClient("http://localhost:11434", transport=httpx.MockTransport(handler))


# ---------------------------------------------------------------- client behaviour

def test_only_local_ollama_allowed():
    for url in ["http://localhost:11434", "http://127.0.0.1:11434"]:
        assert ai.assert_local_url(url)
    for url in ["https://api.example.com", "http://192.168.1.20:11434", "ftp://localhost"]:
        with pytest.raises(ValueError):
            ai.assert_local_url(url)


def test_settings_reject_remote_ollama(monkeypatch):
    from app.config import Settings
    with pytest.raises(ValueError):
        Settings(ollama_base_url="https://cloud-ai.example.com")


def test_chat_success_and_payload():
    seen = []
    with ai.OllamaClient("http://localhost:11434", transport=fake_ollama(seen=seen)) as c:
        res = c.chat("Hi", model="qwen2.5:7b", system="Be brief", language="ar", temperature=0.2)
    assert res.text == "Hello from Demo Electronics." and res.model == "qwen2.5:7b"
    assert not res.fallback_used and res.output_tokens == 12
    sent = seen[0]
    assert sent["stream"] is False and sent["options"]["temperature"] == 0.2
    assert "Arabic" in sent["messages"][0]["content"]
    # English reply to an Arabic request is flagged.
    assert any("Arabic" in w for w in res.warnings)


def test_fallback_to_smaller_installed_model():
    with make_client(models=("qwen2.5:3b",)) as c:
        res = c.chat("Hi", model="qwen2.5:7b")
    assert res.model == "qwen2.5:3b" and res.fallback_used
    assert "not installed" in res.warnings[0]


def test_no_model_installed():
    with make_client(models=()) as c, pytest.raises(ai.AIModelMissing):
        c.chat("Hi", model="qwen2.5:7b")


def test_ollama_down_raises_unavailable():
    with down_client() as c, pytest.raises(ai.AIUnavailable):
        c.chat("Hi", model="qwen2.5:7b")


def test_server_error_and_empty_reply():
    with make_client(chat_status=500) as c, pytest.raises(ai.AIError):
        c.chat("Hi", model="qwen2.5:7b")
    with make_client(reply="") as c, pytest.raises(ai.AIError):
        c.chat("Hi", model="qwen2.5:7b")


def test_json_mode_parsing():
    seen = []
    with ai.OllamaClient("http://localhost:11434",
                         transport=fake_ollama(reply='```json\n{"score": 80}\n```', seen=seen)) as c:
        res = c.chat("Score", model="qwen2.5:7b", json_mode=True)
    assert seen[0]["format"] == "json" and res.as_json() == {"score": 80}
    with pytest.raises(ai.AIError):
        ai.AIResult("not json", "m", "m", 1).as_json()


def test_script_detection():
    assert ai.script_matches("مرحبا بكم", "ar")
    assert ai.script_matches("नमस्ते", "hi")
    assert not ai.script_matches("Hello", "ar")


# ---------------------------------------------------------------- API endpoints

@pytest.fixture()
def with_fake_ai(app_client):
    from app.main import app

    def install(factory):
        app.dependency_overrides[get_ai_client] = factory
    yield install
    app.dependency_overrides.pop(get_ai_client, None)


def test_status_endpoint(app_client, auth, with_fake_ai):
    with_fake_ai(lambda: make_client(models=("qwen3:8b", "qwen2.5:7b")))
    s = app_client.get("/api/system/ai/status", headers=auth).json()
    assert s["reachable"] and s["version"] == "0.40.16"
    assert s["configured_model"] == "qwen3:8b" and s["active_model"] == "qwen3:8b"
    assert s["configured_model_installed"] and s["loaded_models"][0]["gpu_percent"] == 50

    app_client.put("/api/system/settings", headers=auth, json={"ollama_model": "qwen2.5:1.5b"})
    s = app_client.get("/api/system/ai/status", headers=auth).json()
    assert s["fallback_used"] and s["active_model"] == "qwen3:8b"


def test_status_when_ollama_down(app_client, auth, with_fake_ai):
    with_fake_ai(down_client)
    s = app_client.get("/api/system/ai/status", headers=auth).json()
    assert s["reachable"] is False and "not reachable" in s["message"]


def test_test_endpoint(app_client, iz, with_fake_ai):
    with_fake_ai(lambda: make_client(reply="مرحبا، نحن مورد إلكترونيات في دبي."))
    r = app_client.post("/api/system/ai/test", headers=iz, json={"language": "ar"})
    assert r.status_code == 200 and r.json()["language_ok"] is True

    with_fake_ai(down_client)
    assert app_client.post("/api/system/ai/test", headers=iz, json={}).status_code == 503
    with_fake_ai(lambda: make_client(models=()))
    assert app_client.post("/api/system/ai/test", headers=iz, json={}).status_code == 409


def test_ai_endpoints_require_login(app_client):
    assert app_client.get("/api/system/ai/status").status_code == 401
    assert app_client.post("/api/system/ai/test", json={}).status_code == 401
    assert app_client.post("/api/system/ai/pull", json={"model": "qwen2.5:3b"}).status_code == 401


def test_pull_rejects_bad_model_name(app_client, auth):
    r = app_client.post("/api/system/ai/pull", headers=auth, json={"model": "../../etc; rm"})
    assert r.status_code == 422
    assert app_client.get("/api/system/ai/pull/never-started", headers=auth).status_code == 404


def test_qwen3_thinking_disabled_and_stripped():
    seen = []
    with ai.OllamaClient("http://localhost:11434", transport=fake_ollama(
            models=("qwen3:8b",), reply="<think>internal reasoning</think>\nHello partner.",
            seen=seen)) as c:
        res = c.chat("Hi", model="qwen3:8b")
    assert seen[0]["think"] is False
    assert res.text == "Hello partner."
    with make_client(seen=(seen2 := [])) as c:
        c.chat("Hi", model="qwen2.5:7b")
    assert "think" not in seen2[0]


def test_fallback_prefers_qwen3_when_installed():
    with make_client(models=("qwen2.5:3b", "qwen3:8b")) as c:
        assert c.resolve_model("qwen2.5:7b") == ("qwen3:8b", True)
