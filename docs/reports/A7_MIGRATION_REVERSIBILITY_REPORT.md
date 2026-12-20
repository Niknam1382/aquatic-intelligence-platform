# A7 Migration Reversibility Report

## Status

**PASS on dedicated disposable database `aip_a7_drill`.** All A7 migrations were applied, reversed in dependency order, verified removed, reapplied, and probed for accounting integrity. The drill database was dropped after the run. Artifact: `docs/reports/artifacts/a7-migration-reverse-drill.json`.

## Environment and command

- Disposable PostgreSQL 18.7 at `127.0.0.1:12448`, admin user `aip`
- Drill DB: `aip_a7_drill` (tool refuses any other name)
- Settings inherited from `config.settings.test`; tool overrides `POSTGRES_DB=aip_a7_drill` for subprocess calls
- Command:

```bash
.venv/Scripts/python.exe tools/a7_migration_reverse_drill.py \
  --out docs/reports/artifacts/a7-migration-reverse-drill.json
```

CI quality job adds the same drill step with `--out docs/reports/artifacts/a7-migration-reverse-drill-ci.json` and uploads the artifact.

## Reverse drill sequence and measured state

Reverse steps executed in order:

1. `reporting zero`
2. `accounting 0001` (reverses `0002_ledger_triggers`)
3. `accounting zero`
4. `support zero`
5. `breeding zero`
6. `livestock zero`

| State | A7 tables | Accounting triggers | Accounting functions | Entry sequence | A7 columns |
| --- | ---: | ---: | ---: | --- | ---: |
| Forward migrate | 32 | 12 | 11 | present | 355 |
| After full reverse | 0 | 0 | 0 | absent | 0 |
| After reapply | 32 | 12 | 11 | present | 355 |

- Forward table list covers all 32 A7 tables: 5 livestock, 8 breeding, 5 support, 10 accounting, 3 reporting.
- Forward triggers are the 12 accounting triggers from `accounting.0002_ledger_triggers` (entry/line guards, balance, reversal, currency, expense, supplier invoice, ledger config, period snapshot).
- Forward functions are the 11 `accounting_*` SQL functions installed by the migration.
- Reapply restores identical counts and names; migration drift check (`manage.py makemigrations --check --dry-run`) exits `0`.
- Integrity probe after reapply creates an owner, seeds the chart, posts a balanced entry, verifies an UPDATE against `JournalEntry` is blocked by the immutability trigger, reverses the entry, and prints `REVERSAL_OK` with return code `0`.
- The drill terminates connections to `aip_a7_drill` and drops it in `finally`; owner/A5 databases are untouched.

## Artifact fields (exact)

- `passed: true`
- `steps`: `forward_migrate`, `reverse reporting zero`, `reverse accounting 0001`, `reverse accounting zero`, `reverse support zero`, `reverse breeding zero`, `reverse livestock zero`
- `integrity_probe_stdout` includes `REVERSAL_OK`
- `integrity_probe_returncode: 0`
- `migration_drift_exit: 0`

## Residual limitations

- Drill executed on local disposable PostgreSQL 18.7; remote CI executes the same tool in the quality job.
- Drill verifies schema object counts and key integrity triggers; it is not a data-preservation test (reverse drops A7 data by design).
