"""Server-side capability map. Roles do not automatically grant every permission."""

from __future__ import annotations

from typing import Any

from apps.l0.core.errors import PermissionDeniedError

ROLE_OWNER = "owner"
ROLE_ADMINISTRATOR = "administrator"
ROLE_INVENTORY_MANAGER = "inventory_manager"
ROLE_ORDER_MANAGER = "order_manager"
ROLE_CONTENT_EDITOR = "content_editor"
ROLE_ACCOUNTANT = "accountant"
ROLE_SUPPORT = "support"

ROLE_DEFINITIONS: dict[str, dict[str, Any]] = {
    ROLE_OWNER: {
        "name": "Owner",
        "description": "Platform owner. Only owner role may manage sensitive settings and outbox operations.",
        "capabilities": [
            "platform.settings.manage",
            "platform.flags.manage",
            "identity.manage_roles",
            "identity.manage_users",
            "audit.read",
            "jobs.manage",
            "observability.read",
            "catalog.view",
            "catalog.create",
            "catalog.edit",
            "catalog.publish",
            "catalog.archive",
            "catalog.attributes.manage",
            "catalog.media.manage",
            "inventory.view",
            "inventory.receive",
            "inventory.adjust",
            "inventory.reserve",
            "inventory.commit",
            "inventory.dispatch",
            "inventory.policy.manage",
            "orders.view",
            "orders.manage",
            "payments.view",
            "payments.reconcile",
            "payments.settlement.manage",
            "payments.provider.manage",
            "species.create",
            "species.edit",
            "species.review",
            "species.publish",
            "knowledge.create",
            "knowledge.edit",
            "knowledge.review",
            "knowledge.publish",
            "compatibility.manage",
            "compatibility.publish",
            "seo.view",
            "seo.manage",
            "seo.approve",
            "seo.apply",
            "seo.gsc.manage",
            "assistant.provider.manage",
            "assistant.workflow.manage",
            "livestock.view",
            "livestock.manage",
            "livestock.publish",
            "breeding.view",
            "breeding.manage",
            "support.view",
            "support.manage",
            "support.decide",
            "accounting.view",
            "accounting.post",
            "accounting.reverse",
            "accounting.expenses",
            "accounting.settings",
            "reporting.view",
            "reporting.export",
            "reporting.manage",
            "private_ledger.access",
        ],
    },
    ROLE_ADMINISTRATOR: {
        "name": "Administrator",
        "description": "Administrative staff without owner-only capabilities.",
        "capabilities": [
            "platform.flags.manage",
            "identity.manage_roles",
            "identity.manage_users",
            "audit.read",
            "observability.read",
            "catalog.view",
            "catalog.create",
            "catalog.edit",
            "catalog.publish",
            "catalog.archive",
            "catalog.attributes.manage",
            "catalog.media.manage",
            "inventory.view",
            "inventory.receive",
            "inventory.adjust",
            "inventory.reserve",
            "inventory.commit",
            "inventory.dispatch",
            "inventory.policy.manage",
            "orders.view",
            "orders.manage",
            "payments.view",
            "payments.reconcile",
            "payments.settlement.manage",
            "payments.provider.manage",
            "species.create",
            "species.edit",
            "species.review",
            "species.publish",
            "knowledge.create",
            "knowledge.edit",
            "knowledge.review",
            "knowledge.publish",
            "compatibility.manage",
            "compatibility.publish",
            "seo.view",
            "seo.manage",
            "seo.approve",
            "seo.apply",
            "seo.gsc.manage",
            "assistant.provider.manage",
            "assistant.workflow.manage",
            "livestock.view",
            "livestock.manage",
            "livestock.publish",
            "breeding.view",
            "breeding.manage",
            "support.view",
            "support.manage",
            "support.decide",
            "reporting.view",
            "reporting.export",
            "reporting.manage",
        ],
    },
    ROLE_INVENTORY_MANAGER: {
        "name": "Inventory Manager",
        "description": (
            "Manages stock receipt, adjustment, reservations, commitment, and dispatch; "
            "cannot change inventory policy/configuration."
        ),
        "capabilities": [
            "catalog.view",
            "inventory.view",
            "inventory.receive",
            "inventory.adjust",
            "inventory.reserve",
            "inventory.commit",
            "inventory.dispatch",
            "livestock.view",
            "livestock.manage",
            "breeding.view",
            "breeding.manage",
            "reporting.view",
        ],
    },
    ROLE_ORDER_MANAGER: {
        "name": "Order Manager",
        "description": (
            "Views and manages approved order transitions, inspects payment state, "
            "and performs reconciliation/inquiry actions with recorded evidence."
        ),
        "capabilities": [
            "orders.view",
            "orders.manage",
            "payments.view",
            "payments.reconcile",
            "support.view",
            "support.manage",
            "reporting.view",
        ],
    },
    ROLE_CONTENT_EDITOR: {
        "name": "Content Editor",
        "description": (
            "Manages catalog content but cannot publish, archive, or change attribute definitions."
        ),
        "capabilities": [
            "catalog.view",
            "catalog.create",
            "catalog.edit",
            "catalog.media.manage",
            "species.create",
            "species.edit",
            "knowledge.create",
            "knowledge.edit",
            "seo.view",
        ],
    },
    ROLE_ACCOUNTANT: {
        "name": "Accountant",
        "description": (
            "Business accounting ledger, expenses, reconciliation and finance reports. "
            "Never receives private ledger access."
        ),
        "capabilities": [
            "accounting.view",
            "accounting.post",
            "accounting.reverse",
            "accounting.expenses",
            "accounting.settings",
            "reporting.view",
            "reporting.export",
            "reporting.manage",
        ],
    },
    ROLE_SUPPORT: {
        "name": "Support",
        "description": (
            "Customer support and DOA claim intake/review. Cannot see accounting, "
            "payments settings or private ledger data."
        ),
        "capabilities": [
            "support.view",
            "support.manage",
            "support.decide",
            "reporting.view",
        ],
    },
}

CAPABILITY_ROLES: dict[str, set[str]] = {}
for _code, _definition in ROLE_DEFINITIONS.items():
    for _capability in _definition["capabilities"]:
        CAPABILITY_ROLES.setdefault(_capability, set()).add(_code)


def user_role_codes(user: Any) -> set[str]:
    if user is None or not getattr(user, "is_authenticated", False) or not getattr(user, "is_active", False):
        return set()
    from apps.l1.identity.models import UserRole

    return set(
        UserRole.objects.filter(user=user).values_list("role__code", flat=True)
    )


def user_capabilities(user: Any) -> set[str]:
    codes = user_role_codes(user)
    capabilities: set[str] = set()
    for capability, roles in CAPABILITY_ROLES.items():
        if roles & codes:
            capabilities.add(capability)
    return capabilities


def can(user: Any, capability: str) -> bool:
    """Capability checks are always server-side and never use is_superuser as a bypass."""
    if capability not in CAPABILITY_ROLES:
        return False
    return bool(CAPABILITY_ROLES[capability] & user_role_codes(user))


def require_capability(user: Any, capability: str) -> None:
    if not can(user, capability):
        raise PermissionDeniedError(f"Missing required capability: {capability}")
