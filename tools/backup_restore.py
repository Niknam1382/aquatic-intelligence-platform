# ruff: noqa: E501, S603
"""Encrypted PostgreSQL + media backup, checksum, and restore tool.

Provider-neutral: uses env configuration and local filesystem/Compose Postgres.
Backup encryption key comes only from AIP_BACKUP_ENCRYPTION_KEY (never stored
beside the backup). Each backup writes encrypted files, checksums, and a final
atomic manifest with complete=true only after all files succeed.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

ROOT = Path(__file__).resolve().parent.parent


def _env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None or value == "":
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def _is_within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def key_source() -> tuple[bytes, str]:
    """Load the backup key from an independently mounted secret file.

    Preferred: AIP_BACKUP_ENCRYPTION_KEY_FILE points to a read-only secret mount
    that is outside the project tree and outside the backup output directory.
    The raw environment variable remains a fallback for local test tooling only.
    """
    key_file = os.environ.get("AIP_BACKUP_ENCRYPTION_KEY_FILE", "").strip()
    if key_file:
        path = Path(key_file)
        if not path.is_file():
            raise RuntimeError("AIP_BACKUP_ENCRYPTION_KEY_FILE does not exist.")
        if _is_within(path, ROOT):
            raise RuntimeError("Backup key file must be stored outside the project tree.")
        if os.name == "posix":
            mode = stat.S_IMODE(path.stat().st_mode)
            if mode & 0o077:
                raise RuntimeError("Backup key file permissions are too open; use 0600.")
        raw = path.read_bytes().strip()
        if not raw:
            raise RuntimeError("Backup key file is empty.")
        return raw, "key_file"
    value = os.environ.get("AIP_BACKUP_ENCRYPTION_KEY", "").strip()
    if not value:
        raise RuntimeError(
            "Missing backup encryption key: set AIP_BACKUP_ENCRYPTION_KEY_FILE."
        )
    return value.encode("utf-8"), "environment"


def _assert_key_separate_from(path: Path) -> None:
    key_file = os.environ.get("AIP_BACKUP_ENCRYPTION_KEY_FILE", "").strip()
    if key_file and _is_within(Path(key_file), path):
        raise RuntimeError("Backup key file must not be stored in the backup or media directory.")


def _load_dotenv() -> None:
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, value = text.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def _fernet() -> Fernet:
    key, _source = key_source()
    try:
        return Fernet(key)
    except Exception as exc:
        raise RuntimeError("Backup encryption key is not a valid Fernet key.") from exc


def _docker_postgres(args: list[str], *, input_bytes: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    container = os.environ.get("AIP_BACKUP_PG_CONTAINER", "").strip()
    password = os.environ.get("POSTGRES_PASSWORD", "")
    if container:
        cmd = ["docker", "exec", "-i"]
        if password:
            cmd += ["-e", f"PGPASSWORD={password}"]
        cmd += [container, *args]
    else:
        cmd = ["docker", "compose", "exec", "-T"]
        if password:
            cmd += ["-e", f"PGPASSWORD={password}"]
        cmd += ["postgres", *args]
    return subprocess.run(
        cmd,
        input=input_bytes,
        capture_output=True,
        cwd=ROOT,
        check=False,
    )


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def backup(out_dir: Path, *, label: str = "aip", media_dir: Path | None = None) -> dict[str, Any]:
    started = time.monotonic()
    _assert_key_separate_from(out_dir)
    if media_dir is not None:
        _assert_key_separate_from(media_dir)
    _key_bytes, source = key_source()
    out_dir.mkdir(parents=True, exist_ok=True)
    host = _env("POSTGRES_HOST", "127.0.0.1")
    port = int(_env("POSTGRES_PORT", "55432"))
    if host not in {"127.0.0.1", "localhost", "postgres"}:
        raise RuntimeError("Backup tool only supports the approved local/Compose PostgreSQL endpoint.")
    if port not in {5432, 55432, 55433}:
        raise RuntimeError("Unexpected PostgreSQL port.")
    db_name = _env("POSTGRES_DB", "aip")
    db_user = _env("POSTGRES_USER", "aip")
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    base = f"{label}-{stamp}"
    dump = _docker_postgres(
        ["pg_dump", "-U", db_user, "-d", db_name, "-Fc", "--no-owner", "--no-privileges"]
    )
    if dump.returncode != 0 or not dump.stdout:
        raise RuntimeError("pg_dump failed: " + dump.stderr.decode("utf-8", "replace")[:500])
    encrypted_db = _fernet().encrypt(dump.stdout)
    db_file = out_dir / f"{base}.dump.fernet"
    db_sha = out_dir / f"{base}.dump.sha256"
    _atomic_write(db_file, encrypted_db)
    _atomic_write(db_sha, (_sha256(encrypted_db) + "  " + db_file.name + "\n").encode("utf-8"))

    media_meta: dict[str, Any] | None = None
    if media_dir is not None:
        media_dir.mkdir(parents=True, exist_ok=True)
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
            for path in sorted(media_dir.rglob("*")):
                if path.is_file():
                    archive.add(path, arcname=str(path.relative_to(media_dir)), recursive=False)
        media_bytes = buffer.getvalue()
        encrypted_media = _fernet().encrypt(media_bytes)
        media_file = out_dir / f"{base}.media.fernet"
        media_sha = out_dir / f"{base}.media.sha256"
        _atomic_write(media_file, encrypted_media)
        _atomic_write(media_sha, (_sha256(encrypted_media) + "  " + media_file.name + "\n").encode("utf-8"))
        media_meta = {
            "file": media_file.name,
            "checksum_file": media_sha.name,
            "sha256": _sha256(encrypted_media),
            "plain_bytes": len(media_bytes),
            "encrypted_bytes": len(encrypted_media),
        }

    duration = round(time.monotonic() - started, 3)
    manifest = {
        "complete": True,
        "created_at": datetime.now(UTC).isoformat(),
        "label": label,
        "database": db_name,
        "format": "pg_dump-custom-fernet",
        "key_source": source,
        "database_backup": {
            "file": db_file.name,
            "checksum_file": db_sha.name,
            "sha256": _sha256(encrypted_db),
            "plain_bytes": len(dump.stdout),
            "encrypted_bytes": len(encrypted_db),
        },
        "media_backup": media_meta,
        "duration_seconds": duration,
        "size_bytes": len(encrypted_db) + (media_meta["encrypted_bytes"] if media_meta else 0),
    }
    manifest_path = out_dir / f"{base}.manifest.json"
    _atomic_write(manifest_path, json.dumps(manifest, indent=2).encode("utf-8"))
    print(json.dumps({"status": "ok", "manifest": str(manifest_path), **manifest}))
    return manifest


def _read_file(path: Path) -> bytes:
    if not path.exists():
        raise RuntimeError(f"Backup file missing: {path}")
    return path.read_bytes()


def _verify_sidecar(backup_dir: Path, meta: dict[str, Any], data: bytes, label: str) -> None:
    checksum_file = backup_dir / meta["checksum_file"]
    if not checksum_file.exists():
        raise RuntimeError(f"{label} checksum file missing.")
    line = checksum_file.read_text(encoding="utf-8").strip().split()
    if not line or line[0] != _sha256(data):
        raise RuntimeError(f"{label} checksum sidecar does not match the backup file.")


def _prepare_restore(
    backup_dir: Path, manifest: dict[str, Any]
) -> tuple[bytes, bytes | None, dict[str, Any] | None]:
    """Validate and decrypt every backup artifact before touching a database."""
    if manifest.get("complete") is not True:
        raise RuntimeError("Backup manifest is incomplete; refusing restore.")
    fernet = _fernet()
    db_meta = manifest["database_backup"]
    db_file = backup_dir / db_meta["file"]
    encrypted_db = _read_file(db_file)
    if _sha256(encrypted_db) != db_meta["sha256"]:
        raise RuntimeError("Database backup checksum mismatch.")
    _verify_sidecar(backup_dir, db_meta, encrypted_db, "Database backup")
    try:
        plain_db = fernet.decrypt(encrypted_db)
    except InvalidToken as exc:
        raise RuntimeError("Database backup decryption failed: wrong key or corrupted archive.") from exc

    media_meta = manifest.get("media_backup")
    raw_media: bytes | None = None
    if media_meta:
        media_file = backup_dir / media_meta["file"]
        encrypted_media = _read_file(media_file)
        if _sha256(encrypted_media) != media_meta["sha256"]:
            raise RuntimeError("Media backup checksum mismatch.")
        _verify_sidecar(backup_dir, media_meta, encrypted_media, "Media backup")
        try:
            raw_media = fernet.decrypt(encrypted_media)
        except InvalidToken as exc:
            raise RuntimeError("Media backup decryption failed: wrong key or corrupted archive.") from exc
        with tarfile.open(fileobj=io.BytesIO(raw_media), mode="r:gz") as archive:
            for member in archive.getmembers():
                if member.isfile() and (
                    member.name.startswith(("/", "\\")) or ".." in Path(member.name).parts
                ):
                    raise RuntimeError("Media archive contains an unsafe path.")
    return plain_db, raw_media, media_meta


def restore(backup_dir: Path, manifest_path: Path, *, target_db: str, media_out: Path | None = None) -> dict[str, Any]:
    started = time.monotonic()
    _assert_key_separate_from(backup_dir)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if target_db == manifest.get("database"):
        raise RuntimeError("Refusing to restore over the backed-up source database name.")
    plain_db, raw_media, media_meta = _prepare_restore(backup_dir, manifest)
    db_user = _env("POSTGRES_USER", "aip")
    recreate = _docker_postgres(
        ["psql", "-U", db_user, "-d", "postgres", "-v", "ON_ERROR_STOP=1", "-c", f'DROP DATABASE IF EXISTS "{target_db}"']
    )
    if recreate.returncode != 0:
        raise RuntimeError(recreate.stderr.decode("utf-8", "replace")[:500])
    create = _docker_postgres(
        ["psql", "-U", db_user, "-d", "postgres", "-v", "ON_ERROR_STOP=1", "-c", f'CREATE DATABASE "{target_db}"']
    )
    if create.returncode != 0:
        raise RuntimeError(create.stderr.decode("utf-8", "replace")[:500])
    restored = _docker_postgres(
        ["pg_restore", "-U", db_user, "-d", target_db, "--no-owner", "--no-privileges"],
        input_bytes=plain_db,
    )
    restore_stderr = restored.stderr.decode("utf-8", "replace")
    if restored.returncode != 0 or "error:" in restore_stderr.lower():
        raise RuntimeError("pg_restore failed: " + restore_stderr[:2000])
    if media_meta and raw_media is not None and media_out is not None:
        media_out.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(raw_media), mode="r:gz") as archive:
            archive.extractall(media_out, filter="data")
    duration = round(time.monotonic() - started, 3)
    result = {
        "status": "ok",
        "target_database": target_db,
        "source_database": manifest.get("database"),
        "key_source": manifest.get("key_source"),
        "media_restored": bool(media_meta and media_out is not None),
        "duration_seconds": duration,
    }
    print(json.dumps(result))
    return result


def main() -> int:
    _load_dotenv()
    parser = argparse.ArgumentParser(description="Encrypted PostgreSQL/media backup and restore tool")
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("backup")
    b.add_argument("--out-dir", required=True)
    b.add_argument("--label", default="aip")
    b.add_argument("--media-dir", default="")
    r = sub.add_parser("restore")
    r.add_argument("--backup-dir", required=True)
    r.add_argument("--manifest", required=True)
    r.add_argument("--target-db", required=True)
    r.add_argument("--media-out", default="")
    args = parser.parse_args()
    try:
        if args.command == "backup":
            backup(
                Path(args.out_dir),
                label=args.label,
                media_dir=Path(args.media_dir) if args.media_dir else None,
            )
        else:
            restore(
                Path(args.backup_dir),
                Path(args.manifest),
                target_db=args.target_db,
                media_out=Path(args.media_out) if args.media_out else None,
            )
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
