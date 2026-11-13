from __future__ import annotations

import pytest

from app.services.egress import UnsafeDestination, validate_outbound_url


@pytest.mark.asyncio
@pytest.mark.parametrize("url", [
    "file:///etc/passwd",
    "http://127.0.0.1/admin",
    "http://169.254.169.254/latest/meta-data",
    "http://user:pass@example.com/",
    "http://service.internal/",
])
async def test_outbound_policy_rejects_non_public_urls(url):
    with pytest.raises(UnsafeDestination):
        await validate_outbound_url(url)
