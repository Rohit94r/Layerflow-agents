# Database: Neon

Aentazo stores everything in one Postgres database: workspaces, users, agents and their versions, workflows, runs
and their events, content, datasets (keyword map, page plan, audit, leads, your records), connections (secrets
encrypted), memory and skills, and the job queue. [Neon](https://neon.tech) runs that Postgres for you. It is
serverless, branchable and backed up continuously. The same database works for your local PC and the VPS.

## 1. Create the project

1. Sign up at neon.tech, then **New project**. Choose the region closest to your VPS (for India: AWS Asia
   Pacific, Singapore or Mumbai if offered) and Postgres 16 or 17.
2. Create a database named `aentazo`. The default `neondb` also works; the name is in the connection string.
3. Open **Connect** and copy two connection strings:
   - **Pooled** (host contains `-pooler`): the app uses it at run time.
   - **Direct** (the same without `-pooler`): used for migrations and backups.

They look like this:

```
postgresql://aentazo_owner:****@ep-cool-name-123456-pooler.ap-southeast-1.aws.neon.tech/aentazo?sslmode=require&channel_binding=require
```

## 2. Put them in the settings

| Where | File | Keys |
| --- | --- | --- |
| Your PC (`pnpm dev`) | `apps/api/.env` (the setup script asks for them) | `DATABASE_URL` = pooled, `DATABASE_URL_DIRECT` = direct |
| VPS (Docker) | `.env` at the repository root (`scripts/vps/install.sh` asks) | the same two keys |

Paste the strings as they are. The app converts them for its async driver (`asyncpg`): it turns `sslmode=require`
into SSL, drops `channel_binding`, and disables prepared-statement caching on `-pooler` hosts, which Neon's
PgBouncer requires. Quote the value in `.env` if you edit it by hand (`DATABASE_URL='postgresql://…'`).

## 3. Create the tables

```powershell
cd apps/api
.\.venv\Scripts\python -m aentazo.cli migrate      # uses DATABASE_URL_DIRECT when set
.\.venv\Scripts\python -m aentazo.cli bootstrap    # home workspace + your admin login
```

On the VPS the `api` container runs both on every start (idempotent).

## 4. Good to know

| Topic | What to do |
| --- | --- |
| **Free tier and scale-to-zero** | Neon suspends an idle compute and wakes it on the next query, with a cold start of about a second. The worker polls the job queue every `WORKER_POLL_INTERVAL_S` seconds (default 2), which keeps the compute awake while the worker runs. On the free tier set `WORKER_POLL_INTERVAL_S=15`. Jobs then start up to 15 s later, but you use fewer compute hours. On a paid plan keep 2. |
| **Connection limits** | Use the pooled string for the app (thousands of client connections through PgBouncer). The API and worker each keep a small pool. |
| **Branches for testing** | In Neon, **Branches → Create branch** gives an instant copy of the database. Point a second `.env` at it to try a change or a migration safely, then delete the branch. |
| **Backups** | Neon keeps point-in-time history (the window depends on your plan) and can restore to any second in that window from the console. That is the primary backup. `scripts/vps/backup.sh` adds a daily `pg_dump` copy (offsite with rclone if `BACKUP_RCLONE_REMOTE` is set), and `scripts/vps/restore-check.sh` proves the dump restores. |
| **Regions and latency** | Keep the VPS and the Neon project in the same region. Every API request and job step talks to the database. |
| **Local without Neon** | `DATABASE_URL=sqlite+aiosqlite:///./aentazo.db` works for offline development on one machine. The test suite always uses throwaway SQLite files. |
| **A local Postgres instead** | On the VPS: `COMPOSE_PROFILES=local-model,local-db`, set `POSTGRES_PASSWORD`, and `DATABASE_URL=postgresql://aentazo:<password>@postgres:5432/aentazo`. |

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `password authentication failed` | Copy the string again from Neon (**Connect**). Reset the role password there if needed. |
| `prepared statement … does not exist` | You are on a pooled host without the automatic fix: make sure the host contains `-pooler`, or use the direct string. |
| First request after a pause is slow | Neon was waking the compute (cold start). Expected on scale-to-zero. |
| `migrate` hangs or fails on the pooled host | Set `DATABASE_URL_DIRECT` to the direct string. Migrations prefer it. |
