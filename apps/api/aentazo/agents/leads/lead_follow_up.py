"""Follow-up Desk (lead_follow_up), the lead's own step after reply_classify → followup_plan → followup_send.

Replies were sorted (unsubscribe, not interested, interested, question) and lead statuses updated; due follow-ups were planned and,
after your approval, sent. Here the room's outcome is summarised for the report: replies by kind, follow-ups due / drafted /
sent. A question reply stays in the flow so the Knowledge Answerer (off by default) can draft an answer from your own notes; this
agent itself never sends anything."""

from __future__ import annotations

from aentazo.harness.context import AgentCall
from aentazo.platform.flow import FlowItem


async def run(call: AgentCall, items: list[FlowItem]) -> list[FlowItem]:
    replies = call.shared.get("reply_results") or {}
    plan = call.shared.get("followup_plan") or {}
    sent = (call.shared.get("outreach_results") or {}).get("followup") or {}
    call.shared["report_facts"] = {"replies_sorted": sum(replies.values()), "replies_unsubscribed": replies.get("unsubscribe", 0),
                                   "replies_interested": replies.get("interested", 0) + replies.get("question", 0),
                                   "followups_due": int(plan.get("due") or 0), "followups_drafted": int(sent.get("drafted") or 0),
                                   "followups_sent": int(sent.get("sent") or 0)}
    await call.log(f"{sum(replies.values())} reply(ies) sorted; {plan.get('due', 0)} follow-up(s) due; {sent.get('sent', 0)} sent")
    return items
