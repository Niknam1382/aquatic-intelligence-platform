"""Public compatibility checker and staff rule administration."""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse, HttpResponseForbidden
from django.shortcuts import render
from django.utils import translation
from django.views.decorators.http import require_http_methods

from apps.l0.core import i18n
from apps.l0.core.errors import AppError
from apps.l1.identity.capabilities import can
from apps.l2.species import queries as species_queries
from apps.l3.compatibility import services
from apps.l3.compatibility.models import RESULT_CHOICES, RULE_TYPE_CHOICES, CompatibilityRule, RuleSet


def _guard(request: HttpRequest, language: str) -> HttpResponse | None:
    request.shell_language = language  # type: ignore[attr-defined]
    if language not in i18n.SUPPORTED_LANGUAGES or not i18n.language_enabled(language):
        with translation.override(language if language in i18n.SUPPORTED_LANGUAGES else "fa"):
            return render(request, "404.html", {}, status=404)
    return None


@require_http_methods(["GET", "POST"])
def compatibility_checker(request: HttpRequest, language: str) -> HttpResponse:
    response = _guard(request, language)
    if response is not None:
        return response
    with translation.override(language):
        species = species_queries.list_published_profiles(language=language)
        result = None
        error = ""
        status = 200
        form = {
            "species_ids": request.POST.getlist("species_id") if request.method == "POST" else [],
            "volume_liters": request.POST.get("volume_liters", "") if request.method == "POST" else "",
            "temperature_c": request.POST.get("temperature_c", "") if request.method == "POST" else "",
            "ph": request.POST.get("ph", "") if request.method == "POST" else "",
            "gh": request.POST.get("gh", "") if request.method == "POST" else "",
            "kh": request.POST.get("kh", "") if request.method == "POST" else "",
            "tds": request.POST.get("tds", "") if request.method == "POST" else "",
        }
        if request.method == "POST":
            payload: dict[str, object] = {
                "species": [{"species_id": sid, "count": 1} for sid in form["species_ids"] if sid]
            }
            for key in ("volume_liters", "temperature_c", "ph", "gh", "kh", "tds"):
                if form[key] not in ("", None):
                    payload[key] = form[key]
            try:
                result = services.evaluate(payload, language=language)
            except AppError as exc:
                error = exc.message
                status = 400
            except Exception:
                error = (
                    "The compatibility input could not be evaluated."
                    if language == "en"
                    else "ورودی سازگاری قابل ارزیابی نیست."
                )
                status = 400
        return render(
            request,
            "compatibility/checker.html",
            {
                "language": language,
                "is_home": False,
                "species": species,
                "result": result,
                "error": error,
                "form": form,
                "result_labels": dict(RESULT_CHOICES),
                "seo": {
                    "title": translation.gettext("Compatibility checker"),
                    "description": translation.gettext("Deterministic, versioned compatibility checks."),
                    "canonical": request.build_absolute_uri(f"/{language}/compatibility/"),
                    "robots": "index, follow",
                    "og_type": "website",
                    "alternate_links": [],
                },
            },
            status=status,
        )


def _staff_allowed(request: HttpRequest, capability: str) -> bool:
    user = getattr(request, "user", None)
    return bool(
        user is not None
        and user.is_authenticated
        and user.is_active
        and user.is_staff
        and can(user, capability)
    )


@require_http_methods(["GET", "POST"])
def manage_rules(request: HttpRequest, language: str) -> HttpResponse:
    if not _staff_allowed(request, "compatibility.manage") and not _staff_allowed(
        request, "compatibility.publish"
    ):
        return HttpResponseForbidden("Compatibility management access is required.")
    request.shell_language = language  # type: ignore[attr-defined]
    message = ""
    error = ""
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            if action == "create_ruleset":
                services.create_rule_set(
                    actor=request.user,
                    notes=request.POST.get("notes", ""),
                )
                message = "Draft rule set created."
            elif action == "add_rule":
                rule_set = RuleSet.objects.filter(pk=request.POST.get("rule_set_id") or 0).first()
                if rule_set is None:
                    raise AppError("Rule set not found.")
                params_text = request.POST.get("params", "{}")
                import json

                params = json.loads(params_text)
                services.add_rule(
                    actor=request.user,
                    rule_set=rule_set,
                    code=request.POST.get("code", ""),
                    rule_type=request.POST.get("rule_type", ""),
                    severity=request.POST.get("severity", ""),
                    message_fa=request.POST.get("message_fa", ""),
                    message_en=request.POST.get("message_en", ""),
                    params=params,
                    subject_species=request.POST.get("subject_species") or None,
                    object_species=request.POST.get("object_species") or None,
                    evidence_reference=request.POST.get("evidence_reference", ""),
                )
                message = "Rule added."
            elif action == "add_source":
                rule_set = RuleSet.objects.filter(pk=request.POST.get("rule_set_id") or 0).first()
                if rule_set is None:
                    raise AppError("Rule set not found.")
                services.add_rule_source(
                    actor=request.user,
                    rule_set=rule_set,
                    title=request.POST.get("title", ""),
                    citation=request.POST.get("citation", ""),
                    url=request.POST.get("url", ""),
                )
                message = "Source added."
            elif action == "publish_ruleset":
                rule_set = RuleSet.objects.filter(pk=request.POST.get("rule_set_id") or 0).first()
                if rule_set is None:
                    raise AppError("Rule set not found.")
                services.publish_rule_set(actor=request.user, rule_set=rule_set)
                message = "Rule set published."
        except AppError as exc:
            error = exc.message
        except Exception as exc:
            error = str(exc)[:300]
    with translation.override(language):
        return render(
            request,
            "compatibility/manage_rules.html",
            {
                "language": language,
                "is_home": False,
                "rule_sets": RuleSet.objects.prefetch_related("rules", "sources").order_by("-version"),
                "species": species_queries.list_all_profiles(),
                "rule_types": RULE_TYPE_CHOICES,
                "result_choices": RESULT_CHOICES,
                "message": message,
                "error": error,
                "rules_count": CompatibilityRule.objects.count(),
            },
        )
