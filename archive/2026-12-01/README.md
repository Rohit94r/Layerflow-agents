# Archive 2026-12-01 (staged deletions)

Files moved out of the product during the Aentazo rebuild. They are kept for one release so nothing is lost while
the new setup is verified, then deleted in a later commit (procedure: grep references → move here → full test
suite green → delete).

| File | Reason |
| --- | --- |
| `frontend-demo.md` | Described the browser-only demo mode, which was removed: the dashboard only shows real data now. |
| `vps-hostinger-kvm8.md` | The KVM 8 deploy guide. Replaced by `docs/setup/vps-kvm4.md` (the guide notes the KVM 8 values too). |

Also removed from the product in this rebuild (no copy kept, nothing referenced them any more):

- `apps/web/lib/demo/**` (in-memory demo backend, fictional fixtures) and `apps/web/public/demo/*.svg`
- the `seed-demo-platform` CLI command; its fictional workspaces now live only as a test fixture
  (`apps/api/tests/legacy_demo_seed.py`) for the blueprint installer test
