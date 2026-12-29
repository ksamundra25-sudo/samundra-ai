"""Tools the agent can call. Each function has a docstring and type hints,
which the Gemini SDK uses to describe the tool to the model."""

import ast
import logging
import operator
import os
import re
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests

DOCUMENTS_DIR = Path("documents").resolve()
MAX_FILE_CHARS = 20_000
SEARCH_URL = "https://api.tavily.com/search"
TIME_FORMAT = "%A %d %B %Y, %H:%M"
NEWS_OPTIONS = {
    "topic": "news",
    "time_range": "week",
    "include_domains": [
        "reuters.com",
        "apnews.com",
        "bbc.co.uk",
        "bbc.com",
        "theguardian.com",
        "news.sky.com",
        "aljazeera.com",
        "dw.com",
        "france24.com",
        "npr.org",
        "thehindu.com",
        "kathmandupost.com",
    ],
    "include_domains_mode": "restrict",
    "max_results": 20,  # More than needed, so _varied can choose a mix.
}
NEWS_RESULTS = 8
RESULTS_PER_OUTLET = 2
NEWS_WORDS = re.compile(r"\b(news|headlines?)\b", re.IGNORECASE)
LESSER_KNOWN_NOTE = (
    "Note: the well-known news outlets had nothing on this, so these results are from the wider "
    "web. Tell the user that."
)

_ALLOWED_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.USub: operator.neg,
}


def local_now(timezone: str | None) -> datetime:
    """Return the visitor's time, or this computer's time if their time zone is unknown."""
    try:
        return datetime.now(ZoneInfo(timezone)) if timezone else datetime.now()
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return datetime.now()


def _evaluate(node: ast.AST) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_OPERATORS:
        return _ALLOWED_OPERATORS[type(node.op)](_evaluate(node.left), _evaluate(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_OPERATORS:
        return _ALLOWED_OPERATORS[type(node.op)](_evaluate(node.operand))
    raise ValueError("Only numbers and the operators + - * / are allowed.")


def calculate(expression: str) -> str:
    """Work out a simple arithmetic expression such as '12 * (3 + 4)'. Supports + - * / and brackets."""
    try:
        tree = ast.parse(expression, mode="eval")
        return str(_evaluate(tree.body))
    except ZeroDivisionError:
        return "Error: division by zero."
    except (ValueError, SyntaxError) as error:
        return f"Error: {error}"


def read_text_file(filename: str) -> str:
    """Read a .txt or .md file from the 'documents' folder. Pass only the file name, for example 'notes.txt'."""
    try:
        path = (DOCUMENTS_DIR / filename).resolve()
        if not path.is_relative_to(DOCUMENTS_DIR):
            return "Error: files can only be read from the documents folder."
        if path.suffix.lower() not in {".txt", ".md"}:
            return "Error: only .txt and .md files can be read."
        if not path.is_file():
            return f"Error: no file named '{filename}' in the documents folder."
        text = path.read_text(encoding="utf-8")
        return text[:MAX_FILE_CHARS]
    except OSError as error:
        return f"Error reading file: {error}"


def search_web(query: str, is_news: bool = False) -> str:
    """Search the web for current facts. Returns results with their web addresses.

    Args:
        query: What to search for, in a few words. For general news use 'top world news',
            without the date, because dates bring up small local events.
        is_news: True for news and recent events, False for prices, facts and everything else.
    """
    # The model sometimes forgets is_news, so the words of the search count too.
    is_news = is_news or bool(NEWS_WORDS.search(query))
    plain = {"query": query, "max_results": 5}
    note = ""
    try:
        response = _search({**plain, **NEWS_OPTIONS} if is_news else plain)
        if is_news and (response.status_code == 400 or _is_empty(response)):
            response = _search(plain)
            note = LESSER_KNOWN_NOTE
            is_news = False
        if response.status_code == 401:
            return "Error: the search service did not accept TAVILY_API_KEY."
        if response.status_code in (429, 432, 433):
            if os.getenv("TAVILY_API_KEY", "").strip():
                return "Error: the web search limit has been reached."
            return (
                "Error: the limit for searching without a key has been reached. Try again in a "
                "few minutes, or add a free TAVILY_API_KEY from https://app.tavily.com."
            )
        response.raise_for_status()
        found = response.json()["results"]
        results = [_describe(item) for item in (_varied(found) if is_news else found)]
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        logging.warning("Web search failed: %r", error)
        return "Error: web search is not available right now."
    if not results:
        return "No results found."
    return "\n\n".join([note, *results] if note else results)


def _is_empty(response: requests.Response) -> bool:
    return response.status_code == 200 and not response.json()["results"]


def _varied(found: list[dict]) -> list[dict]:
    """Choose articles rather than front pages, and only a few from each outlet."""
    chosen, per_outlet = [], Counter()
    for item in [item for item in found if _is_article(item["url"])] or found:
        outlet = urlsplit(item["url"]).netloc.removeprefix("www.")
        if per_outlet[outlet] < RESULTS_PER_OUTLET:
            per_outlet[outlet] += 1
            chosen.append(item)
    return chosen[:NEWS_RESULTS]


def _is_article(url: str) -> bool:
    """Article addresses end in a headline or a number. Front pages end in a plain word."""
    last = urlsplit(url).path.rstrip("/").rpartition("/")[2]
    return "-" in last or any(character.isdigit() for character in last)


def _search(body: dict) -> requests.Response:
    key = os.getenv("TAVILY_API_KEY", "").strip()
    # Tavily works without a key at a lower limit. A free key raises that limit.
    headers = {"Authorization": f"Bearer {key}"} if key else {"X-Tavily-Access-Mode": "keyless"}
    return requests.post(SEARCH_URL, headers=headers, json=body, timeout=20)


def _describe(result: dict) -> str:
    date = result.get("published_date")
    heading = f"{result['title']} ({date})" if date else result["title"]
    return f"{heading}\n{result['url']}\n{result['content']}"


def make_tools(timezone: str | None = None) -> list[Callable]:
    """Return the tools for one visitor. timezone is theirs, such as 'Europe/London'."""

    def get_current_time(place: str = "") -> str:
        """Return the current date and time.

        Args:
            place: Leave empty for the user's own time. For another place, give its IANA time
                zone, for example 'Asia/Kathmandu'.
        """
        if place:
            try:
                zone = ZoneInfo(place)
            except (ZoneInfoNotFoundError, ValueError, OSError):
                return f"Error: '{place}' is not a known time zone."
            return f"{datetime.now(zone):{TIME_FORMAT}} in {place}"
        return f"{local_now(timezone):{TIME_FORMAT}}"

    return [get_current_time, calculate, read_text_file, search_web]
