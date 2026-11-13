# Phase 1 threat model

## Protected assets

Tenant editorial records, sources, drafts, publication destinations, connector secrets, account sessions, model prompts/results, generated files and platform administration.

## Trust boundaries

- Browser/API: authenticated session plus CSRF; workspace is selected from server-side session and membership.
- API/database: application tenant predicates are primary isolation; current PostgreSQL RLS and composite tenant FKs are absent.
- Queue/worker: job payloads are untrusted identifiers; worker validates persisted job and referenced record ownership before handling.
- Tenant configured destination: outbound HTTP can expose credentials or reach internal services if URL policy is bypassed; public DNS checks and non-following redirects reduce but do not eliminate rebinding.
- Reverse proxy: forwarded IP headers are untrusted unless the direct peer is an explicitly trusted CIDR.
- Model provider: generated text is untrusted content; existing deterministic orchestration and human approval gate constrain publish actions.

## Highest residual risks

1. Incomplete isolation coverage and lack of DB-enforced tenant consistency.
2. DNS check and socket connection are not pinned; deployment egress filtering is required.
3. Legacy TEN environment connector fallback remains during migration; new tenants are denied this fallback.
4. Missing verified production backup restoration and repeatable staging deployment.
5. No global identity model for duplicate email identities; workspace prompt resolves ambiguity but is not SSO-grade identity management.

Evidence/tests: `apps/api/app/core/deps.py`, `apps/api/app/worker.py`, `apps/api/app/services/egress.py`, `apps/api/tests/test_tenant_isolation.py`, `apps/api/tests/test_egress.py`.
