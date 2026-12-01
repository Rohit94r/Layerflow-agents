# Local setup (Windows first; macOS/Linux notes inline)

Runs the API, the worker and the dashboard on your machine with SQLite and your local Ollama: real models, real
fetches, real runs. There is no demo mode and no mock model outside the test suite.

**You need:** Python 3.12+, Node 20+ with pnpm (`npm i -g pnpm`), Git, and [Ollama](https://ollama.com/download).

## 1. Models (Ollama)

```powershell
ollama pull qwen2.5:3b-instruct      # fast: extraction, intent, tagging, alt text, scoring reasons
ollama pull qwen2.5:7b-instruct      # writer: blog writing, advisor summaries
ollama pull nomic-embed-text         # embed: dedupe, change detection
# optional: ollama pull moondream    # vision: image understanding (then set MODEL_VISION=moondream)
ollama list
```

With less than 16 GB RAM, set `MODEL_WRITER=qwen2.5:3b-instruct` in `apps/api/.env`. The blog writer then uses
the 3B model, and quality is lower.

## 2. API (FastAPI + worker)

```powershell
cd apps/api
python -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"          # macOS/Linux: .venv/bin/pip install -e ".[dev]"
Copy-Item .env.example .env                       # macOS/Linux: cp .env.example .env
# .env already says: APP_ENV=local, MODEL_PROVIDER=ollama, OLLAMA_BASE_URL=http://localhost:11434,
#                    DATABASE_URL=sqlite+aiosqlite:///./aentazo.db — set ADMIN_EMAIL / ADMIN_PASSWORD
.\.venv\Scripts\python -m app.cli migrate
.\.venv\Scripts\python -m app.cli bootstrap      # creates the "aentazo" home workspace + your admin login
.\.venv\Scripts\python -m app.cli doctor         # agent registry check: must end with "OK"
.\.venv\Scripts\python -m app.cli seed-sample    # optional: the CollegeApplier sample project (SEO + Lead rooms)
```

## 3. Start everything

```powershell
cd ../..
pnpm install          # installs the dashboard dependencies (apps/web)
pnpm dev              # API :8000 + worker + dashboard :3000 in one terminal (Ctrl+C stops all three)
```

`pnpm dev` runs `scripts/dev.mjs`, which works the same on Windows, macOS and Linux. Use other ports with
`$env:API_PORT=8001; $env:WEB_PORT=3100; pnpm dev` (PowerShell) or `API_PORT=8001 WEB_PORT=3100 pnpm dev`.

## 4. Verify (all must pass before calling local "done")

```powershell
curl http://localhost:8000/api/v1/health
curl http://localhost:3000/login
cd apps/api; .\.venv\Scripts\python -m pytest        # offline suite: SQLite + mock model + mocked internet
cd ../..; docker compose -f docker-compose.yml config --quiet   # only if Docker is installed
```

On Windows, `curl` in PowerShell may be an alias for `Invoke-WebRequest`. Use `curl.exe` if the output looks
odd.

Then in the dashboard (http://localhost:3000, log in with ADMIN_EMAIL / ADMIN_PASSWORD):

1. **Onboarding** → enter a real website you own. The onboarding agent reads it and proposes cities, courses, seed
   keywords and feeds, each with the page it found them on. Review, pick the SEO Room (and Lead Room), apply.
   Or switch to the **CollegeApplier** workspace if you ran `seed-sample`.
2. **Rooms → SEO Room → SEO Content Team → Run.** Watch the room: each character is an agent, its bubble is the real
   step it is on (fetching a page, thinking with the model, saving). Click an agent to see its sub-agents at work.
3. The run pauses before publishing. **Approve** in the room (or under Runs). Without a publishing connection the
   content stays approved and is not published. Add a Next.js / WordPress / webhook connection to publish for real.
4. Open the run (Runs → the run). Every step has nested sub-steps (2.1, 2.2, …) with real tool calls, model calls,
   tokens and timings, and the event log shows each `tool.called` / `model.called`.

Do **not** set `NEXT_PUBLIC_DEMO_MODE` (it no longer exists) and do not set `MODEL_PROVIDER=mock` outside tests:
the mock writes deterministic test text, and production refuses to start with it.

## Docker instead (same as the VPS)

```powershell
Copy-Item .env.example .env     # fill POSTGRES_PASSWORD, APP_SECRET_KEY, ADMIN_EMAIL/PASSWORD; DOMAIN=localhost
docker compose up -d --build     # docker-compose.override.yml exposes :8000/:3000 and hot-reloads the API
docker compose exec ollama ollama pull qwen2.5:3b-instruct
```

To use your host's Ollama from Docker instead of the container: remove `local-model` from `COMPOSE_PROFILES` and
set `OLLAMA_BASE_URL=http://host.docker.internal:11434`.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `doctor` lists problems | A manifest, runner, contract or prompt is missing or invalid. The line names the file |
| Runs stay `queued` | The worker is not running: `pnpm dev` starts it, or run `.\.venv\Scripts\python -m app.worker` |
| Steps fail with "Model unavailable" | Ollama is not running or the model is not pulled (`ollama list`). The circuit breaker waits 60 s after 3 failures |
| Writer steps are slow | Expected on CPU: an article takes several minutes. The room shows "Thinking with qwen2.5:7b" while it works |
| A run waits forever | It is waiting for approval: approve or reject it in the room or under Runs |
| Port in use | `$env:API_PORT=8001; pnpm dev` |
| Reset the local database | stop `pnpm dev`, delete `apps/api/aentazo.db`, run `migrate` + `bootstrap` again |

## Tests

```powershell
cd apps/api
.\.venv\Scripts\python -m pytest                   # everything offline (default excludes `integration`)
.\.venv\Scripts\python -m pytest tests/harness     # the harness only
.\.venv\Scripts\python -m pytest -m integration    # optional: needs a real Ollama / OpenAI-compatible endpoint
cd ../web; pnpm typecheck
```
