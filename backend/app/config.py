"""Centralized backend configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")


def _get_int_env(name: str, default: int, minimum: int = 1) -> int:
    raw = os.getenv(name, str(default)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be an integer, got '{raw}'.") from exc
    if value < minimum:
        raise ValueError(f"Environment variable {name} must be >= {minimum}, got {value}.")
    return value


@dataclass(frozen=True)
class Settings:
    """Immutable backend runtime settings."""

    gemini_api_key: str
    gemini_model: str
    gemini_strong_model: str
    github_token: str
    frontend_origin: str
    max_review_retries: int
    max_debug_retries: int
    sandbox_timeout_seconds: int
    sandbox_max_memory_mb: int

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-4-hydrogen").strip(),
            gemini_strong_model=os.getenv("GEMINI_STRONG_MODEL", "gemini-4-neon").strip(),
            github_token=os.getenv("GITHUB_TOKEN", "").strip(),
            frontend_origin=os.getenv("FRONTEND_ORIGIN", "http://localhost:8501").strip(),
            max_review_retries=_get_int_env("MAX_REVIEW_RETRIES", 2, minimum=0),
            max_debug_retries=_get_int_env("MAX_DEBUG_RETRIES", 3, minimum=0),
            sandbox_timeout_seconds=_get_int_env("SANDBOX_TIMEOUT_SECONDS", 20, minimum=5),
            sandbox_max_memory_mb=_get_int_env("SANDBOX_MAX_MEMORY_MB", 512, minimum=128),
        )

    def validate_gemini_key(self) -> None:
        if not self.gemini_api_key or self.gemini_api_key == "your_gemini_api_key_here":
            raise ValueError(
                "GEMINI_API_KEY is missing or unset. Add your key to backend/.env."
            )


settings = Settings.from_env()