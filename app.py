"""Web chat page for the agent.

Run with:  python -m streamlit run app.py
It uses the same agent, tools and saved conversations as chat.py.
"""

import base64
import hmac
import html
import logging
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import streamlit as st

from agent import AgentError, explain_error, make_client, quiet_library_logs, stream_reply
from config import load_settings
from files import FILE_TYPES, FileError, extract_text
from storage import (
    Conversation,
    delete_conversation,
    import_old_history,
    list_conversations,
    personal_folder,
    save_conversation,
)

quiet_library_logs()

STARTER_PROMPTS = [
    "What time is it right now?",
    "Work out 245 * (12 + 8) for me",
    "What is in the news today?",
]
MIN_CODE_LENGTH = 6
LOGO = Path(__file__).parent / "assets" / "logo.png"

try:
    settings = load_settings()
except SystemExit as error:
    st.error(str(error))
    st.stop()

st.set_page_config(page_title=settings.agent_name, page_icon=str(LOGO), layout="centered")

st.markdown(
    """
    <style>
        #MainMenu, footer, [data-testid="stAppDeployButton"] { visibility: hidden; }
        header[data-testid="stHeader"] { background: transparent; }
        .block-container { padding-top: 2rem; padding-bottom: 6rem; max-width: 860px; }
        .hero {
            background: linear-gradient(135deg, #1e293b 0%, #334155 60%, #0f766e 100%);
            color: #ffffff;
            padding: 1.25rem 1.5rem;
            display: flex; align-items: center; gap: 1.1rem;
            border-radius: 16px;
            margin-bottom: 1.25rem;
            box-shadow: 0 8px 24px rgba(15, 23, 42, 0.18);
        }
        .hero img { width: 60px; height: 60px; border-radius: 14px; }
        .hero h1 { margin: 0; padding: 0; font-size: 1.8rem; font-weight: 700; color: #ffffff; }
        .hero p { margin: 0.35rem 0 0 0; opacity: 0.85; font-size: 0.98rem; }
        .section-title { font-weight: 600; font-size: 1.05rem; margin: 0.5rem 0 0.6rem 0; }
        /* Chat list: left-aligned titles that stay on one line. */
        [class*="st-key-open_"] button, [class*="st-key-open_"] button > div { justify-content: flex-start; }
        [class*="st-key-open_"] button p {
            white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
        }
    </style>
    """,
    unsafe_allow_html=True,
)


def show_header() -> None:
    logo = base64.b64encode(LOGO.read_bytes()).decode()
    st.markdown(
        f"""
        <div class="hero">
            <img src="data:image/png;base64,{logo}" alt="">
            <div>
                <h1>{html.escape(settings.agent_name)}</h1>
                <p>{html.escape(settings.tagline)}</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def sign_in() -> str:
    """Return the folder with this person's chats, and stop here until they have signed in.

    On your own computer, without a password, there is one shared folder and no sign-in.
    """
    if "folder" in st.session_state:
        return st.session_state.folder
    if not settings.password:
        if urlsplit(st.context.url or "").hostname in ("localhost", "127.0.0.1", "::1"):
            return settings.conversations_dir
        st.error("This page is online without a password. Set APP_PASSWORD in the app's secrets.")
        st.stop()
    with st.form("sign_in"):
        entered = st.text_input("App password (from the owner)", type="password")
        name = st.text_input("Your name", autocomplete="username")
        code = st.text_input(
            "Your private code", type="password", autocomplete="current-password"
        )
        st.caption(
            f"Make up your own code, at least {MIN_CODE_LENGTH} characters, and don't share it. "
            "Your chats open only with the same name and code."
        )
        submitted = st.form_submit_button("Open", type="primary")
    if submitted:
        time.sleep(1)  # Slows down anyone guessing.
        if not hmac.compare_digest(entered.encode(), settings.password.encode()):
            st.error("That app password isn't right.")
        elif not name.strip() or len(code) < MIN_CODE_LENGTH:
            st.error(f"Enter your name and a private code of at least {MIN_CODE_LENGTH} characters.")
        elif hmac.compare_digest(code.encode(), settings.password.encode()):
            st.error("Choose a private code that is different from the app password.")
        else:
            st.session_state.folder = personal_folder(settings.conversations_dir, name, code)
            st.session_state.person = name.strip()
            st.session_state.pop("conversation", None)
            st.rerun()
    st.stop()


show_header()
folder = sign_in()

get_client = st.cache_resource(make_client)
client = get_client(settings)


def open_conversation(conversation: Conversation) -> None:
    st.session_state.conversation = conversation
    st.session_state.answer_now = False
    st.session_state.error = None


def remove_conversation(conversation_id: str) -> None:
    try:
        delete_conversation(folder, conversation_id)
    except OSError as error:
        st.session_state.error = f"Could not delete this chat: {error}"
        return
    open_conversation(Conversation())


def sign_out() -> None:
    st.session_state.clear()
    st.query_params.clear()


def save_current() -> None:
    try:
        save_conversation(folder, st.session_state.conversation)
    except OSError as error:
        logging.error("Could not save the conversation: %s", error)
        st.session_state.error = f"Could not save this chat: {error}"


def ask(text: str, file: dict | None = None) -> None:
    """Add the user's message and have the reply written on this run of the page."""
    st.session_state.conversation.add("user", text, file)
    st.session_state.answer_now = True
    st.session_state.error = None
    save_current()


def ask_typed() -> None:
    typed = st.session_state.typed
    if not typed.files:
        ask(typed.text)
        return
    upload = typed.files[0]
    try:
        text, was_cut = extract_text(upload.name, upload.getvalue())
    except FileError as error:
        st.session_state.error = str(error)
        return
    name = f"{upload.name} (first part only, the file is very long)" if was_cut else upload.name
    ask(typed.text.strip() or f"Summarise {upload.name}", {"name": name, "text": text})


def try_again() -> None:
    st.session_state.answer_now = True
    st.session_state.error = None


def escape_markdown(text: str) -> str:
    """Show titles and file names exactly as written, where Streamlit expects Markdown."""
    return "".join(f"\\{char}" if char in "\\`*_[]()#$:~<>!-+." else char for char in text)


def build_transcript(conversation: Conversation) -> str:
    lines = [f"{conversation.title} - {datetime.now():%d %B %Y, %H:%M}", ""]
    for message in conversation.messages:
        who = "You" if message["role"] == "user" else "Agent"
        if message.get("file"):
            lines.append(f"[File: {message['file']['name']}]")
        lines += [f"{who}: {message['parts'][0]['text']}", ""]
    return "\n".join(lines)


# ---------- Start: open the chat named in the address, or the newest one ----------
if "conversation" not in st.session_state:
    if folder == settings.conversations_dir:
        import_old_history(settings.history_file, folder)
    saved = list_conversations(folder)
    wanted = st.query_params.get("chat")
    newest = saved[0] if saved else Conversation()
    open_conversation(next((item for item in saved if item.id == wanted), newest))

conversation = st.session_state.conversation
st.query_params["chat"] = conversation.id  # So a browser refresh stays on this chat.

# ---------- Sidebar ----------
with st.sidebar:
    st.button(
        "New chat",
        icon=":material/add:",
        type="primary",
        width="stretch",
        on_click=lambda: open_conversation(Conversation()),
    )

    st.markdown('<div class="section-title">Your chats</div>', unsafe_allow_html=True)
    saved = list_conversations(folder)
    if not saved:
        st.caption("Your chats will be listed here.")
    for item in saved:
        st.button(
            escape_markdown(item.title),
            key=f"open_{item.id}",
            type="secondary" if item.id == conversation.id else "tertiary",
            width="stretch",
            on_click=open_conversation,
            args=(item,),
        )

    if conversation.messages:
        st.markdown('<div class="section-title">This chat</div>', unsafe_allow_html=True)
        st.download_button(
            "Download transcript",
            data=build_transcript(conversation),
            file_name=f"chat_transcript_{datetime.now():%Y%m%d_%H%M}.txt",
            mime="text/plain",
            width="stretch",
        )
        with st.popover("Delete chat", width="stretch"):
            st.write("Delete this chat for good?")
            st.button(
                "Yes, delete it",
                key="confirm_delete",
                on_click=remove_conversation,
                args=(conversation.id,),
            )
        st.caption(f"The agent remembers the last {settings.max_messages} messages of each chat.")

    if "person" in st.session_state:
        st.caption(f"Signed in as {escape_markdown(st.session_state.person)}")
        st.button("Sign out", on_click=sign_out, width="stretch")

    with st.expander("What I can do"):
        st.markdown(
            "- Search the web\n"
            "- Read a PDF, `.txt` or `.md` file you add with the + button\n"
            "- Current date and time\n"
            "- Calculator (`+ - * /` and brackets)\n"
            "- Read `.txt` and `.md` files from `documents/`"
        )
        st.caption(f"Model: {settings.model}")

# ---------- Starter prompts (only when the chat is empty) ----------
if not conversation.messages:
    st.markdown('<div class="section-title">How can I help?</div>', unsafe_allow_html=True)
    columns = st.columns(len(STARTER_PROMPTS))
    for column, text in zip(columns, STARTER_PROMPTS):
        column.button(text, on_click=ask, args=(text,), key=f"starter_{text}")

# ---------- Messages ----------
for message in conversation.messages:
    is_reply = message["role"] == "model"
    with st.chat_message(
        "assistant" if is_reply else "user", avatar=str(LOGO) if is_reply else ":material/person:"
    ):
        if message.get("file"):
            st.caption(f":material/description: {escape_markdown(message['file']['name'])}")
        st.markdown(message["parts"][0]["text"])

st.chat_input(
    f"Message {settings.agent_name}...",
    key="typed",
    accept_file=True,
    file_type=FILE_TYPES,
    on_submit=ask_typed,
)

# ---------- Reply ----------
if st.session_state.answer_now:
    st.session_state.answer_now = False
    reply = ""
    with st.chat_message("assistant", avatar=str(LOGO)):
        notice = st.empty()
        answer = st.empty()
        notice.caption("Thinking...")
        try:
            for text in stream_reply(client, settings, conversation.messages, notice.caption):
                if not reply:
                    notice.empty()
                reply += text
                answer.markdown(reply + " ▌")
        except AgentError as error:
            st.session_state.error = str(error)
        except Exception as error:
            logging.exception("Unexpected error while asking the model")
            st.session_state.error = explain_error(error)
        else:
            conversation.add("model", reply)
            save_current()
    st.rerun()  # Redraw the page from the saved messages, without the progress text.

if st.session_state.error:
    st.error(st.session_state.error)
if conversation.messages and conversation.messages[-1]["role"] == "user":
    st.button("Try again", icon=":material/refresh:", on_click=try_again)
