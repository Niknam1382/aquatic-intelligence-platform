# A7 PostgreSQL Concurrency Report

## Status

**PASS locally against real PostgreSQL 18.7.** Three new tests in `tests/test_a7_concurrency.py` use two worker threads, two independent Django database connections, a `threading.Barrier(2)` before the competing operation, and `transaction=True` so each worker observes committed rows. No sequential-call substitute or SQLite result is used.

## Environment and command

- Disposable PostgreSQL 18.7 at `127.0.0.1:12448`, database `aip_test`, superuser `aip`
- Disposable Redis at `127.0.0.1:12449`
- Settings: `config.settings.test`
- Command:

```bash
export DJANGO_SETTINGS_MODULE=config.settings.test \
  DJANGO_SECRET_KEY=local-a7-test-secret-key-0123456789abcdef \
  AIP_MFA_ENCRYPTION_KEY=MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY= \
  POSTGRES_DB=aip_test POSTGRES_USER=aip POSTGRES_PASSWORD=benchpass \
  POSTGRES_HOST=127.0.0.1 POSTGRES_PORT=12448 \
  REDIS_URL=redis://127.0.0.1:12449/0 \
  CELERY_BROKER_URL=redis://127.0.0.1:12449/1 \
  PRIVATE_POSTGRES_DB=aip_private CACHE_KEY_PREFIX=aip-a7-test \
  AIP_PRIVATE_LEDGER_ENABLED=true
.venv/Scripts/python.exe -m pytest tests/test_a7_concurrency.py -q
```

Full regression run on the same tree: `pytest -q` exited `0` with `251 tests collected` (all passed). The CI quality job includes these tests automatically through `pytest -ra`.

## Tests and deterministic assertions

1. **`test_concurrent_same_source_accounting_posting_creates_one_entry`**
   - Both workers call the public `accounting.services.post_entry` with the same `source_type`, `source_id`, and external key.
   - Both calls return the same `entry_public_id`; exactly one `JournalEntry` row and exactly two `JournalLine` rows exist for the source.
2. **`test_concurrent_breeding_sale_ready_handoff_creates_one_pool`**
   - Both workers call `breeding.services.mark_sale_ready` for the same batch with `ready_for_sale: 12`.
   - Both return the same batch PK and one pool ID; exactly one `StockPool` exists with `on_hand=12`; exactly one `StockMovement` with idempotency prefix `intake:breeding-intake:<batch>` exists with quantity `12`.
   - A later retry after both calls is still idempotent (same pool ID, one pool, one intake movement).
3. **`test_concurrent_duplicate_outbox_delivery_posts_once`**
   - Creates a claimed `payment.captured` outbox event (lock owner `dup-worker`) and invokes `outbox._apply_event(event, "dup-worker")` concurrently from both workers, simulating duplicate delivery of the same claimed event.
   - Exactly one worker reports applied (`sorted([False, True])`), one `ProcessedEvent` exists for handler `accounting.handlers.payment.captured`, and exactly one balanced `JournalEntry` with two lines exists for `payment.captured`.
   - Replay path: event is reset to pending and `outbox.process_outbox()` is run; it is claimed/processed again, still with one `ProcessedEvent` and one `JournalEntry`.
   - Because earlier outbox tests clear the global handler registry, this test explicitly re-registers accounting handlers only when `handlers_for("payment.captured")` is empty.

## Real bug found and fixed

`apps/l4/accounting/services.py`:

- `post_entry` and `reverse_entry` previously relied on the caller to open `transaction.atomic()`. Outbox `publish` requires an active atomic block, so the public service API could fail when called outside an existing transaction.
- Both public services are now wrapped in their own `transaction.atomic()` blocks. The concurrency test calls the public `post_entry` directly and validates the one-entry/one-outbox-publish outcome; the existing unique/idempotent source mechanism prevents duplicates under race conditions.
- `reverse_entry` uses the same wrapper so reversal and its outbox event are atomic for direct callers.

## Residual limitations

- Tests run on the disposable local PostgreSQL and will run in CI on the PostgreSQL 18.7 service.
- No sustained multi-process load, lock-timeout injection, or failover test is included; those remain load-testing/staging scope.
- The outbox duplicate-delivery test races `_apply_event` after a claim lock is already held by the same worker name; it intentionally targets duplicate delivery of one claimed event, while `outbox.process_outbox` replay covers the normal worker path.
