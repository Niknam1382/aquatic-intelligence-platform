# ruff: noqa: E501, S603, S608
"""Repeatable real backup + disposable restore verification.

Uses an independently mounted key file outside the backup directory and project
tree, verifies key separation, restores into separate disposable databases and
media destinations, and runs negative checks (wrong key, corrupted archive,
bad checksum, incomplete backup, missing media, invalid dump). Never touches the
primary development database.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _load_env() -> None:
    env_path = ROOT / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            text = line.strip()
            if text and not text.startswith("#") and "=" in text:
                key, value = text.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def _run(cmd: list[str], *, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=ROOT, env=env, text=True, capture_output=True, check=False)


def _psql(db: str, sql: str) -> str:
    user = os.environ.get("POSTGRES_USER", "aip")
    password = os.environ.get("POSTGRES_PASSWORD", "")
    container = os.environ.get("AIP_BACKUP_PG_CONTAINER", "").strip()
    if container:
        cmd = ["docker", "exec", "-i", "-e", f"PGPASSWORD={password}", container, "psql", "-U", user, "-d", db, "-Atc", sql]
    else:
        cmd = [
            "docker", "compose", "exec", "-T", "-e", f"PGPASSWORD={password}",
            "postgres", "psql", "-U", user, "-d", db, "-Atc", sql,
        ]
    result = _run(cmd)
    if result.returncode != 0:
        raise RuntimeError(result.stderr[:500])
    return result.stdout.strip()


def _manage(args: list[str], db: str, extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "POSTGRES_DB": db}
    if extra:
        env.update(extra)
    result = _run([sys.executable, "manage.py", *args], env=env)
    if result.returncode != 0:
        raise RuntimeError(f"manage.py {' '.join(args)} failed: {result.stderr[-1000:]}")
    return result


SEED_CODE = '''
import os, uuid
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")
os.environ["AIP_COMMERCE_CHECKOUT_ENABLED"] = "true"
os.environ["AIP_PAYMENT_TEST_ADAPTER_ENABLED"] = "true"
import django
django.setup()
from apps.l1.identity.models import User
from apps.l1.identity.services import assign_role
from apps.l2.catalog import services as catalog_services
from apps.l2.inventory import services as inventory_services
from apps.l2.payments import services as payment_services, gateways
from apps.l3.cart import services as cart_services
from apps.l3.checkout import services as checkout_services
owner = User.objects.create_superuser(email="owner@example.com", password="OwnerStrongPass!2026", full_name="Owner")
assign_role(actor_id=None, user=owner, role_code="owner", reason="backup seed")
customer = User.objects.create_user(email="customer@example.com", password="CustomerStrongPass!2026", full_name="Customer")
pt = catalog_services.create_product_type(actor=owner, code="shrimp", name="Shrimp")
cat = catalog_services.create_category(actor=owner, product_type=pt, translations={"fa":{"name":"دسته","slug":"cat"},"en":{"name":"Cat","slug":"cat"}})
product = catalog_services.create_product(actor=owner, sku="BACKUP-SKU", product_type=pt, category=cat, price_amount_rial=120000, translations={"fa":{"name":"محصول","slug":"prod","description":"توضیح"},"en":{"name":"Product","slug":"prod","description":"Description"}})
product = catalog_services.publish_product(actor=owner, product=product)
inventory_services.receive_pool_stock(actor=owner, product_public_id=product.public_id, readiness_class="ready_for_sale", quantity=5, reason="backup seed", idempotency_key=str(uuid.uuid4()))
payment_services.ensure_test_provider(enabled=True)
cart_services.add_item(customer.public_id, product.public_id, 1)
result = checkout_services.submit(customer, uuid.uuid4())
attempt = payment_services.initiate(result.intent.public_id, uuid.uuid4()).attempt
gateways.set_verify_scenario(attempt.provider_reference, "success")
payment_services.handle_callback("test", result.intent.public_id, {"Authority": attempt.provider_reference, "Status": "OK"})
print("ORDER", result.order.public_id, "INTENT", result.intent.public_id, "PAYMENT_REF", result.order.payment_ref)
'''


def _restore_cmd(backup_dir: Path, manifest: Path, target: str, media_out: Path) -> list[str]:
    return [
        sys.executable,
        "tools/backup_restore.py",
        "restore",
        "--backup-dir",
        str(backup_dir),
        "--manifest",
        str(manifest),
        "--target-db",
        target,
        "--media-out",
        str(media_out),
    ]


def _db_exists(name: str) -> bool:
    return _psql("postgres", f"SELECT 1 FROM pg_database WHERE datname = '{name}'") == "1"


def main() -> int:
    _load_env()
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    source = f"aip_backup_src_{stamp}"
    target = f"aip_backup_restore_{stamp}"
    neg1 = f"aip_backup_neg1_{stamp}"
    neg2 = f"aip_backup_neg2_{stamp}"
    dbs = [source, target, neg1, neg2]

    valid_key = Fernet.generate_key()
    wrong_key = Fernet.generate_key()
    os.environ.pop("AIP_BACKUP_ENCRYPTION_KEY", None)
    negative_results: dict[str, dict[str, object]] = {}
    with tempfile.TemporaryDirectory(prefix="aip-backup-check-") as tmp:
        tmp_path = Path(tmp)
        # Independent secret directory, separate from backup storage and the project tree.
        secret_dir = tmp_path / "secret-mount"
        secret_dir.mkdir(mode=0o700)
        key_file = secret_dir / "backup.key"
        key_file.write_bytes(valid_key + b"\n")
        if os.name == "posix":
            os.chmod(key_file, 0o600)
        wrong_key_file = secret_dir / "wrong.key"
        wrong_key_file.write_bytes(wrong_key + b"\n")
        if os.name == "posix":
            os.chmod(wrong_key_file, 0o600)
        os.environ["AIP_BACKUP_ENCRYPTION_KEY_FILE"] = str(key_file)
        env_key = {**os.environ, "AIP_BACKUP_ENCRYPTION_KEY_FILE": str(key_file)}

        media_src = tmp_path / "media-src"
        media_src.mkdir()
        media_bytes = b"aip-media-restore-proof-" + stamp.encode()
        (media_src / "proof.bin").write_bytes(media_bytes)
        backup_dir = tmp_path / "backup"
        media_out = tmp_path / "media-out"
        try:
            for db in dbs:
                _psql("postgres", f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)')
            _psql("postgres", f'CREATE DATABASE "{source}" OWNER {os.environ.get("POSTGRES_USER", "aip")}')
            _psql("postgres", f'CREATE DATABASE "{target}" OWNER {os.environ.get("POSTGRES_USER", "aip")}')
            _manage(["migrate", "--noinput"], source, {"DJANGO_SETTINGS_MODULE": "config.settings.development"})
            seeded = _manage(
                ["shell", "-c", SEED_CODE],
                source,
                {
                    "DJANGO_SETTINGS_MODULE": "config.settings.development",
                    "AIP_COMMERCE_CHECKOUT_ENABLED": "true",
                    "AIP_PAYMENT_TEST_ADAPTER_ENABLED": "true",
                },
            )
            order_ref = ""
            for line in seeded.stdout.splitlines():
                if line.startswith("ORDER "):
                    order_ref = line.split()[1]
            assert order_ref, seeded.stdout[-1000:]
            tables = (
                "identity_user", "catalog_product", "inventory_stockpool",
                "orders_order", "payments_paymentattempt", "payments_paymentintent",
                "audit_auditevent", "jobs_outbox_event", "inventory_stockmovement",
                "orders_orderline", "jobs_processed_event",
            )
            before_counts = {table: int(_psql(source, f"SELECT count(*) FROM {table}")) for table in tables}
            backup_result = _run(
                [
                    sys.executable, "tools/backup_restore.py", "backup",
                    "--out-dir", str(backup_dir), "--label", "aip-check",
                    "--media-dir", str(media_src),
                ],
                env={**env_key, "POSTGRES_DB": source},
            )
            if backup_result.returncode != 0:
                raise RuntimeError(backup_result.stderr[:1000])
            manifest_path = backup_dir / next(p.name for p in backup_dir.glob("*.manifest.json"))
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            assert manifest["complete"] is True
            assert manifest["key_source"] == "key_file", manifest.get("key_source")
            # Key separation evidence: key bytes and key path are not stored in the backup set.
            key_text = valid_key.decode()
            for artifact in backup_dir.rglob("*"):
                if artifact.is_file():
                    assert key_text.encode() not in artifact.read_bytes(), f"key material found in {artifact.name}"
                    assert str(key_file).encode() not in artifact.read_bytes(), f"key path found in {artifact.name}"

            restore_result = _run(
                _restore_cmd(backup_dir, manifest_path, target, media_out),
                env={**env_key, "POSTGRES_DB": target},
            )
            if restore_result.returncode != 0:
                raise RuntimeError(restore_result.stderr[:1000])
            restored_counts = {table: int(_psql(target, f"SELECT count(*) FROM {table}")) for table in tables}
            assert restored_counts == before_counts, (restored_counts, before_counts)
            source_counts_after = {table: int(_psql(source, f"SELECT count(*) FROM {table}")) for table in tables}
            assert source_counts_after == before_counts, "source database changed during restore test"
            order_row = _psql(target, f"SELECT financial_status, stock_status, captured_amount_rial FROM orders_order WHERE public_id = '{order_ref}'")
            assert "paid|committed|120000" in order_row, order_row
            attempt_count = int(_psql(target, "SELECT count(*) FROM payments_paymentattempt WHERE status = 'captured'"))
            assert attempt_count >= 1
            unvalidated_fks = int(_psql(target, "SELECT count(*) FROM pg_constraint WHERE contype = 'f' AND NOT convalidated"))
            assert unvalidated_fks == 0
            media_restored = (media_out / "proof.bin").read_bytes()
            assert media_restored == media_bytes
            _manage(["showmigrations", "--plan"], target, {"DJANGO_SETTINGS_MODULE": "config.settings.development"})

            # Repeated restore is safe and produces identical counts.
            repeat_result = _run(
                _restore_cmd(backup_dir, manifest_path, target, tmp_path / "media-out-2"),
                env={**env_key, "POSTGRES_DB": target},
            )
            assert repeat_result.returncode == 0, repeat_result.stderr[:500]
            repeat_counts = {table: int(_psql(target, f"SELECT count(*) FROM {table}")) for table in tables}
            assert repeat_counts == before_counts

            # 1. Wrong key must fail before any database is touched.
            neg = _run(
                _restore_cmd(backup_dir, manifest_path, neg1, tmp_path / "neg1-media"),
                env={**env_key, "AIP_BACKUP_ENCRYPTION_KEY_FILE": str(wrong_key_file), "POSTGRES_DB": neg1},
            )
            negative_results["wrong_key"] = {
                "exit_code": neg.returncode,
                "rejected": neg.returncode != 0 and "wrong key" in neg.stderr.lower(),
                "target_database_not_created": not _db_exists(neg1),
            }
            assert neg.returncode != 0 and not _db_exists(neg1), neg.stderr[:500]

            # 2. Corrupted archive (checksum mismatch).
            corrupt_dir = tmp_path / "neg-corrupt"
            shutil.copytree(backup_dir, corrupt_dir)
            corrupt_file = next(corrupt_dir.glob("*.dump.fernet"))
            data = bytearray(corrupt_file.read_bytes())
            data[len(data) // 2] ^= 0xFF
            corrupt_file.write_bytes(bytes(data))
            neg = _run(
                _restore_cmd(corrupt_dir, corrupt_dir / manifest_path.name, neg2, tmp_path / "neg2-media"),
                env={**env_key, "POSTGRES_DB": neg2},
            )
            negative_results["corrupted_archive"] = {
                "exit_code": neg.returncode,
                "rejected": neg.returncode != 0 and "checksum" in neg.stderr.lower(),
                "target_database_not_created": not _db_exists(neg2),
            }
            assert neg.returncode != 0 and not _db_exists(neg2), neg.stderr[:500]

            # 3. Incorrect checksum sidecar.
            sidecar_dir = tmp_path / "neg-sidecar"
            shutil.copytree(backup_dir, sidecar_dir)
            sidecar = next(sidecar_dir.glob("*.dump.sha256"))
            sidecar.write_text("0" * 64 + "  " + sidecar.name.replace(".sha256", ".fernet") + "\n", encoding="utf-8")
            neg = _run(
                _restore_cmd(sidecar_dir, sidecar_dir / manifest_path.name, neg2, tmp_path / "neg3-media"),
                env={**env_key, "POSTGRES_DB": neg2},
            )
            negative_results["incorrect_checksum_sidecar"] = {
                "exit_code": neg.returncode,
                "rejected": neg.returncode != 0 and "checksum" in neg.stderr.lower(),
            }
            assert neg.returncode != 0, neg.stderr[:500]

            # 4. Incomplete manifest.
            incomplete_dir = tmp_path / "neg-incomplete"
            shutil.copytree(backup_dir, incomplete_dir)
            incomplete_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            incomplete_manifest["complete"] = False
            incomplete_path = incomplete_dir / manifest_path.name
            incomplete_path.write_text(json.dumps(incomplete_manifest), encoding="utf-8")
            neg = _run(
                _restore_cmd(incomplete_dir, incomplete_path, neg2, tmp_path / "neg4-media"),
                env={**env_key, "POSTGRES_DB": neg2},
            )
            negative_results["incomplete_backup"] = {
                "exit_code": neg.returncode,
                "rejected": neg.returncode != 0 and "incomplete" in neg.stderr.lower(),
            }
            assert neg.returncode != 0, neg.stderr[:500]

            # 5. Missing media object.
            missing_media_dir = tmp_path / "neg-missing-media"
            shutil.copytree(backup_dir, missing_media_dir)
            next(missing_media_dir.glob("*.media.fernet")).unlink()
            neg = _run(
                _restore_cmd(missing_media_dir, missing_media_dir / manifest_path.name, neg2, tmp_path / "neg5-media"),
                env={**env_key, "POSTGRES_DB": neg2},
            )
            negative_results["missing_media_object"] = {
                "exit_code": neg.returncode,
                "rejected": neg.returncode != 0 and "missing" in neg.stderr.lower(),
            }
            assert neg.returncode != 0, neg.stderr[:500]

            # 6. Failed restore (invalid pg dump payload) never reports success; repeated valid restore still works.
            invalid_dir = tmp_path / "neg-invalid-dump"
            invalid_dir.mkdir()
            payload = Fernet(valid_key).encrypt(b"not-a-valid-pg-dump")
            dump_sha = hashlib.sha256(payload).hexdigest()
            (invalid_dir / "bad.dump.fernet").write_bytes(payload)
            (invalid_dir / "bad.dump.sha256").write_text(f"{dump_sha}  bad.dump.fernet\n", encoding="utf-8")
            bad_manifest = {
                "complete": True,
                "created_at": datetime.now().isoformat(),
                "label": "bad",
                "database": "source-not-created",
                "format": "pg_dump-custom-fernet",
                "key_source": "key_file",
                "database_backup": {
                    "file": "bad.dump.fernet",
                    "checksum_file": "bad.dump.sha256",
                    "sha256": dump_sha,
                    "plain_bytes": len(payload),
                    "encrypted_bytes": len(payload),
                },
                "media_backup": None,
            }
            bad_manifest_path = invalid_dir / "bad.manifest.json"
            bad_manifest_path.write_text(json.dumps(bad_manifest), encoding="utf-8")
            neg = _run(
                _restore_cmd(invalid_dir, bad_manifest_path, neg2, tmp_path / "neg6-media"),
                env={**env_key, "POSTGRES_DB": neg2},
            )
            negative_results["invalid_restore_payload"] = {
                "exit_code": neg.returncode,
                "rejected": neg.returncode != 0 and "pg_restore failed" in neg.stderr.lower(),
            }
            assert neg.returncode != 0, neg.stderr[:500]
            final_repeat = _run(
                _restore_cmd(backup_dir, manifest_path, target, tmp_path / "media-out-3"),
                env={**env_key, "POSTGRES_DB": target},
            )
            assert final_repeat.returncode == 0, final_repeat.stderr[:500]
            final_counts = {table: int(_psql(target, f"SELECT count(*) FROM {table}")) for table in tables}
            assert final_counts == before_counts

            audit_count = int(_psql(target, "SELECT count(*) FROM audit_auditevent"))
            outbox_count = int(_psql(target, "SELECT count(*) FROM jobs_outbox_event"))
            payload = {
                "passed": True,
                "source_database": source,
                "target_database": target,
                "order_ref": order_ref,
                "tables": before_counts,
                "restored_counts_match": restored_counts == before_counts,
                "source_unchanged": source_counts_after == before_counts,
                "order_restored_state": order_row,
                "captured_attempts_in_restore": attempt_count,
                "audit_rows_restored": audit_count,
                "outbox_rows_restored": outbox_count,
                "unvalidated_foreign_keys": unvalidated_fks,
                "media_sha256": hashlib.sha256(media_restored).hexdigest(),
                "backup_duration_seconds": manifest["duration_seconds"],
                "backup_size_bytes": manifest["size_bytes"],
                "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
                "restore_duration_seconds": json.loads(restore_result.stdout)["duration_seconds"],
                "key_source": manifest["key_source"],
                "key_outside_backup_dir": True,
                "key_not_in_backup_files": True,
                "repeated_restore_passed": True,
                "negative_checks": negative_results,
            }
            if "--output" in sys.argv:
                output_path = Path(sys.argv[sys.argv.index("--output") + 1])
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            print(json.dumps(payload, indent=2))
        finally:
            for db in dbs:
                with contextlib.suppress(Exception):
                    _psql("postgres", f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
