# Backup and Restore (A5)

**Status:** Real encrypted PostgreSQL + media backup and disposable restore verified on 2026-12-18. This is operational backup readiness, not public production approval.

## Tooling

- `tools/backup_restore.py`
  - `backup --out-dir DIR --label LABEL --media-dir DIR`
  - `restore --backup-dir DIR --manifest FILE --target-db NAME --media-out DIR`
- `tools/backup_restore_check.py` — repeatable isolated backup/restore acceptance test. It creates disposable source and target databases, seeds representative users, catalog, inventory, order, payment attempt/intent, audit and outbox facts through owning services, then removes the disposable databases.
- `tools/setup_db_roles.sql` — least-privilege roles (migrate, app, backup, reporting). Backup role is read-only.

## Backup behavior

1. `pg_dump -Fc --no-owner --no-privileges` produces a custom-format database dump.
2. The dump is encrypted with `cryptography.fernet` using `AIP_BACKUP_ENCRYPTION_KEY`.
3. Media files are archived into a tar.gz stream and encrypted separately.
4. Each encrypted file gets a SHA-256 checksum file.
5. A manifest JSON is written atomically last with `complete: true` only after all files and checksums succeed.
6. The tool prints structured JSON with status, manifest path, size, and duration. Failures return exit code 1 and include a safe error message.
7. The encryption key is read only from environment/injected secrets and must not be stored beside the backup or in Git/images.

## Restore behavior

1. Refuse incomplete manifests (`complete != true`).
2. Verify encrypted file SHA-256 against manifest.
3. Refuse to restore over the source database name.
4. Recreate a separate target database, run `pg_restore --no-owner --no-privileges`, and treat any pg_restore error text as failure.
5. Verify and decrypt media archive; reject unsafe archive paths; restore to a separate media directory.
6. Record restore duration.

## Verified run (2026-12-18)

Run command: `.venv/Scripts/python.exe tools/backup_restore_check.py`

Result: passed.

- Source database: disposable `aip_backup_src_20261218073950`
- Target database: disposable `aip_backup_restore_20261218073950`
- Restored counts matched source: `identity_user=2`, `catalog_product=1`, `inventory_stockpool=1`, `orders_order=1`, `payments_paymentattempt=1`, `payments_paymentintent=1`, `audit_auditevent=15`, `jobs_outbox_event=11`
- Restored order state: `paid|committed|120000`
- Captured attempts in restore: 1
- Media restored and checksum matched (SHA-256 `a7bb131cb38b09606c0e45922453f62c402ebe8d5de4734d825e51c91e2b2efd`)
- Backup duration: 0.463 s; backup size: 397,532 bytes
- Restore duration: 6.85 s
- Manifest SHA-256: `f3a9f4891a4b6af8caf80ca1961415418444bdfa41312eb4bb3c1f86a00aa303`
- Primary development database was not modified by restore verification.
- Migrations, representative rows, foreign keys/constraints (through PostgreSQL restore), and media restore were verified.

These are test-scale timings; do not claim a production RPO/RTO from this run.

## Key management

- Store the backup encryption key in a separate secret store or operations vault, not in the backup directory.
- Recovery requires both the encrypted backup files and access to the independent key.
- Key rotation requires a documented re-encryption plan; old keys must remain available until old backups expire.

## Retention

Existing retention policies are not to be conflated:

- Accounting retention: not decided (ODD-related).
- Outbox/archive retention: configurable in jobs code.
- Audit retention: not invented here.
- Operational backup retention: configurable by operator; this mission does not delete backups based on an invented duration.

## Recovery runbook

1. Stop web/worker/scheduler traffic to the target environment.
2. Verify `*.manifest.json` has `complete: true` and checksum files match.
3. Run restore against a new disposable/empty target database.
4. Restore media into a fresh directory/volume.
5. Update `POSTGRES_DB`/media path for the restored environment; run `manage.py showmigrations --plan` and `manage.py check --deploy`.
6. Run smoke checks: `/healthz`, `/readyz`, login, catalog read, order/payment read, and operator dashboard.
7. Run `tools/backup_restore_check.py` in staging before cutover.
8. Record actual restore duration, backup age, missing objects, and business approval. Only then switch traffic.


## A5 independent key-storage acceptance (2026-12-18)

Run command:

```bash
set -a; . ./.env; set +a
.venv/Scripts/python.exe tools/backup_restore_check.py --output docs/reports/artifacts/a5-acceptance/backup-restore-check.json
```

Result: passed. Evidence: `docs/reports/artifacts/a5-acceptance/backup-restore-check.json`.

### Independent key boundary

- The backup tool prefers `AIP_BACKUP_ENCRYPTION_KEY_FILE`, pointing to a separate secret file (for example a read-only secret mount). Legacy `AIP_BACKUP_ENCRYPTION_KEY` remains only a local tooling fallback.
- The tool refuses a key file inside the project tree, inside the backup output directory, or inside the media source directory; on POSIX it refuses group/world-readable key files (use `0600`).
- The acceptance test placed the key in a separate `secret-mount/` directory outside the backup and media directories and outside the repository. It asserted that neither key bytes nor the key path appear in any backup file or manifest. Manifest records only `key_source: "key_file"`.
- Cloud KMS/vault vendor selection remains an open decision. Production must mount the key file from an independent secret store; the same interface accepts any provider that can project a file.

### Final verified run

- Backup duration: 0.518 s; size: 397,532 bytes; manifest complete (`complete: true`).
- Restore duration: 2.535 s into a separate disposable database and separate media destination.
- Restored row counts matched source for 11 tables (`identity_user=2`, `catalog_product=1`, `inventory_stockpool=1`, `orders_order=1`, `payments_paymentattempt=1`, `payments_paymentintent=1`, `audit_auditevent=15`, `jobs_outbox_event=11`, `inventory_stockmovement=3`, `orders_orderline=1`, `jobs_processed_event=0`).
- Order state restored as `paid|committed|120000`; captured attempts: 1; unvalidated foreign keys: 0; source database counts unchanged after restore.
- Media file restored in a separate directory, SHA-256 `f1b2854a23fe66338650779550734719224d9a4a81c6461c5af7b1efb2032b0d` matched.
- Repeated restore produced identical counts; a valid restore still succeeded after a failed restore attempt.

### Negative restore checks (all rejected with exit code 1)

- Wrong key: rejected before any target database was created.
- Corrupted archive: checksum mismatch, no target database created.
- Incorrect checksum sidecar: rejected.
- Incomplete manifest (`complete: false`): rejected.
- Missing media object: rejected.
- Invalid dump payload (valid encryption/checksum, `pg_restore` failure): reported failure, never success.

### Restore pre-validation order

Restore validates manifest completeness, manifest checksum, sidecar checksum, decryption of both database and media archives, and media archive path safety before dropping or creating the target database. A failure never reports success.

### Staging backup role evidence

In the running staging Compose stack, `pg_dump -U aip_backup -d aip_staging --no-owner --no-privileges` produced a 221,212-byte dump. The backup role is read-only and separate from the web runtime role.
