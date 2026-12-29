"""Terminal chat agent powered by the Gemini API.

Run with:  python chat.py
Commands:  /new      starts a new conversation
           /list     shows your conversations
           /open 2   opens number 2 from the list
           /exit     quits
"""

import logging

from agent import AgentError, explain_error, make_client, quiet_library_logs, stream_reply
from config import load_settings
from storage import Conversation, FileStore, import_old_history

HELP = "Commands: /new, /list, /open NUMBER, /exit"


def main() -> None:
    settings = load_settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s: %(message)s")
    quiet_library_logs()
    client = make_client(settings)

    import_old_history(settings.history_file, settings.conversations_dir)
    store = FileStore(settings.conversations_dir)
    saved = store.list()
    conversation = (store.load(saved[0].id) if saved else None) or Conversation()

    print(f"Chat agent ready. Type a message.\n{HELP}")
    if conversation.messages:
        print(f'(Continuing "{conversation.title}", {len(conversation.messages)} messages.)')

    while True:
        try:
            user_text = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if not user_text:
            continue
        if user_text == "/exit":
            break
        if user_text in ("/new", "/reset"):
            conversation = Conversation()
            print("Started a new conversation. The old one is still saved.")
            continue
        if user_text == "/list":
            saved = store.list()
            for number, item in enumerate(saved, start=1):
                print(f"{number}. {item.title}")
            if not saved:
                print("No saved conversations yet.")
            continue
        if user_text.split()[0] == "/open":
            choice = user_text.removeprefix("/open").strip()
            number = int(choice) if choice.isdecimal() else 0
            opened = store.load(saved[number - 1].id) if 1 <= number <= len(saved) else None
            if opened:
                conversation = opened
                print(f'Opened "{conversation.title}".')
            else:
                print("Type /list first, then for example /open 2.")
            continue
        if user_text.startswith("/"):
            print(HELP)
            continue

        conversation.add("user", user_text)
        reply = ""
        try:
            print("\nAgent: ", end="", flush=True)
            for text in stream_reply(
                client, settings, conversation.messages, lambda notice: print(f"({notice}) ", end="", flush=True)
            ):
                reply += text
                print(text, end="", flush=True)
            print()
        except KeyboardInterrupt:
            print("\n(Stopped. This message was not saved.)")
            conversation.messages.pop()
            continue
        except AgentError as error:
            print(f"\n{error}")
            conversation.messages.pop()
            continue
        except Exception as error:
            logging.exception("Unexpected error while asking the model")
            print(f"\n{explain_error(error)}")
            conversation.messages.pop()
            continue

        conversation.add("model", reply)
        try:
            store.save(conversation)
        except OSError as error:
            print(f"(Could not save this conversation: {error})")

    print("Goodbye.")


if __name__ == "__main__":
    main()
