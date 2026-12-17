"""Automated SQLite backup and verified restore utilities."""

from __future__ import annotations

import shutil
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from contentmemory.config import REPO_ROOT
from contentmemory.db import DEFAULT_DB_PATH

DEFAULT_BACKUPS_DIR = REPO_ROOT / "backups" / "db"


@dataclass(frozen=True)
class BackupVerificationResult:
    backup_path: Path
    integrity_ok: bool
    source_counts: dict[str, int]
    restored_counts: dict[str, int]
    verified_at: str


def _table_counts(db_path: Path) -> dict[str, int]:
    tables = ("users", "workspaces", "posts", "predictions")
    counts: dict[str, int] = {}
    with closing(sqlite3.connect(db_path)) as conn:
        for tbl in tables:
            row = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()
            counts[tbl] = int(row[0]) if row else 0
    return counts


def create_sqlite_backup(
    *,
    db_path: Path | None = None,
    backups_dir: Path | None = None,
) -> Path:
    """Create an online, consistent SQLite snapshot using sqlite3.Connection.backup()."""
    src_path = db_path or DEFAULT_DB_PATH
    if not src_path.exists():
        raise FileNotFoundError(f"Database file does not exist: {src_path}")

    out_dir = backups_dir or DEFAULT_BACKUPS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest_path = out_dir / f"contentmemory_{stamp}.db"

    with closing(sqlite3.connect(src_path)) as src_conn, closing(sqlite3.connect(dest_path)) as dst_conn:
        src_conn.backup(dst_conn)
    return dest_path


def verify_backup_restore(
    backup_path: Path,
    *,
    source_db_path: Path | None = None,
) -> BackupVerificationResult:
    """Restore a backup into an isolated staging file and verify PRAGMA integrity_check + row counts."""
    if not backup_path.exists():
        raise FileNotFoundError(f"Backup file not found: {backup_path}")

    tmp_dir = Path(tempfile.mkdtemp(prefix="cm_restore_test_"))
    try:
        staged_db = tmp_dir / "restored.db"
        with closing(sqlite3.connect(backup_path)) as bkp_conn, closing(sqlite3.connect(staged_db)) as dst_conn:
            bkp_conn.backup(dst_conn)

        with closing(sqlite3.connect(staged_db)) as check_conn:
            integrity_row = check_conn.execute("PRAGMA integrity_check;").fetchone()
            integrity_ok = bool(integrity_row and str(integrity_row[0]).lower() == "ok")

        restored_counts = _table_counts(staged_db)
        src_counts = _table_counts(source_db_path) if (source_db_path and source_db_path.exists()) else restored_counts

        return BackupVerificationResult(
            backup_path=backup_path,
            integrity_ok=integrity_ok and (restored_counts == src_counts),
            source_counts=src_counts,
            restored_counts=restored_counts,
            verified_at=datetime.now(timezone.utc).isoformat(),
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
