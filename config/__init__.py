"""Django project configuration for Aquatic Intelligence Platform."""

from .celery import app as celery_app

__all__ = ("celery_app",)
