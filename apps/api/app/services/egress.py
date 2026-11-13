"""Validation for customer-configured outbound HTTP destinations.

HTTP clients keep redirects disabled. This DNS check rejects private, reserved, and
loopback destinations; production deployments should also enforce an outbound network
policy because application DNS validation alone cannot pin the later socket resolution.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from urllib.parse import urljoin, urlsplit

Resolver = Callable[[str, int], Awaitable[list[str]]]


class UnsafeDestination(ValueError):
    pass


def _public(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global


async def _default_resolver(host: str, port: int) -> list[str]:
    loop = asyncio.get_running_loop()
    records = await asyncio.wait_for(
        loop.getaddrinfo(host, port, type=socket.SOCK_STREAM),
        timeout=3,
    )
    return sorted({record[4][0] for record in records})


async def validate_outbound_url(url: str, *, resolver: Resolver | None = None) -> list[str]:
    """Validate an outbound URL. Returns the resolved public addresses used for the decision."""
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise UnsafeDestination("Outbound URL must be an http(s) URL without embedded credentials")
    host = parts.hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".localhost", ".local", ".internal")):
        raise UnsafeDestination("Outbound host is not public")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        addresses = [str(ipaddress.ip_address(host))]
    except ValueError:
        resolve = resolver or _default_resolver
        try:
            addresses = await resolve(host, port)
        except (OSError, TimeoutError) as exc:
            raise UnsafeDestination("Outbound host DNS lookup failed") from exc
    if not addresses:
        raise UnsafeDestination("Outbound host DNS lookup returned no addresses")
    # Mixed public/private answers are treated as unsafe (DNS rebinding pattern).
    if not all(_public(address) for address in addresses):
        raise UnsafeDestination("Outbound host resolves to a non-public address")
    return addresses


async def validate_redirect_target(base_url: str, location: str, *, resolver: Resolver | None = None) -> str:
    """Validate a redirect Location against the same outbound policy before any follow."""
    if not location:
        raise UnsafeDestination("Redirect location is empty")
    target = urljoin(base_url, location)
    await validate_outbound_url(target, resolver=resolver)
    return target
