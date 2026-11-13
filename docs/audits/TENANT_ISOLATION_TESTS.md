# Tenant isolation test plan and evidence

## Automated evidence present

Run with `cd apps/api && python3 -m pytest`.

| Boundary | Test | Result |
| --- | --- | --- |
| Tenant article list | `apps/api/tests/test_tenant_isolation.py::test_tenant_article_is_not_listed_or_read_by_other_workspace` | Second workspace article is excluded from TEN list. |
| Article direct read | Same test | Cross-tenant article ID returns 404. |
| Search | Same test | Cross-tenant article does not appear in article search. |
| Job to article owner | `apps/api/tests/test_tenant_isolation.py::test_worker_rejects_cross_tenant_article_job_before_handler` | Malformed research job is marked failed before `_handle`. |
| Job to publication/social/source owner | `apps/api/tests/test_tenant_isolation.py::test_worker_rejects_cross_tenant_connector_references` | Publish, distribute, social generation and source discovery reference mismatches fail pre-dispatch. |
| Membership/invitation/switch | `apps/api/tests/test_tenant_isolation.py::test_invited_user_can_switch_workspace_and_invitation_is_one_time` | Existing identity accepts target-workspace invite; token replay fails; role follows membership; workspace switch succeeds. |
| Duplicate email | Same test | Two password-matching identities return `workspace_required`. |
| Platform operator | Same test | Non-operator is denied; operator can invite owner and suspend tenant. |
| Suspended tenant | Same test | Suspended workspace disappears from available workspaces and cannot be selected. |
| Queue fairness | `apps/api/tests/test_queue_state.py::test_queue_claim_prefers_workspace_with_less_running_work` | Claim favors tenant with fewer running jobs. |
| Queue quota | `apps/api/tests/test_queue_state.py::test_queue_quota_is_enforced_from_tenant_settings` | Admission rejects work above tenant active-job cap. |
| URL restrictions | `apps/api/tests/test_egress.py` | Rejects file scheme, localhost, metadata IP, embedded credentials and `.internal` host. |
| Legacy migration | `apps/api/tests/test_migrations.py::test_multitenant_migration_backfills_existing_ten_workspace` | TEN owner, session context and platform operator are backfilled. |

## Required before production second-tenant release

Current automated tests are a starting slice and do **not** prove full tenant isolation. Add tenant A/B negative tests for:

- Topic, source, feed item, article version, research pack, publication, social post, prompt version, tenant settings, audit events and model runs.
- Mutations and exports, including publish/update/unpublish and social distribution; confirm no external adapter call happens on mismatch.
- Job event, job detail, retry, cancellation, SSE and polling paths.
- Integration secret reads/writes, OAuth state/tokens, connector URL and destinations.
- File output, artifacts, static publishing, cache keys and any object storage paths.
- Duplicate email memberships, login selection, workspace switching, removed member, suspended workspace and invitation expiry/replay/email mismatch.
- Malformed publish job, distribution job, social generation job, discovery source job, mismatched persisted job identity and dangling entity cases. Current cases cover cross-tenant references but do not yet assert adapter mocks were never called or assert every entity's database state is unchanged.
- PostgreSQL RLS/composite constraints if adopted, and migrations with representative TEN production-shaped data.

Tests should assert both response/data isolation and absence of side effects. A test that only observes a 404 does not prove no external publish occurred.
