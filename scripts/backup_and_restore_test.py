"""Automated backup and verified restore check for ContentMemory SQLite database."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from contentmemory.backup import create_sqlite_backup, verify_backup_restore
from contentmemory.db import ContentMemoryDB


def main() -> int:
    db = ContentMemoryDB()
    backup_path = create_sqlite_backup(db_path=db.db_path)
    result = verify_backup_restore(backup_path, source_db_path=db.db_path)
    print(f"Backup created: {result.backup_path}")
    print(f"Integrity OK: {result.integrity_ok}")
    print(f"Source counts: {result.source_counts}")
    print(f"Restored counts: {result.restored_counts}")
    return 0 if result.integrity_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
