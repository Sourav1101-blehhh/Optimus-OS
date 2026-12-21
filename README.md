# 🤖 Optimus OS

> **A local AI assistant for Windows: local LLMs through Ollama, an offline wake word, live web access, desktop control, and a WebGL dashboard.**

Optimus runs on your own PC. You talk to it by voice or text, and it can launch apps, search the web, read your email and calendar, work with files, run code and control the desktop. Anything that changes something (running a command, writing a file, sending an email, clicking on screen) is shown to you for approval first.

![Optimus dashboard](docs/images/dashboard.png)

---

## ✨ Features

### 🧠 Multi-engine AI
- **Local first:** `qwen2.5-coder:7b` through [Ollama](https://ollama.com/) by default, `llava` for images. Every model name is configurable in `.env`.
- **Cloud fallbacks (optional):** Gemini, OpenAI, DeepSeek and Anthropic. If Ollama is down, Optimus falls back to Gemini.
- **Specialised flows:** coding questions get a coder pass followed by a QA review. Explicit research asks get a structured report.

### ⚡ Fast path for simple commands
Messages that *start* with a plain command (`open`, `launch`, `start`, `volume`, `mute`, `screenshot`) skip the LLM and run straight away.

### ✅ Human approval for anything that acts
| Needs your OK in the dashboard | Runs without asking |
|---|---|
| Shell commands, running code | Web search, weather, system stats |
| Writing, appending or deleting files | Reading and listing files in the workspace |
| Sending email | Reading email and calendar |
| Smart home actions | Screenshots, clipboard, notifications |
| Desktop automation and vision clicks | Searching indexed documents |
| Indexing a folder into memory | |

The AI can only touch files inside `workspace/` (set `OPTIMUS_WORKSPACE` to change it), so it can never edit `.env` or its own code. Text that tools return (web pages, emails, files) is treated as data, never as instructions.

### 🔌 23 plugins
Every plugin is a self-contained module in `backend/plugins/` that is discovered when the server starts.

| Plugin | What it does |
|---|---|
| `app_launcher` | Launch apps from an allow-list (Notepad, Chrome, VS Code, Spotify…) |
| `media_control` | Volume, mute, play/pause, next/previous |
| `web_search` | DuckDuckGo and Wikipedia search |
| `browser` | Read the text of a web page with headless Chromium (Playwright) |
| `weather` | Current weather from wttr.in |
| `terminal` | Run PowerShell commands (bash outside Windows) |
| `code_runner` | Run Python in a Docker sandbox, or locally behind a safety check |
| `file_system` | Read, write, list, search and delete files in the workspace |
| `local_indexer` | Index PDFs, DOCX and text files into ChromaDB and search them |
| `memory` | Long-term semantic memory (ChromaDB) |
| `screenshot` | Capture the screen for the vision model |
| `screen_reader` | Read on-screen text with Tesseract OCR |
| `vision_control` | Find a UI element with a vision model and click, type or drag |
| `desktop_automation` | Keyboard and mouse macros with PyAutoGUI |
| `window_manager` | Focus, minimise and switch windows (Win32 API) |
| `system_vitals` | CPU, RAM, disk, network and uptime |
| `clipboard` | Read and write the clipboard |
| `notifications` | Desktop notifications |
| `scheduler` | A simple local agenda |
| `google_calendar` | Read and create Google Calendar events* |
| `google_mail` | Read Gmail and send email* |
| `email_reader` | Read unread mail over IMAP |
| `smart_home` | Control Home Assistant devices |

\* Loaded only when `credentials.json` is present (see setup step 5).

### 🎙️ Voice
- Offline wake word ("Hey Optimus") with **Vosk**
- Optional neural speech with **Kokoro-ONNX**, streamed to the browser as PCM audio

### 🌐 Dashboard
- **Three.js** orb that pulses with the model's token rate
- Markdown and code highlighting (`marked.js`, `highlight.js`), sanitised with **DOMPurify**
- Live CPU, RAM, disk and network telemetry
- Installable as a PWA

### 🔐 Security
- Listens on `127.0.0.1` only by default
- A fresh random boot token on every start, plus your master password
- After login the browser gets a session token that stops working when the server restarts. The password itself is never stored.
- Rate limiting (10 messages per 5 s per connection, 20 overall) and a 1 MB message cap
- Each browser connection gets its own conversation state

---

## 🛠️ Setup

### Prerequisites
- **Windows 10/11** (desktop control uses Win32 APIs, PowerShell and `os.startfile`)
- **Python 3.11+**
- **[Ollama](https://ollama.com/)** installed and running

### 1. Clone the repository
```bash
git clone https://github.com/Sourav1101-blehhh/Optimus-OS.git
cd Optimus-OS
```

### 2. Create a virtual environment and install dependencies
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
```
Optional extras (neural speech, Docker sandbox, GPU stats, ngrok):
```bash
pip install -r requirements-optional.txt
```
For `screen_reader`, also install [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki).

### 3. Pull the local models
```bash
ollama pull qwen2.5-coder:7b
ollama pull llava            # optional, for images and vision control
```

### 4. Configure `.env`
Copy `.env.example` to `.env` and set at least a master password:
```env
OPTIMUS_MASTER_PASSWORD=choose_a_strong_password
```
Every other setting (API keys, model names, email, Home Assistant, port) is listed and explained in `.env.example`. Optimus will not start without a master password.

### 5. (Optional) Gmail and Google Calendar
Create an OAuth client ID ("Desktop app") in the Google Cloud Console, download it as `credentials.json` into the project folder, and sign in when Optimus first asks. Both `credentials.json` and the saved `data/token.json` are git-ignored.

### 6. Download the wake-word model
```bash
python download_model.py
```

### 7. (Optional) Neural speech
Download `kokoro.onnx` and the voices file from [Kokoro-ONNX](https://github.com/thewh1teagle/kokoro-onnx) into `model/`.

### 8. Run Optimus
```bash
python run_headless.py            # add --port 8081 or --no-tray if you like
```
The terminal prints a dashboard link that already includes the boot token, or use **Open Dashboard** from the tray icon. Then log in with your master password.

---

## 🏗️ Architecture

```
Optimus-OS/
├── backend/
│   ├── main.py               # FastAPI app, WebSocket gateway, auth, telemetry
│   ├── core/
│   │   ├── agent.py          # LLM engines, cache, memory, tool-use loop
│   │   ├── orchestrator.py   # Coder / research / general flows
│   │   ├── routing.py        # Fast-path and task-type routing (no heavy imports)
│   │   ├── plugin_manager.py # Plugin discovery and async execution
│   │   ├── scheduler.py      # Background jobs (data/cron_jobs.json)
│   │   ├── daemon.py         # Proactive email check
│   │   ├── audio_engine.py   # Wake word and text-to-speech
│   │   └── security.py       # Boot token check, screen lock
│   ├── plugins/              # 23 plugins (+ docker_runner helper)
│   └── utils/google_auth.py  # Google OAuth
├── frontend/                 # Dashboard (HTML/CSS/JS, Three.js)
├── tests/                    # pytest suite
├── data/                     # Scheduled jobs, local agenda, Google token
├── workspace/                # The only folder the AI may write to (created on first use)
├── model/                    # Vosk and Kokoro models (downloaded, not in git)
└── run_headless.py           # Starts the server and tray icon
```

### Request lifecycle
```
Voice ("Hey Optimus") or text
    ↓
WebSocket → boot token + password/session check
    ↓
Fast path?  ── yes → run the plugin directly
    ↓ no
Orchestrator: CODE / RESEARCH / GENERAL
    ↓
Cache check (skipped for live topics, 10-minute expiry)
    ↓
Ollama (or the engine you picked) streams tokens
    ↓
Tool call in the reply? → run the plugin (asking for approval if it acts) → loop, max 5 steps
    ↓
Text streamed to the dashboard, speech streamed as PCM audio
```

---

## 💬 Example commands

```
"Open Spotify"
"Mute"
"Search the web for the population of India"
"Take a screenshot and describe what you see"
"Run this Python script: print('Hello World')"
"List the files in my workspace"
"Add a meeting with Rahul tomorrow at 6pm to my schedule"
"What's the weather like in Mumbai?"
"Read my latest emails"
"What's my CPU and RAM usage?"
```

---

## 🧪 Development

```bash
pip install -r requirements-dev.txt
pytest          # unit tests
ruff check .    # lint
```
GitHub Actions runs both on every push and pull request.

To measure performance on your own PC (router speed, plugin times, Ollama
response time and tokens/s, wake-word and speech speed):
```bash
python scripts/benchmark.py          # add --mic to test the wake word with your voice
```

---

## 🧰 Tech stack

| Layer | Technology |
|---|---|
| **Backend** | Python 3.11, FastAPI, Uvicorn, asyncio |
| **AI inference** | Ollama (local), Gemini, OpenAI, DeepSeek, Anthropic |
| **Local models** | qwen2.5-coder:7b, llava |
| **Speech** | Vosk (wake word), Kokoro-ONNX (TTS) |
| **Memory** | ChromaDB |
| **Scheduling** | APScheduler |
| **Desktop control** | ctypes (Win32 API), PyAutoGUI, mss |
| **Frontend** | HTML/CSS/JS, Three.js, marked.js, highlight.js, DOMPurify |
| **Testing** | pytest, ruff, GitHub Actions |

---

## 📄 License

MIT License. See [LICENSE](LICENSE).
