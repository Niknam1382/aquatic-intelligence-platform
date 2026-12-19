"""Build a CVE disposition inventory from Trivy JSON and Debian tracker pages.

The script is read-only with respect to the image and scan artifacts. It joins
every CRITICAL/HIGH finding in the Trivy JSON with the corresponding saved
Debian Security Tracker HTML page, preserves package/version status, and adds
an explicit applicability and runtime-reachability assessment. It never removes
or suppresses findings.
"""

from __future__ import annotations

import argparse
import html
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

HISTORICAL_CVES = {
    "CVE-2025-7458": {
        "title": "SQLite integer overflow in sqlite3KeyInfoFromExprList",
        "final_disposition": "fixed",
        "rationale": (
            "Bookworm baseline finding (CRITICAL). The final Debian 13 image "
            "installs libsqlite3-0 3.46.1-7+deb13u2; Debian tracker marks trixie "
            "fixed at that version and Trivy does not flag it in the final scan."
        ),
    },
    "CVE-2023-45853": {
        "title": "MiniZip heap overflow in zlib contrib/minizip",
        "final_disposition": "fixed",
        "rationale": (
            "Bookworm baseline finding (CRITICAL). The final Debian 13 image "
            "installs zlib1g 1:1.3.dfsg+really1.3.1-1+deb13u1; Debian tracker "
            "marks trixie fixed at that version and Trivy does not flag it. On "
            "Bookworm the zlib source build did not build contrib/minizip; the "
            "separate minizip binary package carried the fix."
        ),
    },
}

REACHABILITY = {
    "libsqlite3-0": (
        "Installed OS library; application uses PostgreSQL, not SQLite, and no "
        "exposed endpoint executes attacker-supplied SQLite SQL. Vulnerable code "
        "is present in the image; reachability through web/worker request paths "
        "is not demonstrated."
    ),
    "libncursesw6": (
        "ncurses library/CLI tooling installed in the base image; the web server "
        "and worker entrypoints do not invoke ncurses CLI tools or parse "
        "attacker-controlled terminfo. Library code is present; no request-path "
        "reachability demonstrated."
    ),
    "libtinfo6": (
        "ncurses terminal-info library/CLI tooling installed in the base image; "
        "not invoked by web/worker entrypoints. Code is present; no request-path "
        "reachability demonstrated."
    ),
    "ncurses-base": (
        "ncurses terminal definitions installed in the base image; not invoked by "
        "web/worker entrypoints. No request-path reachability demonstrated."
    ),
    "ncurses-bin": (
        "ncurses CLI utilities installed in the base image; not invoked by "
        "web/worker entrypoints. No request-path reachability demonstrated."
    ),
    "libsystemd0": (
        "Installed shared library; the container runs gunicorn as PID 1 without "
        "systemd-homed. Vulnerable systemd-homed path is not used by the "
        "application; library code is present."
    ),
    "libudev1": (
        "Installed shared library; the container does not run udev/systemd-homed "
        "and the application does not manage devices. Library code is present; "
        "no request-path reachability demonstrated."
    ),
    "libacl1": (
        "Installed ACL library; the application does not perform ACL operations "
        "on attacker-controlled paths. Library code is present; no request-path "
        "reachability demonstrated."
    ),
    "bsdutils": (
        "util-linux family installed in the base image. The container runs as "
        "non-root appuser (uid 10001) without CAP_SYS_ADMIN and does not invoke "
        "mount/nsenter/X-mount helpers. Package code is present; no request-path "
        "reachability demonstrated."
    ),
    "dpkg": (
        "Debian package manager installed in the base image; not invoked at "
        "runtime and not exposed through application endpoints. Package code is "
        "present; no request-path reachability demonstrated."
    ),
    "perl-base": (
        "Perl runtime and Archive::Tar module installed in the base image; the "
        "application is Python and does not invoke Perl or Archive::Tar. Module "
        "code is present; no request-path reachability demonstrated."
    ),
}
UTIL_LINUX_PACKAGES = {
    "bsdutils",
    "libblkid1",
    "liblastlog2-2",
    "libmount1",
    "libsmartcols1",
    "libuuid1",
    "login",
    "mount",
    "util-linux",
}


def _strip(value: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", value)).strip()


def parse_tracker(path: Path) -> dict[str, Any]:
    if not path.exists():
        cve = path.stem.split("-", 1)[-1]
        return {
            "available": False,
            "url": f"https://security-tracker.debian.org/tracker/{cve}",
        }
    source = path.read_text(encoding="utf-8", errors="ignore")
    description_match = re.search(r"Description</b></td><td>(.*?)</td>", source, re.S)
    description = _strip(description_match.group(1)) if description_match else ""
    rows: list[dict[str, str]] = []
    current_package = ""
    start = source.find("Vulnerable and fixed packages")
    if start != -1:
        table_end = source.find("</table>", start)
        table = source[start:table_end]
        for tr in re.findall(r"<tr>(.*?)</tr>", table, re.S):
            cells = [_strip(cell) for cell in re.findall(r"<td>(.*?)</td>", tr, re.S)]
            if len(cells) != 4 or cells[0] == "Source Package":
                continue
            package = cells[0].replace(" (PTS)", "").strip() or current_package
            current_package = package
            rows.append(
                {
                    "source_package": package,
                    "release": cells[1],
                    "version": cells[2],
                    "status": cells[3],
                }
            )
    notes = ""
    notes_match = re.search(r"<h2>Notes</h2><pre>(.*?)</pre>", source, re.S)
    if notes_match:
        raw_notes = html.unescape(re.sub(r"<br\s*/?>", "\n", notes_match.group(1)))
        notes = re.sub(r"<[^>]+>", "", raw_notes).strip()
    return {
        "available": True,
        "description": description,
        "package_rows": rows,
        "notes": notes,
        "url": f"https://security-tracker.debian.org/tracker/{path.stem.removeprefix('tracker-')}",
    }


def reachability_for(package: str) -> str:
    if package in UTIL_LINUX_PACKAGES:
        return REACHABILITY["bsdutils"]
    return REACHABILITY.get(package, "Installed OS package; runtime reachability not demonstrated.")


def build_inventory(
    trivy_path: Path,
    tracker_dir: Path,
    sbom_path: Path | None,
    image_digest: str,
    image_size: int,
    db_updated_at: str,
) -> dict[str, Any]:
    scan = json.loads(trivy_path.read_text(encoding="utf-8"))
    findings: list[dict[str, Any]] = []
    for result in scan.get("Results", []):
        for item in result.get("Vulnerabilities") or []:
            if item.get("Severity") in {"CRITICAL", "HIGH"}:
                findings.append({**item, "Target": result.get("Target")})
    by_cve: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in findings:
        by_cve[item["VulnerabilityID"]].append(item)

    all_vulns = [
        item
        for result in scan.get("Results", [])
        for item in (result.get("Vulnerabilities") or [])
    ]
    severity_counts = dict.fromkeys(("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"), 0)
    for item in all_vulns:
        severity = item.get("Severity", "UNKNOWN")
        severity_counts[severity] = severity_counts.get(severity, 0) + 1
    unique_by_severity: dict[str, set[str]] = defaultdict(set)
    for item in all_vulns:
        unique_by_severity[item.get("Severity", "UNKNOWN")].add(item["VulnerabilityID"])

    entries: list[dict[str, Any]] = []
    for cve in sorted(by_cve):
        rows = by_cve[cve]
        first = rows[0]
        tracker = parse_tracker(tracker_dir / f"tracker-{cve}.html")
        packages = sorted(
            {
                (
                    item["PkgName"],
                    item["InstalledVersion"],
                    item.get("FixedVersion") or None,
                    item.get("Status") or "unknown",
                )
                for item in rows
            }
        )
        trixie_rows = [
            row
            for row in tracker.get("package_rows", [])
            if "trixie" in row["release"].split(", ")
        ]
        trixie_status = "; ".join(
            f"{row['source_package']} {row['version']} ({row['status']})" for row in trixie_rows
        ) or "no trixie row in saved tracker table; see notes"
        entries.append(
            {
                "cve": cve,
                "severity": first.get("Severity"),
                "title": first.get("Title") or "",
                "description": first.get("Description") or tracker.get("description") or "",
                "primary_url": first.get("PrimaryURL"),
                "packages": [
                    {
                        "package": pkg,
                        "installed_version": installed,
                        "fixed_version": fixed,
                        "trivy_status": status,
                    }
                    for pkg, installed, fixed, status in packages
                ],
                "affected_package_occurrences": len(rows),
                "trivy_fixed_version": None,
                "debian_tracker": {
                    "url": tracker.get("url"),
                    "trixie_status": trixie_status,
                    "package_rows": tracker.get("package_rows", []),
                    "notes": tracker.get("notes", ""),
                },
                "applicability": (
                    "Unresolved and applicable: affected OS package and vulnerable code "
                    "are installed in the final image."
                ),
                "disposition": "unfixed_by_debian",
                "runtime_reachability": (
                    f"{reachability_for(first['PkgName'])} "
                    f"CVSS: {json.dumps(first.get('CVSS', {}), sort_keys=True)}"
                ),
                "owner_action": (
                    "Track Debian 13 point release for a fixed package; keep public "
                    "production blocked until fixed or formal owner risk acceptance "
                    "is documented. Do not suppress the finding."
                ),
            }
        )

    historical: list[dict[str, Any]] = []
    for cve, info in HISTORICAL_CVES.items():
        tracker = parse_tracker(tracker_dir / f"tracker-{cve}.html")
        historical.append(
            {
                "cve": cve,
                "title": info["title"],
                "disposition": info["final_disposition"],
                "flagged_in_final_scan": cve in by_cve,
                "debian_tracker_url": tracker.get("url"),
                "debian_tracker_rows": tracker.get("package_rows", []),
                "debian_tracker_notes": tracker.get("notes", ""),
                "rationale": info["rationale"],
            }
        )

    sbom_components = None
    if sbom_path and sbom_path.exists():
        sbom_components = len(json.loads(sbom_path.read_text(encoding="utf-8")).get("components", []))

    unfixed_high = [entry["cve"] for entry in entries if entry["disposition"] == "unfixed_by_debian"]
    return {
        "schema": 1,
        "generated_for": "A6 final acceptance addendum",
        "image": {
            "name": "aip-a6-acceptance:final-trixie",
            "digest": image_digest,
            "size_bytes": image_size,
            "os": scan.get("Metadata", {}).get("OS"),
            "base_image": (
                "python:3.14.11-slim-trixie@sha256:"
                "f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76"
            ),
            "assets_stage": (
                "node:24-trixie-slim@sha256:"
                "fc3d17e5f2086c620cceb5410af6a7b1e44e6e3079865fbd991101784c896fe6"
            ),
        },
        "scanner": {
            "name": "Trivy",
            "version": "0.58.2",
            "scan_created_at": scan.get("CreatedAt"),
            "db_updated_at": db_updated_at,
            "db_updated_at_source": "Trivy cache db metadata.json UpdatedAt",
            "trivy_json_targets": [
                {"target": result.get("Target"), "vulnerabilities": len(result.get("Vulnerabilities") or [])}
                for result in scan.get("Results", [])
            ],
        },
        "summary": {
            "total_vulnerability_rows": len(all_vulns),
            "unique_vulnerability_ids": len({item["VulnerabilityID"] for item in all_vulns}),
            "rows_by_severity": severity_counts,
            "unique_ids_by_severity": {
                severity: len(ids) for severity, ids in sorted(unique_by_severity.items())
            },
            "critical_rows": severity_counts.get("CRITICAL", 0),
            "high_rows": severity_counts.get("HIGH", 0),
            "unique_high_cves": len(entries),
            "high_affected_package_occurrences": sum(e["affected_package_occurrences"] for e in entries),
            "python_findings": 0,
            "node_findings": 0,
            "sbom_components": sbom_components,
        },
        "disposition_counts": {
            "fixed_in_final_image": len([item for item in historical if item["disposition"] == "fixed"]),
            "not_applicable_with_evidence": 0,
            "unfixed_by_debian": len(unfixed_high),
            "unresolved_applicable": len(unfixed_high),
            "blocked_pending_validation": 0,
        },
        "unfixed_high_cves": unfixed_high,
        "public_production_verdict": "BLOCKED: unresolved applicable HIGH CVEs remain unfixed by Debian 13.",
        "entries": entries,
        "historical_critical_cves": historical,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trivy", required=True, type=Path)
    parser.add_argument("--tracker-dir", required=True, type=Path)
    parser.add_argument("--sbom", type=Path)
    parser.add_argument("--image-digest", required=True)
    parser.add_argument("--image-size", required=True, type=int)
    parser.add_argument("--db-updated-at", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    inventory = build_inventory(
        args.trivy,
        args.tracker_dir,
        args.sbom,
        args.image_digest,
        args.image_size,
        args.db_updated_at,
    )
    args.output.write_text(json.dumps(inventory, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(inventory["summary"], indent=2))
    print(json.dumps(inventory["disposition_counts"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
