"""Snapshot the SQLite database with VACUUM INTO and copy it off-machine."""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path


def _load_dotenv(env_file: Path) -> None:
    if not env_file.is_file():
        return
    for raw_line in env_file.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        cleaned_key = key.strip()
        if not cleaned_key:
            continue
        cleaned_value = value.strip().strip('"').strip("'")
        os.environ.setdefault(cleaned_key, cleaned_value)


def _resolve_db_path(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit)
    configured_db = os.environ.get("SHOP_DB_PATH", "").strip()
    if configured_db:
        return Path(configured_db)
    data_dir = os.environ.get("SHOP_DATA_DIR", "").strip()
    if data_dir:
        return Path(data_dir) / "db.sqlite3"
    if os.name == "nt":
        return Path(r"C:\printshop\data\db.sqlite3")
    return Path(__file__).resolve().parent.parent / "config" / "db.sqlite3"


def _default_snapshot_dir() -> tuple[Path, bool]:
    if os.name == "nt":
        if Path("D:/").exists():
            return Path(r"D:\printshop-backups"), True
        return Path(r"C:\printshop\backups"), False
    configured = os.environ.get("SHOP_BACKUP_DIR", "").strip()
    if configured:
        return Path(configured), True
    return Path.cwd() / "printshop-backups", False


def _unique_snapshot_path(snapshot_dir: Path) -> Path:
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = snapshot_dir / f"printly-{stamp}.sqlite3"
    suffix = 1
    while candidate.exists():
        candidate = snapshot_dir / f"printly-{stamp}-{suffix}.sqlite3"
        suffix += 1
    return candidate


def _create_snapshot(db_path: Path, snapshot_path: Path) -> None:
    if not db_path.is_file():
        raise FileNotFoundError(f"database not found: {db_path}")
    connection = sqlite3.connect(str(db_path))
    try:
        escaped = str(snapshot_path).replace("'", "''")
        connection.execute(f"VACUUM INTO '{escaped}'")
    finally:
        connection.close()
    verify = sqlite3.connect(str(snapshot_path))
    try:
        row = verify.execute("PRAGMA integrity_check").fetchone()
    finally:
        verify.close()
    if row is None or row[0] != "ok":
        raise RuntimeError(f"snapshot integrity check failed: {row}")


def _copy_off_machine(snapshot_path: Path, offsite_dir: Path | None) -> bool:
    if offsite_dir is None:
        print("OFF-MACHINE COPY UNAVAILABLE: SHOP_OFFSITE_DIR is not configured.")
        return False
    if not offsite_dir.is_dir():
        print(f"OFF-MACHINE COPY UNAVAILABLE: directory not found: {offsite_dir}")
        return False
    destination = offsite_dir / snapshot_path.name
    shutil.copy2(snapshot_path, destination)
    print(f"off-machine copy: {destination}")
    return True


def main(argv: list[str] | None = None) -> int:
    app_root = Path(__file__).resolve().parent.parent
    _load_dotenv(app_root / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=None, help="Path to the SQLite database file")
    parser.add_argument("--snapshot-dir", default=None, help="Directory for snapshots")
    parser.add_argument("--offsite-dir", default=None, help="Google Drive synced folder")
    args = parser.parse_args(argv)

    db_path = _resolve_db_path(args.db)
    if args.snapshot_dir:
        snapshot_dir = Path(args.snapshot_dir)
        second_disk_available = True
    else:
        snapshot_dir, second_disk_available = _default_snapshot_dir()
        if os.name == "nt" and not second_disk_available:
            print(
                "SECOND DISK UNAVAILABLE: D:\\ not found; using C:\\printshop\\backups."
            )
    snapshot_path = _unique_snapshot_path(snapshot_dir)
    _create_snapshot(db_path, snapshot_path)
    print(f"snapshot: {snapshot_path}")

    offsite_raw = args.offsite_dir or os.environ.get("SHOP_OFFSITE_DIR", "")
    offsite_dir = Path(offsite_raw) if offsite_raw.strip() else None
    copied = _copy_off_machine(snapshot_path, offsite_dir)
    print(f"off-machine copied: {'yes' if copied else 'no'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
