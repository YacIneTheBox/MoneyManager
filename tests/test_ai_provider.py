import json

import httpx
import pytest

from app.main import llm_service
from app.services import llm_client
from app.services.llm_client import LLMProviderError, LLMService


@pytest.fixture(autouse=True)
def reset_global_provider():
    yield
    llm_service.configure("ollama")


def _patch_transport(monkeypatch, handler):
    """Redirige tous les httpx.AsyncClient du client IA vers un faux serveur."""
    real_client = httpx.AsyncClient

    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(llm_client.httpx, "AsyncClient", factory)


def _chat_reply(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


# ---------------------------------------------------------------- API /ai/config

def test_ai_config_defaults_to_local_ollama(client):
    data = client.get("/ai/config").json()
    assert data["provider"] == "ollama"
    assert data["has_api_key"] is False
    assert {p["id"] for p in data["presets"]} == {"ollama", "openai", "groq", "mistral", "custom"}


def test_api_key_is_stored_but_never_returned(client):
    secret = "gsk_test_SECRET_1234567890abcd"
    res = client.put("/ai/config", json={"provider": "groq", "api_key": secret})
    assert res.status_code == 200
    body = res.json()
    assert body["has_api_key"] is True
    assert body["api_key_hint"] == "…abcd"
    assert secret not in res.text
    assert secret not in client.get("/ai/config").text
    assert llm_service.provider == "groq"
    assert llm_service.cloud_api_key == secret

    # api_key absent => clé conservée ; "" => clé supprimée
    client.put("/ai/config", json={"provider": "groq", "text_model": "llama-3.1-8b-instant"})
    assert client.get("/ai/config").json()["has_api_key"] is True
    client.put("/ai/config", json={"provider": "groq", "api_key": ""})
    assert client.get("/ai/config").json()["has_api_key"] is False


def test_custom_provider_requires_https_for_remote_hosts(client):
    bad = client.put("/ai/config", json={"provider": "custom", "api_base_url": "http://evil.example.com/v1"})
    assert bad.status_code == 422
    assert client.put("/ai/config", json={"provider": "custom"}).status_code == 422
    ok = client.put(
        "/ai/config",
        json={"provider": "custom", "api_base_url": "http://127.0.0.1:1234/v1/", "text_model": "local-model"},
    )
    assert ok.status_code == 200
    assert ok.json()["api_base_url"] == "http://127.0.0.1:1234/v1"


def test_ai_test_endpoint_reports_missing_key(client):
    client.put("/ai/config", json={"provider": "openai", "api_key": ""})
    data = client.post("/ai/test").json()
    assert data["ok"] is False
    assert "Clé API" in data["detail"]


# ---------------------------------------------------------------- Client cloud

@pytest.mark.asyncio
async def test_cloud_text_request_format_and_fenced_json(monkeypatch):
    captured = {}

    def handler(request: httpx.Request):
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("Authorization")
        captured["body"] = json.loads(request.content)
        return _chat_reply('```json\n{"estimated_cost": 25.5, "has_cost": true}\n```')

    _patch_transport(monkeypatch, handler)
    svc = LLMService()
    svc.configure("mistral", api_key="mk-123456789")
    cost = await svc.estimate_event_cost("Dîner au restaurant")

    assert cost == 25.5
    assert captured["url"] == "https://api.mistral.ai/v1/chat/completions"
    assert captured["auth"] == "Bearer mk-123456789"
    assert captured["body"]["model"] == "mistral-small-latest"
    assert captured["body"]["response_format"] == {"type": "json_object"}
    assert captured["body"]["temperature"] == 0


@pytest.mark.asyncio
async def test_cloud_vision_sends_image_as_data_url(monkeypatch):
    from io import BytesIO

    from PIL import Image

    captured = {}

    def handler(request: httpx.Request):
        captured["body"] = json.loads(request.content)
        return _chat_reply(json.dumps({"transactions": [{"clean_merchant": "LIDL", "amount": 12.3}]}))

    _patch_transport(monkeypatch, handler)
    buf = BytesIO()
    Image.new("RGB", (20, 20), "white").save(buf, format="PNG")

    svc = LLMService()
    svc.configure("openai", api_key="sk-test-123456")
    txs, model = await svc.extract_transactions_from_image(buf.getvalue())

    assert model == "gpt-4o-mini"
    assert txs[0]["clean_merchant"] == "LIDL"
    content = captured["body"]["messages"][0]["content"]
    assert content[0]["type"] == "text"
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")


@pytest.mark.asyncio
async def test_rejected_key_raises_readable_error(monkeypatch):
    _patch_transport(monkeypatch, lambda request: httpx.Response(401, json={"error": "invalid key"}))
    svc = LLMService()
    svc.configure("groq", api_key="gsk_wrong_key")
    with pytest.raises(LLMProviderError, match="refusée"):
        await svc.test_connection()


@pytest.mark.asyncio
async def test_classification_falls_back_to_heuristics_when_cloud_fails(monkeypatch):
    _patch_transport(monkeypatch, lambda request: httpx.Response(503))
    svc = LLMService()
    svc.configure("groq", api_key="gsk_test_key_123")
    result = await svc.classify_transaction("CB CARREFOUR MARKET 23,40 EUR")
    assert result.amount == 23.40
    assert result.category == "Groceries"


@pytest.mark.asyncio
async def test_list_models_from_cloud_provider(monkeypatch):
    def handler(request: httpx.Request):
        assert str(request.url) == "https://api.groq.com/openai/v1/models"
        return httpx.Response(200, json={"data": [{"id": "b-model"}, {"id": "a-model"}]})

    _patch_transport(monkeypatch, handler)
    svc = LLMService()
    svc.configure("groq", api_key="gsk_test_key_123")
    assert await svc.list_available_models() == ["a-model", "b-model"]
