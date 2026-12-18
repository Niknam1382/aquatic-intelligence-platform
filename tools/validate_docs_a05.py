#!/usr/bin/env python3
"""Read-only documentation validator for Mission A0.5.

Checks counts, canonical dependency rules, inventory bucket/movement rules,
payment/order state separation, settlement ownership, outbox retention,
private-ledger privileges, mobile acceptance, and the final report.
It does not render Mermaid, compile SQL triggers, or run any application,
database, provider, LLM, browser, mobile, or performance test.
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
REPORT = DOCS / "reports" / "MISSION_A0_5_FINAL_ARCHITECTURE_REPORT.md"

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

# 1. Counts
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

adr_files = sorted(ADRS.glob("ADR-*.md"))
print(f"ADR files: {len(adr_files)}")
if len(adr_files) != 21:
    fail(f"Expected 21 ADR files, found {len(adr_files)}")
for f in adr_files:
    t = read(f)
    if "**Status:** Proposed" not in t:
        fail(f"{f.name}: status is not Proposed")
    if "**Status:** Accepted" in t:
        fail(f"{f.name}: marked Accepted without independent approval")

inv_ids = sorted(set(re.findall(r"\|\s*(INV-\d+)\s*\|", ts)))
print(f"Critical invariants: {len(inv_ids)} ({inv_ids[0]}..{inv_ids[-1]})")
if len(inv_ids) != 33:
    fail(f"Expected 33 invariants (INV-01..INV-33), found {len(inv_ids)}")

mmd_files = sorted(DIAGRAMS.glob("*.mmd"))
print(f"Mermaid sources: {len(mmd_files)}")
if len(mmd_files) != 7:
    fail(f"Expected 7 Mermaid files, found {len(mmd_files)}")
valid_heads = ("flowchart ", "sequenceDiagram", "erDiagram")
for f in mmd_files:
    t = read(f)
    first = t.splitlines()[0].strip() if t.strip() else ""
    if not first.startswith(valid_heads):
        fail(f"{f.name}: unrecognized header {first!r}")
    if t.count("[") != t.count("]"):
        fail(f"{f.name}: unbalanced square brackets")
    if t.count("(") != t.count(")"):
        fail(f"{f.name}: unbalanced parentheses")
    for stale in ("core_outbox", "PAYMENT_TRANSACTION", "intent authorized", "attempt verified"):
        if stale in t:
            fail(f"{f.name}: stale text {stale!r}")

# 2. Dependency graph and ownership
dep_table = arch.split("### 5.1 Dependency table")[1].split("### 5.2")[0]
def dep_row(module: str) -> str:
    m = re.search(rf"^\|\s*{module}\s*\|.*$", dep_table, flags=re.M)
    return m.group(0) if m else ""

print("Dependency graph checks:")
for label, target, needle, negate in [
    ("inventory does not depend on payments", dep_row("inventory"), "payments", True),
    ("payments calls inventory services", dep_row("payments"), "inventory", False),
    ("shipping calls inventory services", dep_row("shipping"), "inventory", False),
    ("checkout->cart", dep_row("checkout"), "cart", False),
    ("seo->cms", dep_row("seo"), "cms", False),
    ("cms->reviews", dep_row("cms"), "reviews", False),
    ("assistant->seo", dep_row("assistant"), "seo", False),
    ("assistant->aquariums", dep_row("assistant"), "aquariums", False),
    ("promotions->catalog", dep_row("promotions"), "catalog", False),
    ("orders->catalog", dep_row("orders"), "catalog", False),
    ("accounting does not import payments module", dep_row("accounting"), "payments", True),
    ("admin_console never private_ledger", dep_row("admin_console"), "never private_ledger", False),
]:
    ok = (needle not in target) if negate else (needle in target)
    print(f"- {label}: {'PASS' if ok else 'FAIL'}")
    if not ok:
        fail(f"Dependency rule failed: {label}")

exception_block = arch.split("**Same-layer exception table")[1].split("The following edges")[0]
for edge in ("checkout` → `cart", "seo` → `cms", "cms` → `reviews", "assistant` → `seo",
             "assistant` → `aquariums", "promotions` → `catalog", "shipping` → `inventory",
             "shipping` → `orders", "payments` → `orders", "payments` → `inventory",
             "orders` → `catalog", "aquariums` → `compatibility"):
    if edge not in exception_block:
        fail(f"Missing explicit same-layer exception: {edge}")
require("no private_ledger importer", arch, "**No module imports `private_ledger`.**", "SYSTEM_ARCHITECTURE")
require("inventory never reads payments", arch.lower(), "inventory never reads payments", "SYSTEM_ARCHITECTURE")
for owner_needle in ("`InventoryItem`", "`StockPool`", "`StockUnit`", "`IndividualAnimal`",
                     "`BreedingBatch`", "`PaymentAttempt`", "`PaymentSettlement`",
                     "`OutboxEvent`", "`JournalEntry`", "`ProductShippingAssignment`"):
    if owner_needle not in arch:
        fail(f"SYSTEM_ARCHITECTURE missing canonical owner entity: {owner_needle}")

# 3. Inventory bucket, unit, and movement rules
print("Inventory model checks:")
inv_needles = (
    ("reserved + committed <= on_hand", "pool sum check"),
    ("on_hand - reserved - committed", "saleable formula"),
    ("reserved = 0 AND committed = on_hand", "ready_for_shipping committed-only rule"),
    ("ready_for_shipping` is a fulfilment staging", "fulfilment staging statement"),
    ("Reserved stock is never reclassified", "reserved reclassify prohibition"),
    ("committed stock moves only between `ready_for_sale` and `ready_for_shipping`", "committed reclassify rule"),
    ("dispatch", "physical dispatch"),
)
for needle, label in inv_needles:
    if needle not in arch:
        fail(f"SYSTEM_ARCHITECTURE missing inventory rule ({label}): {needle!r}")
for needle in ("`on_hand`", "`reserved`", "`committed`", "reserved + committed <= on_hand",
               "on_hand - reserved - committed", "ready_for_shipping", "reserved = 0 AND committed = on_hand",
               "Reserved stock is never reclassified", "committed stock moves only between `ready_for_sale` and `ready_for_shipping`",
               "historical cumulative counter", "Physical stock does not decrease at payment capture or order commitment",
               "dispatch"):
    if needle not in adr010:
        fail(f"ADR-010 missing: {needle!r}")
for kind in ("intake", "reservation", "reservation_release", "reservation_expire", "commitment",
             "commit_release", "packing", "dispatch", "delivery", "reclassify", "damage",
             "damage_to_loss", "mortality", "loss", "customer_return", "supplier_return",
             "reconciliation_gain", "reconciliation_loss", "manual_adjustment"):
    if f"`{kind}`" not in adr010:
        fail(f"ADR-010 movement table missing kind: {kind}")
for state in ("quarantined", "acclimating", "unavailable", "damaged", "available", "reserved",
              "committed", "packed", "dispatched", "delivered", "lost", "returned", "supplier_returned"):
    if f"`{state}`" not in adr010:
        fail(f"ADR-010 unit state missing: {state}")
if "on_hand - reserved` when" in adr010 or "reserved <= on_hand" in adr010:
    fail("ADR-010 still contains old two-bucket formula/check")
if "order_payment_state" in adr010 or "payments.queries" in arch.split("## 9.")[1]:
    fail("Inventory still references payments state query")
for needle in ("Physical `on_hand`", "on_hand` unchanged", "committed +q"):
    if needle not in arch and needle not in adr011:
        warnings.append(f"check wording: {needle}")

# 4. Payment/order state separation and attempt ownership
print("Payment/order checks:")
for needle in ("`payments.services.initiate`", "creates/claims PaymentAttempt", "`order.paid`",
               "`mark_paid_financial`", "`mark_stock_outcome`", "step 3a", "step 3b",
               "`inventory.stock_committed`", "`order.needs_stock_resolution`",
               "`amount_mismatch`", "`fulfil_captured`", "`ShipmentItem`",
               "inventory commitment only", "sole meaning"):
    if needle not in arch and needle not in adr011:
        fail(f"SYSTEM_ARCHITECTURE/ADR-011 missing payment rule: {needle!r}")
for needle in ("Checkout creates no `PaymentAttempt`", "only `payments.services.initiate` creates or claims an attempt",
               "`order.paid` has one meaning", "No financial status change and no `order.paid` emission occurs in step 3b",
               "capture fact transaction", "Inventory effects", "Financial effects", "Recovery path",
               "`amount_mismatch` is not terminal", "`authorized` is not a stored state",
               "`NOK` callback is verified", "code 101", "ShipmentItem", "External HTTP requests are always outside"):
    if needle not in adr011:
        fail(f"ADR-011 missing: {needle!r}")
if re.search(r"States:.*`authorized`", adr011):
    fail("ADR-011 still lists `authorized` as a stored state")
if "step 3b" in adr011 and "order.paid" in adr011 and "step 3b" not in adr011.split("order.paid")[0]:
    pass
if "Checkout/retry initiates payment" in adr011:
    fail("ADR-011 still says checkout creates the first attempt")

# 5. Financial and settlement ownership
print("Financial checks:")
for path, t, where in ((ARCH / "SYSTEM_ARCHITECTURE.md", arch, "SYSTEM_ARCHITECTURE"),
                       (ADRS / "ADR-012-financial-ledger.md", adr012, "ADR-012")):
    for needle in ("debit_amount_rial", "credit_amount_rial", "FOR SHARE", "PaymentSettlement",
                   "settlement.recorded", "integer Rial", "immutable"):
        if needle not in t:
            fail(f"{where} missing financial rule: {needle!r}")
for needle in ("`payments` owns provider `PaymentSettlement`", "only producer of `settlement.recorded`",
               "`accounting` consumes the event", "settlement ledger effect"):
    if needle not in arch and needle not in adr012:
        fail(f"Settlement ownership statement missing: {needle!r}")
if re.search(r"accounting[^.\n]{0,60}owns `?PaymentSettlement`?", adr012):
    fail("ADR-012 still says accounting owns PaymentSettlement")
if "accounting (settlement import/recording service)" in arch:
    fail("Event catalogue still names accounting as settlement producer")
if "accounting is the only producer of `settlement.recorded`" in arch:
    fail("SYSTEM_ARCHITECTURE still says accounting is the only settlement producer")

# 6. Outbox/event consistency
print("Outbox/event checks:")
for needle in ("Model `OutboxEvent`, table `jobs_outbox_event`", "at-least-once",
               "retained indefinitely", "30 days", "settlement.recorded:<settlement_uuid>",
               "`order.paid`", "`inventory.stock_committed`", "`inventory.dispatched`",
               "`inventory.return_recorded`", "no exactly-once", "No exactly-once"):
    if needle not in arch and needle not in adr004:
        warnings.append(f"outbox wording not found exactly: {needle}")
require("financial dedupe retention", adr004, "retained indefinitely", "ADR-004")
require("settlement key", adr004, "settlement.recorded:<settlement_uuid>", "ADR-004")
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
for event in ("payment.captured", "order.paid", "order.needs_stock_resolution",
              "inventory.stock_committed", "inventory.dispatched", "inventory.return_recorded",
              "refund.completed", "settlement.recorded", "doa.claim.decided"):
    if event not in catalogue:
        fail(f"Canonical catalogue missing {event}")
if "payments settlement import" in catalogue:
    fail("settlement.recorded producer is still ambiguous")
if "`*`" in module_section and "Consumes: `*`" in module_section:
    fail("Wildcard consumer remains in module section")
if "`settlement.recorded` | accounting" in catalogue:
    fail("Catalogue still assigns settlement.recorded producer to accounting")

# 7. Private ledger
print("Private ledger checks:")
for needle in ("Only the `web` process holds the `aip_private` credential",
               "worker` and `scheduler` have no private DB credential",
               "full `web`-process compromise", "ODD-27"):
    if needle.replace("`", "") not in arch.replace("`", ""):
        fail(f"SYSTEM_ARCHITECTURE missing private-ledger rule: {needle!r}")
for needle in ("**No credential, no connection alias access**", "aip_private_app", "aip_backup",
               "aip_private_backup", "No module imports it", "Stage 1 residual risk"):
    if needle not in adr013:
        fail(f"ADR-013 missing: {needle!r}")
for needle in ("excluded from demo data", "excluded from AI", "logs"):
    if needle.lower() not in adr013.lower():
        warnings.append(f"private ledger exclusion wording: {needle}")

# 8. Mobile
print("Mobile checks:")
for width in ("320", "360", "375", "390", "430", "768", "1024", "1280", "1440"):
    if f"| {width} |" not in arch:
        fail(f"Mobile viewport matrix missing {width}")
for mob in range(1, 17):
    if f"MOB-{mob:02d}" not in ts:
        fail(f"TEST_STRATEGY missing MOB-{mob:02d}")
for needle in ("Mobile target", "Desktop target", "separate budgets", "44×44", "RTL/LTR",
               "visual regression", "real-device"):
    if needle.lower() not in (arch + ts).lower():
        fail(f"Mobile criterion missing: {needle}")
for page in ("Home", "Category discovery", "Search", "Product details", "Cart", "Checkout",
             "Payment result", "Order tracking", "Knowledge center", "AI assistant"):
    if page not in arch and page not in ts:
        fail(f"Mobile acceptance missing page/flow: {page}")

# 9. Cross-document consistency / stale terms (current docs, excluding preserved reports)
print("Stale-term scan:")
stale_patterns = {
    r"inventory\.sale_committed": "stale event name",
    r"`sale` movement": "stale sale movement",
    r"commits the sale": "stale sale commit wording",
    r"available = on_hand - reserved` for `ready_for_sale`/`ready_for_shipping`": "stale availability rule",
    r"accounting` owns `PaymentSettlement`": "stale settlement owner",
    r"order_payment_state": "stale inventory->payments query",
    r"core_outbox": "stale outbox name",
    r"PaymentTransaction": "stale payment entity name",
    r"Checkout/retry initiates payment": "stale checkout attempt creator",
}
for pat, msg in stale_patterns.items():
    hits = 0
    for p in DOCS.rglob("*.md"):
        if "reports" in p.parts:
            continue
        t = read(p)
        for m in re.finditer(pat, t):
            line = t[: m.start()].count("\n") + 1
            context = t.splitlines()[line - 1]
            if any(w in context.lower() for w in ("removed", "not a canonical", "rejected", "legacy", "stale", "no longer", "resolved", "replaced", "retired")):
                continue
            fail(f"{p.relative_to(ROOT)}:{line}: {msg}: {context.strip()[:140]}")
            hits += 1
    print(f"- {msg}: {'PASS' if hits == 0 else 'FAIL'}")

# 10. Report and README
print("Final report checks:")
if not REPORT.exists():
    fail("Missing docs/reports/MISSION_A0_5_FINAL_ARCHITECTURE_REPORT.md")
else:
    report = read(REPORT)
    headings = (
        "## 1. Repository verification",
        "## 2. Exact files changed",
        "## 3. Final module dependency graph and ownership",
        "## 4. Final livestock/inventory identity model",
        "## 6. Final payment/order/fulfilment state models",
        "## 7. Capture and inventory failure-recovery workflow",
        "## 8. Final monetary and financial ledger design",
        "## 9. Outbox/event ownership and idempotency",
        "## 10. Private-ledger privilege matrix and threat boundary",
        "## 11. Mobile acceptance requirements and budgets",
        "## 12. Complete open-decision register and feature-specific blockers",
        "## 13. Cross-document consistency matrix",
        "## 14. Validation commands actually executed and their real outputs",
        "## 15. Mermaid validation and rendering limitations",
        "## 16. Remaining risks and ambiguities",
        "## 17. Final recommendation on architecture readiness",
    )
    for heading in headings:
        if heading not in report:
            fail(f"Final report missing section: {heading}")
    if "(run results" in report or "to be inserted" in report:
        fail("Final report still has a validation placeholder")
    if not any(v in report for v in ("READY FOR INDEPENDENT APPROVAL", "READY WITH CONDITIONS", "NOT READY")):
        fail("Final report has no allowed verdict")
    print(f"- required sections checked: {len(headings)} (plus section 5 stock equations checked by presence of section heading)")
    if "## 5. Final stock equations and movement deltas" not in report:
        fail("Final report missing section 5 stock equations")

if "MISSION_A0_5_FINAL_ARCHITECTURE_REPORT" not in readme:
    fail("README does not link the A0.5 final report")
if "READY FOR INDEPENDENT APPROVAL" not in readme:
    fail("README verdict is not updated")

for bad in ("manage.py", "pyproject.toml", "requirements.txt", "package.json", "Dockerfile", "docker-compose.yml"):
    if (ROOT / bad).exists():
        warn(f"Implementation file present after A0.5 documentation stage: {bad}")

print(f"\nStructural errors: {len(errors)}")
for e in errors:
    print(f"ERROR: {e}")
print(f"Warnings: {len(warnings)}")
for w in warnings:
    print(f"WARNING: {w}")

print("\nA0.5 key checks:")
print("- module dependency graph and ownership: " + ("PASS" if not any("Dependency rule failed" in e or "Missing explicit same-layer" in e or "canonical owner" in e for e in errors) else "FAIL"))
print("- livestock/inventory identity and buckets: " + ("PASS" if not any("inventory rule" in e.lower() or "ADR-010" in e or "unit state" in e or "movement table" in e for e in errors) else "FAIL"))
print("- stock equations/movement deltas: " + ("PASS" if not any("movement table" in e or "old two-bucket" in e for e in errors) else "FAIL"))
print("- payment/order/attempt ownership: " + ("PASS" if not any("ADR-011" in e or "payment rule" in e or "checkout creates the first" in e for e in errors) else "FAIL"))
print("- financial/settlement ownership: " + ("PASS" if not any("settlement" in e.lower() or "financial rule" in e for e in errors) else "FAIL"))
print("- outbox/event consistency: " + ("PASS" if not any("event" in e.lower() or "outbox" in e.lower() for e in errors) else "FAIL"))
print("- private ledger boundary: " + ("PASS" if not any("private" in e.lower() for e in errors) else "FAIL"))
print("- mobile acceptance and budgets: " + ("PASS" if not any("mobile" in e.lower() or "MOB-" in e for e in errors) else "FAIL"))
print("- final report completeness: " + ("PASS" if not any("Final report" in e or "report" in e.lower() and "missing" in e.lower() for e in errors) else "FAIL"))

sys.exit(1 if errors else 0)
