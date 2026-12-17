"""Parameterized SQLite persistence for users, workspaces, posts, predictions, and rate limits."""

from __future__ import annotations

import json
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from contentmemory.config import REPO_ROOT
from contentmemory.predictions import PredictionRecord
from contentmemory.security import (
    SecurityValidationError,
    hash_password,
    validate_text_field,
    validate_username,
    validate_workspace_slug,
    verify_password,
)
from contentmemory.workspaces import WorkspaceProfile

DEFAULT_DB_PATH = REPO_ROOT / "data" / "contentmemory.db"

MAX_FAILED_LOGINS = 5
LOGIN_LOCKOUT_MINUTES = 15


class AuthorizationError(PermissionError):
    """Raised when a user tries to access a resource or admin action they do not own."""


class RateLimitExceededError(RuntimeError):
    """Raised when a user exceeds login lockout or API action rate limits."""


@dataclass(frozen=True)
class UserAccount:
    user_id: str
    username: str
    display_name: str
    role: str  # "user" | "admin"
    created_at: str


@dataclass(frozen=True)
class WorkspaceRecord:
    workspace_id: str
    slug: str
    owner_user_id: str
    bank_id: str
    profile: WorkspaceProfile


class ContentMemoryDB:
    """Thread-safe parameterized SQLite store enforcing tenant ownership and rate limits."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('user', 'admin')),
                    failed_login_count INTEGER NOT NULL DEFAULT 0,
                    locked_until TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS workspaces (
                    workspace_id TEXT PRIMARY KEY,
                    slug TEXT NOT NULL,
                    owner_user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    bank_id TEXT NOT NULL UNIQUE,
                    profile_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(owner_user_id, slug)
                );

                CREATE TABLE IF NOT EXISTS posts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    workspace_id TEXT NOT NULL REFERENCES workspaces(workspace_id) ON DELETE CASCADE,
                    owner_user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    post_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(workspace_id, post_id)
                );

                CREATE TABLE IF NOT EXISTS predictions (
                    prediction_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL REFERENCES workspaces(workspace_id) ON DELETE CASCADE,
                    owner_user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    status TEXT NOT NULL CHECK (status IN ('pending', 'hit', 'miss')),
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (workspace_id, prediction_id)
                );

                CREATE TABLE IF NOT EXISTS rate_limits (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor_key TEXT NOT NULL,
                    action TEXT NOT NULL,
                    occurred_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_rate_limits_lookup
                    ON rate_limits(actor_key, action, occurred_at);
                """
            )

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    # --- Rate limiting -----------------------------------------------------

    def check_and_record_rate_limit(
        self,
        *,
        actor_key: str,
        action: str,
        max_attempts: int,
        window_seconds: int,
    ) -> None:
        """Enforce a server-side sliding-window rate limit using parameterized queries."""
        now = self._now()
        cutoff = (now - timedelta(seconds=window_seconds)).isoformat()
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM rate_limits WHERE actor_key = ? AND action = ? AND occurred_at < ?",
                (actor_key, action, cutoff),
            )
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM rate_limits WHERE actor_key = ? AND action = ? AND occurred_at >= ?",
                (actor_key, action, cutoff),
            ).fetchone()
            count = int(row["cnt"]) if row else 0
            if count >= max_attempts:
                raise RateLimitExceededError(
                    f"Rate limit exceeded for '{action}' ({max_attempts} requests per {window_seconds}s). Please wait."
                )
            conn.execute(
                "INSERT INTO rate_limits (actor_key, action, occurred_at) VALUES (?, ?, ?)",
                (actor_key, action, now.isoformat()),
            )

    # --- Users & Authentication -------------------------------------------

    def register_user(
        self,
        *,
        username: str,
        password: str,
        display_name: str = "",
        actor_ip: str = "local",
    ) -> UserAccount:
        clean_user = validate_username(username)
        clean_display = validate_text_field(display_name or clean_user, field_name="Display name", min_len=1, max_len=64)
        self.check_and_record_rate_limit(
            actor_key=f"register:{actor_ip}",
            action="register",
            max_attempts=10,
            window_seconds=3600,
        )
        pw_hash = hash_password(password)
        now_iso = self._now().isoformat()
        user_id = f"usr_{secrets.token_hex(8)}"

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT user_id FROM users WHERE username = ?",
                (clean_user,),
            ).fetchone()
            if existing is not None:
                raise SecurityValidationError(f"Username '{clean_user}' is already registered.")

            total_row = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()
            is_first = (int(total_row["cnt"]) == 0) if total_row else False
            role = "admin" if is_first else "user"

            conn.execute(
                """
                INSERT INTO users (user_id, username, display_name, password_hash, role, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, clean_user, clean_display, pw_hash, role, now_iso),
            )

        return UserAccount(
            user_id=user_id,
            username=clean_user,
            display_name=clean_display,
            role=role,
            created_at=now_iso,
        )

    def authenticate_user(self, *, username: str, password: str) -> UserAccount:
        """Verify credentials with per-account lockout after repeated failures."""
        clean_user = validate_username(username)
        now = self._now()
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE username = ?", (clean_user,)).fetchone()
            if row is None:
                # Constant-time dummy check to avoid timing user enumeration
                verify_password(password, "pbkdf2_sha256$260000$0000000000000000$0000")
                raise AuthorizationError("Invalid username or password.")

            locked_until = row["locked_until"]
            if locked_until:
                lock_dt = datetime.fromisoformat(locked_until)
                if now < lock_dt:
                    mins_left = max(1, int((lock_dt - now).total_seconds() // 60) + 1)
                    raise RateLimitExceededError(
                        f"Account temporarily locked after {MAX_FAILED_LOGINS} failed attempts. Try again in ~{mins_left} minute(s)."
                    )

            if not verify_password(password, row["password_hash"]):
                new_fails = int(row["failed_login_count"]) + 1
                new_lock: str | None = None
                if new_fails >= MAX_FAILED_LOGINS:
                    new_lock = (now + timedelta(minutes=LOGIN_LOCKOUT_MINUTES)).isoformat()
                conn.execute(
                    "UPDATE users SET failed_login_count = ?, locked_until = ? WHERE user_id = ?",
                    (new_fails, new_lock, row["user_id"]),
                )
                conn.commit()
                if new_lock:
                    raise RateLimitExceededError(
                        f"Account locked for {LOGIN_LOCKOUT_MINUTES} minutes after {MAX_FAILED_LOGINS} failed login attempts."
                    )
                raise AuthorizationError("Invalid username or password.")

            conn.execute(
                "UPDATE users SET failed_login_count = 0, locked_until = NULL WHERE user_id = ?",
                (row["user_id"],),
            )
            return UserAccount(
                user_id=row["user_id"],
                username=row["username"],
                display_name=row["display_name"],
                role=row["role"],
                created_at=row["created_at"],
            )

    def get_user_by_id(self, user_id: str) -> UserAccount | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT user_id, username, display_name, role, created_at FROM users WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            if row is None:
                return None
            return UserAccount(
                user_id=row["user_id"],
                username=row["username"],
                display_name=row["display_name"],
                role=row["role"],
                created_at=row["created_at"],
            )

    # --- Workspaces (Strictly Owner-Scoped) --------------------------------

    def list_owned_workspaces(self, owner_user_id: str) -> list[WorkspaceRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM workspaces WHERE owner_user_id = ? ORDER BY slug ASC",
                (owner_user_id,),
            ).fetchall()
            return [self._row_to_workspace(r) for r in rows]

    def get_owned_workspace(self, *, slug: str, owner_user_id: str) -> WorkspaceRecord:
        clean_slug = validate_workspace_slug(slug)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM workspaces WHERE slug = ? AND owner_user_id = ?",
                (clean_slug, owner_user_id),
            ).fetchone()
            if row is None:
                raise AuthorizationError(
                    f"Workspace '{clean_slug}' does not exist or does not belong to your account."
                )
            return self._row_to_workspace(row)

    def create_or_open_owned_workspace(self, *, slug: str, owner_user_id: str) -> WorkspaceRecord:
        clean_slug = validate_workspace_slug(slug)
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM workspaces WHERE slug = ? AND owner_user_id = ?",
                (clean_slug, owner_user_id),
            ).fetchone()
            if existing is not None:
                return self._row_to_workspace(existing)

        self.check_and_record_rate_limit(
            actor_key=owner_user_id,
            action="create_workspace",
            max_attempts=10,
            window_seconds=3600,
        )
        ws_id = f"ws_{secrets.token_hex(8)}"
        user_short = owner_user_id.replace("usr_", "")[:8]
        bank_id = f"cm-{user_short}-{clean_slug}"[:180]
        now_iso = self._now().isoformat()
        profile = WorkspaceProfile(
            workspace_slug=clean_slug,
            bank_id=bank_id,
            created_at=now_iso,
            is_demo=False,
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO workspaces (workspace_id, slug, owner_user_id, bank_id, profile_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (ws_id, clean_slug, owner_user_id, bank_id, json.dumps(asdict(profile)), now_iso),
            )
            row = conn.execute(
                "SELECT * FROM workspaces WHERE workspace_id = ?",
                (ws_id,),
            ).fetchone()
        assert row is not None
        return self._row_to_workspace(row)

    def save_owned_profile(
        self, *, workspace_id: str, owner_user_id: str, profile: WorkspaceProfile
    ) -> None:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE workspaces SET profile_json = ? WHERE workspace_id = ? AND owner_user_id = ?",
                (json.dumps(asdict(profile)), workspace_id, owner_user_id),
            )
            if cur.rowcount == 0:
                raise AuthorizationError("Cannot update profile for a workspace you do not own.")

    # --- Posts & Predictions (Strictly Owner-Scoped) -----------------------

    def list_posts(self, *, workspace_id: str, owner_user_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM posts WHERE workspace_id = ? AND owner_user_id = ? ORDER BY id ASC",
                (workspace_id, owner_user_id),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]

    def upsert_posts(
        self, *, workspace_id: str, owner_user_id: str, posts: list[dict[str, Any]]
    ) -> int:
        if not posts:
            return 0
        now_iso = self._now().isoformat()
        with self._connect() as conn:
            ws = conn.execute(
                "SELECT workspace_id FROM workspaces WHERE workspace_id = ? AND owner_user_id = ?",
                (workspace_id, owner_user_id),
            ).fetchone()
            if ws is None:
                raise AuthorizationError("Workspace ownership verification failed.")

            count = 0
            for post in posts:
                pid = str(post.get("post_id") or "").strip()
                if not pid:
                    continue
                conn.execute(
                    """
                    INSERT INTO posts (workspace_id, owner_user_id, post_id, payload_json, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(workspace_id, post_id) DO UPDATE SET payload_json = excluded.payload_json
                    """,
                    (workspace_id, owner_user_id, pid, json.dumps(post), now_iso),
                )
                count += 1
            return count

    def list_predictions(self, *, workspace_id: str, owner_user_id: str) -> list[PredictionRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM predictions WHERE workspace_id = ? AND owner_user_id = ? ORDER BY created_at ASC",
                (workspace_id, owner_user_id),
            ).fetchall()
            return [PredictionRecord(**json.loads(r["payload_json"])) for r in rows]

    def upsert_prediction(
        self, *, workspace_id: str, owner_user_id: str, record: PredictionRecord
    ) -> None:
        with self._connect() as conn:
            ws = conn.execute(
                "SELECT workspace_id FROM workspaces WHERE workspace_id = ? AND owner_user_id = ?",
                (workspace_id, owner_user_id),
            ).fetchone()
            if ws is None:
                raise AuthorizationError("Workspace ownership verification failed.")
            conn.execute(
                """
                INSERT INTO predictions (prediction_id, workspace_id, owner_user_id, status, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(workspace_id, prediction_id) DO UPDATE SET
                    status = excluded.status,
                    payload_json = excluded.payload_json
                """,
                (
                    record.prediction_id,
                    workspace_id,
                    owner_user_id,
                    record.status,
                    json.dumps(asdict(record)),
                    record.created_at,
                ),
            )

    @staticmethod
    def _row_to_workspace(row: sqlite3.Row) -> WorkspaceRecord:
        profile_dict = json.loads(row["profile_json"])
        return WorkspaceRecord(
            workspace_id=row["workspace_id"],
            slug=row["slug"],
            owner_user_id=row["owner_user_id"],
            bank_id=row["bank_id"],
            profile=WorkspaceProfile(**profile_dict),
        )
