"""Mocked public community feed for the intent-signal scanner tests (test fixtures only, never product data).

  community.example.com   /feed.xml an RSS feed of public posts: two with buying intent, one that only mentions the keyword,
                          one without any match, and one duplicate link with a tracking parameter
"""

from __future__ import annotations

import httpx

COMMUNITY = "https://community.example.com"

FEED = f"""<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Community</title>
<item><title>Looking for a CRM, any suggestions?</title><link>{COMMUNITY}/p/101</link>
<description>We are a small agency and need a CRM for our sales team. Can anyone recommend one?</description></item>
<item><title>Alternative to our old CRM tool</title><link>{COMMUNITY}/p/102</link>
<description>Our contract ends soon and we are shopping around.</description></item>
<item><title>CRM release notes for March</title><link>{COMMUNITY}/p/103</link>
<description>A new CRM version shipped with bug fixes.</description></item>
<item><title>Weekend hiking photos</title><link>{COMMUNITY}/p/104</link>
<description>Pictures from the trail, anyone going next week?</description></item>
<item><title>Looking for a CRM, any suggestions? (repost)</title><link>{COMMUNITY}/p/101?utm_source=rss</link>
<description>Same post with a tracking link.</description></item>
</channel></rss>"""


def route(request: httpx.Request) -> httpx.Response | None:
    if request.url.host != "community.example.com":
        return None
    if request.url.path == "/feed.xml":
        return httpx.Response(200, text=FEED, headers={"content-type": "application/rss+xml"})
    return httpx.Response(404, text="Not found")
