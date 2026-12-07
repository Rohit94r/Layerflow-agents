# Run the dashboard without a backend (demo mode)

Use this to **show LayerFlow from any laptop** (e.g. a MacBook that can't run models) or to host a public demo. No Python, no database and no model are needed. The dashboard runs on built-in sample data for three clients:

| Workspace | What it shows |
| --- | --- |
| **MarketPulse News** | 7 agents (scraper → persona rewriter → multi-format → SEO → quality → auto-post), live pipeline runs, multi-format content |
| **CollegeCompass** | College dataset (sample data), data-collector pipelines, real-time comparison assistant |
| **The Executive Narrative** | The original newsroom module (feed, studio, review, SEO, calendar, social) |

Clicks work: creating agents, editing pipelines, **Run now** (steps animate), approving content and chatting with the assistant. Changes live in memory and reset on reload. Nothing is sent anywhere.

**No setup needed on Vercel/Netlify:** a production build with no `API_INTERNAL_URL` now opens straight into demo mode. You do not need to add `NEXT_PUBLIC_DEMO_MODE=true` or host a model/API. Set `NEXT_PUBLIC_DEMO_MODE=false` only when you want to connect a real backend.

## On a Mac (first time)

```bash
# 1. Tools (skip what you already have)
xcode-select --install                    # git
brew install node@22 && npm i -g pnpm@10  # or download Node 22 LTS from nodejs.org

# 2. Code
git clone https://github.com/Rohit94r/Layerflow-agents.git
cd Layerflow-agents/apps/web
pnpm install

# 3. Run in demo mode
NEXT_PUBLIC_DEMO_MODE=true pnpm dev
# open http://localhost:3000
```

Or run `pnpm dev` without the variable and click **Explore the live demo** on the login page. That sets demo mode in the browser; **Exit demo** in the top banner turns it off.

For a faster, production-like demo:

```bash
NEXT_PUBLIC_DEMO_MODE=true pnpm build && pnpm start
```

## Host a public demo (Vercel / Netlify)

Import the repo and set **Root Directory = `apps/web`** on Vercel (framework *Next.js*, install command `pnpm install`). No environment variables are required: the deployed dashboard detects that no API is configured and shows the sample data at `/`. The demo never calls an API, so no backend URL or model is needed.

A root-level `vercel.json` is included for projects imported from the repository root; it builds `apps/web` and serves `apps/web/.next`. If you set Root Directory in the dashboard, that setting takes precedence.

If you see **“Couldn't load this — The page could not be found”**:

1. Open the site root (`https://your-project.vercel.app/`), not `/api/...` or an old nested link.
2. In Vercel → Settings → Build and Deployment, set **Root Directory** to `apps/web` and redeploy.
3. Make sure the deployment is not trying to use the API. Demo mode is automatic when `API_INTERNAL_URL` is unset; `NEXT_PUBLIC_DEMO_MODE=true` also forces it.

## Switching to the real backend

Set `NEXT_PUBLIC_DEMO_MODE=false` and `API_INTERNAL_URL=https://your-api-host` on the web deployment, and run the API (see [local-dev.md](./local-dev.md)) or use the VPS deployment. The same screens then show real data instead of samples. In `pnpm dev` the real backend on `http://localhost:8000` is still the default; use `NEXT_PUBLIC_DEMO_MODE=true pnpm dev` to force the demo locally.
