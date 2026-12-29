import sqlite3
import subprocess
import sys
from pathlib import Path


def test_backup_script_produces_snapshot_and_offsite_copy(tmp_path: Path) -> None:
    source_db = tmp_path / "source.sqlite3"
    connection = sqlite3.connect(str(source_db))
    try:
        connection.execute("CREATE TABLE sample_rows (id INTEGER PRIMARY KEY, label TEXT)")
        connection.execute("INSERT INTO sample_rows (label) VALUES ('kept')")
        connection.commit()
    finally:
        connection.close()

    snapshot_dir = tmp_path / "snapshots"
    offsite_dir = tmp_path / "drive"
    offsite_dir.mkdir()
    script = Path(__file__).resolve().parent.parent / "scripts" / "backup.py"
    completed = subprocess.run(
        [
            sys.executable,
            str(script),
            "--db",
            str(source_db),
            "--snapshot-dir",
            str(snapshot_dir),
            "--offsite-dir",
            str(offsite_dir),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    snapshots = list(snapshot_dir.glob("printly-*.sqlite3"))
    assert len(snapshots) == 1
    assert (offsite_dir / snapshots[0].name).is_file()
    restored = sqlite3.connect(str(snapshots[0]))
    try:
        row = restored.execute("SELECT label FROM sample_rows").fetchone()
    finally:
        restored.close()
    assert row == ("kept",)
