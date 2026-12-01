"""Local AI via Ollama. Customer data never leaves this machine.

- Only local Ollama endpoints are allowed (localhost / 127.0.0.1 / ::1).
- The model comes from the machine-wide setting (default qwen3:8b).
- If the configured model is not installed, another installed Qwen model is used
  (7b -> 3b -> 1.5b) and the result says so. If Ollama is not running, AIUnavailable
  is raised so callers can fall back to template-based output.
"""
from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx

from ..config import get_settings

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
FALLBACK_CHAIN = ["qwen3:8b", "qwen2.5:7b", "qwen3:4b", "qwen2.5:3b", "qwen2.5:1.5b"]
_THINK_BLOCK = re.compile(r"<think>.*?</think>\s*", re.S)


def is_thinking_model(model: str) -> bool:
    """Qwen3 models reason before answering unless told not to."""
    return model.split("/")[-1].startswith("qwen3")
LANGUAGE_NAMES = {"en": "English", "ar": "Arabic", "hi": "Hindi"}
_SCRIPT_CHECK = {
    "ar": re.compile(r"[؀-ۿ]"),
    "hi": re.compile(r"[ऀ-ॿ]"),
    "en": re.compile(r"[A-Za-z]"),
}


class AIError(Exception):
    """Generic AI failure."""


class AIUnavailable(AIError):
    """Ollama is not running / not reachable."""


class AIModelMissing(AIError):
    """No usable model is installed."""


@dataclass
class AIResult:
    text: str
    model: str
    requested_model: str
    duration_ms: int
    prompt_tokens: int | None = None
    output_tokens: int | None = None
    fallback_used: bool = False
    warnings: list[str] = field(default_factory=list)

    def as_json(self) -> dict | list:
        """Parse the reply as JSON (tolerates ```json fences)."""
        text = self.text.strip()
        fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.S)
        if fence:
            text = fence.group(1)
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise AIError(f"Model did not return valid JSON: {exc}") from exc


def assert_local_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or (parts.hostname or "").lower() not in LOCAL_HOSTS:
        raise ValueError("OLLAMA_BASE_URL must point to this computer (localhost); "
                         "customer data may not be sent to remote AI services.")
    return url.rstrip("/")


def script_matches(text: str, language: str) -> bool:
    """Cheap check that the reply is written in the requested language's script."""
    pattern = _SCRIPT_CHECK.get(language)
    return bool(pattern.search(text)) if pattern else True


def language_instruction(language: str) -> str:
    name = LANGUAGE_NAMES.get(language, "English")
    extra = {
        "ar": " Use Modern Standard Arabic suitable for UAE business correspondence.",
        "hi": " Use Devanagari script and polite business Hindi.",
    }.get(language, "")
    return f"Write the entire reply in {name}.{extra}"


class OllamaClient:
    def __init__(self, base_url: str | None = None, timeout: float = 240.0,
                 transport: httpx.BaseTransport | None = None):
        self.base_url = assert_local_url(base_url or get_settings().ollama_base_url)
        self._http = httpx.Client(base_url=self.base_url, transport=transport,
                                  timeout=httpx.Timeout(timeout, connect=3.0))

    def close(self) -> None:
        self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ------------------------------------------------------------ discovery

    def _get(self, path: str) -> dict:
        try:
            r = self._http.get(path)
        except httpx.TransportError as exc:
            raise AIUnavailable(f"Ollama is not reachable at {self.base_url}. Is it running?") from exc
        r.raise_for_status()
        return r.json()

    def version(self) -> str:
        return self._get("/api/version").get("version", "unknown")

    def installed_models(self) -> list[dict]:
        models = self._get("/api/tags").get("models", [])
        return [{"name": m.get("name"), "size_bytes": m.get("size"),
                 "parameter_size": (m.get("details") or {}).get("parameter_size"),
                 "quantization": (m.get("details") or {}).get("quantization_level")}
                for m in models]

    def loaded_models(self) -> list[dict]:
        """Models currently in memory, with how much sits on the GPU."""
        out = []
        for m in self._get("/api/ps").get("models", []):
            size, vram = m.get("size") or 0, m.get("size_vram") or 0
            out.append({"name": m.get("name"), "size_bytes": size, "vram_bytes": vram,
                        "gpu_percent": round(100 * vram / size) if size else 0})
        return out

    def resolve_model(self, wanted: str) -> tuple[str, bool]:
        """Return (model_to_use, fallback_used)."""
        names = {m["name"] for m in self.installed_models()}
        aliases = {wanted, f"{wanted}:latest"} if ":" not in wanted else {wanted}
        for n in aliases:
            if n in names:
                return n, False
        for candidate in FALLBACK_CHAIN:
            if candidate in names:
                return candidate, True
        raise AIModelMissing(
            f"Model '{wanted}' is not installed and no fallback Qwen model is available. "
            f"Install it from Settings or run: ollama pull {wanted}")

    # ------------------------------------------------------------ generation

    def chat(self, prompt: str, *, model: str, system: str | None = None,
             temperature: float = 0.4, json_mode: bool = False, max_tokens: int = 700,
             language: str | None = None) -> AIResult:
        use_model, fell_back = self.resolve_model(model)
        messages = []
        sys_text = system or ""
        if language:
            sys_text = (sys_text + "\n" + language_instruction(language)).strip()
        if sys_text:
            messages.append({"role": "system", "content": sys_text})
        messages.append({"role": "user", "content": prompt})
        body = {
            "model": use_model, "messages": messages, "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens, "num_ctx": 4096},
            "keep_alive": "10m",
        }
        if json_mode:
            body["format"] = "json"
        if is_thinking_model(use_model):
            body["think"] = False  # faster, and keeps reasoning text out of drafts
        started = time.perf_counter()
        try:
            r = self._http.post("/api/chat", json=body)
        except httpx.TimeoutException as exc:
            raise AIError("The local AI took too long to answer. Try a smaller model "
                          "(qwen2.5:3b) in Settings.") from exc
        except httpx.TransportError as exc:
            raise AIUnavailable(f"Ollama is not reachable at {self.base_url}. Is it running?") from exc
        if r.status_code == 404:
            raise AIModelMissing(f"Model '{use_model}' not found in Ollama")
        if r.status_code >= 400:
            raise AIError(f"Ollama error {r.status_code}: {r.text[:300]}")
        data = r.json()
        text = _THINK_BLOCK.sub("", (data.get("message") or {}).get("content", "")).strip()
        result = AIResult(
            text=text, model=use_model, requested_model=model,
            duration_ms=int((time.perf_counter() - started) * 1000),
            prompt_tokens=data.get("prompt_eval_count"), output_tokens=data.get("eval_count"),
            fallback_used=fell_back,
        )
        if fell_back:
            result.warnings.append(f"'{model}' is not installed; used '{use_model}' instead.")
        if not text:
            raise AIError("The local AI returned an empty answer")
        if language and not json_mode and not script_matches(text, language):
            result.warnings.append(
                f"Reply does not appear to be in {LANGUAGE_NAMES.get(language, language)}.")
        return result


# ---------------------------------------------------------------- model downloads

@dataclass
class PullJob:
    model: str
    status: str = "starting"
    completed_bytes: int = 0
    total_bytes: int = 0
    error: str | None = None
    done: bool = False
    started_at: float = field(default_factory=time.time)

    @property
    def percent(self) -> int:
        return int(100 * self.completed_bytes / self.total_bytes) if self.total_bytes else 0

    def as_dict(self) -> dict:
        return {"model": self.model, "status": self.status, "percent": self.percent,
                "completed_bytes": self.completed_bytes, "total_bytes": self.total_bytes,
                "done": self.done, "error": self.error}


class PullManager:
    """Runs `ollama pull` through the local API in a background thread."""

    def __init__(self) -> None:
        self._jobs: dict[str, PullJob] = {}
        self._lock = threading.Lock()

    def get(self, model: str) -> PullJob | None:
        with self._lock:
            return self._jobs.get(model)

    def start(self, model: str, base_url: str | None = None) -> PullJob:
        with self._lock:
            job = self._jobs.get(model)
            if job and not job.done:
                return job
            job = PullJob(model=model)
            self._jobs[model] = job
        url = assert_local_url(base_url or get_settings().ollama_base_url)
        threading.Thread(target=self._run, args=(job, url), daemon=True).start()
        return job

    @staticmethod
    def _run(job: PullJob, base_url: str) -> None:
        try:
            with httpx.Client(base_url=base_url, timeout=httpx.Timeout(None, connect=3.0)) as http:
                with http.stream("POST", "/api/pull", json={"model": job.model, "stream": True}) as r:
                    if r.status_code >= 400:
                        r.read()
                        raise AIError(f"Ollama error {r.status_code}: {r.text[:200]}")
                    for line in r.iter_lines():
                        if not line:
                            continue
                        msg = json.loads(line)
                        if msg.get("error"):
                            raise AIError(msg["error"])
                        job.status = msg.get("status", job.status)
                        if msg.get("total"):
                            job.total_bytes = msg["total"]
                            job.completed_bytes = msg.get("completed", 0)
            job.status = "success"
        except httpx.TransportError:
            job.error = "Ollama is not reachable. Is it running?"
            job.status = "failed"
        except Exception as exc:  # reported to the UI
            job.error = str(exc)
            job.status = "failed"
        finally:
            job.done = True


pull_manager = PullManager()
