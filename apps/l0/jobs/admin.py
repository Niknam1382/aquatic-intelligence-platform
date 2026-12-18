from __future__ import annotations

from django.contrib import admin, messages
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.html import format_html

from apps.l0.jobs import outbox
from apps.l0.jobs.models import OutboxEvent, ProcessedEvent, WorkerHeartbeat


def _has_observability_capability(request: HttpRequest) -> bool:
    from apps.l0.core import hooks

    return bool(
        request.user.is_active
        and request.user.is_staff
        and hooks.has_capability(request.user, "observability.read")
    )


def _has_jobs_capability(request: HttpRequest) -> bool:
    from apps.l0.core import hooks

    return bool(
        request.user.is_active
        and request.user.is_staff
        and hooks.has_capability(request.user, "jobs.manage")
    )


@admin.register(OutboxEvent)
class OutboxEventAdmin(admin.ModelAdmin):
    list_display = (
        "event_type",
        "status",
        "attempts",
        "next_attempt_at",
        "occurred_at",
        "processed_at",
        "event_id",
    )
    list_filter = ("status", "event_type", "error_classification")
    search_fields = ("event_type", "event_id", "aggregate_type", "aggregate_id")
    readonly_fields = [field.name for field in OutboxEvent._meta.fields]
    ordering = ("-occurred_at", "-id")
    actions = ["replay_dead_letter_events"]

    def has_module_permission(self, request: HttpRequest) -> bool:
        return _has_jobs_capability(request)

    def has_view_permission(self, request: HttpRequest, obj: OutboxEvent | None = None) -> bool:
        return _has_jobs_capability(request)

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: OutboxEvent | None = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: OutboxEvent | None = None) -> bool:
        return False

    @admin.display(description="Payload")
    def payload_preview(self, obj: OutboxEvent) -> str:
        return format_html("<pre>{}</pre>", obj.payload)

    @admin.action(description="Replay selected dead-letter events")
    def replay_dead_letter_events(self, request: HttpRequest, queryset: QuerySet[OutboxEvent]) -> None:
        replayed = 0
        failed = 0
        actor_id = getattr(request.user, "public_id", None)
        if actor_id is None:
            self.message_user(request, "No actor identifier; replay refused.", level=messages.ERROR)
            return
        for event in queryset:
            try:
                outbox.replay_dead_letter(
                    event.event_id,
                    actor_id=str(actor_id),
                    reason="Admin operator replay action",
                )
                replayed += 1
            except Exception:
                failed += 1
        self.message_user(
            request,
            f"Replayed {replayed} event(s); {failed} skipped or failed.",
            level=messages.SUCCESS if failed == 0 else messages.WARNING,
        )


@admin.register(ProcessedEvent)
class ProcessedEventAdmin(admin.ModelAdmin):
    list_display = ("event_id", "handler_name", "event_type", "processed_at")
    search_fields = ("event_id", "handler_name", "event_type")
    readonly_fields = [field.name for field in ProcessedEvent._meta.fields]
    ordering = ("-processed_at",)

    def has_module_permission(self, request: HttpRequest) -> bool:
        return _has_jobs_capability(request)

    def has_view_permission(self, request: HttpRequest, obj: ProcessedEvent | None = None) -> bool:
        return _has_jobs_capability(request)

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: ProcessedEvent | None = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: ProcessedEvent | None = None) -> bool:
        return False


@admin.register(WorkerHeartbeat)
class WorkerHeartbeatAdmin(admin.ModelAdmin):
    list_display = ("kind", "name", "last_seen_at")
    list_filter = ("kind",)
    readonly_fields = [field.name for field in WorkerHeartbeat._meta.fields]
    ordering = ("kind", "name")

    def has_module_permission(self, request: HttpRequest) -> bool:
        return _has_observability_capability(request)

    def has_view_permission(self, request: HttpRequest, obj: WorkerHeartbeat | None = None) -> bool:
        return _has_observability_capability(request)

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(
        self, request: HttpRequest, obj: WorkerHeartbeat | None = None
    ) -> bool:
        return False

    def has_delete_permission(
        self, request: HttpRequest, obj: WorkerHeartbeat | None = None
    ) -> bool:
        return False
