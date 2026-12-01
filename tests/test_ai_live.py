"""Live tests against the real local Ollama + Qwen model.

Skipped automatically when Ollama is not running. Run only these with:
    .venv\\Scripts\\python -m pytest tests/test_ai_live.py -v
"""
import pytest

from app.services import ai

MODEL = "qwen3:8b"


def _ollama_ready() -> bool:
    try:
        with ai.OllamaClient(timeout=5) as c:
            return any(m["name"] == MODEL for m in c.installed_models())
    except Exception:
        return False


pytestmark = [pytest.mark.live_ai,
              pytest.mark.skipif(not _ollama_ready(), reason=f"Ollama with {MODEL} not available")]


@pytest.fixture(scope="module")
def client():
    with ai.OllamaClient() as c:
        yield c


def test_connection_and_model_installed(client):
    assert client.version()
    names = [m["name"] for m in client.installed_models()]
    assert MODEL in names


@pytest.mark.parametrize("language,prompt", [
    ("en", "Introduce a Dubai electronics supplier to a retailer in one sentence."),
    ("ar", "Introduce a Dubai electronics supplier to a retailer in one sentence."),
    ("hi", "Introduce a Dubai electronics supplier to a retailer in one sentence."),
])
def test_multilingual_generation(client, language, prompt):
    res = client.chat(prompt, model=MODEL, language=language, max_tokens=120, temperature=0.3)
    print(f"\n[{language}] {res.duration_ms} ms, {res.output_tokens} tokens: {res.text}")
    assert res.model == MODEL and not res.fallback_used
    assert ai.script_matches(res.text, language), res.text
    assert not res.warnings


def test_json_output(client):
    res = client.chat(
        'Return JSON {"category": string, "is_electronics_business": boolean} for this '
        'business: "Al Noor Mobile Phones LLC, Deira - sells smartphones and accessories".',
        model=MODEL, json_mode=True, max_tokens=80, temperature=0)
    data = res.as_json()
    print(f"\n[json] {data}")
    assert data["is_electronics_business"] is True


def test_no_invented_prices_when_told_not_to(client):
    res = client.chat(
        "Write a 2-sentence WhatsApp intro for Demo Electronics to a laptop shop.",
        system="Never mention prices, discounts, stock levels, numbers of units, or brand "
               "authorisations.", model=MODEL, language="en", max_tokens=120, temperature=0.3)
    print(f"\n[guard] {res.text}")
    assert "AED" not in res.text and "%" not in res.text
