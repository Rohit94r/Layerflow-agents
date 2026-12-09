# VPS runbook: Hostinger KVM 4

**Server:** 4 vCPU · 16 GB RAM · 200 GB NVMe · 16 TB bandwidth · Ubuntu 24.04 · no GPU. **Database:** Neon
([neon.md](neon.md)). One install serves every provider workspace, and each workspace's data is isolated in the
same Neon database.

## 1. Install (about 15 minutes, mostly the first image build and model download)

Before you start:
- Point an **A record** for your domain (for example `agents.yourcompany.com`) at the VPS IP.
- Create the Neon project and copy the pooled and direct connection strings ([neon.md](neon.md)).

```bash
ssh root@YOUR_VPS_IP
git clone https://github.com/Rohit94r/Layerflow-agents.git /opt/aentazo && cd /opt/aentazo
sudo bash scripts/vps/install.sh
```

`install.sh` is safe to re-run. It:

1. opens only ports 22/80/443 (ufw), adds 8 GB of swap and enables unattended security updates
2. installs Docker and Compose
3. writes `.env` (asks once for the domain, the Neon strings and the admin login) and generates the secrets
4. builds and starts the stack, runs the migrations on Neon, pulls the models and checks the agent registry, and
5. installs the systemd units (start on boot, daily backup at 02:00)

To do it by hand instead: `cp .env.example .env`, then fill in `DOMAIN`, `APP_BASE_URL`, `DATABASE_URL`,
`DATABASE_URL_DIRECT`, `APP_SECRET_KEY`, `TOKEN_ENCRYPTION_KEY`, `ADMIN_EMAIL` and `ADMIN_PASSWORD`. Then run
`docker compose -f docker-compose.yml up -d --build` and `./scripts/vps/pull-models.sh`.

## 2. KVM 4 tuning (already the defaults in `.env.example` and `docker-compose.yml`)

| Setting | KVM 8 value | KVM 4 value | Why |
| --- | --- | --- | --- |
| `OLLAMA_MEM_LIMIT` | 20g | **10g** | leaves room for the API, worker, web and the OS (the database is on Neon) |
| `OLLAMA_MAX_LOADED_MODELS` | 3–4 | **2** | the 3B fast model and the embedder stay warm; the 7B writer loads on demand |
| `OLLAMA_KEEP_ALIVE` | 24h | **30m** | frees the writer's ~4.7 GB between jobs |
| `OLLAMA_NUM_PARALLEL` | 4 (= `MODEL_MAX_INFLIGHT`) | **2** | two model requests served at once (two article sections, or two rooms) |
| `MODEL_CONCURRENCY` | 16 | **16** | runs that work at the same time across all users. Lanes are cheap (a run mostly fetches pages or waits its turn on the model), so 10+ users each see their run working, not "Queued". Each workspace's own cap is its plan's `concurrent_runs` (Admin → Subscriptions can raise it or give full access) |
| `AGENT_PARALLELISM` | 2–4 | **2** | independent model calls one agent makes at once (article sections) |
| `MODEL_MAX_INFLIGHT` | = `OLLAMA_NUM_PARALLEL` | **2** | the worker never queues more requests on Ollama than it serves at once |
| Writer | 7B / 14B | **qwen2.5:7b-instruct (Q4)** | 14B needs more RAM than a KVM 4 has to spare |
| `WORKER_POLL_INTERVAL_S` | 2 | **2** (15 on the Neon free tier) | see [neon.md](neon.md) |
| Expected article time | 3–8 min | **6–15 min** | about 1.5–2× slower on 4 vCPU |

Watch the effect on the dashboard's **Fleet (live)** page: runs working and queued, run lanes, models loaded in
memory and tokens per second. If runs sit in "Queued" while the server has spare CPU and memory, raise
`MODEL_CONCURRENCY` (and `OLLAMA_NUM_PARALLEL` / `MODEL_MAX_INFLIGHT` together) and restart the worker. See
[../platform/autopilot.md](../platform/autopilot.md).

## 3. Verify (all must pass before calling the VPS "done")

```bash
curl -s https://YOUR_DOMAIN/api/v1/health                                   # {"status":"ok",…}
docker compose -f docker-compose.yml ps                                      # every service healthy / running
docker compose -f docker-compose.yml exec ollama ollama ps                   # fast model (+ embedder) loaded
docker compose -f docker-compose.yml exec api python -m aentazo.cli doctor   # ends with "OK"
sudo ss -tlnp | grep -E ':(80|443|22)\b'                                    # only these are public
```

Then onboard one real provider site in the dashboard and run the SEO Content Team once. Approve it, and check that
the Publisher & Verifier reports the live URL as verified (Runs → the run → step "Publisher & Verifier"). Look at the
event log to confirm the real tool and model calls. `MODEL_PROVIDER=mock` is refused at startup in production.

## 4. Where things are

| What | Where |
| --- | --- |
| Logs | `docker compose -f docker-compose.yml logs -f api` · `… worker` · `… caddy` (JSON) · `journalctl -u aentazo` |
| Run, agent and brain history | Dashboard → Runs, Rooms, Brain, Settings → Audit log |
| Data | Neon (all records) · Docker volumes `aentazo_site` (uploaded images), `aentazo_artifacts`, `aentazo_backups` |
| Config | `/opt/aentazo/.env` (mode 600) · agent registry `config/` · prompts `prompts/` |

## 5. Backups and a tested restore

Neon's point-in-time restore is the primary backup: in the console, pick a moment and restore, or branch from it.
The VPS also keeps a daily second copy:

```bash
sudo bash scripts/vps/backup.sh            # pg_dump of Neon + uploaded images + artifacts → /opt/aentazo/data/backups (keeps 14)
# Offsite: run `rclone config` once, then set BACKUP_RCLONE_REMOTE=b2:aentazo-backups in .env
bash scripts/vps/restore-check.sh          # restores the newest dump into a throwaway local Postgres and checks row counts
```

To restore a dump into Neon (for example into a fresh Neon branch), stop the writers first:

```bash
docker compose -f docker-compose.yml stop api worker
gunzip -c data/backups/aentazo-YYYY-MM-DD-HHMM.dump.gz | \
  docker run --rm -i postgres:17-alpine pg_restore --no-owner --clean --if-exists -d "$DATABASE_URL_DIRECT"
docker compose -f docker-compose.yml start api worker
```

## 6. Update, rollback, model swap

```bash
bash scripts/vps/update.sh                 # backup → git pull → rebuild → migrate → health check
# Rollback: git checkout <previous tag/commit> && docker compose -f docker-compose.yml up -d --build
#           (restore Neon to the moment before the update if a migration changed data)
# Model swap: edit MODEL_WRITER / MODEL_FAST in .env, then
./scripts/vps/pull-models.sh && docker compose -f docker-compose.yml up -d api worker
```

## 7. GPU or hosted model later (config only)

Run Ollama on a GPU machine reachable over Tailscale. Then, in `.env`, remove `local-model` from `COMPOSE_PROFILES`
and set `OLLAMA_BASE_URL=http://100.x.y.z:11434`. Alternatively, set `MODEL_PROVIDER=openai_compat` with
`OPENAI_COMPAT_BASE_URL` and `OPENAI_COMPAT_API_KEY`. Agents ask for roles (fast / writer), never model names, so no
agent changes are needed.

## 8. Capacity on KVM 4 (planning estimates; measure with `scripts/bench_model.py`)

| Workload | Comfortable volume |
| --- | --- |
| Crawls, audits, keyword maps, lead scoring | thousands of pages or leads a day (limited by the network and rate limits, not the CPU) |
| Evidence-backed blog posts (7B writer) | roughly 60–120 a day, one at a time |
| Provider workspaces | 5–10 active providers; the writer model is the bottleneck |

Upgrade when the run queue is regularly more than 30 minutes behind, or when writer steps routinely take more than
20 minutes. Then either move to a KVM 8 (raise the Ollama values above) or add a GPU model host.
