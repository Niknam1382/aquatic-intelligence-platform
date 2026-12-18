"""Controlled Redis stop/start check for login throttling fallback.

Run against a real Django server connected to the Compose PostgreSQL and Redis
containers. Uses a disposable verification database (aip_e2e).
"""

from __future__ import annotations

import http.cookiejar
import json
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE_URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8010"
PROBE_USER = "outage-check@example.com"
OWNER_USER = "owner@example.com"
OWNER_PASSWORD = "OwnerStrongPass!2026"


def wait_port(host: str, port: int, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.3)
    raise RuntimeError(f"Port {host}:{port} did not become reachable")


def wait_port_closed(host: str, port: int, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                time.sleep(0.3)
        except OSError:
            return
    raise RuntimeError(f"Port {host}:{port} did not close")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


def attempt_login(username: str, password: str) -> dict[str, object]:
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(jar), _NoRedirect()
    )
    login_url = f"{BASE_URL}/admin/login/"
    with opener.open(login_url, timeout=20) as response:
        page = response.read().decode("utf-8", errors="replace")
    match = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page)
    token = match.group(1) if match else ""
    data = urllib.parse.urlencode(
        {"username": username, "password": password, "csrfmiddlewaretoken": token}
    ).encode()
    request = urllib.request.Request(
        login_url,
        data=data,
        headers={"Referer": login_url, "Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with opener.open(request, timeout=20) as response:
            body = response.read().decode("utf-8", errors="replace")
            return {
                "status": response.status,
                "location": response.headers.get("Location", ""),
                "blocked_text": "Too many login attempts" in body,
            }
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        location = exc.headers.get("Location", "") if exc.headers else ""
        result: dict[str, object] = {"status": exc.code, "location": location}
        if exc.code not in {301, 302, 303, 307, 308}:
            result["body"] = body[:120]
        return result


def redis_state() -> dict[str, bool]:
    out = subprocess.run(
        ["docker", "compose", "ps", "--format", "json", "redis"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    return {"running": "running" in out.lower()}


def main() -> None:
    evidence: dict[str, object] = {}
    wait_port("127.0.0.1", 56379)
    # 1. Redis healthy: normal admin login succeeds (sets session, redirects).
    evidence["redis_healthy_login"] = attempt_login(PROBE_USER, "wrong-password")
    # Reset any pre-existing Redis counters for the probe/owner accounts.
    evidence["redis_healthy_owner_login"] = attempt_login(OWNER_USER, OWNER_PASSWORD)
    subprocess.run(["docker", "compose", "stop", "redis"], check=True, capture_output=True)
    wait_port_closed("127.0.0.1", 56379)
    # Confirm cache degraded on readiness while database stays ok.
    with urllib.request.urlopen(f"{BASE_URL}/readyz", timeout=20) as response:
        ready = json.loads(response.read().decode())
    evidence["readyz_during_outage"] = {
        "status": ready.get("status"),
        "checks": ready.get("checks"),
    }
    # 2. During Redis outage, PostgreSQL fallback records failures and blocks.
    outage_attempts = []
    for index in range(6):
        result = attempt_login(PROBE_USER, "wrong-password")
        outage_attempts.append({"attempt": index + 1, **result})
    evidence["outage_failures"] = outage_attempts
    # 3. Restart Redis; primary path returns and clears stale fallback rows.
    subprocess.run(["docker", "compose", "start", "redis"], check=True, capture_output=True)
    wait_port("127.0.0.1", 56379, timeout=40)
    time.sleep(3)
    after_restart_failure = attempt_login(PROBE_USER, "wrong-password")
    evidence["after_redis_restart_wrong_password"] = after_restart_failure
    evidence["after_redis_restart_owner_login"] = attempt_login(OWNER_USER, OWNER_PASSWORD)
    evidence["redis_state"] = redis_state()
    failures = []
    if evidence["redis_healthy_login"]["status"] != 200:
        failures.append("healthy baseline wrong password status was not 200")
    if evidence["redis_healthy_owner_login"]["status"] != 302:
        failures.append("healthy baseline owner login did not redirect")
    if evidence["readyz_during_outage"]["checks"]["cache"] != "unavailable":
        failures.append("readiness did not report cache unavailable during outage")
    if evidence["readyz_during_outage"]["checks"]["database"] != "ok":
        failures.append("readiness reported database failure during Redis outage")
    for item in outage_attempts[:5]:
        if item["status"] != 200:
            failures.append(f"outage attempt {item['attempt']} status {item['status']} != 200")
    if outage_attempts[5]["status"] != 429:
        failures.append(f"outage 6th attempt status {outage_attempts[5]['status']} != 429")
    if after_restart_failure["status"] != 200:
        failures.append(
            f"after Redis restart wrong-password status {after_restart_failure['status']} != 200"
        )
    if evidence["after_redis_restart_owner_login"]["status"] != 302:
        failures.append(
            f"owner login after Redis restart status {evidence['after_redis_restart_owner_login']['status']} != 302"
        )
    evidence["failures"] = failures
    evidence["passed"] = not failures
    print(json.dumps(evidence, indent=2, ensure_ascii=False))
    raise SystemExit(0 if not failures else 1)


if __name__ == "__main__":
    main()
