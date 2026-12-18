"""Reproducible non-destructive local load-test procedure.

Uses HTTP GET only against public/storefront health/catalog routes. Never writes
business data. Reports throughput, latency percentiles, and error rate per
concurrency level; measured results only (no invented SLO).
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HEADERS: dict[str, str] = {}


def _request(url: str) -> tuple[int, float]:
    started = time.perf_counter()
    if not url.startswith(("http://", "https://")):
        raise ValueError("Only http(s) URLs are allowed")
    try:
        request = urllib.request.Request(url, headers=HEADERS)  # noqa: S310
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
            response.read(1024)
            status = response.status
    except urllib.error.HTTPError as exc:
        status = exc.code
    except Exception:
        status = 0
    return status, (time.perf_counter() - started) * 1000.0


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((pct / 100.0) * (len(ordered) - 1))))
    return round(ordered[index], 2)


def run_level(base_url: str, paths: list[str], concurrency: int, total: int) -> dict[str, object]:
    urls = [base_url.rstrip("/") + paths[i % len(paths)] for i in range(total)]
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        results = list(pool.map(_request, urls))
    elapsed = time.perf_counter() - started
    latencies = [latency for _, latency in results]
    errors = sum(1 for status, _ in results if status == 0 or status >= 500)
    return {
        "concurrency": concurrency,
        "requests": total,
        "duration_seconds": round(elapsed, 3),
        "throughput_rps": round(total / elapsed, 2) if elapsed else 0.0,
        "latency_ms_mean": round(statistics.mean(latencies), 2) if latencies else 0.0,
        "latency_ms_p50": _percentile(latencies, 50),
        "latency_ms_p95": _percentile(latencies, 95),
        "latency_ms_p99": _percentile(latencies, 99),
        "error_count": errors,
        "error_rate": round(errors / total, 5) if total else 0.0,
        "statuses": sorted({status for status, _ in results}),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8019")
    parser.add_argument("--paths", default="/fa/,/en/,/readyz,/healthz")
    parser.add_argument("--levels", default="1,4,8")
    parser.add_argument("--requests", type=int, default=40)
    parser.add_argument(
        "--forwarded-proto",
        default="",
        help="Optional X-Forwarded-Proto value (staging TLS proxy simulation)",
    )
    parser.add_argument("--output", default="", help="Optional JSON output path")
    args = parser.parse_args()
    if args.forwarded_proto:
        HEADERS["X-Forwarded-Proto"] = args.forwarded_proto
    paths = [item.strip() for item in args.paths.split(",") if item.strip()]
    levels = [int(item) for item in args.levels.split(",") if item.strip()]
    report = {
        "procedure": "tools/load_test.py (GET-only, non-destructive, local staging-like app server)",
        "base_url": args.base_url,
        "paths": paths,
        "requests_per_level": args.requests,
        "results": [run_level(args.base_url, paths, level, args.requests) for level in levels],
    }
    if args.output:
        from pathlib import Path as _Path

        _Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        _Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
