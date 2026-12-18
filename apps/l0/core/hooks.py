"""Dependency-inversion hooks.

`core` is the shared kernel and imports no other application module. Higher
foundation modules (audit, jobs, media) register sinks here while preserving
the L5 -> L0 dependency direction.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

AuditSink = Callable[..., Any]
CapabilityChecker = Callable[[Any, str], bool]
HealthProvider = Callable[..., dict[str, str]]
MediaAccessChecker = Callable[[str], bool]

_audit_sink: AuditSink | None = None
_capability_checker: CapabilityChecker | None = None
_health_provider: HealthProvider | None = None
_media_access_checker: MediaAccessChecker | None = None
_operations_providers: list[Callable[[], dict[str, Any]]] = []


def register_audit_sink(sink: AuditSink) -> None:
    global _audit_sink
    _audit_sink = sink


def reset_audit_sink() -> None:
    global _audit_sink
    _audit_sink = None


def emit_audit(**kwargs: Any) -> Any:
    if _audit_sink is None:
        return None
    return _audit_sink(**kwargs)


def register_capability_checker(checker: CapabilityChecker) -> None:
    global _capability_checker
    _capability_checker = checker


def has_capability(user: Any, capability: str) -> bool:
    """Delegate to the identity capability map without importing L1 from L0."""
    if _capability_checker is None:
        return False
    return bool(_capability_checker(user, capability))


def register_health_provider(provider: HealthProvider) -> None:
    """Jobs registers its heartbeat query here; observability never imports jobs."""
    global _health_provider
    _health_provider = provider


def reset_health_provider() -> None:
    global _health_provider
    _health_provider = None


def health_snapshot(*, now: Any = None) -> dict[str, str]:
    if _health_provider is None:
        return {"worker": "unknown", "scheduler": "unknown"}
    try:
        return dict(_health_provider(now=now))
    except Exception:
        return {"worker": "unknown", "scheduler": "unknown"}


def register_operations_provider(provider: Callable[[], dict[str, Any]]) -> None:
    if provider not in _operations_providers:
        _operations_providers.append(provider)


def operations_snapshot() -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for provider in list(_operations_providers):
        try:
            data = provider()
        except Exception:  # noqa: S112
            continue
        if isinstance(data, dict):
            for key, value in data.items():
                if isinstance(value, (int, float, str, bool)) or value is None:
                    merged[str(key)] = value
    return merged


def register_media_access_checker(checker: MediaAccessChecker) -> None:
    """Catalog registers whether an asset belongs to a public object."""
    global _media_access_checker
    _media_access_checker = checker


def is_media_public(asset_public_id: str) -> bool:
    if _media_access_checker is None:
        return False
    try:
        return bool(_media_access_checker(asset_public_id))
    except Exception:
        return False
