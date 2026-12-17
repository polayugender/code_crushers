"""Per-user isolated workspace management for ContentMemory.

Each user gets their own workspace slug, Hindsight bank ID (`cm-<slug>`),
brand profile, uploaded/logged posts store, and prediction ledger—starting clean
with zero pre-filled company data.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from contentmemory.config import REPO_ROOT

WORKSPACES_ROOT = REPO_ROOT / "data" / "workspaces"


def slugify_workspace(raw: str) -> str:
    """Normalize a user/brand name into a safe lowercase Hindsight bank & folder slug."""
    cleaned = re.sub(r"[^a-z0-9]+", "-", (raw or "").strip().lower()).strip("-")
    return cleaned[:48] or "my-workspace"


@dataclass
class WorkspaceProfile:
    """User-owned brand configuration (starts empty until the user sets it up)."""

    workspace_slug: str
    bank_id: str
    owner_name: str = ""
    company_name: str = ""
    product_summary: str = ""
    target_personas: list[str] = field(default_factory=list)
    channels: list[str] = field(default_factory=lambda: ["linkedin", "blog", "email"])
    voice_rules: list[str] = field(default_factory=list)
    banned_phrases: list[str] = field(default_factory=list)
    primary_goal: str = ""
    core_topics: list[str] = field(default_factory=list)
    created_at: str = ""
    is_demo: bool = False


@dataclass(frozen=True)
class WorkspacePaths:
    """Isolated filesystem paths for one user's workspace."""

    slug: str
    bank_id: str
    root_dir: Path
    profile_path: Path
    posts_path: Path
    ledger_path: Path


def get_workspace_paths(workspace_slug: str, *, is_demo: bool = False) -> WorkspacePaths:
    """Return isolated paths and bank_id for a given workspace."""
    if is_demo:
        return WorkspacePaths(
            slug="flowdesk-demo",
            bank_id="flowdesk-content-memory",
            root_dir=REPO_ROOT / "data",
            profile_path=REPO_ROOT / "data" / "flowdesk_brand_guide.json",
            posts_path=REPO_ROOT / "data" / "flowdesk_posts.json",
            ledger_path=REPO_ROOT / "data" / "predictions_ledger.json",
        )

    slug = slugify_workspace(workspace_slug)
    root_dir = WORKSPACES_ROOT / slug
    return WorkspacePaths(
        slug=slug,
        bank_id=f"cm-{slug}",
        root_dir=root_dir,
        profile_path=root_dir / "profile.json",
        posts_path=root_dir / "posts.json",
        ledger_path=root_dir / "predictions_ledger.json",
    )


def ensure_workspace_initialized(workspace_slug: str) -> WorkspacePaths:
    """Create empty workspace directory and files if they do not exist yet."""
    paths = get_workspace_paths(workspace_slug, is_demo=False)
    paths.root_dir.mkdir(parents=True, exist_ok=True)
    if not paths.profile_path.exists():
        profile = WorkspaceProfile(
            workspace_slug=paths.slug,
            bank_id=paths.bank_id,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        paths.profile_path.write_text(json.dumps(asdict(profile), indent=2), encoding="utf-8")
    if not paths.posts_path.exists():
        paths.posts_path.write_text("[]", encoding="utf-8")
    if not paths.ledger_path.exists():
        paths.ledger_path.write_text("[]", encoding="utf-8")
    return paths


def list_user_workspaces() -> list[str]:
    """List existing user workspace slugs stored locally."""
    if not WORKSPACES_ROOT.exists():
        return []
    return sorted(
        d.name for d in WORKSPACES_ROOT.iterdir() if d.is_dir() and (d / "profile.json").exists()
    )


def load_workspace_profile(paths: WorkspacePaths) -> WorkspaceProfile:
    """Load user workspace profile (or FlowDesk demo profile if demo mode)."""
    if paths.slug == "flowdesk-demo" and paths.profile_path.exists():
        raw = json.loads(paths.profile_path.read_text(encoding="utf-8"))
        personas = [p.get("name", "") for p in raw.get("personas", []) if p.get("name")]
        return WorkspaceProfile(
            workspace_slug="flowdesk-demo",
            bank_id=paths.bank_id,
            owner_name="Maya Patel",
            company_name=raw.get("company", "FlowDesk"),
            product_summary=raw.get("product_summary", ""),
            target_personas=personas or ["Support Manager", "Founder"],
            channels=list(raw.get("channels", ["blog", "linkedin", "email"])),
            voice_rules=list(raw.get("voice_rules", [])),
            banned_phrases=list(raw.get("banned_phrases", [])),
            primary_goal=raw.get("primary_goal", ""),
            core_topics=list(raw.get("core_topics", [])),
            created_at=raw.get("timestamp", ""),
            is_demo=True,
        )

    if not paths.profile_path.exists():
        return WorkspaceProfile(workspace_slug=paths.slug, bank_id=paths.bank_id)

    raw = json.loads(paths.profile_path.read_text(encoding="utf-8"))
    return WorkspaceProfile(**raw)


def save_workspace_profile(paths: WorkspacePaths, profile: WorkspaceProfile) -> None:
    """Persist user workspace profile locally."""
    paths.root_dir.mkdir(parents=True, exist_ok=True)
    paths.profile_path.write_text(json.dumps(asdict(profile), indent=2), encoding="utf-8")


def load_workspace_posts(paths: WorkspacePaths) -> list[dict[str, Any]]:
    """Load posts exclusively for this workspace."""
    if not paths.posts_path.exists():
        return []
    try:
        data = json.loads(paths.posts_path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def append_workspace_posts(paths: WorkspacePaths, new_posts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Upsert posts by `post_id` into this workspace's local post history."""
    existing = load_workspace_posts(paths)
    by_id: dict[str, dict[str, Any]] = {str(p.get("post_id")): p for p in existing if p.get("post_id")}
    for post in new_posts:
        pid = str(post.get("post_id") or "").strip()
        if pid:
            by_id[pid] = post
    merged = list(by_id.values())
    paths.root_dir.mkdir(parents=True, exist_ok=True)
    paths.posts_path.write_text(json.dumps(merged, indent=2), encoding="utf-8")
    return merged
