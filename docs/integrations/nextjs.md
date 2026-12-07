# Next.js sites

Setup takes about 10 minutes. Content stays in Aentazo: the site fetches it with ISR caching, and Aentazo pings the
site to refresh the moment something is published. The SEO Applier can also open pull requests with metadata
changes for the site's pages (GitHub connection, always after a human approves the diff).

## 1. In Aentazo (the provider's workspace)

1. **Developers → API keys → New key**: name it `website`, scopes `content:read` + `datasets:read`. Copy the secret.
2. **Connections → Next.js site → Set up**:
   - Receiver URL: `https://clientsite.com/api/aentazo`
   - Signing secret: any long random string (save it: the site needs the same value)
   - Public site URL: `https://clientsite.com` · Post path: `/blog` (used to build live links for verification)
   - **Test**: it fails until step 2 is deployed, then shows OK.
3. In the SEO Room, open **Publisher & Verifier → Customise** and pick this connection, or leave the setting empty
   to publish to every publishing connection.

## 2. In the client's Next.js project

```bash
# .env.local (and the hosting provider's env settings)
AENTAZO_API_URL=https://agents.yourcompany.com
AENTAZO_API_KEY=lf_pk_xxxxxxxx
AENTAZO_WEBHOOK_SECRET=the-same-secret-as-the-connection
```

Copy these files from [`integrations/nextjs/`](../../integrations/nextjs/):

| File | Purpose |
| --- | --- |
| `lib/aentazo.ts` | `getPosts()`, `getPost(slug)`, `getRecords(dataset)`, `getRecord()`, `askAssistant()`. Server-side, cached for 5 minutes |
| `app/api/aentazo/route.ts` | Verifies `X-Aentazo-Signature` and revalidates pages on publish (adjust the post path inside) |

Use them in any server component:

```tsx
import { getPost, getPosts } from "@/lib/aentazo";

const { items: posts } = await getPosts({ limit: 10 });
const post = await getPost(params.slug); // post.seo has title_tag, meta_description, json_ld (from the SEO agents)
```

## 3. How publishing flows

```
SEO Content Team run → quality gate passes → you approve → Publisher & Verifier
   → POST https://clientsite.com/api/aentazo (signed) → revalidatePath() → the next request renders the new post
   → Live Checker fetches the live URL and compares title, meta, canonical, Open Graph, JSON-LD and the image
```

No database on the client side, no rebuilds and no redeploys.

## Variant: store posts in the site's own database

If the site has its own CMS or database, handle the webhook payload yourself. `event.content` contains the full post
(`body_html`, `body_markdown`, `seo`, `tags`, images). See [webhook.md](./webhook.md).
