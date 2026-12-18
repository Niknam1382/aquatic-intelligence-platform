#!/usr/bin/env python3
"""Read-only documentation validator for Mission A0.2.

Checks structure, counts, canonical terms, and required A0.2 corrections.
It does not render Mermaid and does not run any application test.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"

errors: list[str] = []
warnings: list[str] = []


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def fail(msg: str) -> None:
    errors.append(msg)


def warn(msg: str) -> None:
    warnings.append(msg)


# --- Requirement IDs ---
baseline = read(DOCS / "product" / "PRODUCT_BASELINE.md")
matrix = read(DOCS / "architecture" / "TRACEABILITY_MATRIX.md")

base_ids = re.findall(r"\*\*(PRD-[A-Z]+-\d+)\s*\(", baseline)
matrix_ids = re.findall(r"^\|\s*(PRD-[A-Z]+-\d+)\s*\|", matrix, flags=re.M)
print(f"Baseline requirement IDs: {len(base_ids)} (unique {len(set(base_ids))})")
print(f"Traceability matrix rows: {len(matrix_ids)} (unique {len(set(matrix_ids))})")
if len(set(base_ids)) != len(base_ids):
    fail("Duplicate requirement ID in PRODUCT_BASELINE.md")
if set(base_ids) != set(matrix_ids):
    fail(
        "Requirement ID mismatch between baseline and matrix: "
        f"missing in matrix={sorted(set(base_ids)-set(matrix_ids))}, "
        f"extra in matrix={sorted(set(matrix_ids)-set(base_ids))}"
    )
if len(base_ids) != 84:
    warn(f"Requirement count changed from Mission A0/A0.1 baseline of 84: {len(base_ids)}")

# --- Open decisions ---
od = read(DOCS / "architecture" / "OPEN_DECISIONS.md")
od_ids = sorted(set(re.findall(r"###\s+(ODD-\d+)", od)))
print(f"Open decisions: {len(od_ids)} ({od_ids[0]}..{od_ids[-1]})")
if len(od_ids) != 32:
    fail(f"Expected 32 open decisions, found {len(od_ids)}")
for i in range(23, 33):
    oid = f"ODD-{i:02d}"
    if oid not in od_ids:
        fail(f"Missing {oid}")
if "still open" in od.lower() and "odd-28" not in od.lower():
    warn("Open decision summary wording check")

# --- ADRs ---
adr_dir = DOCS / "architecture" / "ADRs"
adr_files = sorted(adr_dir.glob("ADR-*.md"))
print(f"ADR files: {len(adr_files)}")
if len(adr_files) != 21:
    fail(f"Expected 21 ADR files, found {len(adr_files)}")
for f in adr_files:
    text = read(f)
    if "**Status:** Proposed" not in text:
        fail(f"{f.name}: status is not Proposed")
    if "**Status:** Accepted" in text:
        fail(f"{f.name}: ADR marked Accepted without approval")

# --- Invariants ---
ts = read(DOCS / "architecture" / "TEST_STRATEGY.md")
inv_ids = sorted(set(re.findall(r"\|\s*(INV-\d+)\s*\|", ts)))
print(f"Critial invariants: {len(inv_ids)} ({inv_ids[0] if inv_ids else '-'}..{inv_ids[-1] if inv_ids else '-'})")
if len(inv_ids) not in (25, 29, 33):
    fail(f"Expected 25 (A0.2), 29 (A0.4), or 33 (A0.5) invariants, found {len(inv_ids)}")

# --- Mermaid structural checks (not rendering) ---
mmd_files = sorted((DOCS / "architecture" / "diagrams").glob("*.mmd"))
print(f"Mermaid sources: {len(mmd_files)}")
if len(mmd_files) != 7:
    fail(f"Expected 7 Mermaid files, found {len(mmd_files)}")
valid_heads = ("flowchart ", "sequenceDiagram", "erDiagram")
for f in mmd_files:
    text = read(f)
    first = text.splitlines()[0].strip() if text.strip() else ""
    if not first.startswith(valid_heads):
        fail(f"{f.name}: unrecognized Mermaid header: {first!r}")
    if text.count("[") != text.count("]"):
        fail(f"{f.name}: unbalanced square brackets")
    if text.count("(") != text.count(")"):
        fail(f"{f.name}: unbalanced parentheses")
    if "PAYMENT_TRANSACTION" in text:
        fail(f"{f.name}: stale PAYMENT_TRANSACTION name")
    if "core_outbox" in text:
        fail(f"{f.name}: stale core_outbox name")

# --- Cross-document canonical checks ---
all_text = "\n".join(read(p) for p in DOCS.rglob("*.md"))
arch = read(DOCS / "architecture" / "SYSTEM_ARCHITECTURE.md")
threat = read(DOCS / "architecture" / "THREAT_MODEL.md")
readme = read(ROOT / "README.md")

# stale design phrases (allow rejection/explanation mentions in specific contexts)
stale_patterns = {
    r"core_outbox": "stale outbox name",
    r"PaymentTransaction": "stale payment entity name",
    r"available = on_hand - reserved - quarantined - unavailable - damaged": "stale bucket formula",
    r"order\.delivered`/completion": "stale accounting event name",
}
for pat, msg in stale_patterns.items():
    for p in DOCS.rglob("*.md"):
        if "reports" in p.parts:
            continue
        for m in re.finditer(pat, read(p)):
            line = read(p)[: m.start()].count("\n") + 1
            # allow explicit rejection/removal mentions in ADR-004/009/012 and architecture
            context = read(p).splitlines()[line - 1]
            if any(w in context.lower() for w in ("removed", "not a canonical", "rejected", "legacy", "stale", "no longer", "must not", "resolved here", "resolved in mission")):
                continue
            fail(f"{p.relative_to(ROOT)}:{line}: {msg}: {context.strip()[:120]}")

required_checks = {
    "ADR-009: UNIQUE (id, definition_id)": ("docs/architecture/ADRs/ADR-009-dynamic-product-attributes.md", "UNIQUE (id, definition_id)"),
    "ADR-009: multi-choice trigger name": ("docs/architecture/ADRs/ADR-009-dynamic-product-attributes.md", "catalog_assert_multi_choice_parent"),
    "ADR-009: product-type composite FK": ("docs/architecture/ADRs/ADR-009-dynamic-product-attributes.md", "(product_id, product_type_id)"),
    "ADR-010: reservation group": ("docs/architecture/ADRs/ADR-010-live-inventory-concurrency.md", "StockReservationGroup"),
    "ADR-010: split pools": ("docs/architecture/ADRs/ADR-010-live-inventory-concurrency.md", "homogeneous"),
    "ADR-010: grace window": ("docs/architecture/ADRs/ADR-010-live-inventory-concurrency.md", "grace_window"),
    "ADR-011: unresolved blocks retry": ("docs/architecture/ADRs/ADR-011-payment-boundaries.md", "unresolved"),
    "ADR-011: capture step 3a": ("docs/architecture/ADRs/ADR-011-payment-boundaries.md", "step 3a"),
    "ADR-011: lock order": ("docs/architecture/ADRs/ADR-011-payment-boundaries.md", "Lock ordering"),
    "ADR-012: functional currency trigger": ("docs/architecture/ADRs/ADR-012-financial-ledger.md", "accounting_assert_functional_currency"),
    "ADR-012: canonical shipment.delivered": ("docs/architecture/ADRs/ADR-012-financial-ledger.md", "shipment.delivered"),
    "ADR-013: worker no private credential": ("docs/architecture/ADRs/ADR-013-owner-private-ledger-isolation.md", "worker"),
    "ARCH: OutboxEvent canonical": ("docs/architecture/SYSTEM_ARCHITECTURE.md", "jobs_outbox_event"),
    "ARCH: mobile viewport matrix": ("docs/architecture/SYSTEM_ARCHITECTURE.md", "1440"),
    "ARCH: money integer Rial": ("docs/architecture/SYSTEM_ARCHITECTURE.md", "1 Toman = 10 Rial"),
    "TEST_STRATEGY: MOB criteria": ("docs/architecture/TEST_STRATEGY.md", "MOB-16"),
    "THREAT_MODEL: T-31 duplicate charge": ("docs/architecture/THREAT_MODEL.md", "T-31"),
    "README: A0.2 report link": ("README.md", "MISSION_A0_2_FINAL_ARCHITECTURE_CLOSURE_REPORT"),
}
for label, (rel, needle) in required_checks.items():
    target = read(ROOT / rel)
    if needle not in target:
        fail(f"Missing required content ({label}): {needle!r} in {rel}")

# Check all ADRs referenced in index exist
index = read(DOCS / "architecture" / "ADR_INDEX.md")
for adr_id in re.findall(r"ADR-(\d{3})", index):
    expected = list(adr_dir.glob(f"ADR-{adr_id}-*.md"))
    if not expected:
        fail(f"ADR_INDEX references missing ADR-{adr_id}")

# Historical A0.2 state was documentation-only. Implementation files are now
# expected after approved A1/A1.1/A2 work; keep a warning for transparency
# instead of failing the architectural-content checks.
for bad in ("manage.py", "pyproject.toml", "requirements.txt", "package.json", "Dockerfile", "docker-compose.yml"):
    if (ROOT / bad).exists():
        warn(f"Implementation file present after A0.2 documentation stage: {bad}")

print("\nA0.2 key architecture checks:")
print("- ADR-009 UNIQUE (id, definition_id) + composite FK: " + ("PASS" if "UNIQUE (id, definition_id)" in read(adr_dir / "ADR-009-dynamic-product-attributes.md") else "FAIL"))
print("- ADR-009 authoritative multi-choice trigger: " + ("PASS" if "catalog_assert_multi_choice_parent" in read(adr_dir / "ADR-009-dynamic-product-attributes.md") else "FAIL"))
print("- ADR-010 split readiness pools: " + ("PASS" if "homogeneous" in read(adr_dir / "ADR-010-live-inventory-concurrency.md").lower() else "FAIL"))
print("- ADR-011 unresolved retry block + capture step 3a: " + ("PASS" if "unresolved" in read(adr_dir / "ADR-011-payment-boundaries.md") and "step 3a" in read(adr_dir / "ADR-011-payment-boundaries.md") else "FAIL"))
print("- ADR-012 functional-currency trigger: " + ("PASS" if "accounting_assert_functional_currency" in read(adr_dir / "ADR-012-financial-ledger.md") else "FAIL"))
print("- ADR-013 worker/scheduler credential exclusion: " + ("PASS" if "no credential" in read(adr_dir / "ADR-013-owner-private-ledger-isolation.md").lower() else "FAIL"))

print(f"\nStructural errors: {len(errors)}")
for e in errors:
    print(f"ERROR: {e}")
print(f"Warnings: {len(warnings)}")
for w in warnings:
    print(f"WARNING: {w}")

sys.exit(1 if errors else 0)
