import os
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import agent
from test_files import blank_pdf, photo

DATABASE_URL = os.getenv("TEST_DATABASE_URL")
APP = str(Path(__file__).parent.parent / "app.py")


COOKIES = {}


@pytest.fixture(params=["files", "database"])
def open_app(request, monkeypatch):
    if request.param == "database":
        if not DATABASE_URL:
            pytest.skip("TEST_DATABASE_URL is not set")
        monkeypatch.setenv("DATABASE_URL", DATABASE_URL)

    visitor = {"cookies": COOKIES, "url": "https://example.com", "timezone": "Asia/Kathmandu"}
    for name, value in visitor.items():
        monkeypatch.setattr(type(st.context), name, property(lambda self, value=value: value))

    def reply(client, settings, messages, on_notice, timezone, unwanted):
        if unwanted and "broken" in unwanted:
            raise agent.AgentError("Google is busy")
        if unwanted:
            yield "Something else"
            return
        if messages[-1]["parts"][0]["text"] == "fail":
            raise agent.AgentError("Google is busy")
        assert timezone == "Asia/Kathmandu"
        file = messages[-1].get("file", {})
        yield f"You said: {messages[-1]['parts'][0]['text']} {file.get('text', '')}"

    monkeypatch.setattr(agent, "stream_reply", reply)
    COOKIES.clear()
    monkeypatch.setattr(agent, "read_scan", lambda client, settings, pages, notice: "scanned words")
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


def click(app, label):
    next(button for button in app.button if button.label == label).click().run()
    assert not app.exception


def test_another_answer_replaces_the_last_one(open_app):
    app = sign_in(open_app(), os.urandom(4).hex())
    app.chat_input[0].set_value("hello").run()
    click(app, "Try a different answer")
    assert "Something else" in shown(app) and "You said" not in shown(app)


def test_old_answer_stays_when_another_one_fails(open_app):
    app = sign_in(open_app(), os.urandom(4).hex())
    app.chat_input[0].set_value("broken").run()
    click(app, "Try a different answer")
    assert "You said: broken" in shown(app) and app.error[0].value == "Google is busy"


def test_rename_and_search(open_app):
    app = sign_in(open_app(), os.urandom(4).hex())
    app.chat_input[0].set_value("hello").run()
    next(field for field in app.text_input if field.label == "New name").set_value("My plans")
    click(app, "Save name")
    assert "My plans" in [button.label for button in app.button]
    app.text_input(key="query").set_value("nothing like it").run()
    assert "My plans" not in [button.label for button in app.button]
    app.text_input(key="query").set_value("PLANS").run()
    assert "My plans" in [button.label for button in app.button]


def test_photo_and_scan(open_app):
    app = sign_in(open_app(), os.urandom(4).hex())
    app.chat_input[0].upload("cat.png", photo("PNG")).run()
    assert not app.exception and "What is in this picture?" in shown(app)
    app.chat_input[0].upload("scan.pdf", blank_pdf()).run()
    assert not app.exception and "scanned words" in shown(app)


def test_failed_reply_offers_another_try(open_app):
    app = sign_in(open_app(), os.urandom(4).hex())
    app.chat_input[0].set_value("fail").run()
    assert app.error[0].value == "Google is busy"
    assert "Try again" in [button.label for button in app.button]


@pytest.fixture
def google_visitor(monkeypatch):
    """Pretend Google sign-in is set up. Change the result to sign someone in."""
    visitor = {"is_logged_in": False}
    monkeypatch.setattr(st, "user", type("User", (dict,), {"__getattr__": dict.get})(visitor))
    monkeypatch.setattr(st, "secrets", {"auth": {"client_id": "test"}})
    return st.user


@pytest.mark.parametrize("open_app", ["database"], indirect=True)
def test_google_sign_in_and_older_chats(open_app, google_visitor):
    name = os.urandom(4).hex()
    app = open_app()
    assert app.button[0].label == "Continue with Google" and not app.chat_input
    for field, value in zip(app.text_input, ("owner-password", name, "code-123")):
        field.set_value(value)
    next(button for button in app.button if button.label == "Open").click().run()
    app.chat_input[0].set_value("older question").run()
    assert "You said: older question" in shown(app)

    google_visitor.update(is_logged_in=True, sub=name, name="Sam")
    app = open_app()
    assert app.chat_input and "older question" not in shown(app)
    move_chats(app, "wrong", name)
    assert "password" in app.info[0].value
    move_chats(app, "owner-password", name)
    assert "moved: 1" in app.info[0].value
    assert "You said: older question" in shown(open_app())

    google_visitor["sub"] = name + "-other"
    assert "older question" not in shown(open_app())


def move_chats(app, password, name):
    for key, value in (("old_password", password), ("old_name", name), ("old_code", "code-123")):
        app.text_input(key=key).set_value(value)
    next(button for button in app.button if button.label == "Move them here").click().run()
    assert not app.exception


def test_google_sign_in_needs_the_database(open_app, google_visitor):
    labels = [button.label for button in open_app().button]
    assert ("Continue with Google" in labels) == bool(os.getenv("DATABASE_URL"))


@pytest.mark.parametrize("open_app", ["database"], indirect=True)
def test_guest_demo_and_keeping_the_chat(open_app, google_visitor, monkeypatch):
    monkeypatch.setenv("GUEST_LIMIT", "2")
    monkeypatch.setenv("GUEST_TOTAL", "100000")
    monkeypatch.setenv("DAILY_TOTAL", "100000")
    app = open_app()
    click(app, "Try it without signing in (2 messages a day)")
    for text in ("one", "two", "three"):
        app.chat_input[0].set_value(text).run()
    assert "You said: two" in shown(app) and "three" not in shown(app)
    assert "Sign in with Google" in app.error[0].value

    COOKIES["samundra_ai"] = app.session_state.token
    assert "You said: two" in shown(open_app())
    google_visitor.update(is_logged_in=True, sub=os.urandom(4).hex(), name="Sam")
    app = open_app()
    assert "You said: two" in shown(app)
    app.chat_input[0].set_value("four").run()
    assert "You said: four" in shown(app)


@pytest.mark.parametrize("open_app", ["database"], indirect=True)
def test_guest_demo_can_be_turned_off(open_app, google_visitor, monkeypatch):
    monkeypatch.setenv("GUEST_LIMIT", "0")
    assert not [button for button in open_app().button if button.label.startswith("Try it")]
