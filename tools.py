"""Tools the agent can call. Each function has a docstring and type hints,
which the Gemini SDK uses to describe the tool to the model."""

import ast
import datetime
import logging
import operator
import os
from pathlib import Path

import requests

DOCUMENTS_DIR = Path("documents").resolve()
MAX_FILE_CHARS = 20_000
SEARCH_URL = "https://api.tavily.com/search"

_ALLOWED_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.USub: operator.neg,
}


def get_current_time() -> str:
    """Return the current local date and time, for example 'Monday 28 December 2026, 10:48'."""
    return datetime.datetime.now().strftime("%A %d %B %Y, %H:%M")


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


def search_web(query: str) -> str:
    """Search the web for current news, prices, events or facts. Returns results with their web addresses."""
    key = os.getenv("TAVILY_API_KEY", "").strip()
    # Tavily works without a key at a lower limit. A free key raises that limit.
    headers = {"Authorization": f"Bearer {key}"} if key else {"X-Tavily-Access-Mode": "keyless"}
    try:
        response = requests.post(
            SEARCH_URL, headers=headers, json={"query": query, "max_results": 5}, timeout=20
        )
        if response.status_code == 401:
            return "Error: the search service did not accept TAVILY_API_KEY in the .env file."
        if response.status_code in (429, 432, 433):
            if key:
                return "Error: the monthly web search limit has been reached."
            return (
                "Error: the limit for searching without a key has been reached. Try again in a "
                "few minutes, or add a free TAVILY_API_KEY from https://app.tavily.com."
            )
        response.raise_for_status()
        results = response.json()["results"]
        lines = [f"{item['title']}\n{item['url']}\n{item['content']}" for item in results]
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        logging.warning("Web search failed: %r", error)
        return "Error: web search is not available right now."
    return "\n\n".join(lines) or "No results found."


ALL_TOOLS = [get_current_time, calculate, read_text_file, search_web]
