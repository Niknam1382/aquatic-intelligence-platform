from __future__ import annotations

from django.contrib import admin
from django.http import HttpRequest

from apps.l0.audit.models import AuditEvent


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ("occurred_at", "action", "actor_type", "actor_id", "target_type", "module", "source")
    list_filter = ("actor_type", "source", "module")
    search_fields = ("action", "target_public_id", "module", "request_correlation_id")
    readonly_fields = [field.name for field in AuditEvent._meta.fields]
    ordering = ("-occurred_at", "-id")
    actions = None

    def _can_read(self, request: HttpRequest) -> bool:
        from apps.l0.core import hooks

        return bool(
            request.user.is_active
            and request.user.is_staff
            and hooks.has_capability(request.user, "audit.read")
        )

    def has_view_permission(self, request: HttpRequest, obj: AuditEvent | None = None) -> bool:
        return self._can_read(request)

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: AuditEvent | None = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: AuditEvent | None = None) -> bool:
        return False
