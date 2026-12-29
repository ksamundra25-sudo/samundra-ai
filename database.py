"""Saves chats in a PostgreSQL database, so the online version keeps them after a restart."""

import hashlib
import json
import logging
import secrets

import psycopg
from psycopg_pool import ConnectionPool

from storage import ChatSummary, Conversation, FileStore, valid_messages

SIGN_IN_DAYS = 30
GUEST = "guest-"  # Every guest's key starts with this.

TABLES = """
CREATE TABLE IF NOT EXISTS chats (
    person text NOT NULL,
    id text NOT NULL,
    title text NOT NULL,
    updated text NOT NULL,
    messages text NOT NULL,
    PRIMARY KEY (person, id)
);
CREATE TABLE IF NOT EXISTS sign_ins (
    token_hash text PRIMARY KEY,
    person text NOT NULL,
    name text NOT NULL,
    expires timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS daily_messages (
    person text NOT NULL,
    day date NOT NULL,
    messages integer NOT NULL,
    PRIMARY KEY (person, day)
);
"""
# Google resets its free allowance at midnight Pacific time, so the limits here do too.
TODAY = "(now() AT TIME ZONE 'America/Los_Angeles')::date"


class Database:
    def __init__(self, url: str) -> None:
        self.pool = ConnectionPool(
            url,
            min_size=0,
            max_size=4,
            timeout=15,
            check=ConnectionPool.check_connection,  # The free database sleeps when idle.
            kwargs={"prepare_threshold": None},  # Needed for Neon's pooled address.
            open=True,
        )
        try:
            with self.pool.connection() as connection:
                connection.execute(TABLES)
        except psycopg.Error:
            self.pool.close()
            raise

    def remember(self, person: str, name: str) -> str:
        """Return a token that keeps this browser signed in. Only its hash is stored."""
        token = secrets.token_urlsafe(32)
        with self.pool.connection() as connection:
            connection.execute("DELETE FROM sign_ins WHERE expires < now()")
            connection.execute(
                "INSERT INTO sign_ins VALUES (%s, %s, %s, now() + make_interval(days => %s))",
                (_hash(token), person, name, SIGN_IN_DAYS),
            )
        return token

    def start_guest(self) -> tuple[str, str]:
        """Return a new guest's key and token. Chats of guests who are gone are deleted."""
        person = GUEST + secrets.token_hex(16)
        token = self.remember(person, "Guest")
        with self.pool.connection() as connection:
            connection.execute(
                """
                DELETE FROM chats WHERE starts_with(person, %s)
                AND person NOT IN (SELECT person FROM sign_ins)
                """,
                (GUEST,),
            )
        return person, token

    def recognise(self, token: str) -> tuple[str, str] | None:
        """Return the person and name for a token, or None if it is unknown or has expired."""
        with self.pool.connection() as connection:
            return connection.execute(
                "SELECT person, name FROM sign_ins WHERE token_hash = %s AND expires > now()",
                (_hash(token),),
            ).fetchone()

    def forget(self, token: str) -> None:
        with self.pool.connection() as connection:
            connection.execute("DELETE FROM sign_ins WHERE token_hash = %s", (_hash(token),))

    def move_chats(self, old_person: str, new_person: str) -> int:
        """Give one person's chats to another key, and end the old sign-ins. Return how many moved."""
        with self.pool.connection() as connection:
            moved = connection.execute(
                "UPDATE chats SET person = %s WHERE person = %s", (new_person, old_person)
            ).rowcount
            connection.execute("DELETE FROM sign_ins WHERE person = %s", (old_person,))
        return moved

    def count_message(
        self, person: str, limit: int, total_limit: int, guest_total: int = 0
    ) -> bool:
        """Count one message for today. Return False if a daily limit is already reached.

        guest_total is the limit for all guests together, who also count towards total_limit.
        """
        with self.pool.connection() as connection:
            total, by_guests = connection.execute(
                f"""
                SELECT coalesce(sum(messages), 0),
                    coalesce(sum(messages) FILTER (WHERE starts_with(person, %s)), 0)
                FROM daily_messages WHERE day = {TODAY}
                """,
                (GUEST,),
            ).fetchone()
            if total >= total_limit or limit < 1:
                return False
            if person.startswith(GUEST) and by_guests >= guest_total:
                return False
            counted = connection.execute(
                f"""
                INSERT INTO daily_messages AS d VALUES (%s, {TODAY}, 1)
                ON CONFLICT (person, day) DO UPDATE SET messages = d.messages + 1
                WHERE d.messages < %s
                RETURNING messages
                """,
                (person, limit),
            ).fetchone()
        return counted is not None


class DatabaseStore:
    """One person's chats in the database. Has the same methods as FileStore."""

    def __init__(self, database: Database, person: str) -> None:
        self.pool = database.pool
        self.person = person

    def _search(self, query: str) -> list[ChatSummary]:
        with self.pool.connection() as connection:
            rows = connection.execute(
                # Photos are left out, because they are large and hold no words.
                """
                SELECT id, title, updated,
                    regexp_replace(messages, '"image": "[^"]*"', '"image": ""', 'g')
                FROM chats WHERE person = %s ORDER BY updated DESC
                """,
                (self.person,),
            ).fetchall()
        chats = [Conversation(*row[:3], valid_messages(json.loads(row[3]))) for row in rows]
        return [ChatSummary(chat.id, chat.title) for chat in chats if chat.matches(query)]

    def list(self, query: str = "") -> list[ChatSummary]:
        """Return the saved chats that match, newest first."""
        if query.strip():
            return self._search(query)
        with self.pool.connection() as connection:
            rows = connection.execute(
                "SELECT id, title FROM chats WHERE person = %s ORDER BY updated DESC",
                (self.person,),
            ).fetchall()
        return [ChatSummary(*row) for row in rows]

    def load(self, conversation_id: str) -> Conversation | None:
        with self.pool.connection() as connection:
            row = connection.execute(
                "SELECT id, title, updated, messages FROM chats WHERE person = %s AND id = %s",
                (self.person, conversation_id),
            ).fetchone()
        return Conversation(*row[:3], valid_messages(json.loads(row[3]))) if row else None

    def save(self, conversation: Conversation) -> None:
        with self.pool.connection() as connection:
            connection.execute(
                """
                INSERT INTO chats VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (person, id) DO UPDATE
                SET title = excluded.title, updated = excluded.updated,
                    messages = excluded.messages
                """,
                (
                    self.person,
                    conversation.id,
                    conversation.title,
                    conversation.updated,
                    json.dumps(conversation.messages),
                ),
            )

    def delete(self, conversation_id: str) -> None:
        with self.pool.connection() as connection:
            connection.execute(
                "DELETE FROM chats WHERE person = %s AND id = %s", (self.person, conversation_id)
            )

    def move_from(self, files: FileStore) -> None:
        """Move in chats that this person saved before the database was added."""
        for summary in files.list():
            conversation = files.load(summary.id)
            if conversation:
                self.save(conversation)
                files.delete(summary.id)
                logging.info("Moved one chat into the database")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
