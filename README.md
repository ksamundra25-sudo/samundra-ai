# Samundra AI

An AI chat agent that answers questions, searches the web and reads your documents. Built with Python, Streamlit and Google's Gemini API.

**Try it:** https://samundra.streamlit.app. Click **Try it without signing in** for 5 free messages a day, or sign in with Google for 30.

[![Tests](https://github.com/ksamundra25-sudo/samundra-ai/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/ksamundra25-sudo/samundra-ai/actions/workflows/tests.yml)

![The start page of Samundra AI](docs/screenshot.png)

## What it can do
- Show replies as they are written, and keep several conversations
- Search the web and link its sources
- Answer questions about a PDF, a scanned PDF, a photo, or a `.txt` or `.md` file
- Copy a reply, or ask for a different one
- Rename chats, and search them by title, message or file name
- Tell the time, do arithmetic, and read files from the `documents` folder
- Give each person online their own private chats, kept in a database
- Retry when Google is busy, then switch to a backup model

## How it works

```mermaid
flowchart LR
    You([Visitor]) --> Page["Web page<br>app.py"]
    Page --> Agent["Agent<br>agent.py"]
    Agent <--> Gemini["Google Gemini"]
    Agent <--> Tools["Tools<br>tools.py"]
    Tools --> Search["Web search<br>(Tavily)"]
    Page <--> Database[("PostgreSQL<br>chats, sign-ins, limits")]
```

1. The page sends the recent messages to Gemini, together with a list of tools.
2. Gemini either answers or asks for a tool, such as a web search. The app runs the tool and sends the result back. This repeats until Gemini has what it needs.
3. The reply is shown as it arrives, then the chat is saved.

## Design choices

| Problem | What the app does |
|---|---|
| The free model is sometimes busy or over its limit | Retries twice, then switches to a backup model |
| News answers used little-known sites | Searches a list of known outlets first, and says so when it has to look wider |
| Visitors could see each other's chats | Every chat is saved under a key for one person, and a test checks that others can't open it |
| Strangers could use up the free allowance | Daily limits per person, for all guests together, and for everyone together |
| Employers don't want to create an account | A guest demo, whose chat is kept if the guest signs in with Google |
| Scanned PDFs contain no text | Gemini writes out the pages once, and the text is saved for later questions |
| Text in web pages and files could try to give the agent orders | The model is told to treat it as information only, and the tools can only look things up or calculate |

**Known limits:** the agent can still be wrong, so check its links. It reads the last 40 messages of a chat, the first 15 pages of a scan, and about 15,000 words of a document. Free-tier messages may be used by Google to improve its models.

## Privacy and sign-in
- On your own computer, chats are saved as files. Online, they are saved in PostgreSQL.
- A Google account is saved as a scrambled account number, not an email address. A name and private code become a key made with scrypt. Tokens that keep someone signed in are stored only as hashes.
- A guest's chats are deleted after the guest signs out, or after 30 days, the next time another guest starts.

## Files
| File | Purpose |
|---|---|
| `app.py` | The web page |
| `agent.py` | Talks to Gemini: streaming, retries, backup model, error messages |
| `tools.py` | The tools the agent can use |
| `files.py` | Gets the text out of uploaded files, and makes photos smaller |
| `storage.py` | Conversations, and saving them as files |
| `database.py` | Saves chats, sign-ins and daily limits in PostgreSQL |
| `config.py` | Loads and checks the settings |
| `chat.py` | The same agent in the terminal |
| `test_setup.py` | Checks your key works, run this first |
| `.env.example` | Template for your settings |

## Setup, step by step

### 1. Install Python 3.11 or newer
Download it from python.org. On Windows, tick **Add python.exe to PATH**.

### 2. Install VS Code and its Python extension
Download VS Code from code.visualstudio.com. In VS Code, open the Extensions panel (`Ctrl+Shift+X`) and install **Python** by Microsoft.

### 3. Open the project
Unzip the folder. In VS Code, click **File → Open Folder** and select `chat-agent`.

### 4. Open a terminal
Click **Terminal → New Terminal**.

### 5. Create a virtual environment and activate it

**Windows (PowerShell):**
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```
If PowerShell blocks the script, run this once and try again:
```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

**Mac / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

Your prompt should now start with `(.venv)`.

### 6. Install the libraries
```bash
python -m pip install -r requirements.txt
```

### 7. Get a free Gemini API key
1. Go to **https://aistudio.google.com/apikey** and sign in with a Google account.
2. Click **Create API key** and copy it.
3. No credit card is needed. Don't put private information into the chat, because free-tier requests may be used to improve Google's models.

### 8. Create your `.env` file
Copy the template:

**Windows:**
```powershell
copy .env.example .env
```

**Mac / Linux:**
```bash
cp .env.example .env
```

Open `.env` in VS Code and replace `paste-your-key-here` with your key. Keep it on one line, with no quotes and no spaces around the `=`.

### 9. Test the connection
```bash
python test_setup.py
```
You should see `SUCCESS:` once for the main model and once for the backup model.

If you see `FAILED`, check:
- the key in `.env` is complete and has no extra spaces
- `GEMINI_MODEL` is set to a model your key can use (try `gemini-3.5-flash-lite`)
- your free-tier limits in AI Studio have not been used up for the day

### 10. Start the web page
```bash
python -m streamlit run app.py
```
Open the `Local URL` it prints. Press `Ctrl+C` in the terminal to stop it.

To chat in the terminal instead, run `python chat.py`. Its commands are:
- `/new` starts a new conversation
- `/list` shows your conversations
- `/open 2` opens number 2 from that list
- `/exit` quits

### Things to try
- `What time is it?`
- `What is 12 * (3 + 4)?`
- `Read sample.txt and summarise it.`
- Close the chat, run it again, and ask `What did we talk about?` to check the memory works.

## Troubleshooting
- **`GEMINI_API_KEY is missing`**: your `.env` file is missing, in the wrong folder, or still has the placeholder.
- **`ModuleNotFoundError`**: the `(.venv)` is not active. Activate it and run step 6 again.
- **The API returns an error about quota or rate limits**: wait a minute and try again, or use the next day's free allowance.
- **The agent forgot something from earlier in a long chat**: it reads only the last 40 messages. Raise `MAX_MESSAGES` in `.env`.

## Safety notes
- Never share your `.env` file or put your key into a chat or a public repository.
- The agent can only read files inside `documents/`, and files you add on the page.
- Uploaded text goes to Google, and web searches go to Tavily (tavily.com). Don't upload private documents such as bank statements or ID.
- For a scanned PDF, Gemini writes out the first 15 pages as text. Photos are made smaller, and hidden details such as the location are removed.
- Smaller copies of photos and the text of uploaded files are saved with the chat: in `conversations/` on your computer, or in the database online.

## Changing the name, logo and colour
- **Name and tagline**: set `AGENT_NAME` and `AGENT_TAGLINE` in `.env`.
- **Logo**: replace `assets/logo.png` with a square picture.
- **Colour**: change `primaryColor` in `.streamlit/config.toml`.

## Putting it online (Streamlit Community Cloud, free)
1. Sign in at **https://share.streamlit.io** with your GitHub account.
2. Click **Create app**, choose this repository, the `main` branch and `app.py`.
3. Open **Advanced settings** and paste this into **Secrets**, with your own values in the quotes:
   ```toml
   GEMINI_API_KEY = "your-key"
   GEMINI_MODEL = "gemini-3.5-flash-lite"
   APP_PASSWORD = "a-long-password"
   TAVILY_API_KEY = "your-free-key-from-app.tavily.com"
   SYSTEM_PROMPT = "the same text as in your .env"
   ```
4. Click **Deploy**.
5. To keep chats after a restart, create a free database at **https://neon.com**, copy its connection string, and add it to **Secrets**:
   ```toml
   DATABASE_URL = "postgresql://..."
   ```
6. To let people sign in with Google, create a **Web application** client at **https://console.cloud.google.com/auth/clients** with the redirect address `https://your-app.streamlit.app/oauth2callback`. Then add this at the **very end** of **Secrets**:
   ```toml
   [auth]
   redirect_uri = "https://your-app.streamlit.app/oauth2callback"
   cookie_secret = "a-long-random-text"
   client_id = "from-google"
   client_secret = "from-google"
   server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"
   ```

Good to know:
- Google sign-in and the guest demo appear only when both `[auth]` and `DATABASE_URL` are set. Anyone with a Google account can then sign in, within the daily limits. It asks Google for a name, email address and picture link. The app saves chats under a scrambled version of the Google account number, not the email address.
- Someone who used a name and private code before can move those chats after signing in with Google, under **Bring in my older chats**.
- The page refuses to open online until `APP_PASSWORD` is set.
- Web search needs the free Tavily key online, because keyless searches are limited per internet address and hosted apps share theirs.
- People sign in with the app password, their name and a private code they make up. Chats open only with the same name and code, so each person sees only their own.
- A forgotten code can't be recovered.
- As the owner, you can read what is stored in the database, so tell people not to enter anything sensitive.
- With a database, each person can send 30 messages a day, and everyone together 200. Guests get 5 each and 40 together, which count towards the 200. Change these with `DAILY_LIMIT`, `DAILY_TOTAL`, `GUEST_LIMIT` and `GUEST_TOTAL`. Setting `GUEST_LIMIT` to 0 turns the guest demo off.
- Without a database, chats saved online disappear when the app restarts. Chats on your computer are not affected.

## Updating from the first version
Keep your `.env` file. Your old chat in `chat_history.json` is copied into the chat list the first time you start the new version, and the old file is not changed.
