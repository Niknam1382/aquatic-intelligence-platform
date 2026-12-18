"""Validate A4 commerce documentation, open-decision boundaries, and report presence."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
errors: list[str] = []


def read(path: str) -> str:
    target = ROOT / path
    if not target.exists():
        errors.append(f"Missing file: {path}")
        return ""
    return target.read_text(encoding="utf-8")


commerce = read("docs/commerce/COMMERCE_FOUNDATION.md")
master = read("docs/reports/MASTER_A1_A4_VERIFICATION_REPORT.md")
mission = read("docs/reports/MISSION_A4_COMMERCE_FOUNDATION_REPORT.md")
operations = read("docs/operations/OPERATIONS.md")
development = read("docs/development/DEVELOPMENT.md")
readme = read("README.md")

for token in [
    "payments.services.initiate",
    "captured_awaiting_commit",
    "needs_stock_resolution",
    "AIP_COMMERCE_CHECKOUT_ENABLED",
    "AIP_PAYMENT_TEST_ADAPTER_ENABLED",
    "resolved_refunded",
    "TestGateway",
    "ODD-03",
    "ODD-02",
    "ODD-04",
    "ODD-17",
    "ODD-18",
    "ODD-28",
]:
    if token not in commerce:
        errors.append(f"COMMERCE_FOUNDATION missing token: {token}")

for name, text in (("master", master), ("mission", mission)):
    for token in ["pytest", "PostgreSQL", "Playwright", "RTL", "LTR", "ODD-03", "TestGateway"]:
        if token.lower() not in text.lower():
            errors.append(f"{name} report missing token: {token}")

for name, text in (
    ("OPERATIONS", operations),
    ("DEVELOPMENT", development),
    ("README", readme),
):
    if "commerce" not in text.lower():
        errors.append(f"{name} does not mention commerce")

# No fake provider or refund claims in production configuration.
production = read("config/settings/production.py")
if "AIP_COMMERCE_CHECKOUT_ENABLED = False" not in production:
    errors.append("Production must keep AIP_COMMERCE_CHECKOUT_ENABLED = False")
if "AIP_PAYMENT_TEST_ADAPTER_ENABLED = False" not in production:
    errors.append("Production must keep AIP_PAYMENT_TEST_ADAPTER_ENABLED = False")
if "resolved_refunded" in commerce and "not available" not in commerce and "unavailable" not in commerce:
    errors.append("Commerce doc must state resolved_refunded is unavailable")

if errors:
    print("A4 documentation validation failed:")
    for error in errors:
        print(f"- {error}")
    raise SystemExit(1)
print("A4 documentation validation passed.")
