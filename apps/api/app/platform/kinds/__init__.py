"""One module per agent kind. Each exposes `async run(ctx, config, items) -> items`."""

from __future__ import annotations

from app.platform.kinds import (
    auto_publisher,
    change_detector,
    comparison_assistant,
    custom_llm,
    data_transform,
    dataset_builder,
    fact_checker,
    http_action,
    image_finder,
    multi_format,
    news_monitor,
    notifier,
    persona_rewriter,
    quality_gate,
    report_builder,
    researcher,
    seo_optimizer,
    site_auditor,
    web_scraper,
)

RUNNERS = {
    "web_scraper": web_scraper.run,
    "news_monitor": news_monitor.run,
    "persona_rewriter": persona_rewriter.run,
    "multi_format": multi_format.run,
    "seo_optimizer": seo_optimizer.run,
    "quality_gate": quality_gate.run,
    "auto_publisher": auto_publisher.run,
    "data_transform": data_transform.run,
    "dataset_builder": dataset_builder.run,
    "comparison_assistant": comparison_assistant.run,
    "custom_llm": custom_llm.run,
    "researcher": researcher.run,
    "fact_checker": fact_checker.run,
    "site_auditor": site_auditor.run,
    "image_finder": image_finder.run,
    "change_detector": change_detector.run,
    "http_action": http_action.run,
    "notifier": notifier.run,
    "report_builder": report_builder.run,
}
