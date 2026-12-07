# WordPress sites and blogs

## Option A: no plugin (fastest)

Aentazo publishes straight into WordPress through its built-in REST API.

1. In WordPress: **Users → Profile → Application Passwords** → name it `Aentazo` → **Add**. Copy the password.
2. In Aentazo: **Connections → WordPress → Set up**:
   - Site URL `https://clientblog.com`, username and the application password
   - Post status: *Publish* or *Save as draft* (draft lets the client review in WordPress too)
   - **Test** checks the credentials against `/wp-json/wp/v2/users/me`.
3. In the SEO Room, pick this connection in **Publisher & Verifier → Customise**, or leave that setting empty to use
   every publishing connection.

Posts arrive with title, content, excerpt, tags and slug.

## Option B: the Aentazo Connector plugin (more features)

[`integrations/wordpress/aentazo-connector/`](../../integrations/wordpress/aentazo-connector/aentazo-connector.php)
is a single PHP file.

**Install:** zip the `aentazo-connector` folder, then in WP Admin go to Plugins → Add New → Upload → Activate.

**Configure:** Settings → Aentazo:

| Field | Value |
| --- | --- |
| Aentazo URL | `https://agents.yourcompany.com` |
| Server API key | key with `content:read` + `datasets:read` (stays on the server) |
| Assistant key (public) | key with **only** `assistant:chat` (it is visible in the page source) |
| Webhook secret | the same secret as the Aentazo **Webhook** connection |
| New posts | Publish / Draft / Pending review |

Then, in Aentazo, add a **Webhook** connection with the URL `https://clientblog.com/wp-json/aentazo/v1/publish` and
that same value as the signing secret.

What the plugin adds:

- **Idempotent publishing:** re-publishing updates the same post (matched by its Aentazo id).
- **SEO fields** written for Yoast, Rank Math and AIOSEO (title tag and meta description from the SEO agents).
- **Shortcodes** for any page or post:

```text
[aentazo_assistant dataset="products" title="Compare products"]
[aentazo_table dataset="products" fields="name,price,rating" sort="price:asc"]
[aentazo_posts limit="5" tag="admissions"]
```

`aentazo_table` and `aentazo_posts` render on the server (good for SEO) and are cached for 5–10 minutes.
