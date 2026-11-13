# Outbound network policy

`apps/api/app/services/egress.py` rejects non-HTTP(S), embedded URL credentials, localhost/internal names and DNS results that are not globally routable. WordPress and webhook adapters call this policy before real outbound requests. Their HTTPX clients do not follow redirects, preventing a public endpoint from redirecting the request to a private destination. Mock transports intentionally bypass DNS during tests.

The fetcher (`apps/api/app/services/fetcher.py`) validates host and every redirect hop, enforces robots policy, response type/size, timeout and concurrency controls. Both paths currently validate DNS separately from the eventual socket connection, so rebinding remains possible.

Production requirement: enforce outbound network rules at the host/firewall or egress proxy to deny loopback, RFC1918, link-local/metadata, reserved and internal service ranges from API and worker containers. Preserve required public scraping and approved connector access. Keep Postgres, Ollama, Redis (if introduced), Docker socket and worker control ports unreachable from the public network. Add an integration test proving the deployed egress control blocks a private destination; the local app test is not that proof.
