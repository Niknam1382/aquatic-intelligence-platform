"""Breeding read queries."""

from __future__ import annotations

import uuid
from typing import Any

from apps.l2.breeding.models import (
    BreedingBatch,
    BreedingCost,
    BreedingCycle,
    Colony,
    MortalityRecord,
    PopulationEstimate,
    WaterParameterLog,
)


def _as_uuid(value: Any) -> uuid.UUID:
    return uuid.UUID(str(value))


def list_colonies(*, limit: int = 100) -> list[Colony]:
    return list(Colony.objects.all().order_by("-created_at", "-id")[: max(1, min(limit, 200))])


def list_cycles(*, limit: int = 100) -> list[BreedingCycle]:
    return list(
        BreedingCycle.objects.select_related("colony").order_by("-start_date", "-id")[
            : max(1, min(limit, 200))
        ]
    )


def list_batches(*, limit: int = 100) -> list[BreedingBatch]:
    return list(
        BreedingBatch.objects.select_related("cycle", "cycle__colony").order_by("-created_at", "-id")[
            : max(1, min(limit, 200))
        ]
    )


def get_batch(batch_id: Any) -> BreedingBatch | None:
    try:
        return (
            BreedingBatch.objects.select_related("cycle", "cycle__colony")
            .filter(public_id=_as_uuid(batch_id))
            .first()
        )
    except ValueError, TypeError:
        return None


def list_estimates(batch_id: Any) -> list[PopulationEstimate]:
    return list(
        PopulationEstimate.objects.filter(batch__public_id=_as_uuid(batch_id)).order_by(
            "-estimated_at", "-id"
        )
    )


def list_costs(*, cycle_id: Any = None, batch_id: Any = None, limit: int = 200) -> list[BreedingCost]:
    qs = BreedingCost.objects.select_related("cycle", "batch").all()
    if cycle_id is not None:
        qs = qs.filter(cycle__public_id=_as_uuid(cycle_id))
    if batch_id is not None:
        qs = qs.filter(batch__public_id=_as_uuid(batch_id))
    return list(qs.order_by("-cost_date", "-id")[: max(1, min(limit, 500))])


def list_water_logs(
    *, cycle_id: Any = None, batch_id: Any = None, limit: int = 200
) -> list[WaterParameterLog]:
    qs = WaterParameterLog.objects.all()
    if cycle_id is not None:
        qs = qs.filter(cycle__public_id=_as_uuid(cycle_id))
    if batch_id is not None:
        qs = qs.filter(batch__public_id=_as_uuid(batch_id))
    return list(qs.order_by("-recorded_at", "-id")[: max(1, min(limit, 500))])


def list_mortality(*, batch_id: Any = None, cycle_id: Any = None, limit: int = 200) -> list[MortalityRecord]:
    qs = MortalityRecord.objects.select_related("batch", "cycle").all()
    if batch_id is not None:
        qs = qs.filter(batch__public_id=_as_uuid(batch_id))
    if cycle_id is not None:
        qs = qs.filter(cycle__public_id=_as_uuid(cycle_id))
    return list(qs.order_by("-recorded_at", "-id")[: max(1, min(limit, 500))])


def cost_summary(*, cycle_id: Any = None, batch_id: Any = None) -> dict[str, Any]:
    """Raw cost totals by category and direct/shared; no allocation applied."""
    rows = list_costs(cycle_id=cycle_id, batch_id=batch_id, limit=500)
    by_category: dict[str, int] = {}
    by_kind: dict[str, int] = {"direct": 0, "shared": 0}
    total = 0
    for row in rows:
        by_category[row.category] = by_category.get(row.category, 0) + row.amount_rial
        by_kind[row.direct_or_shared] = by_kind.get(row.direct_or_shared, 0) + row.amount_rial
        total += row.amount_rial
    return {
        "currency_code": "IRR",
        "total_rial": total,
        "by_category": by_category,
        "by_direct_or_shared": by_kind,
        "allocation_applied": False,
        "limitation": "ODD-25 open: raw costs recorded; no allocation or unit cost applied.",
    }
