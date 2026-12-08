"""Pure helpers of the scraper and image rooms, and the fetcher's header-only probe (HEAD, then a 1-byte ranged GET)."""

from __future__ import annotations

import httpx

from aentazo.scraper import posts
from aentazo.scraper import text as T
from aentazo.services.fetcher import Fetcher
from tests.conftest import public_resolver


def test_prices_fingerprints_and_diffs():
    lines = ["Now only ₹1,999.00 (was Rs. 2,499)", "Pay 19.99 USD or $20", "Order #12345 shipped"]
    assert T.prices(lines) == ["INR 1999", "INR 2499", "USD 19.99", "USD 20"], "only numbers with a currency count"
    assert T.fingerprint(["A", "b"]) == T.fingerprint(["a", "B"]) != T.fingerprint(["a"])
    d = T.diff_lines(["one", "two"], ["one", "three"])
    assert d["added"] == ["three"] and d["removed"] == ["two"] and d["change_pct"] == 50.0
    assert T.unpack_lines(T.pack_lines(["é", "x"])) == ["é", "x"] and T.unpack_lines("garbage") is None
    assert T.diff_sets(["a", "b"], ["b", "c"]) == (["c"], ["a"])


def test_grounded_values_must_be_on_the_page():
    page = "Fees: 2,50,000 per year. Exams: JEE Main, MHT-CET"
    assert T.grounded(250000, page) and T.grounded(["JEE Main"], page) and not T.grounded(300000, page) and not T.grounded(["NEET"], page)


def test_topic_and_post_helpers():
    assert posts.clean_topic("Winter Guide | Rival", "blog.rival.example.com") == "winter guide"
    assert posts.clean_topic("Pune - best colleges", "blog.rival.example.com") == "pune - best colleges"
    assert posts.slug_title("https://x.example.com/blog/hostel-fees-explained/") == "Hostel fees explained"
    assert posts.looks_like_feed("https://x.example.com/feed/") and not posts.looks_like_feed("https://x.example.com/blog")
    assert posts.is_post_url("https://x.example.com/blog/a-post", []) and not posts.is_post_url("https://x.example.com/pricing", [])


async def test_probe_falls_back_to_a_ranged_get_when_head_is_refused():
    calls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.method)
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        if req.method == "HEAD":
            return httpx.Response(405)
        return httpx.Response(206, content=b"x", headers={"content-range": "bytes 0-0/123456", "content-type": "image/png"})

    async with Fetcher(transport=httpx.MockTransport(handler), resolver=public_resolver, min_interval_s=0) as f:
        res = await f.probe("https://img.example.com/a.png")
        assert res["bytes"] == 123456 and res["content_type"] == "image/png" and res["status"] == 206
        assert calls[-2:] == ["HEAD", "GET"]
        blocked = await Fetcher(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="User-agent: *\nDisallow: /")),
                                resolver=public_resolver, min_interval_s=0).probe("https://img.example.com/a.png")
        assert blocked["blocked_by_robots"] is True
