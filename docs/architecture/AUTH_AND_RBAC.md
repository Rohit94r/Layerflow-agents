# Authentication and workspace authorization

Browser session cookies remain HTTP-only; the CSRF token uses the existing double-submit cookie/header. Session rows carry `active_tenant_id`. For every non-public request, `current_principal()` verifies session expiry, user active state, CSRF on mutations, active membership and tenant status. Forwarded client IP is only used when the peer IP belongs to configured `TRUSTED_PROXY_CIDRS`.

Setup uses a singleton `platform_installation` row to coordinate first setup across API instances. The setup transaction creates the initial TEN owner membership and gives that first user the separate `operator` platform role. Operator routes create tenants, invite a tenant owner and suspend/restore tenant status.

Invitations store a hash of a random one-time token and expire after seven days. Acceptance checks exact invited email and existing-user password before attaching an existing identity. Login accepts optional `tenant_slug`; duplicate email/password matches return workspace choices. Workspace switching only updates the session after membership is rechecked.

Key modules: `apps/api/app/routers/auth.py`, `apps/api/app/routers/tenancy.py`, `apps/api/app/core/deps.py`, `apps/api/app/core/security.py`, `apps/web/app/(auth)/login/page.tsx`, `apps/web/components/shell.tsx`.
