from __future__ import annotations

import pytest
from django.test import Client

from apps.l0.core import i18n
from apps.l0.jobs.models import WorkerHeartbeat
from apps.l0.jobs.services import record_heartbeat


@pytest.mark.django_db
def test_root_redirects_to_default_language():
    response = Client().get("/")
    assert response.status_code == 302
    assert response["Location"] == "/fa/"


@pytest.mark.django_db
def test_persian_rtl_shell():
    response = Client().get("/fa/")
    assert response.status_code == 200
    body = response.content.decode()
    assert '<html lang="fa" dir="rtl"' in body
    assert "پلتفرم هوش آبزیان" in body
    assert 'aria-current="page"' in body
    assert 'href="/en/"' in body
    assert "skip-link" in body
    assert 'aria-label="ناوبری اصلی"' in body
    assert "/healthz" in body and "/readyz" in body


@pytest.mark.django_db
def test_english_ltr_shell():
    response = Client().get("/en/")
    assert response.status_code == 200
    body = response.content.decode()
    assert '<html lang="en" dir="ltr"' in body
    assert "Aquatic Intelligence Platform" in body
    assert "A calm, precise core for aquatic commerce and intelligence." in body
    assert 'href="/fa/"' in body


@pytest.mark.django_db
def test_english_disable_returns_404_and_keeps_translations():
    i18n.set_language_enabled(actor_id=None, code="en", enabled=False)
    client = Client()
    response = client.get("/en/")
    assert response.status_code == 404
    body = response.content.decode()
    assert "This language is not available." in body
    assert 'href="/en/"' not in client.get("/fa/").content.decode()
    # Status fragment for disabled language also returns 404.
    assert client.get("/en/status/").status_code == 404
    # A missing-translation-like stored value is untouched by the toggle.
    from apps.l0.core.services import get_setting, set_setting

    set_setting(key="cms.fixture", value={"en": "kept"}, actor_id=None)
    assert get_setting("cms.fixture") == {"en": "kept"}
    # Re-enabling restores all English URLs immediately.
    i18n.set_language_enabled(actor_id=None, code="en", enabled=True)
    response = client.get("/en/")
    assert response.status_code == 200
    assert "Aquatic Intelligence Platform" in response.content.decode()
    assert 'href="/en/"' in client.get("/fa/").content.decode()


@pytest.mark.django_db
def test_unknown_paths_return_404_page():
    response = Client().get("/does-not-exist/")
    assert response.status_code == 404
    assert "صفحه پیدا نشد" in response.content.decode()


@pytest.mark.django_db
def test_theme_cookie_and_toggle_route():
    client = Client()
    # Default theme follows the system preference via CSS variables.
    response = client.get("/fa/")
    assert '<html lang="fa" dir="rtl" data-theme="system"' in response.content.decode()

    response = client.get("/preferences/theme/dark/?next=/en/")
    assert response.status_code == 302
    assert response["Location"] == "/en/"
    assert response.cookies["aip_theme"].value == "dark"

    client.cookies["aip_theme"] = "dark"
    response = client.get("/fa/")
    body = response.content.decode()
    assert 'data-theme="dark"' in body
    assert "پوسته روشن" in body
    css_source = (
        __import__("pathlib").Path(__file__).resolve().parent.parent
        / "static_src"
        / "css"
        / "input.css"
    ).read_text(encoding="utf-8")
    assert "--bg: #051211" in css_source

    # External next URL is rejected.
    response = client.get("/preferences/theme/light/?next=https://evil.example/")
    assert response.status_code == 302
    assert response["Location"] == "/"
    # Invalid theme value is rejected.
    assert client.get("/preferences/theme/neon/").status_code == 400


@pytest.mark.django_db
def test_shell_includes_accessibility_and_progressive_enhancement():
    body = Client().get("/fa/").content.decode()
    assert '<main id="main"' in body
    assert body.count("<h1") == 1
    assert "Skip to main content" in body or "رفتن به محتوای اصلی" in body
    assert "hx-get=" in body
    assert "x-data=" in body
    assert "aria-label" in body
    assert "<noscript>" in body


@pytest.mark.django_db
def test_status_fragment_renders_dependencies_separately():
    record_heartbeat(WorkerHeartbeat.KIND_WORKER, "test-worker")
    record_heartbeat(WorkerHeartbeat.KIND_SCHEDULER, "scheduler")
    response = Client().get("/fa/status/")
    assert response.status_code == 200
    body = response.content.decode()
    assert "پایگاه داده" in body
    assert "کارگر" in body
    assert "ok" in body


@pytest.mark.django_db
def test_security_headers_csp_and_csrf():
    response = Client().get("/en/")
    assert response.status_code == 200
    csp = response["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert "script-src 'self'" in csp
    assert "unsafe-inline" not in csp
    assert "unsafe-eval" not in csp
    assert response["X-Frame-Options"] == "DENY"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Referrer-Policy"] == "same-origin"
    assert "X-Request-ID" in response

    # CSRF protection is enforced for state-changing requests.
    csrf_client = Client(enforce_csrf_checks=True)
    blocked = csrf_client.post("/admin/login/", {"username": "a@b.c", "password": "x"})
    assert blocked.status_code == 403

    # GET on the health endpoint only; POST is not allowed.
    assert Client().post("/healthz").status_code == 405


def test_csp_refuses_unsafe_values(settings):
    from django.core.checks import run_checks

    settings.DEBUG = False
    settings.SECURE_CSP = {"script-src": ["'self'", "'unsafe-eval'"]}
    errors = [msg for msg in run_checks() if msg.id == "observability.E001"]
    assert errors
