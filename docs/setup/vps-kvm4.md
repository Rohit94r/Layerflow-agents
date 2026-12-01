# VPS runbook: Hostinger KVM 4

**Server:** 4 vCPU · 16 GB RAM · 200 GB NVMe · 16 TB bandwidth · Ubuntu 24.04 · no GPU.
One install serves every provider workspace. Data is isolated per workspace in the same Postgres.

## 1. Install (about 15 minutes, most of it the first image build and model download)

Point an **A record** for your domain (e.g. `agents.yourcompany.com`) at the VPS IP first.

```bash
ssh root@YOUR_VPS_IP
git clone https://github.com/Rohit94r/Layerflow-agents.git /opt/aentazo && cd /opt/aentazo
sudo bash scripts/vps/install.sh
```

`install.sh` is safe to re-run. It:

1. opens only 22/80/443 (ufw), adds 8 GB swap and enables unattended security updates
2. installs Docker + Compose
3. writes `.env` with generated secrets (asks for the domain and the admin login once)
4. builds and starts the stack, pulls the models, optionally creates the CollegeApplier sample project
5. installs systemd units (start on boot, daily backup at 02:00)

Manual alternative: `cp .env.example .env`, fill `DOMAIN`, `APP_BASE_URL`, `POSTGRES_PASSWORD`, `APP_SECRET_KEY`,
`TOKEN_ENCRYPTION_KEY`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`, then `docker compose -f docker-compose.yml up -d --build`
and `./scripts/vps/pull-models.sh`.

## 2. KVM 4 tuning (already the defaults in `.env.example` and `docker-compose.yml`)

| Setting | KVM 8 value | KVM 4 value | Why |
| --- | --- | --- | --- |
| `OLLAMA_MEM_LIMIT` | 20g | **10g** | leaves room for Postgres, API, worker, web and the OS |
| `OLLAMA_MAX_LOADED_MODELS` | 3–4 | **2** | 3B fast + embedder stay warm; the 7B writer loads on demand |
| `OLLAMA_KEEP_ALIVE` | 24h | **30m** | frees the writer's ~4.7 GB between jobs |
| `OLLAMA_NUM_PARALLEL` | 2 | **1** | one long article at a time |
| `MODEL_CONCURRENCY` | 1–2 | **1** | no model queue contention |
| Writer | 7B / 14B | **qwen2.5:7b-instruct (Q4)** | 14B needs more RAM than a KVM 4 has to spare |
| Postgres | 512 MB buffers | **256 MB buffers, 1.5 GB limit** | sized for 16 GB |
| Expected article time | 3–8 min | **6–15 min** | ~1.5–2× slower on 4 vCPU |

## 3. Verify (all must pass before calling the VPS "done")

```bash
curl -s https://YOUR_DOMAIN/api/v1/health                      # {"status":"ok",…}
docker compose -f docker-compose.yml ps                         # every service "healthy" / "running"
docker compose -f docker-compose.yml exec ollama ollama ps      # fast model (+ embedder) loaded
docker compose -f docker-compose.yml exec api python -m app.cli doctor    # ends with "OK"
docker compose -f docker-compose.yml exec api python -c "from app.core.config import get_settings as g; print(g().model_provider)"   # ollama
sudo ss -tlnp | grep -E ':(80|443|22)\b'                       # only these are public
```

Then onboard one real provider site in the dashboard, run the SEO Content Team once, approve it, check that the
Publisher & Verifier reports the live URL as verified (Runs → the run → step "Publisher & Verifier"), and look at
the event log for the real tool and model calls.

`MODEL_PROVIDER=mock` is refused at startup when `APP_ENV=production`.

## 4. Where things are

| What | Where |
| --- | --- |
| Logs | `docker compose -f docker-compose.yml logs -f api` · `… worker` · `… caddy` (JSON) · `journalctl -u layerflow` |
| Run / agent history | Dashboard → Runs, Rooms, Settings → Audit log |
| Data | Docker volumes `aentazo_pgdata`, `aentazo_site` (uploaded images), `aentazo_artifacts`, `aentazo_backups` |
| Config | `/opt/aentazo/.env` (mode 600) · agent registry `config/` · prompts `prompts/` |

## 5. Backups (daily 02:00) and a tested restore

```bash
sudo bash scripts/vps/backup.sh            # pg_dump + uploaded images + artifacts into /opt/aentazo/data/backups, keeps 14
# Offsite: `rclone config` once, then set BACKUP_RCLONE_REMOTE=b2:aentazo-backups in .env
bash scripts/restore_check.sh              # restores the newest dump into a scratch database and checks row counts
```

Restore for real (stop writers first):

```bash
docker compose -f docker-compose.yml stop api worker
# use the newest dump in data/backups/ (the file name keeps its historical "layerflow-" prefix)
gunzip -c data/backups/layerflow-YYYY-MM-DD-HHMM.dump.gz | docker compose -f docker-compose.yml exec -T postgres \
  pg_restore -U aentazo -d aentazo --clean --if-exists
docker compose -f docker-compose.yml start api worker
```

## 6. Update, rollback, model swap

```bash
bash scripts/vps/update.sh                 # backup → git pull → rebuild → migrate → health check
# Rollback: git checkout <previous tag/commit> && docker compose -f docker-compose.yml up -d --build
#           (restore the pre-update backup if a migration changed data)
# Model swap: edit MODEL_WRITER / MODEL_FAST in .env, then
./scripts/vps/pull-models.sh && docker compose -f docker-compose.yml up -d api worker
```

## 7. GPU or hosted model later (config only)

Run Ollama on a GPU box reachable over Tailscale, then in `.env`: remove `local-model` from `COMPOSE_PROFILES` and
set `OLLAMA_BASE_URL=http://100.x.y.z:11434`. Or `MODEL_PROVIDER=openai_compat` with `OPENAI_COMPAT_BASE_URL` and
`OPENAI_COMPAT_API_KEY`. Agents ask for roles (fast / writer), never model names, so no agent changes.

## 8. Capacity on KVM 4 (planning estimates — measure with `scripts/bench_model.py`)

| Workload | Comfortable volume |
| --- | --- |
| Crawls, audits, keyword maps, lead scoring | thousands of pages / leads a day (network and rate-limit bound, not CPU) |
| Evidence-backed blog posts (7B writer) | roughly 60–120 a day, one at a time |
| Provider workspaces | 5–10 active providers; the writer model is the bottleneck |

Upgrade signals: the run queue is regularly more than 30 minutes behind, or writer steps routinely exceed 20
minutes. Then move to KVM 8 (raise the Ollama values above) or add a GPU model host.

## 9. Existing Aentazo installs

The compose project is now `aentazo`. To keep the old volumes, add `COMPOSE_PROJECT_NAME=layerflow` to `.env`
before `docker compose up`. Outbound webhooks send `X-Aentazo-Signature` and the old `X-LayerFlow-Signature`
headers, with the same value, so existing receivers keep working.
