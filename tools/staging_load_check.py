# ruff: noqa: E501, S603
"""Representative seeded read load against the isolated staging stack.

Measures stored/catalog/search/cart/health/ready endpoints at multiple
concurrency levels, and snapshots container CPU/memory, PostgreSQL
connections, lock waits, and outbox status. Reports measured values only.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import load_test  # noqa: E402


def _run(cmd: list[str], *, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, text=True, capture_output=True, check=False, timeout=timeout)


def _http_json(url: str, proto: str) -> dict[str, Any]:
    headers = {"X-Forwarded-Proto": proto} if proto else {}
    request = urllib.request.Request(url, headers=headers)  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
            return {"status": response.status, "body": json.loads(response.read().decode("utf-8"))}
    except Exception as exc:
        return {"status": 0, "error": str(exc)}


def _docker_stats(containers: list[str]) -> list[dict[str, Any]]:
    result = _run(["docker", "stats", "--no-stream", "--format", "{{json .}}", *containers], timeout=60)
    rows: list[dict[str, Any]] = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return [
        {
            "container": row.get("Name"),
            "cpu_percent": row.get("CPUPerc"),
            "memory_usage": row.get("MemUsage"),
            "memory_percent": row.get("MemPerc"),
        }
        for row in rows
    ]


def _pg_metrics(pg_container: str, db: str, admin_user: str, admin_password: str) -> dict[str, Any]:
    sql = (
        "SELECT json_build_object("
        "'connections_total', (SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()),"
        "'connections_active', (SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND state = 'active'),"
        "'connections_idle', (SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND state = 'idle'),"
        "'max_connections', (SELECT setting::int FROM pg_settings WHERE name = 'max_connections'),"
        "'lock_waits', (SELECT count(*) FROM pg_locks WHERE NOT granted),"
        "'longest_transaction_seconds', COALESCE((SELECT max(EXTRACT(EPOCH FROM (now() - xact_start))) FROM pg_stat_activity WHERE datname = current_database() AND xact_start IS NOT NULL), 0)"
        ");"
    )
    result = _run(
        [
            "docker", "exec", "-e", f"PGPASSWORD={admin_password}", pg_container,
            "psql", "-U", admin_user, "-d", db, "-Atc", sql,
        ],
        timeout=30,
    )
    if result.returncode != 0:
        return {"error": result.stderr[:300]}
    return json.loads(result.stdout.strip())


def _outbox_counts(pg_container: str, db: str, admin_user: str, admin_password: str) -> dict[str, int]:
    sql = "SELECT COALESCE(json_object_agg(status, cnt), '{}'::json) FROM (SELECT status, count(*) AS cnt FROM jobs_outbox_event GROUP BY status) s;"
    result = _run(
        [
            "docker", "exec", "-e", f"PGPASSWORD={admin_password}", pg_container,
            "psql", "-U", admin_user, "-d", db, "-Atc", sql,
        ],
        timeout=30,
    )
    if result.returncode != 0:
        return {}
    return {key: int(value) for key, value in json.loads(result.stdout.strip()).items()}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8090")
    parser.add_argument("--forwarded-proto", default="https")
    parser.add_argument(
        "--paths",
        default="/fa/,/en/,/fa/catalog/,/fa/catalog/?q=shrimp,/fa/catalog/category/shrimp-category/,/fa/catalog/product/shrimp-neocaridina-1/,/fa/cart/,/static/dist/app.css,/healthz,/readyz",
    )
    parser.add_argument("--levels", default="1,4,8,16")
    parser.add_argument("--requests", type=int, default=80)
    parser.add_argument("--pg-container", required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--admin-user", required=True)
    parser.add_argument("--admin-password", required=True)
    parser.add_argument("--containers", default="aip_a5_staging-web-1,aip_a5_staging-worker-1,aip_a5_staging-postgres-1,aip_a5_staging-redis-1")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    if args.forwarded_proto:
        load_test.HEADERS["X-Forwarded-Proto"] = args.forwarded_proto
    paths = [item.strip() for item in args.paths.split(",") if item.strip()]
    levels = [int(item) for item in args.levels.split(",") if item.strip()]
    containers = [item.strip() for item in args.containers.split(",") if item.strip()]

    ready_before = _http_json(f"{base}/readyz", args.forwarded_proto)
    pg_before = _pg_metrics(args.pg_container, args.db, args.admin_user, args.admin_password)
    outbox_before = _outbox_counts(args.pg_container, args.db, args.admin_user, args.admin_password)
    results = []
    stats_samples: list[list[dict[str, Any]]] = []
    for level in levels:
        results.append(load_test.run_level(base, paths, level, args.requests))
        stats_samples.append(_docker_stats(containers))
    pg_after = _pg_metrics(args.pg_container, args.db, args.admin_user, args.admin_password)
    outbox_after = _outbox_counts(args.pg_container, args.db, args.admin_user, args.admin_password)
    ready_after = _http_json(f"{base}/readyz", args.forwarded_proto)
    report = {
        "procedure": "tools/staging_load_check.py (GET-only, seeded staging stack, loopback only)",
        "base_url": base,
        "paths": paths,
        "requests_per_level": args.requests,
        "levels": levels,
        "results": results,
        "readyz_before": ready_before,
        "readyz_after": ready_after,
        "postgres_before": pg_before,
        "postgres_after": pg_after,
        "container_stats_samples": stats_samples,
        "outbox_counts_before": outbox_before,
        "outbox_counts_after": outbox_after,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "limitations": [
            "Staging commerce gates (checkout and test payment adapter) are intentionally closed by policy; write flows are verified in the E2E profile.",
            "No approved SLO exists; values are measured samples on one local host, not capacity guarantees.",
        ],
    }
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"results": results, "ready_after_status": ready_after.get("status")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
