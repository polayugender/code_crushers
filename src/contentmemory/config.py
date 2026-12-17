"""Configuration loading for ContentMemory."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_TEMPLATE_PATH = REPO_ROOT / "agent" / "content-strategist" / "bank-template.json"
DEFAULT_BANK_ID = "flowdesk-content-memory"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"


@dataclass(frozen=True)
class Settings:
    """Runtime configuration loaded from environment variables."""

    hindsight_api_url: str
    hindsight_api_key: str
    groq_api_key: str
    groq_model: str
    bank_id: str
    template_path: Path


def load_settings(env_path: Path | None = None) -> Settings:
    """Load and validate environment settings from `.env`."""
    resolved_env = env_path or (REPO_ROOT / ".env")
    if resolved_env.exists():
        load_dotenv(dotenv_path=resolved_env, override=False)

    return Settings(
        hindsight_api_url=os.getenv("HINDSIGHT_API_URL", "").strip(),
        hindsight_api_key=os.getenv("HINDSIGHT_API_KEY", "").strip(),
        groq_api_key=os.getenv("GROQ_API_KEY", "").strip(),
        groq_model=os.getenv("GROQ_MODEL", DEFAULT_GROQ_MODEL).strip() or DEFAULT_GROQ_MODEL,
        bank_id=os.getenv("CONTENTMEMORY_BANK_ID", DEFAULT_BANK_ID).strip() or DEFAULT_BANK_ID,
        template_path=DEFAULT_TEMPLATE_PATH,
    )
