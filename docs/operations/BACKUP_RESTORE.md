# Backup and restore drill

Existing scripts: `scripts/backup.sh` creates a PostgreSQL dump and can copy it off-host using configured rclone; `scripts/restore_check.sh` restores into a scratch database and runs basic checks. Neither was run in this environment because Docker is unavailable and no production backup target was configured.

Before release, on staging:

1. Configure encrypted off-host backup credentials and confirm the backup destination is not on the same VPS/volume.
2. Run the normal backup script and record timestamp, database revision and artifact checksum.
3. Provision an isolated scratch database with no production network route; restore from the off-host artifact.
4. Run migration/schema checks and application smoke tests for TEN, memberships, integrations (secrets decrypt only with separately backed-up key), article history, jobs and audit data.
5. Measure restore time and compare with the service recovery objective. Record operator, duration and issues.
6. Remove scratch data and rotate any credentials exposed to the drill.

A successful backup job is not a verified restore. Release is blocked until this drill is recorded.
