# ruff: noqa: S603
"""Live PostgreSQL outage and recovery drill against an isolated staging stack.

Stops ONLY the PostgreSQL container of the dedicated isolated staging Compose
project, verifies readiness/request degradation, restarts it, verifies recovery,
and confirms durable transactional outbox processing through the real worker.
Never operates on the primary development database container.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def _run(cmd: list[str], *, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, text=True, capture_output=True, check=False, timeout=timeout)


def _http(url: str, forwarded_proto: str = "") -> dict[str, Any]:
    headers = {"X-Forwarded-Proto": forwarded_proto} if forwarded_proto else {}
    request = urllib.request.Request(url, headers=headers)  # noqa: S310
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=15) as response:  # noqa: S310
            body = response.read(4000).decode("utf-8", "replace")
            status = response.status
    except urllib.error.HTTPError as exc:
        body = exc.read(4000).decode("utf-8", "replace")
        status = exc.code
    except Exception as exc:  # connection refused etc.
        body = f"{type(exc).__name__}: {exc}"
        status = 0
    return {"status": status, "body": body, "latency_ms": round((time.monotonic() - started) * 1000, 1)}


def _health(container: str) -> str:
    result = _run(["docker", "inspect", "--format", "{{.State.Health.Status}}", container], timeout=30)
    return result.stdout.strip() or result.stderr.strip()


def _running(container: str) -> bool:
    result = _run(["docker", "inspect", "--format", "{{.State.Running}}", container], timeout=30)
    return result.stdout.strip() == "true"


def _wait_health(container: str, target: str, timeout: int = 120) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _health(container) == target:
            return True
        time.sleep(2)
    return False


def _wait_ready(url: str, proto: str, expected: int, timeout: int = 120) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        last = _http(url, proto)
        if last["status"] == expected:
            return last
        time.sleep(3)
    return last


def _outbox_roundtrip(web_container: str) -> dict[str, Any]:
    script = r"""
import json, uuid
import django
django.setup()
from django.db import transaction
from apps.l0.jobs import outbox
from apps.l0.jobs.models import OutboxEvent, ProcessedEvent
from apps.l0.jobs.registry import handlers_for
from apps.l0.audit.models import AuditEvent

product_id = uuid.uuid4()
event_type = "catalog.product.updated"
if not handlers_for(event_type):
    raise SystemExit("NO_HANDLER")
with transaction.atomic():
    event = outbox.publish(
        event_type,
        aggregate_type="Product",
        aggregate_id=product_id,
        payload={"product_id": str(product_id), "version": 1},
    )
event_id = str(event.event_id)
print(json.dumps({"event_id": event_id, "event_type": event_type, "initial_status": event.status}))
"""
    created = _run(["docker", "exec", web_container, "python", "-c", script], timeout=90)
    if created.returncode != 0:
        return {"passed": False, "error": created.stderr[-500:]}
    data = json.loads(created.stdout.strip().splitlines()[-1])
    poll_script = """
import json
import django
django.setup()
from apps.l0.jobs.models import OutboxEvent, ProcessedEvent

event_id = "__EVENT_ID__"
event = OutboxEvent.objects.filter(event_id=event_id).first()
print(json.dumps({
    "found": event is not None,
    "status": event.status if event else None,
    "attempts": event.attempts if event else None,
    "processed_markers": ProcessedEvent.objects.filter(event_id=event_id).count(),
}))
""".replace("__EVENT_ID__", data["event_id"])
    deadline = time.monotonic() + 40
    final: dict[str, Any] = {}
    while time.monotonic() < deadline:
        poll = _run(["docker", "exec", web_container, "python", "-c", poll_script], timeout=60)
        if poll.returncode == 0:
            final = json.loads(poll.stdout.strip().splitlines()[-1])
            if final.get("status") == "processed":
                break
        time.sleep(2)
    data.update(final)
    data["passed"] = final.get("status") == "processed" and final.get("processed_markers", 0) >= 1
    return data


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pg-container", required=True)
    parser.add_argument("--web-container", required=True)
    parser.add_argument("--worker-container", required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:8090")
    parser.add_argument("--forwarded-proto", default="https")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    report: dict[str, Any] = {
        "procedure": "tools/pg_outage_check.py (isolated staging project only)",
        "postgres_container": args.pg_container,
        "web_container": args.web_container,
        "worker_container": args.worker_container,
        "base_url": base,
    }
    baseline_ready = _http(f"{base}/readyz", args.forwarded_proto)
    report["baseline_readyz"] = baseline_ready
    if baseline_ready["status"] != 200:
        report["passed"] = False
        report["error"] = "baseline /readyz was not 200"
        Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps({"passed": False, "error": report["error"]}, indent=2))
        return 1

    stop = _run(["docker", "stop", args.pg_container], timeout=90)
    report["postgres_stop_exit"] = stop.returncode
    time.sleep(3)
    report["postgres_running_during_outage"] = _running(args.pg_container)
    report["healthz_during_outage"] = _http(f"{base}/healthz", args.forwarded_proto)
    report["readyz_during_outage"] = _wait_ready(f"{base}/readyz", args.forwarded_proto, 503, timeout=30)
    report["home_fa_during_outage"] = _http(f"{base}/fa/", args.forwarded_proto)
    report["catalog_during_outage"] = _http(f"{base}/fa/catalog/", args.forwarded_proto)
    report["worker_running_during_outage"] = _running(args.worker_container)
    worker_logs = _run(["docker", "logs", "--tail", "15", args.worker_container], timeout=30)
    report["worker_log_tail_during_outage"] = (worker_logs.stdout + worker_logs.stderr)[-1200:]

    start = _run(["docker", "start", args.pg_container], timeout=90)
    report["postgres_start_exit"] = start.returncode
    report["postgres_healthy_after_restart"] = _wait_health(args.pg_container, "healthy", timeout=90)
    ready_after = _wait_ready(f"{base}/readyz", args.forwarded_proto, 200, timeout=120)
    report["readyz_after_recovery"] = ready_after
    report["home_fa_after_recovery"] = _http(f"{base}/fa/", args.forwarded_proto)

    report["outbox_roundtrip"] = _outbox_roundtrip(args.web_container)

    checks = {
        "baseline_ready_200": baseline_ready["status"] == 200,
        "healthz_stays_200_during_outage": report["healthz_during_outage"]["status"] == 200,
        "readyz_returns_503_during_outage": report["readyz_during_outage"]["status"] == 503,
        "worker_survives_outage": report["worker_running_during_outage"] is True,
        "postgres_restarted_healthy": report["postgres_healthy_after_restart"] is True,
        "readyz_recovers_200": ready_after["status"] == 200,
        "home_recovers_200": report["home_fa_after_recovery"]["status"] == 200,
        "outbox_processed_after_recovery": report["outbox_roundtrip"].get("passed") is True,
    }
    report["checks"] = checks
    report["passed"] = all(checks.values())
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"passed": report["passed"], "checks": checks}, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
