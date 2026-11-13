# Incident response runbook

## Suspected cross-tenant access

1. Disable customer write access at the reverse proxy or suspend the affected workspace via the platform operator route.
2. Preserve API, worker, proxy and database audit/job logs. Do not copy secrets into tickets.
3. Identify request/session, tenant IDs, object IDs, job payload and any outbound adapter calls. Revoke sessions and connector credentials that may be exposed.
4. Check whether worker ownership preflight ran and whether the external destination accepted a side effect.
5. Restore service only after the isolation test covering the specific path passes and the affected customer is notified under the company incident policy.

## Database or VPS failure

Use `BACKUP_RESTORE.md`; restore to an isolated instance first, verify schema revision and tenant sample records, then route traffic. Keep the failed source intact for forensics where practical.

## Model/worker outage

Check `/api/v1/health`, worker heartbeat, queue oldest age, model provider health and disk usage. Pause intake if queued work exceeds the configured per-tenant cap. Retry only idempotent failed jobs after checking publication state.

This runbook is operational guidance; alert routing, central log retention and incident ownership are deployment-specific and still need configuration.
