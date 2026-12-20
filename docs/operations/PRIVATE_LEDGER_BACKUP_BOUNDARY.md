# Private Ledger Backup and Isolation Boundary (A7)

## Rule

The owner private ledger database (`aip_private`, alias `private_ledger`) must never be included in a combined business database dump or restored into the business database.

## Separate backup invocation (required deployment practice)

Use a separate script/cron entry with separate credentials and a separate encryption key, for example:

```bash
# Business database backup (existing backup flow, unchanged)
pg_dump -U aip_backup -h 127.0.0.1 -d aip -Fc -f /backup/aip-$(date +%F).dump
age -r "$AIP_BACKUP_PUBLIC_KEY" -o /backup/aip-$(date +%F).dump.age /backup/aip-$(date +%F).dump

# Private ledger backup: separate role, separate artifact, separate key
pg_dump -U aip_private_backup -h 127.0.0.1 -d aip_private -Fc -f /backup/aip_private-$(date +%F).dump
age -r "$AIP_PRIVATE_BACKUP_PUBLIC_KEY" -o /backup/aip_private-$(date +%F).dump.age /backup/aip_private-$(date +%F).dump
```

Requirements:

- Separate PostgreSQL role (`aip_private_backup`) with read-only access on `aip_private` only; it must not have access to `aip`.
- Separate encryption key stored separately from the business backup key.
- Separate artifact path and restricted file permissions (owner-only).
- Restore drills restore `aip_private` only into a disposable target database and verify it separately from business restores.
- Worker and scheduler processes must not receive `PRIVATE_POSTGRES_*` credentials (ADR-013 Stage 1 credential matrix).
- Migrations for the private alias are run only with `--database=private_ledger` using the private migration role.

## Status in A7

This boundary is documented; the existing business backup tools were not modified, and no private backup was created or executed in this continuation. ODD-14 and ODD-27 remain open.
