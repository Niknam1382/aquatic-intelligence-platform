from __future__ import annotations

import uuid
from collections.abc import Iterable
from typing import ClassVar

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, Group, PermissionsMixin
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import models
from django.db.models.base import ModelBase
from django.db.models.functions import Lower
from django.utils import timezone


class UserManager(BaseUserManager["User"]):
    use_in_migrations = True

    def _validate_email(self, email: str) -> str:
        if not email:
            raise ValueError("An email address is required.")
        normalized = self.normalize_email(email).strip().lower()
        validate_email(normalized)
        return normalized

    def create_user(self, email: str, password: str | None = None, **extra_fields: object) -> User:
        normalized = self._validate_email(email)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        user = self.model(email=normalized, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, email: str, password: str, **extra_fields: object) -> User:
        if not password:
            raise ValueError("A password is required for a superuser.")
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        return self.create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """Custom user. Email is the login identifier; public UUID is the public identifier."""

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    email = models.EmailField(max_length=254, unique=True)
    full_name = models.CharField(max_length=150, blank=True)
    phone_number = models.CharField(max_length=32, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS: ClassVar[list[str]] = []

    class Meta:
        db_table = "identity_user"
        constraints = [
            models.UniqueConstraint(Lower("email"), name="identity_user_email_ci_unique"),
        ]

    def clean(self) -> None:
        super().clean()
        try:
            self.email = self.__class__.objects.normalize_email(self.email).strip().lower()
            validate_email(self.email)
        except ValidationError:
            raise
        except Exception as exc:
            raise ValidationError({"email": str(exc)}) from exc

    def save(
        self,
        *,
        force_insert: bool | tuple[ModelBase, ...] = False,
        force_update: bool = False,
        using: str | None = None,
        update_fields: Iterable[str] | None = None,
    ) -> None:
        if self.email:
            self.email = self.email.strip().lower()
        super().save(
            force_insert=force_insert,
            force_update=force_update,
            using=using,
            update_fields=update_fields,
        )

    def get_full_name(self) -> str:
        return self.full_name or self.email

    def get_short_name(self) -> str:
        return self.full_name.split(" ")[0] if self.full_name else self.email

    def __str__(self) -> str:
        return self.email


class Role(models.Model):
    code = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    is_system = models.BooleanField(default=True)
    group = models.OneToOneField(
        Group,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="aip_role",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "identity_role"
        ordering = ["code"]

    def __str__(self) -> str:
        return self.code


class UserRole(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="role_memberships")
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="user_roles")
    assigned_by = models.UUIDField(null=True, blank=True)
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "identity_user_role"
        constraints = [
            models.UniqueConstraint(fields=["user", "role"], name="identity_user_role_unique"),
        ]
        indexes = [
            models.Index(fields=["role", "user"], name="identity_user_role_lookup_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.user_id}:{self.role_id}"


class LoginAttempt(models.Model):
    """Bounded PostgreSQL fallback record for login throttling.

    Stores only a SHA-256 hash of the normalized identifier or IP; never raw
    passwords, tokens, or email addresses. Rows are short-lived and purged.
    """

    SCOPE_ACCOUNT = "account"
    SCOPE_IP = "ip"
    SCOPE_CHOICES = [(SCOPE_ACCOUNT, "Account"), (SCOPE_IP, "IP address")]

    id = models.BigAutoField(primary_key=True)
    scope = models.CharField(max_length=16, choices=SCOPE_CHOICES)
    key_hash = models.CharField(max_length=64)
    failure_count = models.PositiveIntegerField(default=0)
    window_started_at = models.DateTimeField()
    blocked_until = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "identity_login_attempt"
        constraints = [
            models.UniqueConstraint(
                fields=["scope", "key_hash"], name="identity_login_attempt_key_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(scope__in=["account", "ip"]),
                name="identity_login_attempt_scope_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["updated_at"], name="identity_login_cleanup_idx"),
            models.Index(fields=["blocked_until"], name="identity_login_block_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.scope}:{self.key_hash[:12]}"


class MFADevice(models.Model):
    """Confirmed TOTP factor for a privileged account.

    The TOTP secret is stored encrypted (Fernet) and never logged. Only one
    active TOTP device is allowed per account.
    """

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="mfa_device")
    secret_encrypted = models.TextField()
    confirmed_at = models.DateTimeField(null=True, blank=True)
    last_used_step = models.BigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "identity_mfa_device"
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(secret_encrypted=""),
                name="identity_mfa_device_secret_nonempty",
            ),
        ]

    def __str__(self) -> str:
        return f"MFA:{self.user_id}:{'confirmed' if self.confirmed_at else 'pending'}"


class RecoveryCode(models.Model):
    """Single-use hashed MFA recovery code."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="recovery_codes")
    code_hash = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "identity_recovery_code"
        constraints = [
            models.UniqueConstraint(fields=["user", "code_hash"], name="identity_recovery_code_unique"),
        ]
        indexes = [
            models.Index(fields=["user", "used_at"], name="identity_recovery_lookup_idx"),
        ]

    def __str__(self) -> str:
        return f"RecoveryCode:{self.user_id}:{'used' if self.used_at else 'unused'}"
