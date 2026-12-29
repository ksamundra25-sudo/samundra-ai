"""Loads settings from the .env file and checks them."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()

PLACEHOLDER_KEY = "paste-your-key-here"


@dataclass(frozen=True)
class Settings:
    api_key: str
    model: str
    backup_model: str
    system_prompt: str
    agent_name: str
    tagline: str
    password: str
    database_url: str
    daily_limit: int
    daily_total: int
    guest_limit: int
    guest_total: int
    history_file: str
    conversations_dir: str
    max_messages: int
    log_level: str


def _whole_number(name: str, default: int, smallest: int = 1) -> int:
    try:
        value = int(os.getenv(name, "").strip() or default)
    except ValueError:
        value = -1
    if value < smallest:
        raise SystemExit(
            f"{name} must be a whole number, {smallest} or more, for example {default}."
        )
    return value


def load_settings() -> Settings:
    """Read settings from environment variables, failing early with a clear message."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == PLACEHOLDER_KEY:
        raise SystemExit(
            "GEMINI_API_KEY is missing or still the placeholder. "
            "Add your real key to the .env file, or to the app's Secrets if it is online."
        )

    return Settings(
        api_key=api_key,
        model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip(),
        backup_model=os.getenv("GEMINI_BACKUP_MODEL", "gemini-3.8-flash").strip(),
        system_prompt=os.getenv(
            "SYSTEM_PROMPT", "You are a helpful, clear and realistic assistant."
        ).strip(),
        agent_name=os.getenv("AGENT_NAME", "Samundra AI").strip(),
        tagline=os.getenv(
            "AGENT_TAGLINE", "Ask questions, search the web, or add a document."
        ).strip(),
        password=os.getenv("APP_PASSWORD", "").strip(),
        database_url=os.getenv("DATABASE_URL", "").strip(),
        daily_limit=_whole_number("DAILY_LIMIT", 30),
        daily_total=_whole_number("DAILY_TOTAL", 200),
        guest_limit=_whole_number("GUEST_LIMIT", 5, smallest=0),  # 0 turns the demo off.
        guest_total=_whole_number("GUEST_TOTAL", 40, smallest=0),
        history_file=os.getenv("HISTORY_FILE", "chat_history.json").strip(),
        conversations_dir=os.getenv("CONVERSATIONS_DIR", "conversations").strip(),
        max_messages=_whole_number("MAX_MESSAGES", 40),
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper(),
    )
