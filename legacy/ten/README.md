# Legacy: The Executive Narrative (TEN) newsroom

Aentazo started as an editorial engine for one publication, The Executive Narrative. That newsroom module still
works for the `ten` workspace, but it is **not** part of the Aentazo product (agents + harness for client websites).

## What moved here and why

| File | Why it moved |
| --- | --- |
| `docs/original-ten-plan.md` | The original single-site master plan. Superseded by the Aentazo harness (`docs/platform/harness.md`). |
| `docs/architecture-ten.html` | Architecture page of the newsroom engine only. |
| `docs/pitch-explainer.md` | Sales talk track written for the newsroom. |
| `docs/demo-script-ten.md` | The 10-minute newsroom demo (its Playwright test is `apps/web/tests/e2e/demo.spec.ts`). |

## What intentionally stays in place

The newsroom code still runs for the `ten` tenant and is covered by the original test suite, so moving it would
break running code for no gain. It stays where it is, clearly separated from the Aentazo agents:

| Path | Used by |
| --- | --- |
| `apps/api/app/agents/` (crawl, discovery, research, writer, editor, seo, critic, publisher, orchestrator, …) | newsroom jobs |
| `apps/api/app/adapters/`, `apps/api/app/routers/` (articles, feed, seo, publications, social) | newsroom API |
| `prompts/system`, `prompts/persona`, `prompts/style`, `prompts/categories`, `prompts/agents/{critic,discovery,editor,linkedin,research,seo,writer}.md` | newsroom agents (versioned prompts) |
| `templates/ten/`, `config/tenants/ten.json`, `config/sources/`, `evals/` | newsroom publishing, seed, sources and evaluation set |

The dashboard only shows the Newsroom menu for workspaces that have the `newsroom` module. A new Aentazo install
starts with the `aentazo` home workspace (`config/tenants/aentazo.json`, `TENANT_DEFAULT=aentazo`); set
`TENANT_DEFAULT=ten` only if you run The Executive Narrative itself.

## Removing it later

1. Confirm no workspace has the `newsroom` module (`SELECT slug, modules FROM tenants`).
2. Delete the paths above, the newsroom routers from `apps/api/app/main.py` and the Newsroom menu group in
   `apps/web/components/shell.tsx`.
3. Run the full test suite and drop the newsroom tests that no longer apply in the same commit.
