# Fany Database Restore Runbook

## Prerequisites
- Access to the backup volume (`fany-backups`) or a `.sql.gz` backup file
- Docker Compose environment running (at minimum: postgres service)

## Steps

1. **Identify the backup to restore:**
   ```bash
   docker run --rm -v fany-backups:/backups alpine ls -lt /backups/
   ```

2. **Stop application services** (keep postgres running):
   ```bash
   docker compose -f infra/docker-compose.yml stop ingestion graph rules models agents audit output portal dashboard settings admin auth billing teams integrations branding notifications
   ```

3. **Restore the backup:**
   ```bash
   docker compose -f infra/docker-compose.yml exec -T postgres bash -c \
     "gunzip -c /backups/fany_YYYYMMDD_HHMMSS.sql.gz | psql -U fany -d fany"
   ```
   Or from a local file:
   ```bash
   gunzip -c /path/to/fany_YYYYMMDD_HHMMSS.sql.gz | \
     docker compose -f infra/docker-compose.yml exec -T postgres psql -U fany -d fany
   ```

4. **Verify the restore:**
   ```bash
   docker compose -f infra/docker-compose.yml exec postgres psql -U fany -d fany -c "\dt"
   ```

5. **Restart application services:**
   ```bash
   docker compose -f infra/docker-compose.yml up -d
   ```
