from __future__ import annotations

from django.contrib import admin
from django.http import HttpRequest

from apps.l1.identity.forms import UserChangeForm, UserCreationForm
from apps.l1.identity.models import Role, User, UserRole


def _has_identity_capability(request: HttpRequest, capability: str) -> bool:
    from apps.l1.identity.capabilities import can

    return bool(
        request.user.is_active
        and request.user.is_staff
        and can(request.user, capability)
    )


class UserRoleInline(admin.TabularInline):
    model = UserRole
    extra = 0
    readonly_fields = ("assigned_at", "assigned_by")
    can_delete = False

    def has_add_permission(self, request: HttpRequest, obj: User | None = None) -> bool:
        return False


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    list_display = ("email", "full_name", "is_active", "is_staff", "is_superuser", "date_joined")
    list_filter = ("is_active", "is_staff", "is_superuser")
    search_fields = ("email", "full_name")
    ordering = ("email",)
    readonly_fields = ("public_id", "date_joined", "created_at", "updated_at", "last_login")
    inlines = [UserRoleInline]
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Profile", {"fields": ("full_name", "phone_number")}),
        (
            "Access",
            {
                "fields": ("is_active", "is_staff", "is_superuser"),
                "description": "Roles are assigned through the identity role service.",
            },
        ),
        (
            "Identifiers and dates",
            {"fields": ("public_id", "last_login", "date_joined", "created_at", "updated_at")},
        ),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "full_name",
                    "phone_number",
                    "password1",
                    "password2",
                    "is_active",
                    "is_staff",
                ),
            },
        ),
    )

    def has_module_permission(self, request: HttpRequest) -> bool:
        return _has_identity_capability(request, "identity.manage_users")

    def has_view_permission(self, request: HttpRequest, obj: User | None = None) -> bool:
        return _has_identity_capability(request, "identity.manage_users")

    def has_add_permission(self, request: HttpRequest) -> bool:
        return _has_identity_capability(request, "identity.manage_users")

    def has_change_permission(self, request: HttpRequest, obj: User | None = None) -> bool:
        return _has_identity_capability(request, "identity.manage_users")

    def has_delete_permission(self, request: HttpRequest, obj: User | None = None) -> bool:
        return False


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "is_system", "group")
    readonly_fields = [field.name for field in Role._meta.fields]
    ordering = ("code",)

    def has_module_permission(self, request: HttpRequest) -> bool:
        return _has_identity_capability(request, "identity.manage_roles")

    def has_view_permission(self, request: HttpRequest, obj: Role | None = None) -> bool:
        return _has_identity_capability(request, "identity.manage_roles")

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Role | None = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Role | None = None) -> bool:
        return False
