# Samundra AI

A chat agent with memory and tools, using Google's Gemini API. It has a web page and a terminal version.

## What it can do
- Hold several conversations, each saved in the `conversations` folder
- Show replies as they are written
- Retry when Google is busy, then switch to a backup model
- Tell the current date and time
- Work out arithmetic such as `12 * (3 + 4)`
- Search the web and link its sources
- Answer questions about a PDF, `.txt` or `.md` file added on the web page
- Read `.txt` and `.md` files from the `documents` folder

## Files
| File | Purpose |
|---|---|
| `config.py` | Loads settings from `.env` and checks them |
| `tools.py` | The tools the agent can use |
| `agent.py` | Talks to Gemini: streaming, retries, backup model, error messages |
| `storage.py` | Saves and loads conversations |
| `files.py` | Gets the text out of uploaded files |
| `app.py` | The web page |
| `assets/logo.png` | The logo |
| `.streamlit/config.toml` | Page colour and upload size limit |
| `chat.py` | The terminal chat |
| `test_setup.py` | Checks your key works, run this first |
| `.env.example` | Template for your settings |
| `requirements.txt` | Libraries to install |
| `documents/` | Folder the agent may read files from |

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
- The text of uploaded files is saved with the chat in `conversations/`, on your computer.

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

Good to know:
- The page refuses to open online until `APP_PASSWORD` is set.
- Web search needs the free Tavily key online, because keyless searches are limited per internet address and hosted apps share theirs.
- People sign in with the app password, their name and a private code they make up. Chats open only with the same name and code, so each person sees only their own.
- A forgotten code can't be recovered. Everyone's messages count towards your daily limit.
- Chats saved online can disappear when the app restarts. Chats on your computer are not affected.

## Updating from the first version
Keep your `.env` file. Your old chat in `chat_history.json` is copied into the chat list the first time you start the new version, and the old file is not changed.
