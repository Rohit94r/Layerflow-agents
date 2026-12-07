"""Mocked GitHub REST API for the SEO Applier's code patch tests (repo.read / repo.patch through a REST API
connection to https://api.github.com). GITHUB_CALLS records every request so tests can prove nothing was applied
before approval."""

from __future__ import annotations

import base64
import json

import httpx

REPO = "acme/site"
PAGE_PATH = "app/blog/btech-colleges-in-pune/page.tsx"
PAGE_SOURCE = """import Article from "@/components/article";

export const metadata = {
  title: "Old title",
  description: "Old description",
};

export default function Page() {
  return <Article slug="btech-colleges-in-pune" />;
}
"""
GITHUB_CALLS: list[httpx.Request] = []


def _json(data, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=data)


def route(request: httpx.Request) -> httpx.Response | None:
    if request.url.host != "api.github.com":
        return None
    GITHUB_CALLS.append(request)
    path, method = request.url.path, request.method
    prefix = f"/repos/{REPO}"
    if method == "GET" and path == f"{prefix}/contents/{PAGE_PATH}":
        return _json({"path": PAGE_PATH, "sha": "blob-sha-1", "encoding": "base64",
                      "content": base64.b64encode(PAGE_SOURCE.encode("utf-8")).decode("ascii")})
    if method == "GET" and path.startswith(f"{prefix}/contents/"):
        return _json({"message": "Not Found"}, 404)
    if method == "GET" and path == f"{prefix}/git/ref/heads/main":
        return _json({"ref": "refs/heads/main", "object": {"sha": "base-commit-sha", "type": "commit"}})
    if method == "POST" and path == f"{prefix}/git/refs":
        body = json.loads(request.content or b"{}")
        return _json({"ref": body.get("ref"), "object": {"sha": body.get("sha")}}, 201)
    if method == "PUT" and path.startswith(f"{prefix}/contents/"):
        return _json({"content": {"path": path.split("/contents/", 1)[1]}, "commit": {"sha": "new-commit-sha"}})
    if method == "POST" and path == f"{prefix}/pulls":
        return _json({"number": 7, "html_url": f"https://github.com/{REPO}/pull/7"}, 201)
    return _json({"message": "Not Found"}, 404)


def calls(method: str, fragment: str) -> list[httpx.Request]:
    return [r for r in GITHUB_CALLS if r.method == method and fragment in r.url.path]
