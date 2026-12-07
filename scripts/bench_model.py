"""Measure real model speed on this machine: a short outreach-style email and a longer article section.

    python scripts/bench_model.py                                  # MODEL_WRITER from settings, 3 runs
    python scripts/bench_model.py --model qwen2.5:3b-instruct --runs 2
    docker compose -f docker-compose.yml exec api python /srv/layerflow/scripts/bench_model.py   # on the VPS
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import time

import _bootstrap_path  # noqa: F401

from app.core.config import get_settings
from app.providers.registry import build_provider

TASKS = {
    "email (~120 words)": ("Write a short, polite B2B email (under 120 words) from a web agency to a dental clinic in Pune "
                           "offering an online booking website. Plain text.", 300),
    "article section (~400 words)": ("Write a 400-word blog section titled 'How much do dental implants cost in Pune?' for "
                                     "patients. Use '## ' subheadings and short paragraphs.", 900),
}


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", default=None)
    p.add_argument("--runs", type=int, default=3)
    args = p.parse_args()
    s = get_settings()
    model = args.model or s.model_writer
    provider = build_provider()
    print(f"provider={s.model_provider} model={model} runs={args.runs}")
    for label, (prompt, max_tokens) in TASKS.items():
        speeds, secs = [], []
        for _ in range(args.runs):
            t0 = time.perf_counter()
            res = await provider.generate(model=model, system="You are a helpful writer.", prompt=prompt, schema=None,
                                          temperature=0.4, max_tokens=max_tokens, timeout_s=s.model_timeout_s, num_ctx=s.model_num_ctx)
            dt = time.perf_counter() - t0
            secs.append(dt)
            tokens = res.completion_tokens or max(1, len(res.text.split()) * 4 // 3)
            speeds.append(tokens / dt)
        print(f"  {label:<30} {statistics.median(secs):6.1f} s   {statistics.median(speeds):5.1f} tok/s (median)")


if __name__ == "__main__":
    asyncio.run(main())
