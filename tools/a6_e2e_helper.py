"""Small deterministic helper for A6 browser acceptance scenarios.

Used only by tools/a6_browser_check.mjs against an isolated browser database:
- process outbox batches (simulating the real worker/outbox consumer path)
- expire GSC connections to exercise safe token-expiry handling
- report audit actions and RAG chunk counts for assertions
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")

import django  # noqa: E402

django.setup()

from django.utils import timezone  # noqa: E402

from apps.l0.audit.models import AuditEvent  # noqa: E402
from apps.l0.jobs import outbox  # noqa: E402
from apps.l3.assistant import retrieval  # noqa: E402
from apps.l3.seo.models import GscConnection, GscSyncRun, SeoSuggestion  # noqa: E402


def process_outbox() -> dict:
    total = {"claimed": 0, "processed": 0, "retried": 0, "dead_lettered": 0, "skipped": 0}
    for _ in range(30):
        result = outbox.process_outbox(limit=100, worker_name="a6-browser-worker")
        data = result.as_dict()
        for key in total:
            total[key] += int(data.get(key, 0))
        if result.claimed == 0:
            break
    return total


def expire_gsc() -> dict:
    now = timezone.now()
    updated = 0
    for connection in GscConnection.objects.filter(status=GscConnection.STATUS_CONNECTED):
        connection.token_expires_at = now - timedelta(minutes=10)
        connection.save(update_fields=["token_expires_at", "updated_at"])
        # Manual sync uses a daily idempotency key; clear prior acceptance runs so
        # the expired-token path executes instead of returning the earlier result.
        GscSyncRun.objects.filter(connection=connection).delete()
        updated += 1
    return {"expired_connections": updated}


def suggestion_ids() -> list[dict]:
    return [
        {
            "public_id": str(row.public_id),
            "entity_type": row.entity_type,
            "entity_id": str(row.entity_id),
            "language": row.language,
            "status": row.status,
        }
        for row in SeoSuggestion.objects.order_by("id")
    ]


def audit_actions(limit: int = 100) -> list[str]:
    return list(
        AuditEvent.objects.order_by("-id").values_list("action", flat=True)[: max(1, int(limit))]
    )


def rag_counts() -> dict:
    return {
        "knowledge_chunks": retrieval.chunk_count(source_type="knowledge"),
        "species_chunks": retrieval.chunk_count(source_type="species"),
        "product_chunks": retrieval.chunk_count(source_type="product"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=["process-outbox", "expire-gsc", "audit-actions", "rag-counts", "suggestion-ids"],
    )
    args = parser.parse_args()
    if args.command == "process-outbox":
        result = process_outbox()
    elif args.command == "expire-gsc":
        result = expire_gsc()
    elif args.command == "audit-actions":
        result = audit_actions()
    elif args.command == "suggestion-ids":
        result = suggestion_ids()
    else:
        result = rag_counts()
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
