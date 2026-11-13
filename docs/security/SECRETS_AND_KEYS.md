# Connector secrets and application keys

Tenant connector credentials are encrypted in `integration_secrets` by tenant and connector key. API secret flags expose presence, not secret values. New customer workspaces do not inherit WordPress, webhook or LinkedIn credentials from process environment. Environment fallback remains restricted to `tenant.slug == "ten"` to support the legacy deployment while its credentials are migrated.

`SECRET_ENCRYPTION_KEY` must be a dedicated Fernet key and distinct from session/signing secrets. Back it up separately from the database in a secret manager. Rotation procedure: deploy code able to decrypt old and new key IDs, re-encrypt rows in bounded batches, verify decryption, switch active key, then remove old key only after restore validation. The current implementation does not yet support key IDs or automated re-encryption; do not rotate by replacing the key in-place.

Secret create/test/rotate/revoke endpoints and last-used metadata are not complete. Never log secret material or include it in API responses. Limit connector permissions and destination domains at the network layer.
