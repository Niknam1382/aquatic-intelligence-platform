# A5 Backup and Restore Acceptance Report

**Date:** 2026-12-18 / 2026-12-19 (UTC + local)  
**Branch:** `phase/a5-final-closure-2026-12-19` (baseline `39151ff`)  
**Environment:** isolated staging Compose project `aip_a5_staging` (PostgreSQL container `aip_a5_staging-postgres-1`), loopback-only drill port `127.0.0.1:55433`. The primary development database, media and backups were not touched.  
**Evidence:** `docs/reports/artifacts/a5-closure/backup-restore-check.json` (`passed: true`), run log `tmp/a5-backup-check.log` (local scratch, not committed).

## 1. Procedure

`tools/backup_restore_check.py` was run against the isolated staging PostgreSQL container with the `AIP_BACKUP_PG_CONTAINER` override added for this closure:

- Disposable source database and a disposable restore database on the isolated staging container.
- Separate disposable media source directory and restored media directory outside the repository backup folder.
- Independent encryption key file stored outside the backup directory.
- Representative seeded application state: users, catalog product, stock pool, order (paid/committed, 120000 Rial), payment intent and captured attempt, audit rows, outbox rows, inventory movements.
- Checks: table counts, foreign-key validation (`unvalidated_foreign_keys: 0`), order state (`paid|committed|120000`), captured attempts, audit/outbox rows, media SHA-256, source immutability, repeated restore.
- Negative checks: wrong key, corrupted archive, incorrect checksum sidecar, incomplete backup, missing media object, invalid restore payload.

## 2. Results

| Check | Result |
|---|---|
| Backup + restore | **Passed** (`passed: true`) |
| Source database | `aip_backup_src_20261219023909` (dropped after check) |
| Restore database | `aip_backup_restore_20261219023909` (dropped after check) |
| Restored table counts match | `true` |
| Source unchanged after restore | `true` |
| Order restored state | `paid|committed|120000` |
| Captured payment attempts restored | `1` |
| Audit rows restored | `15` |
| Outbox rows restored | `11` |
| Unvalidated foreign keys | `0` |
| Media SHA-256 match | `fb31de3768dcaf4e8c742dd115fc342f8edb1283f3086ef0b187177e76cb6bd4` |
| Backup duration / size | 0.343 s / 401948 bytes |
| Restore duration | 2.003 s |
| Manifest SHA-256 | `7809e6482d6f766699f75de15ce6833aa8208e6f432c89a604fab4935d4abcd0` |
| Key source | `key_file`; outside backup dir `true`; key not in backup files `true` |
| Repeated restore | **Passed** |
| Wrong encryption key | **Rejected** (exit 1, target DB not created) |
| Corrupted archive | **Rejected** (exit 1, target DB not created) |
| Incorrect checksum sidecar | **Rejected** (exit 1) |
| Incomplete backup | **Rejected** (exit 1) |
| Missing media object | **Rejected** (exit 1) |
| Invalid restore payload | **Rejected** (exit 1) |

## 3. Implementation changes

- `tools/backup_restore.py`: `AIP_BACKUP_PG_CONTAINER` env override for `pg_dump`/`psql` container execution; loopback drill port `55433` allowed for the isolated staging container.
- `tools/backup_restore_check.py`: container override support and DB owner from environment.

## 4. Limitations

- The drill used disposable databases on the isolated staging PostgreSQL container and temporary media directories; it did not restore into the primary development database or production data.
- Backup files/keys created by the tool are in local temporary directories and were not committed.
- Backup retention duration and KMS/vault vendor selection remain owner decisions.
