"""Web chat page for the agent.

Run with:  python -m streamlit run app.py
It uses the same agent, tools and saved conversations as chat.py.
"""

import base64
import hmac
import html
import logging
import time
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import streamlit as st

from agent import (
    AgentError,
    explain_error,
    make_client,
    quiet_library_logs,
    read_scan,
    stream_reply,
)
from config import load_settings
from database import GUEST, SIGN_IN_DAYS, Database, DatabaseStore
from files import FILE_TYPES, FileError, read_upload
from storage import (
    Conversation,
    FileStore,
    google_key,
    import_old_history,
    person_key,
)
from tools import local_now

quiet_library_logs()

STARTER_PROMPTS = [
    "What time is it right now?",
    "Work out 245 * (12 + 8) for me",
    "What is in the news today?",
]
MIN_CODE_LENGTH = 6
COOKIE = "samundra_ai"
STORAGE_ERRORS = (OSError, psycopg.Error)
COPY_HTML = '<button type="button">Copy</button>'
COPY_CSS = """
button {
    font: inherit; font-size: 0.875rem; padding: 0.25rem 0.5rem; cursor: pointer;
    color: var(--st-text-color); background: none; border: none; border-radius: 0.5rem;
}
button:hover, button:focus-visible { color: var(--st-primary-color); }
"""
COPY_JS = """
export default function ({ data, parentElement }) {
    const button = parentElement.querySelector("button");
    button.onclick = async () => {
        try {
            await navigator.clipboard.writeText(data);
            button.textContent = "Copied";
        } catch {
            button.textContent = "Copying is blocked here";
        }
        setTimeout(() => { button.textContent = "Copy"; }, 2000);
    };
}
"""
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


def set_cookie(token: str, days: int) -> None:
    """Keep the sign-in in this browser. Our tokens hold only letters, digits, - and _."""
    st.html(
        f"""<script>
        document.cookie = "{COOKIE}={token}; Max-Age={days * 86400}; Path=/; SameSite=Lax"
            + (location.protocol === "https:" ? "; Secure" : "");
        </script>""",
        unsafe_allow_javascript=True,
    )


def stop_with(message: str) -> None:
    st.error(message)
    st.stop()


def start_session(person: str, name: str) -> None:
    """Open one person's chats, from the database if there is one."""
    files = FileStore(Path(settings.conversations_dir) / "people" / person)
    store = files
    if database:
        store = DatabaseStore(database, person)
        store.move_from(files)
    st.session_state.store = store
    st.session_state.person = person
    st.session_state.name = name
    st.session_state.pop("conversation", None)


def google_is_set_up() -> bool:
    """Google sign-in needs its [auth] secrets, and the database, which holds the daily limits."""
    try:
        return bool(database and st.secrets.get("auth", {}).get("client_id"))
    except FileNotFoundError:  # There is no secrets file on your own computer.
        return False


def is_app_password(entered: str) -> bool:
    return hmac.compare_digest(entered.encode(), settings.password.encode())


def sign_in() -> None:
    """Stop here until the visitor has signed in.

    On your own computer, without a password, there is one shared folder and no sign-in.
    """
    if "store" in st.session_state:
        return
    with_google = google_is_set_up()
    token = st.context.cookies.get(COOKIE)
    if with_google and st.user.is_logged_in:
        person = google_key(st.user["sub"])
        if token and (known := database.recognise(token)) and known[0].startswith(GUEST):
            database.move_chats(known[0], person)
        start_session(person, st.user.get("name") or st.user.get("email") or "you")
        st.session_state.google = True
        return
    if not settings.password:
        if urlsplit(st.context.url or "").hostname in ("localhost", "127.0.0.1", "::1"):
            import_old_history(settings.history_file, settings.conversations_dir)
            st.session_state.store = FileStore(settings.conversations_dir)
            return
        stop_with("This page is online without a password. Set APP_PASSWORD in the app's secrets.")

    if database and token and (known := database.recognise(token)):
        start_session(*known)
        st.session_state.token = token
        return

    if with_google:
        st.button("Continue with Google", type="primary", width="stretch", on_click=st.login)
        if settings.guest_limit:
            st.button(
                f"Try it without signing in ({settings.guest_limit} messages a day)",
                width="stretch",
                on_click=start_guest,
            )
        st.caption(
            "Google shares your name, email address and profile picture link with this app. Other "
            "visitors can't see your chats. The owner runs the app and could read what is stored, "
            "so don't enter anything sensitive."
        )
        with st.expander("Use a name and private code instead"):
            password_form()
    else:
        password_form()
    st.stop()


def start_guest() -> None:
    try:
        person, token = database.start_guest()
        start_session(person, "Guest")
    except STORAGE_ERRORS as error:
        logging.error("Could not start a guest chat: %s", error)
        return
    st.session_state.token = token
    st.session_state.new_cookie = (token, SIGN_IN_DAYS)


def is_guest() -> bool:
    return st.session_state.get("person", "").startswith(GUEST)


def password_form() -> None:
    with st.form("sign_in"):
        entered = st.text_input("App password (from the owner)", type="password")
        name = st.text_input("Your name", autocomplete="username")
        code = st.text_input(
            "Your private code", type="password", autocomplete="current-password"
        )
        remember = st.checkbox("Keep me signed in on this device") if database else False
        st.caption(
            f"Make up your own code, at least {MIN_CODE_LENGTH} characters, and don't share it. "
            "Other visitors can't open your chats without it. The owner runs the app and could "
            "read what is stored, so don't enter anything sensitive."
        )
        submitted = st.form_submit_button("Open", type="primary")
    if submitted:
        time.sleep(1)  # Slows down anyone guessing.
        if not is_app_password(entered):
            st.error("That app password isn't right.")
        elif not name.strip() or len(code) < MIN_CODE_LENGTH:
            st.error(f"Enter your name and a private code of at least {MIN_CODE_LENGTH} characters.")
        elif is_app_password(code):
            st.error("Choose a private code that is different from the app password.")
        else:
            start_session(person_key(name, code), name.strip())
            if remember:
                st.session_state.token = database.remember(
                    st.session_state.person, st.session_state.name
                )
                st.session_state.new_cookie = (st.session_state.token, SIGN_IN_DAYS)
            st.rerun()


show_header()
get_client = st.cache_resource(make_client)
get_database = st.cache_resource(Database, show_spinner="Opening your chats...")
if "new_cookie" in st.session_state:
    set_cookie(*st.session_state.pop("new_cookie"))
try:
    client = get_client(settings)
    database = get_database(settings.database_url) if settings.database_url else None
    sign_in()
except STORAGE_ERRORS:
    logging.exception("Could not reach the saved chats")
    stop_with("The saved chats can't be reached right now. Refresh the page in a minute.")
store = st.session_state.store


def open_conversation(conversation: Conversation) -> None:
    st.session_state.conversation = conversation
    st.session_state.unwanted = None
    st.session_state.scan = None
    st.session_state.answer_now = False
    st.session_state.error = None


def open_saved(conversation_id: str) -> None:
    try:
        conversation = store.load(conversation_id)
    except STORAGE_ERRORS as error:
        logging.error("Could not open the chat: %s", error)
        conversation = None
    if conversation:
        open_conversation(conversation)
    else:
        st.session_state.error = "This chat can't be opened right now. Try again in a minute."


def remove_conversation(conversation_id: str) -> None:
    try:
        store.delete(conversation_id)
    except STORAGE_ERRORS as error:
        logging.error("Could not delete the chat: %s", error)
        st.session_state.error = "This chat couldn't be deleted. Try again in a minute."
        return
    open_conversation(Conversation())


def sign_out() -> None:
    # Also end an older sign-in kept in this browser, or it would open after Google signs out.
    token = st.session_state.get("token") or st.context.cookies.get(COOKIE)
    with_google = "google" in st.session_state
    if database and token:
        try:
            database.forget(token)
        except STORAGE_ERRORS as error:
            logging.error("Could not end the sign-in: %s", error)
            st.session_state.error = "Signing out didn't work. Try again in a minute."
            return
    st.session_state.clear()
    st.query_params.clear()
    if token:
        st.session_state.new_cookie = ("", 0)
    if with_google:
        st.logout()


def bring_older_chats() -> None:
    """Move chats saved under a name and private code to this Google account."""
    form = st.session_state
    time.sleep(1)  # Slows down anyone guessing.
    if not is_app_password(form.old_password):
        form.moved = "That app password isn't right."
        return
    try:
        count = database.move_chats(person_key(form.old_name, form.old_code), form.person)
    except STORAGE_ERRORS as error:
        logging.error("Could not move the older chats: %s", error)
        form.moved = "Your chats couldn't be moved. Try again in a minute."
        return
    form.moved = (
        f"Done. Chats moved: {count}."
        if count
        else "No chats were found for that name and private code."
    )


def save_current() -> None:
    try:
        store.save(st.session_state.conversation)
    except STORAGE_ERRORS as error:
        logging.error("Could not save the chat: %s", error)
        st.session_state.error = "This chat couldn't be saved. Copy anything you need from it."


def within_daily_limit() -> bool:
    if not database or "person" not in st.session_state:
        return True
    limit = settings.guest_limit if is_guest() else settings.daily_limit
    try:
        if database.count_message(
            st.session_state.person, limit, settings.daily_total, settings.guest_total
        ):
            return True
        st.session_state.error = (
            "The guest messages for today are used up. Sign in with Google on the left to carry on. "
            "This chat comes with you."
            if is_guest()
            else "The free message limit for today is used up. Try again tomorrow."
        )
    except STORAGE_ERRORS as error:
        logging.error("Could not check the daily limit: %s", error)
        st.session_state.error = "Your message couldn't be sent. Try again in a minute."
    return False


def ask(text: str, file: dict | None = None, scan: bytes | None = None) -> None:
    """Add the user's message and have the reply written on this run of the page.

    scan holds the pages of a scanned PDF, which the model reads before it answers.
    """
    if not within_daily_limit():
        return
    st.session_state.conversation.add("user", text, file)
    st.session_state.answer_now = True
    st.session_state.unwanted = None
    st.session_state.scan = scan
    st.session_state.error = None
    save_current()


def ask_typed() -> None:
    typed = st.session_state.typed
    if not typed.files:
        ask(typed.text)
        return
    upload = typed.files[0]
    try:
        file, scan = read_upload(upload.name, upload.getvalue())
    except FileError as error:
        st.session_state.error = str(error)
        return
    question = "What is in this picture?" if file.get("image") else f"Summarise {upload.name}"
    ask(typed.text.strip() or question, file, scan)


def try_again() -> None:
    st.session_state.answer_now = True
    st.session_state.error = None


def answer_differently() -> None:
    """Replace the last reply. The old one stays saved until the new one is finished."""
    if within_daily_limit():
        last = st.session_state.conversation.messages.pop()
        st.session_state.unwanted = last["parts"][0]["text"]
        try_again()


def rename_current() -> None:
    conversation = st.session_state.conversation
    title = st.session_state[f"title_{conversation.id}"].strip()
    if title:
        conversation.rename(title)
        st.session_state.error = None
        save_current()


def escape_markdown(text: str) -> str:
    """Show titles and file names exactly as written, where Streamlit expects Markdown."""
    return "".join(f"\\{char}" if char in "\\`*_[]()#$:~<>!-+." else char for char in text)


def build_transcript(conversation: Conversation) -> str:
    lines = [f"{conversation.title} - {local_now(st.context.timezone):%d %B %Y, %H:%M}", ""]
    for message in conversation.messages:
        who = "You" if message["role"] == "user" else "Agent"
        if message.get("file"):
            lines.append(f"[File: {message['file']['name']}]")
        lines += [f"{who}: {message['parts'][0]['text']}", ""]
    return "\n".join(lines)


# ---------- Start: open the chat named in the address, or the newest one ----------
try:
    saved = store.list()
    if "conversation" not in st.session_state:
        wanted = st.query_params.get("chat")
        known = [item.id for item in saved]
        first = wanted if wanted in known else next(iter(known), None)
        open_conversation((store.load(first) if first else None) or Conversation())
except STORAGE_ERRORS:
    logging.exception("Could not reach the saved chats")
    stop_with("The saved chats can't be reached right now. Refresh the page in a minute.")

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
    found = saved
    if not saved:
        st.caption("Your chats will be listed here.")
    else:
        query = st.text_input(
            "Search chats",
            placeholder="Search chats",
            icon=":material/search:",
            label_visibility="collapsed",
            key="query",
        )
        if query.strip():
            try:
                found = store.list(query)
            except STORAGE_ERRORS as error:
                logging.error("Could not search the chats: %s", error)
                st.caption("Search isn't working right now. Showing all chats.")
            if not found:
                st.caption("No chats match that search.")
    for item in found:
        st.button(
            escape_markdown(item.title),
            key=f"open_{item.id}",
            type="secondary" if item.id == conversation.id else "tertiary",
            width="stretch",
            on_click=open_saved,
            args=(item.id,),
        )

    if conversation.messages:
        st.markdown('<div class="section-title">This chat</div>', unsafe_allow_html=True)
        st.download_button(
            "Download transcript",
            data=build_transcript(conversation),
            file_name=f"chat_transcript_{local_now(st.context.timezone):%Y%m%d_%H%M}.txt",
            mime="text/plain",
            width="stretch",
        )
        with st.popover("Rename chat", width="stretch"):
            with st.form("rename", border=False):
                st.text_input(
                    "New name",
                    value=conversation.title,
                    key=f"title_{conversation.id}",
                )
                st.form_submit_button("Save name", on_click=rename_current)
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
        daily = settings.guest_limit if is_guest() else settings.daily_limit
        limit = f" · {daily} messages a day" if database else ""
        if is_guest():
            st.button("Continue with Google", type="primary", width="stretch", on_click=st.login)
            st.caption("Sign in for more messages. Your guest chats come with you.")
        st.caption(f"Signed in as {escape_markdown(st.session_state.name)}{limit}")
        st.button("Sign out", on_click=sign_out, width="stretch")
    if "google" in st.session_state:
        with st.expander("Bring in my older chats"):
            st.caption("For chats you made with a name and private code.")
            with st.form("older_chats", clear_on_submit=True, border=False):
                st.text_input("App password", type="password", key="old_password")
                st.text_input("Name you used", key="old_name")
                st.text_input("Private code", type="password", key="old_code")
                st.form_submit_button("Move them here", on_click=bring_older_chats)
            if "moved" in st.session_state:
                st.info(st.session_state.pop("moved"))

    with st.expander("What I can do"):
        st.markdown(
            "- Search the web\n"
            "- Read a PDF, scan, `.txt` or `.md` file you add with the + button\n"
            "- Look at a photo or screenshot\n"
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
copy_button = st.components.v2.component(
    "copy_reply", html=COPY_HTML, css=COPY_CSS, js=COPY_JS
)
for number, message in enumerate(conversation.messages):
    is_reply = message["role"] == "model"
    with st.chat_message(
        "assistant" if is_reply else "user", avatar=str(LOGO) if is_reply else ":material/person:"
    ):
        if message.get("file"):
            st.caption(f":material/description: {escape_markdown(message['file']['name'])}")
            if message["file"].get("image"):
                st.image(base64.b64decode(message["file"]["image"]), width=320)
        st.markdown(message["parts"][0]["text"])
        if is_reply:
            with st.container(horizontal=True, vertical_alignment="center"):
                copy_button(
                    data=message["parts"][0]["text"],
                    key=f"copy_{conversation.id}_{number}",
                    width="content",
                    height="content",
                )
                if number == len(conversation.messages) - 1:
                    st.button(
                        "Try a different answer",
                        icon=":material/refresh:",
                        type="tertiary",
                        on_click=answer_differently,
                    )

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
            if st.session_state.scan:
                notice.caption("Reading the scanned pages. This can take a minute...")
                conversation.messages[-1]["file"]["text"] = read_scan(
                    client, settings, st.session_state.scan, notice.caption
                )
                st.session_state.scan = None
                save_current()
                notice.caption("Thinking...")
            for text in stream_reply(
                client,
                settings,
                conversation.messages,
                notice.caption,
                st.context.timezone,
                st.session_state.unwanted,
            ):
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
            st.session_state.unwanted = None
            save_current()
        if st.session_state.unwanted:  # The new answer failed, so bring the old one back.
            conversation.add("model", st.session_state.unwanted)
            st.session_state.unwanted = None
    st.rerun()  # Redraw the page from the saved messages, without the progress text.

if st.session_state.error:
    st.error(st.session_state.error)
if conversation.messages and conversation.messages[-1]["role"] == "user":
    st.button("Try again", icon=":material/refresh:", on_click=try_again)
