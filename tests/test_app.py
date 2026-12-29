import os
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import agent

DATABASE_URL = os.getenv("TEST_DATABASE_URL")
APP = str(Path(__file__).parent.parent / "app.py")


@pytest.fixture(params=["files", "database"])
def open_app(request, monkeypatch):
    if request.param == "database":
        if not DATABASE_URL:
            pytest.skip("TEST_DATABASE_URL is not set")
        monkeypatch.setenv("DATABASE_URL", DATABASE_URL)

    visitor = {"cookies": {}, "url": "https://example.com", "timezone": "Asia/Kathmandu"}
    for name, value in visitor.items():
        monkeypatch.setattr(type(st.context), name, property(lambda self, value=value: value))

    def reply(client, settings, messages, on_notice, timezone):
        if messages[-1]["parts"][0]["text"] == "fail":
            raise agent.AgentError("Google is busy")
        assert timezone == "Asia/Kathmandu"
        yield f"You said: {messages[-1]['parts'][0]['text']}"

    monkeypatch.setattr(agent, "stream_reply", reply)
    return lambda: AppTest.from_file(APP, default_timeout=20).run()


def sign_in(app, name, code="code-123", password="owner-password"):
    for field, value in zip(app.text_input, (password, name, code)):
        field.set_value(value)
    app.button[0].click().run()
    assert not app.exception
    return app


def shown(app):
    return " ".join(item.value for item in app.markdown)


def test_wrong_details_are_refused(open_app):
    assert "password" in sign_in(open_app(), "Sam", password="wrong").error[0].value
    assert "private code" in sign_in(open_app(), "Sam", code="abc").error[0].value
    assert "different" in sign_in(open_app(), "Sam", code="owner-password").error[0].value


def test_page_needs_a_password_when_online(open_app, monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "")
    app = open_app()
    assert "without a password" in app.error[0].value and not app.chat_input


def test_chatting_and_privacy(open_app):
    name = os.urandom(4).hex()
    app = sign_in(open_app(), name)
    app.chat_input[0].set_value("my secret").run()
    assert not app.exception and "You said: my secret" in shown(app)
    assert "You said: my secret" in shown(sign_in(open_app(), name))
    assert "my secret" not in shown(sign_in(open_app(), name, code="other-code"))


def test_failed_reply_offers_another_try(open_app):
    app = sign_in(open_app(), os.urandom(4).hex())
    app.chat_input[0].set_value("fail").run()
    assert app.error[0].value == "Google is busy"
    assert "Try again" in [button.label for button in app.button]
