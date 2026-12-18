from __future__ import annotations

from django.contrib import admin
from django.http import HttpRequest

from apps.l0.core.models import FeatureFlag, PlatformSetting


def _has_capability(request: HttpRequest, capability: str) -> bool:
    from apps.l0.core import hooks

    return bool(
        request.user.is_active
        and request.user.is_staff
        and hooks.has_capability(request.user, capability)
    )


@admin.register(FeatureFlag)
class FeatureFlagAdmin(admin.ModelAdmin):
    list_display = ("key", "enabled", "description", "updated_at")
    list_filter = ("enabled",)
    search_fields = ("key", "description")
    readonly_fields = ("created_at", "updated_at", "updated_by")

    def has_module_permission(self, request: HttpRequest) -> bool:
        return _has_capability(request, "platform.flags.manage")

    def has_view_permission(self, request: HttpRequest, obj: FeatureFlag | None = None) -> bool:
        return _has_capability(request, "platform.flags.manage")

    def has_add_permission(self, request: HttpRequest) -> bool:
        return _has_capability(request, "platform.flags.manage")

    def has_change_permission(self, request: HttpRequest, obj: FeatureFlag | None = None) -> bool:
        return _has_capability(request, "platform.flags.manage")

    def has_delete_permission(self, request: HttpRequest, obj: FeatureFlag | None = None) -> bool:
        return False

    def save_model(self, request: HttpRequest, obj: FeatureFlag, form: object, change: bool) -> None:
        if request.user.is_authenticated:
            obj.updated_by = getattr(request.user, "public_id", None)
        super().save_model(request, obj, form, change)


@admin.register(PlatformSetting)
class PlatformSettingAdmin(admin.ModelAdmin):
    list_display = ("key", "description", "updated_at")
    search_fields = ("key",)
    readonly_fields = ("created_at", "updated_at", "updated_by")

    def has_module_permission(self, request: HttpRequest) -> bool:
        return _has_capability(request, "platform.settings.manage")

    def has_view_permission(self, request: HttpRequest, obj: PlatformSetting | None = None) -> bool:
        return _has_capability(request, "platform.settings.manage")

    def has_add_permission(self, request: HttpRequest) -> bool:
        return _has_capability(request, "platform.settings.manage")

    def has_change_permission(
        self, request: HttpRequest, obj: PlatformSetting | None = None
    ) -> bool:
        return _has_capability(request, "platform.settings.manage")

    def has_delete_permission(
        self, request: HttpRequest, obj: PlatformSetting | None = None
    ) -> bool:
        return False

    def save_model(
        self, request: HttpRequest, obj: PlatformSetting, form: object, change: bool
    ) -> None:
        if request.user.is_authenticated:
            obj.updated_by = getattr(request.user, "public_id", None)
        super().save_model(request, obj, form, change)
