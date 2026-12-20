"""Small state-inspection helper for the A7 browser acceptance workflow.

Only reads state after real browser actions against the disposable E2E
database. It never performs business mutations.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")

import django  # noqa: E402

django.setup()

from apps.l2.breeding.models import BreedingBatch  # noqa: E402
from apps.l2.inventory.models import StockMovement, StockPool  # noqa: E402
from apps.l3.support.models import DoaClaim, DoaEvidence  # noqa: E402
from apps.l4.accounting.models import JournalEntry  # noqa: E402


def breeding_state(batch_id: str) -> dict:
    batch = BreedingBatch.objects.get(public_id=batch_id)
    pool_ids = [item["pool_id"] for item in (batch.inventory_pool_ids or [])]
    movements = StockMovement.objects.filter(
        idempotency_key__startswith=f"intake:breeding-intake:{batch.public_id}"
    )
    pools = StockPool.objects.filter(pk__in=pool_ids)
    return {
        "batch_status": batch.status,
        "pool_count": pools.count(),
        "pool_ids": pool_ids,
        "pool_on_hand": sum(pool.on_hand for pool in pools),
        "intake_movement_count": movements.count(),
        "intake_quantity": sum(m.quantity for m in movements),
    }


def claim_state(claim_id: str) -> dict:
    claim = DoaClaim.objects.get(public_id=claim_id)
    evidence = list(DoaEvidence.objects.filter(claim=claim))
    decisions = list(claim.decisions.all())
    return {
        "status": claim.status,
        "decision_count": len(decisions),
        "any_compensation_applied": any(d.compensation_applied for d in decisions),
        "evidence_count": len(evidence),
        "evidence_ids": [str(item.public_id) for item in evidence],
        "doa_journal_entries": JournalEntry.objects.filter(
            source_type="doa.claim.decided", source_id=str(claim.public_id)
        ).count(),
    }


def accounting_state() -> dict:
    return {
        "entry_count": JournalEntry.objects.count(),
        "original_count": JournalEntry.objects.filter(entry_type="original").count(),
        "reversal_count": JournalEntry.objects.filter(entry_type="reversal").count(),
        "order_revenue_entries": JournalEntry.objects.filter(
            source_type__in=["order.paid", "order.created", "order.completed"]
        ).count(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["breeding-state", "claim-state", "accounting-state"])
    parser.add_argument("identifier", nargs="?")
    args = parser.parse_args()
    if args.command == "breeding-state":
        result = breeding_state(args.identifier)
    elif args.command == "claim-state":
        result = claim_state(args.identifier)
    else:
        result = accounting_state()
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
