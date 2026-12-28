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
    history_file: str
    conversations_dir: str
    max_messages: int
    log_level: str


def load_settings() -> Settings:
    """Read settings from environment variables, failing early with a clear message."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == PLACEHOLDER_KEY:
        raise SystemExit(
            "GEMINI_API_KEY is missing or still the placeholder. "
            "Add your real key to the .env file, or to the app's Secrets if it is online."
        )

    try:
        max_messages = int(os.getenv("MAX_MESSAGES", "40"))
    except ValueError:
        max_messages = 0
    if max_messages < 1:
        raise SystemExit("MAX_MESSAGES in .env must be a whole number above 0, for example 40.")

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
        history_file=os.getenv("HISTORY_FILE", "chat_history.json").strip(),
        conversations_dir=os.getenv("CONVERSATIONS_DIR", "conversations").strip(),
        max_messages=max_messages,
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper(),
    )
