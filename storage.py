"""Conversations, and saving them as one JSON file each. Used on your own computer."""

import hashlib
import json
import logging
import os
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

TITLE_LENGTH = 40
IMPORT_MARKER = ".old_chat_imported"


@dataclass
class Conversation:
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    title: str = "New chat"
    updated: str = ""
    messages: list[dict] = field(default_factory=list)

    def add(self, role: str, text: str, file: dict | None = None) -> None:
        """Add a message. The first user message becomes the title.

        file is an uploaded document, as {"name": ..., "text": ...}. A photo also has "image",
        which is a JPEG as base64 text.
        """
        if role == "user" and not self.messages:
            self.title = make_title(text)
        message = {"role": role, "parts": [{"text": text}]}
        if file:
            message["file"] = file
        self.messages.append(message)
        self.updated = datetime.now().isoformat()


    def rename(self, title: str) -> None:
        self.title = make_title(title)

    def matches(self, query: str) -> bool:
        """Say whether every word of the search is in the title, a message or a file name."""
        texts = [self.title]
        for message in self.messages:
            texts += [message["parts"][0]["text"], message.get("file", {}).get("name", "")]
        everything = " ".join(texts).casefold()
        return all(word in everything for word in query.casefold().split())


class ChatSummary(NamedTuple):
    id: str
    title: str


def person_key(name: str, code: str) -> str:
    """Return the key that one person's chats are saved under, made from their name and code."""
    salt = f"samundra-ai:{name.strip().casefold()}".encode()
    return hashlib.scrypt(code.encode(), salt=salt, n=2**14, r=8, p=1, dklen=16).hex()


def google_key(account_id: str) -> str:
    """Return the key for someone who signed in with Google, made from their fixed account number."""
    return "google-" + hashlib.sha256(account_id.encode()).hexdigest()


def make_title(text: str) -> str:
    title = " ".join(text.replace("\0", "").split())
    if len(title) > TITLE_LENGTH:
        title = title[: TITLE_LENGTH - 1].rstrip() + "…"
    return title or "New chat"


class FileStore:
    """Chats in one folder, one JSON file per conversation."""

    def __init__(self, folder: str | Path) -> None:
        self.folder = Path(folder)

    def list(self, query: str = "") -> list[ChatSummary]:
        """Return the saved chats that match, newest first. Unreadable files are skipped."""
        chats = [self.load(file.stem) for file in self.folder.glob("*.json")]
        found = [chat for chat in chats if chat and chat.matches(query)]
        newest_first = sorted(found, key=lambda chat: chat.updated, reverse=True)
        return [ChatSummary(chat.id, chat.title) for chat in newest_first]

    def load(self, conversation_id: str) -> Conversation | None:
        try:
            data = json.loads(self._path(conversation_id).read_text(encoding="utf-8"))
            return Conversation(
                id=conversation_id,
                title=str(data["title"]),
                updated=str(data["updated"]),
                messages=valid_messages(data["messages"]),
            )
        except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
            logging.warning("Could not read chat %s: %r", conversation_id, error)
            return None

    def save(self, conversation: Conversation) -> None:
        """Write to a temporary file first, so a crash cannot leave a half-written chat."""
        self.folder.mkdir(parents=True, exist_ok=True)
        target = self._path(conversation.id)
        temporary = target.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(asdict(conversation), indent=2, ensure_ascii=False), encoding="utf-8"
        )
        os.replace(temporary, target)

    def delete(self, conversation_id: str) -> None:
        self._path(conversation_id).unlink(missing_ok=True)

    def _path(self, conversation_id: str) -> Path:
        return self.folder / f"{conversation_id}.json"


def import_old_history(history_file: str, folder: str) -> None:
    """Copy the single chat from the first version into the new folder, once.

    The old file is left as it is, so it also serves as a backup.
    """
    old_file = Path(history_file)
    marker = Path(folder) / IMPORT_MARKER
    if marker.exists() or not old_file.is_file():
        return
    try:
        messages = valid_messages(json.loads(old_file.read_text(encoding="utf-8")))
        if messages:
            first_question = next(
                (m["parts"][0]["text"] for m in messages if m["role"] == "user"), ""
            )
            FileStore(folder).save(
                Conversation(
                    title=make_title(first_question),
                    updated=datetime.fromtimestamp(old_file.stat().st_mtime).isoformat(),
                    messages=messages,
                )
            )
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        logging.warning("Could not import %s: %r", history_file, error)


def valid_messages(messages: list[dict]) -> list[dict]:
    """Return clean copies of the messages, raising an error if any is malformed."""
    if not isinstance(messages, list):
        raise ValueError("messages must be a list")
    clean = []
    for message in messages:
        item = {"role": message["role"], "parts": [{"text": str(message["parts"][0]["text"])}]}
        if message.get("file"):
            file = message["file"]
            item["file"] = {"name": str(file["name"]), "text": str(file["text"])}
            if file.get("image"):
                item["file"]["image"] = str(file["image"])
        clean.append(item)
    return clean
