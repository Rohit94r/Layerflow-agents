# Which VPS to buy for LayerFlow (budget: ~₹25,000/year)

Short answer: **buy Hostinger KVM 4 — 4 vCPU / 16 GB RAM / 200 GB NVMe — on a 12-month term**, choose **plain Ubuntu 24.04** (no cPanel/Plesk), then run the one-command installer followed by the 16 GB tuning script below.

Why not the other plans:

| Option you saw | Verdict | Reason |
| --- | --- | --- |
| GoDaddy 1–2 vCPU / 2–4 GB | ❌ | 2 GB is not enough for Postgres + API + worker + Ollama; 3-year lock-in; cPanel costs more RAM/money |
| GoDaddy 4 vCPU / 8–16 GB | ❌ | ₹2,699–3,299/mo (₹32k–40k/year) and a 3-year commitment — over budget |
| Hostinger KVM 1 / KVM 2 (4/8 GB) | ⚠️ | Fine only if you switch to a paid API model (`MODEL_PROVIDER=openai_compat`). With local models they will OOM. |
| **Hostinger KVM 4 (4 vCPU / 16 GB)** | ✅ **buy this** | ~₹13,188 + GST for 12 months. Enough RAM for the whole stack + local models, 4 cores keep inference usable, free weekly backups/snapshots, in-place upgrades to KVM 8. |
| Hostinger KVM 8 (8 vCPU / 32 GB) | 🔼 stretch | This is the repo's "perfect/default" target — all 48 agents, 7B writer warm, ~150–300 articles/day. ~₹26,388 + GST for 12 months, renews at ₹4,399/mo. Choose it instead if ~₹31k first year is acceptable. |
| Network Solutions / Bluehost NVMe 16 (8 vCPU / 16 GB) | ❌ | ₹25,392/year, *infrastructure-only* support, no backups included, still only 16 GB RAM. The bottleneck is RAM, not cores — KVM 4 gives the same 16 GB for about half the price. |

> Prices are promotional and change; check the cart before paying. Set a calendar reminder before renewal — Hostinger KVM 4 renews at ₹2,399/mo (₹28,788/year). If you intend to keep it for 2 years, the 24-month prepay is ₹26,376 total (₹13,188/year) and is better value, but it is a 2-year commitment.

## What actually needs the RAM

The stack is Postgres + FastAPI + Python worker + Next.js + Caddy + Ollama (all in Docker), plus local models kept warm so the website assistant answers instantly:

- 3B chat model ≈ 2.5 GB · 7B writer ≈ 5.5 GB · embedder ≈ 0.3 GB
- On 32 GB (KVM 8) everything stays loaded with the defaults: ~9 GB models + ~6 GB services, ~17 GB free.
- On 16 GB (KVM 4) we cap Ollama at 10 GB and keep **3B + embed** warm (about 3 GB), leaving comfortable headroom. All agents still run; long-form prose is a bit weaker than the 7B writer. If you prefer quality over speed, re-run the tuning script with `--7b` (caps raised to 12 GB).

## 1. Before you buy / configure

1. Pick **Hostinger KVM 4**, **12 months**, India or the region closest to your users.
2. OS template: **Ubuntu 24.04 (plain)**. Skip cPanel/Plesk — you deploy with Docker and they waste RAM.
3. Point a domain's `A` record at the VPS IP (`agents.yourdomain.com`). Caddy gets HTTPS automatically.
4. Keep an SSH key; the installer opens ports 22/80/443 only.

## 2. Install (about 30 minutes)

```bash
ssh root@<VPS IP>
git clone https://github.com/Rohit94r/Layerflow-agents.git /opt/layerflow
cd /opt/layerflow
sudo bash scripts/vps/install.sh
```

The script asks for the domain, admin email and admin password once. It sets up the firewall, 8 GB swap, Docker, `.env`, all services, systemd start-on-boot and a daily 02:00 backup.

Then apply the 16 GB profile:

```bash
cd /opt/layerflow
sudo bash scripts/vps/tune-16gb.sh          # 3B writer (recommended)
# sudo bash scripts/vps/tune-16gb.sh --7b   # better prose, slower, ~12 GB Ollama cap
```

It backs up `.env`, lowers the Postgres/API/worker/Ollama caps, pulls the models and recreates the containers.

## 3. Verify end to end

```bash
cd /opt/layerflow
docker compose -f docker-compose.yml ps                  # all services running/healthy
curl -s https://agents.yourdomain.com/api/v1/health      # database, model, worker all ok
docker compose -f docker-compose.yml exec ollama ollama ps
docker compose -f docker-compose.yml exec api python /srv/layerflow/scripts/bench_model.py
```

Then in the dashboard: **Clients → New client** → pick starter agents → set real sources/persona → **Test** each agent → add a connection (Next.js / WordPress / webhook) → **Pipelines → Run now** → watch **Runs** → approve content → publish.

## 4. Day-2 operations

Same as the [KVM 8 runbook](vps-hostinger-kvm8.md): `bash scripts/vps/update.sh` for code updates, `bash scripts/backup.sh` for a manual backup, `bash scripts/restore_check.sh` to test a restore, `docker compose -f docker-compose.yml logs -f worker` for pipeline logs.

## 5. When to upgrade

Upgrade in place from Hostinger's panel (no code changes) if: the run queue is regularly more than 30 minutes behind, chat replies take over 15 seconds, or you want the 7B writer plus several concurrent clients. On KVM 8 simply stop using the tuned profile: restore the original `.env` backup (or re-run `install.sh` on a fresh clone) so `OLLAMA_MEM_LIMIT=20g` and `MODEL_WRITER=qwen2.5:7b-instruct` are back.
