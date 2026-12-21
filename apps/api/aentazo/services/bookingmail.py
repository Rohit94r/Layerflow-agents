"""Emails for website bookings: one to the team, one confirmation to the visitor. Best effort: a booking is already stored
before this runs, so a mail failure is logged and never fails the visitor's request."""

from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage

from aentazo.core.config import get_settings
from aentazo.core.deps import configured_admin_emails
from aentazo.models import SiteBooking

log = logging.getLogger("aentazo.booking")


def team_recipients() -> list[str]:
    s = get_settings()
    raw = [e.strip() for e in (s.booking_notify_email or "").split(",") if e.strip()]
    return raw or sorted(configured_admin_emails())


def mail_enabled() -> bool:
    return bool(get_settings().booking_smtp_host)


def _team_text(b: SiteBooking) -> str:
    lines = [
        f"New {b.kind.lower()} booking",
        "",
        f"When:     {b.slot_label} (visitor time zone {b.timezone or 'unknown'})",
        f"Name:     {b.name}",
        f"Email:    {b.email}",
        f"Phone:    {b.phone}",
    ]
    if b.company:
        lines.append(f"Company:  {b.company}")
    if b.guests:
        lines.append(f"Guests:   {', '.join(b.guests)}")
    if b.brief:
        lines += ["", "What they want to see or automate:", b.brief]
    lines += ["", f"Booked from: {b.page or 'the website'}", "Reply to this email with the Google Meet link."]
    return "\n".join(lines)


def _visitor_text(b: SiteBooking) -> str:
    return (
        f"Hi {b.name.split()[0]},\n\n"
        f"Your {b.kind.lower()} with Anetazo is booked for {b.slot_label}.\n"
        "We will send the Google Meet link to this email before the call, and may message you on the number you gave.\n\n"
        "If you need to change the time, just reply to this email.\n\nAnetazo AI"
    )


def _send_sync(messages: list[EmailMessage]) -> None:
    s = get_settings()
    ctx = ssl.create_default_context()
    if s.booking_smtp_port == 465:
        server = smtplib.SMTP_SSL(s.booking_smtp_host, s.booking_smtp_port, timeout=20, context=ctx)
    else:
        server = smtplib.SMTP(s.booking_smtp_host, s.booking_smtp_port, timeout=20)
    try:
        if s.booking_smtp_port != 465:
            server.starttls(context=ctx)
        if s.booking_smtp_user:
            server.login(s.booking_smtp_user, s.booking_smtp_password)
        for m in messages:
            server.send_message(m)
    finally:
        try:
            server.quit()
        except Exception:  # noqa: BLE001
            pass


async def send_booking_emails(b: SiteBooking) -> bool:
    """Returns True when the team email went out."""
    if not mail_enabled():
        log.warning("booking %s stored; no BOOKING_SMTP_HOST set, so no email was sent", b.id)
        return False
    s = get_settings()
    sender = s.booking_smtp_from or s.booking_smtp_user
    team = team_recipients()
    messages: list[EmailMessage] = []
    if team:
        m = EmailMessage()
        m["Subject"], m["From"], m["To"], m["Reply-To"] = f"New {b.kind.lower()} booking: {b.slot_label}", sender, ", ".join(team), b.email
        m.set_content(_team_text(b))
        messages.append(m)
    v = EmailMessage()
    v["Subject"], v["From"], v["To"] = f"Your Anetazo {b.kind.lower()} is booked: {b.slot_label}", sender, b.email
    if team:
        v["Reply-To"] = team[0]
    v.set_content(_visitor_text(b))
    messages.append(v)
    try:
        await asyncio.to_thread(_send_sync, messages)
        return bool(team)
    except Exception as exc:  # noqa: BLE001
        log.warning("booking %s: email failed: %s", b.id, exc)
        return False
