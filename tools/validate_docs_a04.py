#!/usr/bin/env python3
"""Read-only documentation validator for Mission A0.4.

Checks counts, canonical dependency rules, state/event consistency, and the
presence of the approval package. It does not render Mermaid, compile SQL
triggers, or run any application, database, provider, or browser test.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
ARCH = DOCS / "architecture"
ADRS = ARCH / "ADRs"
DIAGRAMS = ARCH / "diagrams"
REPORT = DOCS / "reports" / "MISSION_A0_4_ARCHITECTURE_APPROVAL_PACKAGE.md"

errors: list[str] = []
warnings: list[str] = []


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def fail(msg: str) -> None:
    errors.append(msg)


def warn(msg: str) -> None:
    warnings.append(msg)


def require(label: str, text: str, needle: str, where: str) -> bool:
    if needle not in text:
        fail(f"Missing {label}: {needle!r} in {where}")
        return False
    return True


arch = read(ARCH / "SYSTEM_ARCHITECTURE.md")
adr004 = read(ADRS / "ADR-004-module-communication.md")
adr010 = read(ADRS / "ADR-010-live-inventory-concurrency.md")
adr011 = read(ADRS / "ADR-011-payment-boundaries.md")
adr012 = read(ADRS / "ADR-012-financial-ledger.md")
adr013 = read(ADRS / "ADR-013-owner-private-ledger-isolation.md")
baseline = read(DOCS / "product" / "PRODUCT_BASELINE.md")
matrix = read(ARCH / "TRACEABILITY_MATRIX.md")
od = read(ARCH / "OPEN_DECISIONS.md")
ts = read(ARCH / "TEST_STRATEGY.md")
tm = read(ARCH / "THREAT_MODEL.md")
readme = read(ROOT / "README.md")

# 1. Requirement and decision counts
base_ids = re.findall(r"\*\*(PRD-[A-Z]+-\d+)\s*\(", baseline)
matrix_ids = re.findall(r"^\|\s*(PRD-[A-Z]+-\d+)\s*\|", matrix, flags=re.M)
print(f"Baseline requirement IDs: {len(base_ids)} (unique {len(set(base_ids))})")
print(f"Traceability rows: {len(matrix_ids)} (unique {len(set(matrix_ids))})")
if len(set(base_ids)) != len(base_ids):
    fail("Duplicate requirement ID in PRODUCT_BASELINE.md")
if set(base_ids) != set(matrix_ids):
    fail("Requirement IDs differ between baseline and matrix")
if len(base_ids) != 84:
    fail(f"Expected 84 requirement IDs, found {len(base_ids)}")

od_ids = sorted(set(re.findall(r"###\s+(ODD-\d+)", od)))
print(f"Open decisions: {len(od_ids)} ({od_ids[0]}..{od_ids[-1]})")
if len(od_ids) != 32:
    fail(f"Expected 32 open decisions, found {len(od_ids)}")
for i in range(23, 33):
    oid = f"ODD-{i:02d}"
    if oid not in od_ids:
        fail(f"Missing {oid}")
    section = od.split(f"### {oid}")[1].split("### ")[0]
    if "**Status:** Open" not in section:
        fail(f"{oid} must remain Open")

# 2. ADRs
adr_files = sorted(ADRS.glob("ADR-*.md"))
print(f"ADR files: {len(adr_files)}")
if len(adr_files) != 21:
    fail(f"Expected 21 ADR files, found {len(adr_files)}")
for f in adr_files:
    text = read(f)
    if "**Status:** Proposed" not in text:
        fail(f"{f.name}: status is not Proposed")
    if "**Status:** Accepted" in text:
        fail(f"{f.name}: marked Accepted without independent approval")

# 3. Invariants and diagrams
inv_ids = sorted(set(re.findall(r"\|\s*(INV-\d+)\s*\|", ts)))
print(f"Critical invariants: {len(inv_ids)} ({inv_ids[0]}..{inv_ids[-1]})")
if len(inv_ids) not in (29, 33):
    fail(f"Expected 29 (A0.4) or 33 (A0.5) invariants, found {len(inv_ids)}")

mmd_files = sorted(DIAGRAMS.glob("*.mmd"))
print(f"Mermaid sources: {len(mmd_files)}")
if len(mmd_files) != 7:
    fail(f"Expected 7 Mermaid files, found {len(mmd_files)}")
valid_heads = ("flowchart ", "sequenceDiagram", "erDiagram")
for f in mmd_files:
    text = read(f)
    first = text.splitlines()[0].strip() if text.strip() else ""
    if not first.startswith(valid_heads):
        fail(f"{f.name}: unrecognized header {first!r}")
    if text.count("[") != text.count("]"):
        fail(f"{f.name}: unbalanced square brackets")
    if text.count("(") != text.count(")"):
        fail(f"{f.name}: unbalanced parentheses")
    for stale in ("core_outbox", "PAYMENT_TRANSACTION", "intent authorized", "attempt verified"):
        if stale in text:
            fail(f"{f.name}: stale text {stale!r}")

# 4. Dependency graph rules
dep_table = arch.split("### 5.1 Dependency table")[1].split("### 5.2")[0]
def dep_row(module: str) -> str:
    m = re.search(rf"^\|\s*{module}\s*\|.*$", dep_table, flags=re.M)
    return m.group(0) if m else ""

inventory_row = dep_row("inventory")
payments_row = dep_row("payments")
orders_row = dep_row("orders")
checkout_row = dep_row("checkout")
seo_row = dep_row("seo")
cms_row = dep_row("cms")
assistant_row = dep_row("assistant")
promotions_row = dep_row("promotions")
notifications_row = dep_row("notifications")
admin_row = dep_row("admin_console")

print("Dependency graph checks:")
for label, target, needle in [
    ("inventory does not depend on payments", inventory_row, "payments"),
    ("payments calls inventory services", payments_row, "inventory"),
    ("checkout->cart", checkout_row, "cart"),
    ("seo->cms", seo_row, "cms"),
    ("cms->reviews", cms_row, "reviews"),
    ("assistant->seo", assistant_row, "seo"),
    ("assistant->aquariums", assistant_row, "aquariums"),
    ("promotions->catalog", promotions_row, "catalog"),
    ("notifications->customers", notifications_row, "customers"),
    ("admin_console never private_ledger", admin_row, "never private_ledger"),
]:
    if label.startswith("inventory does not"):
        ok = needle not in target
    else:
        ok = needle in target
    print(f"- {label}: {'PASS' if ok else 'FAIL'}")
    if not ok:
        fail(f"Dependency rule failed: {label}")

exception_block = arch.split("**Same-layer exception table")[1].split("The following edges")[0]
for edge in ("checkout` → `cart", "seo` → `cms", "cms` → `reviews", "assistant` → `seo",
             "assistant` → `aquariums", "promotions` → `catalog", "payments` → `inventory",
             "orders` → `catalog", "aquariums` → `compatibility"):
    if edge not in exception_block:
        fail(f"Missing explicit same-layer exception: {edge}")

require("no private_ledger importer", arch, "**No module imports `private_ledger`.**", "SYSTEM_ARCHITECTURE")
require("inventory never reads payments", arch.lower(), "inventory never reads payments", "SYSTEM_ARCHITECTURE")

# 5. Livestock identity and inventory rules
for needle in ("tracking_mode", "animal_ref", "one `StockPool` per readiness class",
               "never offered in cart", "stores no stock quantity", "transfer (source pool"):
    if needle not in arch:
        fail(f"Missing inventory/identity rule: {needle!r}")
for needle in ("tracking_mode", "animal_ref", "one `StockPool` per readiness class", "never adds saleable quantity"):
    if needle not in adr010:
        fail(f"ADR-010 missing: {needle!r}")
if (
    "on_hand - reserved` when `readiness_class = 'ready_for_sale'" not in adr010
    and "CASE WHEN readiness_class = 'ready_for_sale' THEN on_hand - reserved - committed ELSE 0 END"
    not in adr010
):
    fail("ADR-010 saleable formula must restrict availability to ready_for_sale")
if "order_payment_state" in adr010 or "payments.queries" in arch.split("## 9.")[1]:
    fail("Inventory still references payments state query")

# 6. Payment/order state alignment
for needle in ("amount_mismatch", "captured", "fulfil_captured", "protect_reservation",
               "mark_captured", "order.needs_stock_resolution", "order.paid",
               "payment.captured", "no-expiry hold"):
    if needle not in arch:
        fail(f"SYSTEM_ARCHITECTURE missing payment rule: {needle!r}")
for needle in ("`amount_mismatch` is not terminal", "Unresolved (block new attempts while present): `initiated`, `redirected`, `verification_pending`, `unknown`, `amount_mismatch`",
               "`authorized` is not a stored state", "`captured`", "fulfil_captured"):
    if needle not in adr011:
        fail(f"ADR-011 missing state rule: {needle!r}")
if re.search(r"States:.*`authorized`", adr011):
    fail("ADR-011 still lists `authorized` as a stored state")
if "step 3a" not in adr011 or "step 3b" not in adr011:
    fail("ADR-011 capture/fulfilment steps missing")
if "mark_captured" not in adr011 or "protect_reservation" not in adr011:
    fail("ADR-011 missing inventory hold coordination")
if "Step 3b crashes" not in adr011 and "step 3b crashes" not in adr011:
    fail("ADR-011 missing crash recovery statement")

# 7. Financial integrity
for path, text, where in ((ARCH / "SYSTEM_ARCHITECTURE.md", arch, "SYSTEM_ARCHITECTURE"),):
    for needle in ("debit_amount_rial", "credit_amount_rial", "FOR SHARE", "settlement.recorded"):
        if needle not in text:
            fail(f"{where} missing financial rule: {needle!r}")
for needle in ("debit_amount_rial", "credit_amount_rial", "FOR SHARE", "single-row", "PaymentSettlement"):
    if needle not in adr012:
        fail(f"ADR-012 missing: {needle!r}")
if re.search(r"`debit_amount`|`credit_amount`", adr012):
    fail("ADR-012 still uses money column names without _rial")
if "accounting" not in arch.split("`settlement.recorded`")[1][:120] and "accounting" not in arch.split("`settlement.recorded`")[0][-120:]:
    warn("Check settlement producer wording")

# 8. Outbox/event consistency
require("canonical outbox model", arch, "Model `OutboxEvent`, table `jobs_outbox_event`", "SYSTEM_ARCHITECTURE")
require("financial dedupe retention", adr004, "retained indefinitely", "ADR-004")
require("financial dedupe retention (arch)", arch, "retained indefinitely", "SYSTEM_ARCHITECTURE")
catalogue = arch.split("### 5.4 Outbox ownership and canonical event catalogue")[1].split("## 6.")[0]
module_section = arch.split("## 6. Module responsibilities")[1].split("## 7.")[0]
produced: set[str] = set()
for line in module_section.splitlines():
    if "produces" in line:
        for name in re.findall(r"`([a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+)`", line):
            produced.add(name)
missing_events = sorted(e for e in produced if e not in catalogue)
print(f"Module-produced event names: {len(produced)}; not in catalogue: {len(missing_events)}")
if missing_events:
    fail(f"Events produced in section 6 missing from 5.4 catalogue: {missing_events}")
for event in ("payment.expired", "payment.fee_recorded", "order.needs_stock_resolution",
              "inventory.mortality_recorded", "refund.completed", "doa.claim.decided"):
    if event not in catalogue:
        fail(f"Canonical catalogue missing {event}")
if "payments settlement import" in catalogue:
    fail("settlement.recorded producer is still ambiguous")
if "`*`" in module_section and "Consumes: `*`" in module_section:
    fail("Wildcard consumer remains in module section")

# 9. Private ledger
for needle in ("Only the `web` process holds the `aip_private` credential", "worker` and `scheduler` have no private DB credential"):
    if needle.replace("`", "") not in arch.replace("`", ""):
        fail(f"SYSTEM_ARCHITECTURE missing private-ledger rule: {needle!r}")
for needle in ("**No credential, no connection alias access**", "aip_private_app", "aip_backup", "aip_private_backup"):
    if needle not in adr013:
        fail(f"ADR-013 missing credential matrix entry: {needle!r}")
if "No module imports it" not in adr013:
    fail("ADR-013 missing no-import rule")

# 10. Mobile acceptance
for width in ("320", "360", "375", "390", "430", "768", "1024", "1280", "1440"):
    if f"| {width} |" not in arch:
        fail(f"Mobile viewport matrix missing {width}")
if "MOB-16" not in ts or "MOB-01" not in ts:
    fail("TEST_STRATEGY missing MOB acceptance criteria")
if "separate" not in arch.lower() or "Mobile target" not in arch or "Desktop target" not in arch:
    fail("Independent mobile/desktop budgets not clearly present")
for needle in ("44×44", "RTL/LTR", "separate mobile and desktop"):
    if needle.lower() not in ts.lower():
        fail(f"TEST_STRATEGY missing mobile criterion text: {needle}")

# 11. Canonical / stale terms across docs (excluding preserved reports)
stale_patterns = {
    r"core_outbox": "stale outbox name",
    r"PaymentTransaction": "stale payment entity name",
    r"available = on_hand - reserved` for `ready_for_sale`/`ready_for_shipping`": "stale availability rule",
    r"order_payment_state": "stale inventory->payments query",
    r"inventory\.stock_changed": "stale event name",
}
print("Stale-term scan:")
for pat, msg in stale_patterns.items():
    hits = 0
    for p in DOCS.rglob("*.md"):
        if "reports" in p.parts:
            continue
        for m in re.finditer(pat, read(p)):
            line = read(p)[: m.start()].count("\n") + 1
            context = read(p).splitlines()[line - 1]
            if any(w in context.lower() for w in ("removed", "not a canonical", "rejected", "legacy", "stale", "no longer", "resolved")):
                continue
            fail(f"{p.relative_to(ROOT)}:{line}: {msg}: {context.strip()[:120]}")
            hits += 1
    print(f"- {msg}: {'PASS' if hits == 0 else 'FAIL'}")

# 12. Approval package presence and sections
print("Approval package check:")
if not REPORT.exists():
    fail("Missing docs/reports/MISSION_A0_4_ARCHITECTURE_APPROVAL_PACKAGE.md")
else:
    report = read(REPORT)
    for heading in (
        "## 1. Repository verification",
        "## 2. Final module architecture",
        "## 3. Critical data models",
        "## 4. Critical workflows",
        "## 5. Financial integrity",
        "## 6. Private ledger security",
        "## 7. Mobile UX acceptance",
        "## 8. Open decisions",
        "## 9. Consistency validation",
        "## 10. Independent self-critique",
        "## 11. Implementation readiness",
    ):
        if heading not in report:
            fail(f"Approval package missing section: {heading}")
    for verdict in ("READY FOR INDEPENDENT APPROVAL", "READY WITH CONDITIONS", "NOT READY"):
        if verdict in report:
            break
    else:
        fail("Approval package has no allowed verdict")
    print(f"- 11 required sections present: {'PASS' if all(h in report for h in ('## 1.', '## 11.')) else 'CHECK'}")

# 13. Historical A0.4 stage was documentation-only; implementation files now
# exist after approved A1/A1.1/A2 work. Keep a warning, not a failure.
for bad in ("manage.py", "pyproject.toml", "requirements.txt", "package.json", "Dockerfile", "docker-compose.yml"):
    if (ROOT / bad).exists():
        warn(f"Implementation file present after A0.4 documentation stage: {bad}")

# 14. README consistency
if "MISSION_A0_4_ARCHITECTURE_APPROVAL_PACKAGE" not in readme:
    fail("README does not link the A0.4 approval package")
if "READY FOR INDEPENDENT APPROVAL" not in readme:
    fail("README verdict is not updated")

print(f"\nStructural errors: {len(errors)}")
for e in errors:
    print(f"ERROR: {e}")
print(f"Warnings: {len(warnings)}")
for w in warnings:
    print(f"WARNING: {w}")

# Print key check summary (computed above)
print("\nA0.4 key checks:")
print("- module dependency graph (inventory no payments, payments->inventory, same-layer exceptions): "
      + ("PASS" if not any("Dependency rule failed" in e or "Missing explicit same-layer" in e for e in errors) else "FAIL"))
print("- livestock/inventory identity + tracking mode: "
      + ("PASS" if not any("inventory/identity rule" in e or "ADR-010 missing" in e for e in errors) else "FAIL"))
print("- payment/order state and event alignment: "
      + ("PASS" if not any("payment rule" in e or "ADR-011 missing" in e for e in errors) else "FAIL"))
print("- financial integrity (FOR SHARE, _rial, settlement): "
      + ("PASS" if not any("financial rule" in e or "ADR-012 missing" in e for e in errors) else "FAIL"))
print("- outbox/event catalogue consistency: "
      + ("PASS" if not any("event" in e.lower() and ("catalogue" in e.lower() or "missing" in e.lower()) for e in errors) else "FAIL"))
print("- private ledger credential matrix: "
      + ("PASS" if not any("private" in e.lower() for e in errors) else "FAIL"))
print("- mobile acceptance matrix and budgets: "
      + ("PASS" if not any("mobile" in e.lower() for e in errors) else "FAIL"))
print("- approval package sections: "
      + ("PASS" if not any("Approval package" in e for e in errors) else "FAIL"))

sys.exit(1 if errors else 0)
