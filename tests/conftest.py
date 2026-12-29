import pytest


@pytest.fixture(autouse=True)
def clean_settings(monkeypatch, tmp_path):
    """Keep tests away from real keys, real chats and the internet."""
    for name in ("TAVILY_API_KEY", "DATABASE_URL", "GEMINI_BACKUP_MODEL", "MAX_MESSAGES"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("APP_PASSWORD", "owner-password")
    monkeypatch.setenv("CONVERSATIONS_DIR", str(tmp_path / "chats"))
