import json
import os

import pytest

from database import Database, DatabaseStore
from storage import Conversation, FileStore, import_old_history, person_key

DATABASE_URL = os.getenv("TEST_DATABASE_URL")
needs_database = pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL is not set")


@pytest.fixture
def database():
    database = Database(DATABASE_URL)
    with database.pool.connection() as connection:
        connection.execute("TRUNCATE chats, sign_ins, daily_messages")
    yield database
    database.pool.close()


@pytest.fixture(params=["files", pytest.param("database", marks=needs_database)])
def stores(request, tmp_path):
    """Two people's stores, first as files and then in the database."""
    if request.param == "files":
        return FileStore(tmp_path / "ann"), FileStore(tmp_path / "bob")
    database = request.getfixturevalue("database")
    return DatabaseStore(database, "ann"), DatabaseStore(database, "bob")


def make_chat(text="Hello\0 there"):
    chat = Conversation()
    chat.add("user", text, {"name": "a.pdf", "text": "zero\0byte"})
    chat.add("model", "Hi")
    return chat


def test_chats_are_saved_and_private(stores):
    ann, bob = stores
    chat = make_chat()
    ann.save(chat)
    assert ann.load(chat.id) == chat
    assert [item.title for item in ann.list()] == ["Hello there"]
    assert bob.list() == [] and bob.load(chat.id) is None
    bob.delete(chat.id)
    assert ann.load(chat.id) == chat
    ann.delete(chat.id)
    assert ann.list() == []


def test_newest_chat_is_first(stores):
    first, second = make_chat("first"), make_chat("second")
    stores[0].save(first)
    stores[0].save(second)
    first.add("user", "again")
    stores[0].save(first)
    assert [item.title for item in stores[0].list()] == ["first", "second"]


def test_search_and_rename(stores):
    ann, bob = stores
    chat, other = make_chat("Trip to काठमाडौं"), make_chat("Milk prices")
    chat.messages[0]["file"]["image"] = "cGljdHVyZQ=="
    for item in (chat, other):
        ann.save(item)
    assert ann.load(chat.id) == chat
    for query in ("TRIP", "काठमाडौं hi", "a.pdf trip"):
        assert [item.id for item in ann.list(query)] == [chat.id]
    assert ann.list("cGljd") == [] and bob.list("trip") == []
    chat.rename("  Holiday  plans ")
    ann.save(chat)
    assert [item.title for item in ann.list("holiday")] == ["Holiday plans"]


def test_person_key_needs_both_name_and_code():
    assert person_key(" Sam ", "code-1") == person_key("sam", "code-1")
    assert len({person_key("sam", "code-1"), person_key("sam", "code-2"), person_key("al", "code-1")}) == 3


def test_damaged_file_is_skipped(tmp_path):
    (tmp_path / "bad.json").write_text("{")
    assert FileStore(tmp_path).list() == []


def test_first_version_chat_is_imported_once(tmp_path):
    old = tmp_path / "chat_history.json"
    old.write_text(json.dumps(make_chat("old").messages))
    folder = tmp_path / "chats"
    import_old_history(str(old), str(folder))
    store = FileStore(folder)
    store.delete(store.list()[0].id)
    import_old_history(str(old), str(folder))
    assert store.list() == []


@needs_database
def test_staying_signed_in(database):
    token = database.remember("ann", "Ann")
    assert database.recognise(token) == ("ann", "Ann")
    assert database.recognise("something else") is None
    database.forget(token)
    assert database.recognise(token) is None


@needs_database
def test_daily_limits(database):
    assert [database.count_message("ann", 2, 3) for _ in range(3)] == [True, True, False]
    assert [database.count_message("bob", 2, 3) for _ in range(2)] == [True, False]


@needs_database
def test_guest_limits(database):
    guests = [database.start_guest()[0] for _ in range(2)]
    assert [database.count_message(guests[0], 2, 9, 3) for _ in range(3)] == [True, True, False]
    assert [database.count_message(guests[1], 2, 9, 3) for _ in range(2)] == [True, False]
    assert database.count_message("ann", 2, 9, 3)


@needs_database
def test_chats_of_departed_guests_are_deleted(database):
    (gone, token), (here, _) = database.start_guest(), database.start_guest()
    for person in (gone, here, "ann"):
        DatabaseStore(database, person).save(make_chat())
    database.forget(token)
    database.start_guest()
    assert [len(DatabaseStore(database, p).list()) for p in (gone, here, "ann")] == [0, 1, 1]


@needs_database
def test_files_move_into_the_database(database, tmp_path):
    files = FileStore(tmp_path)
    chat = make_chat()
    files.save(chat)
    store = DatabaseStore(database, "ann")
    store.move_from(files)
    assert store.load(chat.id) == chat and files.list() == []
