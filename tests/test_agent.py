import base64
from types import SimpleNamespace

import pytest
from google.genai import errors, types

import agent
from config import load_settings

QUESTION = [{"role": "user", "parts": [{"text": "hi"}]}]


def chunk(text, finished=True):
    reason = types.FinishReason.STOP if finished else None
    content = types.Content(role="model", parts=[types.Part(text=text)])
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=content, finish_reason=reason)]
    )


def error(code):
    return errors.APIError(code, {"error": {"code": code, "message": "m", "status": "s"}})


@pytest.fixture
def ask(monkeypatch):
    """Ask a question. Each scripted step is an error, or a list of chunks to stream."""
    monkeypatch.setattr(agent.time, "sleep", lambda seconds: None)
    monkeypatch.setenv("GEMINI_MODEL", "main")
    monkeypatch.setenv("GEMINI_BACKUP_MODEL", "backup")

    def run(*steps):
        steps, used = list(steps), []

        def generate(model, contents, config):
            used.append(model)
            step = steps.pop(0)
            if isinstance(step, Exception):
                raise step
            yield from step

        client = SimpleNamespace(models=SimpleNamespace(generate_content_stream=generate))
        try:
            reply = "".join(agent.stream_reply(client, load_settings(), QUESTION))
        except agent.AgentError as problem:
            reply = problem
        return reply, used

    return run


def test_streams_the_reply(ask):
    assert ask([chunk("Hel", False), chunk("lo")]) == ("Hello", ["main"])


def test_retries_when_busy(ask):
    assert ask(error(503), [chunk("ok")]) == ("ok", ["main", "main"])


def test_switches_model_when_still_busy_or_over_the_limit(ask):
    assert ask(error(503), error(503), error(503), [chunk("ok")])[1] == ["main"] * 3 + ["backup"]
    assert ask(error(429), [chunk("ok")])[1] == ["main", "backup"]


def test_wrong_key_is_not_retried(ask):
    reply, used = ask(error(403))
    assert "API key" in str(reply) and used == ["main"]


def test_reply_that_stops_early_is_reported(ask):
    reply, used = ask([chunk("half", False)])
    assert "dropped" in str(reply) and used == ["main"]


def test_uploaded_file_goes_before_the_question():
    message = {**QUESTION[0], "file": {"name": "a.txt", "text": "body"}}
    parts = agent.to_contents([message])[0]["parts"]
    assert "body" in parts[0]["text"] and parts[1]["text"] == "hi"


def test_only_the_newest_photos_are_sent():
    image = base64.b64encode(b"jpeg").decode()
    photo = {**QUESTION[0], "file": {"name": "a.jpg", "text": "", "image": image}}
    contents = agent.to_contents([photo] * (agent.MAX_PHOTOS + 1))
    assert len(contents[0]["parts"]) == 2 and "no longer" in contents[0]["parts"][0]["text"]
    assert contents[1]["parts"][1].inline_data.data == b"jpeg"


def test_history_starts_with_a_question():
    messages = [{"role": role} for role in ("user", "model", "user", "model")]
    assert agent.trim_history(messages, 3) == messages[2:]
