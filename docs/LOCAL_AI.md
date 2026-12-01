# Local AI (Ollama + Qwen)

All AI runs on this computer through [Ollama](https://ollama.com). Business and customer data is never sent to a cloud AI service. The backend refuses any `OLLAMA_BASE_URL` that is not `localhost`, `127.0.0.1` or `::1`.

## Models

| Item | Value |
|---|---|
| Default model | `qwen3:8b` (5.2 GB) |
| Lighter options | `qwen2.5:7b` (4.7 GB), `qwen2.5:3b` (1.9 GB) |
| API | `http://localhost:11434` (local only) |

If Ollama is not running, open **Ollama** from the Start menu.

## Choosing a model

The model is a machine-wide setting shared by all clients:

- In the dashboard: **Settings → Local AI** (Phase 6).
- Through the API: `PUT /api/system/settings` with `{"ollama_model": "qwen2.5:3b"}`.

| Model | Download | Suggested for |
|---|---|---|
| `qwen3:8b` | 5.2 GB | Default. Best Arabic and Hindi. 16 GB+ RAM. |
| `qwen2.5:7b` | 4.7 GB | About twice as fast for English and Arabic; weaker Arabic, poor Hindi. |
| `qwen2.5:3b` | 1.9 GB | Weaker PCs (8–16 GB RAM, no GPU). Faster, simpler writing. |
| `qwen2.5:1.5b` | 1.0 GB | Minimum fallback only. |

To install another model, run `POST /api/system/ai/pull` with `{"model": "qwen2.5:3b"}` and follow its progress with `GET /api/system/ai/pull/qwen2.5:3b`. Or run `ollama pull qwen2.5:3b` in a terminal.

## Fallbacks

1. **Configured model not installed:** the next installed Qwen model is used (7b → 3b → 1.5b), and every result carries a warning saying so.
2. **Ollama not running:** AI features return a clear "Ollama is not reachable" message (HTTP 503). Features that can work without AI fall back to the client's templates, so nothing breaks.
3. **Slow answers:** generation times out after 4 minutes with a hint to switch to `qwen2.5:3b`.
4. **Wrong language:** replies requested in Arabic or Hindi are checked for Arabic or Devanagari script and flagged if they don't match.

## API endpoints

| Endpoint | Purpose |
|---|---|
| `GET /api/system/ai/status` | Whether Ollama is reachable, its version, installed and loaded models (with GPU share), configured and active model |
| `POST /api/system/ai/test` | Short test generation in `en`, `ar` or `hi` (uses no customer data) |
| `POST /api/system/ai/pull` | Download a model in the background |
| `GET /api/system/ai/pull/{model}` | Download progress |

## Troubleshooting

- **"Ollama is not reachable":** start Ollama from the Start menu, then check http://localhost:11434 in a browser. It should say "Ollama is running".
- **Very slow first answer:** the first request loads the model into memory, which takes 10–60 s. Later requests are faster. The model stays loaded for 10 minutes after each use.
- **Out of memory:** switch to `qwen2.5:3b` in Settings.
- **Remove a model:** `ollama rm qwen2.5:1.5b`.

## Language quality

English drafts are generally good and Arabic is usually fluent. **Hindi from small local models is unreliable.** To compare models on your own PC, run `.venv\Scripts\python scripts\compare_models.py qwen2.5:7b qwen3:8b --runs 2`.

- Every AI draft stays a draft: a person reviews it and presses Send.
- Hindi AI drafts are marked "review required".
- Hindi follow-ups use the hand-written template by default.
