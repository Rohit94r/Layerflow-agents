"""draft_polish: invisible characters and AI filler go, numbers and structure stay, emoji/script joiners are kept."""

from __future__ import annotations

from aentazo.platform.flow import FlowItem
from aentazo.seo.polish import polish, strip_invisible
from tests.harness_helpers import agent_call, run_agent


def test_filler_swaps_keep_numbers_and_capitalise_sentence_starts():
    out, changes = polish("In conclusion, we delve into B.Tech fees of 180000. Moreover, it's worth noting that 87% placed.\n\n## Furthermore, fees")
    assert out == "We explore B.Tech fees of 180000. Notably, 87% placed.\n\n## Fees"
    assert "delve-into" in changes and "180000" in out and "87%" in out


def test_invisible_characters_removed_but_joiners_kept_where_real():
    assert strip_invisible("fees​ of 180000﻿")[0] == "fees of 180000"
    assert strip_invisible("क्‍ष")[0] == "क्‍ष", "a joiner inside a script is orthographic"
    assert strip_invisible("a‍b")[0] == "ab"
    assert strip_invisible("\U0001F468‍\U0001F469")[0] == "\U0001F468‍\U0001F469", "emoji sequences stay whole"


async def test_agent_cleans_the_article_and_counts(tenant):
    item = FlowItem(title="Cutting-edge fees", formats={"article": "# T\n\nLet's dive into fees​ of 180000.\n"})
    clean = FlowItem(title="ok", formats={"article": "# T\n\nPlain text with 12 figures.\n"})
    async with agent_call(tenant, "draft_polish", config={}) as call:
        out = await run_agent(call, [item, clean])
    assert "180000" in out[0].formats["article"] and "​" not in out[0].formats["article"] and "dive" not in out[0].formats["article"]
    assert out[0].data["polish"]["invisible"] == 1 and "polish" not in out[1].data
    assert call.shared["polish"]["articles_changed"] == 1
