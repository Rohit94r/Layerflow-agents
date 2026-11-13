# Tenant and workspace model

`Tenant` is the workspace boundary. `TenantMembership` grants one user a workspace role; `Session.active_tenant_id` selects the current workspace. `current_principal()` resolves the session and checks that the tenant is active and membership remains active on every API request. The browser never supplies the authoritative tenant ID for data queries; it can request a workspace switch, which is validated against membership.

## Roles

`owner`, `admin`, `editor`, `reviewer`, and `viewer` are tenant roles on membership rows. Platform operator access is a separate `User.platform_role`. Most endpoints continue to enforce existing role sets. Review publication policy and role permission matrix need a separate product security review before inviting customer admins.

## Transitional identity constraint

The legacy user table keeps `tenant_id` and a tenant-scoped email uniqueness constraint. Invitation acceptance may attach an existing authenticated-by-password user to another tenant. New duplicate user rows across tenants remain representable; login returns `workspace_required` if more than one password-matching identity exists and the UI asks for a tenant slug. A global identity table is the long-term model before SSO or broader customer onboarding.

## Tenant data access rules

1. Derive tenant from `Principal` or the persisted job, never a request/body/model-supplied tenant field.
2. Use tenant predicates for lists and `owned()` for direct object access.
3. Verify every parent relationship has the same tenant before mutations or side effects.
4. Key caches, exports, files and connector state by tenant ID.
5. Keep DB RLS/composite tenant foreign keys as defense in depth; these are not yet implemented.

Evidence: `apps/api/app/models/tenancy.py`, `apps/api/app/core/deps.py`, `apps/api/app/routers/auth.py`, `apps/api/app/routers/tenancy.py`, `apps/api/alembic/versions/0003_multitenant_foundation.py`.
