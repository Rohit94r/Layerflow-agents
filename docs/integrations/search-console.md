# Google Search Console

Read-only. The SEO room uses your real queries, pages, clicks, impressions and positions to decide what to improve and
what to write next (Search Console Analyst, first step of the Topic Finder). Nothing is ever changed in Search Console.

## One-time Google Cloud setup (same project as Google sign-in)

1. APIs & Services → Library → enable **Google Search Console API**.
2. OAuth consent screen → add the scope `https://www.googleapis.com/auth/webmasters.readonly`. While the app is in
   *Testing*, add the Google accounts that will connect as test users.
3. Credentials → your OAuth client → add this **Authorized redirect URI**:
   `https://<your-app-domain>/api/v1/integrations/gsc/callback`
   (the domain is `APP_BASE_URL`; the sign-in URI `.../api/v1/auth/google/callback` stays as it is).

## Connect

Connections → Add connection → **Google Search Console** → *Connect with Google*. Sign in with the account that owns the
site in Search Console. The property that matches your website is filled in; change it if you own several. Press *Test*.

## What the team does with it

| Finding | Rule | Action |
| --- | --- | --- |
| Striking distance | average position 5–20, enough impressions | improve the page, add depth and links |
| Low CTR | position ≤ 10 and CTR under 60% of the usual curve | rewrite title and meta description |
| Content gap | impressions but position > 20 | write a new article (becomes a topic) |

All findings are saved in the **Search Console opportunities** table (Results tab and Excel). Without a connection the
step says so and the room still works from your website and news research.
