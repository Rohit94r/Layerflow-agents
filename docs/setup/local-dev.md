# Local setup (Windows first; macOS/Linux notes inline)

Runs the API, the worker and the dashboard on your PC with your local Ollama models and your Neon database: real
models, real fetches, real runs. There is no demo mode. The mock model exists only for the test suite.

**You need:** Python 3.12 (3.13 works; 3.12 is the safest for every dependency), Node 20+, Git,
[Ollama](https://ollama.com/download) running, and a Neon project ([neon.md](neon.md), about 2 minutes).

## The fast way: one script

```powershell
git clone https://github.com/Rohit94r/Layerflow-agents.git aentazo
cd aentazo
powershell -ExecutionPolicy Bypass -File scripts\setup-local.ps1     # macOS/Linux: bash scripts/setup-local.sh
pnpm dev                                                               # API :8000 + worker + dashboard :3000
```

The script is safe to re-run. It:

1. checks Python, Node, pnpm and Ollama
2. pulls `qwen2.5:3b-instruct`, `qwen2.5:7b-instruct` and `nomic-embed-text` if missing
3. creates `apps/api/.venv` and installs the API
4. creates `apps/api/.env`, asks for the Neon connection strings and your admin login, and generates the secrets
5. runs `migrate`, `bootstrap` and `doctor` against Neon
6. offers to create the CollegeApplier sample project
7. runs `pnpm install`

Open http://localhost:3000 and log in with the admin email and password you entered.

## The manual way (same steps)

```powershell
ollama pull qwen2.5:3b-instruct; ollama pull qwen2.5:7b-instruct; ollama pull nomic-embed-text
cd apps/api
python -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"            # macOS/Linux: .venv/bin/pip …
Copy-Item .env.example .env                        # then fill DATABASE_URL (+ DATABASE_URL_DIRECT), ADMIN_EMAIL,
                                                   # ADMIN_PASSWORD, APP_SECRET_KEY, TOKEN_ENCRYPTION_KEY
.\.venv\Scripts\python -m aentazo.cli migrate
.\.venv\Scripts\python -m aentazo.cli bootstrap
.\.venv\Scripts\python -m aentazo.cli doctor       # must end with "OK"
.\.venv\Scripts\python -m aentazo.cli seed-sample  # optional: CollegeApplier (SEO + Lead rooms)
cd ../..
pnpm install
pnpm dev
```

`pnpm dev` runs `scripts/dev.mjs`: uvicorn `aentazo.main:app` with reload, `python -m aentazo.worker` and
`next dev`, all in one terminal. Ctrl+C stops all three. To use other ports:
`$env:API_PORT=8001; $env:WEB_PORT=3100; pnpm dev`.

## Verify

```powershell
curl.exe http://localhost:8000/api/v1/health
curl.exe -I http://localhost:3000/login
cd apps/api; .\.venv\Scripts\python -m pytest        # offline: SQLite + mock model + mocked internet
cd ../..; pnpm typecheck
```

Then in the dashboard:

1. **Onboarding** → enter a website you own. The onboarding agent proposes cities, courses, seed keywords and
   feeds, each with the page it found them on. Pick the SEO Room and the Lead Room and apply.
   Or switch to the **CollegeApplier** workspace if you created the sample.
2. **Rooms → SEO Room → SEO Content Team → Run.** Each character is an agent, and its bubble shows the step it is
   really on. Click an agent to watch its sub-agents.
3. The run pauses before anything leaves the system (publishing, CRM, notifications, code). **Approve** in the
   room or under Runs. Without a publishing connection the content stays approved and unpublished.
4. Ask the room in its chat panel ("what did you publish this week and why?"). Memory and skills are under
   **Brain**.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `doctor` lists problems | A manifest, runner, contract or prompt is missing or invalid. The line names the file. |
| `migrate` fails | Check the Neon strings in `apps/api/.env` ([neon.md](neon.md#troubleshooting)). |
| Runs stay `queued` | The worker is not running. `pnpm dev` starts it, or run `.\.venv\Scripts\python -m aentazo.worker`. |
| Steps fail with "Model unavailable" | Ollama is not running or the model is not pulled (`ollama list`). After 3 failures the gateway waits 60 s. |
| Writer steps are slow | Expected on CPU: an article takes several minutes. The room shows "Thinking with qwen2.5:7b…". |
| A run waits forever | It is waiting for approval. Approve or reject it in the room or under Runs. |
| PowerShell blocks the script | Run it as `powershell -ExecutionPolicy Bypass -File scripts\setup-local.ps1`. |
| Start over | Delete `apps/api/.env`, re-run the script, and point it at a fresh Neon branch. |

## Tests

```powershell
cd apps/api
.\.venv\Scripts\python -m pytest                   # everything offline (default excludes `integration`)
.\.venv\Scripts\python -m pytest tests/harness     # the harness only
$env:INTEGRATION_OLLAMA_URL="http://localhost:11434"; .\.venv\Scripts\python -m pytest -m integration
```
