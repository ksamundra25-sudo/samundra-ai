from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

import tools


class FakeResponse:
    def __init__(self, status_code=200, results=()):
        self.status_code = status_code
        self.results = list(results)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise tools.requests.HTTPError(self.status_code)

    def json(self):
        return {"results": self.results}


@pytest.fixture
def searches(monkeypatch):
    """Record search requests, and answer them with the queued responses."""
    sent, responses = [], []

    def post(url, headers, json, timeout):
        sent.append(json)
        return responses.pop(0)

    monkeypatch.setattr(tools.requests, "post", post)
    return sent, responses


def test_calculate():
    assert tools.calculate("245 * (12 + 8)") == "4900"
    assert tools.calculate("1 / 0") == "Error: division by zero."
    assert tools.calculate("__import__('os')").startswith("Error")


def test_read_text_file_stays_in_documents():
    assert "only be read from the documents folder" in tools.read_text_file("../config.txt")
    assert "only .txt and .md" in tools.read_text_file("photo.png")


def test_time_follows_the_visitor():
    get_current_time = tools.make_tools("Asia/Kathmandu")[0]
    now = datetime.now(ZoneInfo("Asia/Kathmandu"))
    expected = {f"{now + timedelta(minutes=m):{tools.TIME_FORMAT}}" for m in (0, 1)}
    assert get_current_time() in expected
    assert get_current_time("Europe/London").endswith("in Europe/London")
    assert get_current_time("Nowhere/Land").startswith("Error")


def test_unknown_visitor_time_zone_falls_back():
    assert tools.local_now(None) and tools.local_now("not a zone") and tools.local_now("../x")


def test_news_uses_only_known_outlets(searches):
    sent, responses = searches
    result = {"title": "T", "url": "https://bbc.com/a", "content": "C", "published_date": "Today"}
    responses.append(FakeResponse(results=[result]))
    assert tools.search_web("uk news", is_news=True) == "T (Today)\nhttps://bbc.com/a\nC"
    assert sent[0]["topic"] == "news" and "reuters.com" in sent[0]["include_domains"]
    assert sent[0]["include_domains_mode"] == "restrict"


def test_news_is_recognised_from_the_words_of_the_search(searches):
    sent, responses = searches
    responses.append(FakeResponse(results=[{"title": "T", "url": "u", "content": "C"}]))
    tools.search_web("Top headlines today")
    assert sent[0]["topic"] == "news"


def test_news_falls_back_to_the_wider_web_and_says_so(searches):
    sent, responses = searches
    found = [{"title": "T", "url": "u", "content": "C"}]
    responses += [FakeResponse(results=[]), FakeResponse(results=found)]
    assert tools.search_web("village news").startswith(tools.LESSER_KNOWN_NOTE)
    assert "topic" not in sent[1]


def test_news_mixes_outlets_and_skips_front_pages(searches):
    urls = [f"https://www.thehindu.com/news/story-{n}/article{n}.ece" for n in range(5)]
    urls += ["https://apnews.com/", "https://www.npr.org/sections/news?ps=1", "https://bbc.com/news/articles/c1x"]
    searches[1].append(FakeResponse(results=[{"title": "T", "url": u, "content": "C"} for u in urls]))
    text = tools.search_web("top world news", is_news=True)
    assert text.count("thehindu.com") == 2 and "bbc.com" in text
    assert "apnews.com" not in text and "npr.org" not in text


def test_other_searches_use_the_whole_web(searches):
    sent, responses = searches
    responses.append(FakeResponse(results=[{"title": "T", "url": "u", "content": "C"}]))
    assert tools.search_web("price of milk") == "T\nu\nC"
    assert "topic" not in sent[0]


def test_news_search_retries_plainly_if_options_are_refused(searches):
    sent, responses = searches
    responses += [FakeResponse(400), FakeResponse(results=[])]
    assert tools.search_web("uk news", is_news=True) == "No results found."
    assert "topic" not in sent[1]


@pytest.mark.parametrize("status", [401, 429, 432, 500])
def test_search_problems_become_messages(searches, status):
    searches[1].append(FakeResponse(status))
    assert tools.search_web("x").startswith("Error")
