"""Social Post Writer (@self): a LinkedIn post, an X thread, a Facebook post and a newsletter blurb per article, grounded in
the article's own text only.

Articles = run items that carry a content id (the articles of this run, once they are live), else the newest published articles
(`max_items`). An article that is not published yet is never shared.
The writer model proposes the posts; rules check them: every number must appear in the article, lengths fit each platform,
the X posts are at most 280 characters. A model answer that breaks a rule, or no model, gives the rules version (the title and
the article's first sentences). The posts are saved as variants of the same content item (content.variants); the next step
(social_dispatch) shares them after approval. item.data = {content_id, title, url, posts {format: text}, source}."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field

from aentazo.harness.budgets import BudgetExceeded
from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem
from aentazo.queue.jobs import JobError
from aentazo.services.text import numbers_in

DEFAULT_FORMATS = ("linkedin_post", "x_thread", "facebook_post", "newsletter")
LIMITS = {"linkedin_post": 3000, "facebook_post": 2000, "newsletter": 900}
X_MAX = 280


class SocialPosts(BaseModel):
    linkedin_post: str = Field(min_length=40, max_length=3000)
    x_thread: list[str] = Field(min_length=1, max_length=8)
    facebook_post: str = Field(min_length=30, max_length=2000)
    newsletter: str = Field(min_length=30, max_length=900)


def _plain(text: str) -> str:
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text or "")
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"(?m)^#+\s*", "", t)
    t = re.sub(r"[*_`>|]", "", t)
    return re.sub(r"\s+", " ", t).strip()


def sentences(text: str, n: int) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", _plain(text)) if len(s.strip()) > 20][:n]


def _cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0].rstrip(",;:")
    return cut + "…"


def rules_posts(title: str, text: str, url: str | None, tags: list[str]) -> dict[str, str]:
    """Posts built from the article's own title and first sentences: always grounded, never invented."""
    lead = sentences(text, 4)
    link = f"\n\n{url}" if url else ""
    tag = (" " + " ".join(tags[:3])) if tags else ""
    linkedin = _cut(title + "\n\n" + "\n\n".join(lead[:3]), LIMITS["linkedin_post"] - len(link) - len(tag)) + link + tag
    tweets = [_cut(title, X_MAX)] + [_cut(s, X_MAX) for s in lead[:2]]
    if url:
        tweets.append(_cut(f"Read the full article: {url}", X_MAX))
    facebook = _cut(title + ". " + " ".join(lead[:2]), 800) + link
    newsletter = _cut(" ".join(lead[:2]) or title, 600)
    return {"linkedin_post": linkedin, "x_thread": "\n\n".join(tweets), "facebook_post": facebook, "newsletter": newsletter}


def problems_of(p: SocialPosts, allowed: set[str]) -> list[str]:
    out = []
    every = " ".join([p.linkedin_post, p.facebook_post, p.newsletter, *p.x_thread])
    extra = numbers_in(every) - allowed
    if extra:
        out.append(f"use only numbers from the article, not {', '.join(sorted(extra))}")
    long = [i + 1 for i, t in enumerate(p.x_thread) if len(t) > X_MAX]
    if long:
        out.append(f"X posts {', '.join(map(str, long))} are longer than {X_MAX} characters")
    return out


def live_url(rec: dict[str, Any]) -> str | None:
    return next((p.get("url") for p in rec.get("publications") or [] if isinstance(p, dict) and p.get("status") == "published" and p.get("url")),
                None) or rec.get("source_url")


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    limit = max(1, int(call.setting("max_items", 3)))
    formats = [f for f in (call.setting("formats", list(DEFAULT_FORMATS)) or []) if f in DEFAULT_FORMATS] or list(DEFAULT_FORMATS)
    tags = [t if str(t).startswith("#") else f"#{t}" for t in (str(x).strip() for x in call.setting("hashtags", []) or []) if t]
    wanted = [str(it.content_id or it.data.get("content_id") or "") for it in items]
    wanted = [w for w in wanted if w]
    if wanted:
        everything = {c["id"]: c for c in await call.tool("content.list", summary=lambda r: {"items": len(r)}, limit=1000, with_text=True)}
        articles = [everything[w] for w in dict.fromkeys(wanted) if w in everything and everything[w].get("status") == "published"][:limit]
    else:
        articles = await call.tool("content.list", summary=lambda r: {"items": len(r)}, status="published", limit=limit, with_text=True)
    if not articles:
        call.notes.append("No published article to write social posts for yet")
        await call.log("No articles to repurpose", "warn")
        return []

    system = await call.system_prompt() if call.manifest.uses_model else ""
    out: list[FlowItem] = []
    by_model = 0
    for rec in articles:
        await call.check_cancel()
        text = str(rec.get("text") or "")
        title = str(rec.get("title") or rec.get("slug") or "")
        if not text.strip():
            await call.log(f"'{title[:60]}' has no text: skipped", "warn")
            continue
        url = live_url(rec)
        posts, source = rules_posts(title, text, url, tags), "rules"
        if call.manifest.uses_model:
            allowed = numbers_in(f"{title} {text} {url or ''}")
            try:
                p = await call.model(task="seo_social_posts", schema=SocialPosts, system=system,
                                     validate=lambda p, allowed=allowed: problems_of(p, allowed),
                                     context={"title": title, "text": text[:4000], "url": url},
                                     prompt=(f"ARTICLE TITLE: {title}\nARTICLE LINK: {url or '(none yet)'}\n"
                                             + (f"HASHTAGS TO USE: {' '.join(tags)}\n" if tags else "")
                                             + "\nARTICLE TEXT\n" + _plain(text)[:6000] + "\n\nWrite the four posts."))
                posts = {"linkedin_post": p.linkedin_post.strip(), "x_thread": "\n\n".join(t.strip() for t in p.x_thread if t.strip()),
                         "facebook_post": p.facebook_post.strip(), "newsletter": p.newsletter.strip()}
                source = "model"
                by_model += 1
            except BudgetExceeded:
                raise
            except (JobError, ValueError) as exc:
                await call.log(f"'{title[:60]}': posts built from the article itself ({str(exc)[:120]})", "warn")
        posts = {f: posts[f] for f in formats}
        await call.tool("content.variants", summary=lambda r: {"saved": r}, content_id=rec["id"],
                        variants=[{"format": f, "body": body, "title": title} for f, body in posts.items()])
        out.append(FlowItem(title=title, url=url, summary=posts.get("newsletter") or next(iter(posts.values())), content_id=rec["id"],
                            data={"content_id": rec["id"], "title": title, "url": url, "posts": posts, "source": source}))
    await call.log(f"Social posts written for {len(out)} article(s) ({by_model} by the model, {len(out) - by_model} from the article itself)")
    return out
