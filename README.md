# Innovative Skills BD — AI Chatbot

A rule-based conversational chatbot built with **Gradio** and deployed on **Hugging Face Spaces**, designed to help students explore courses, instructors, fees, career paths, and certifications offered by [Innovative Skills BD](https://innovativeskillsbd.com).

---

## Table of Contents

- [Features](#features)
- [Tech Stack](#tech-stack)
- [Project Structure](#project-structure)
- [Full System Workflow](#full-system-workflow)
  - [1. Startup & Data Loading](#1-startup--data-loading)
  - [2. Request → Response Pipeline](#2-request--response-pipeline)
  - [3. Database Connection & Logging](#3-database-connection--logging)
- [Architecture Diagram](#architecture-diagram)
- [Environment Variables](#environment-variables)
- [Local Development](#local-development)
- [Deploying to Hugging Face Spaces](#deploying-to-hugging-face-spaces)
- [How the Chatbot Understands Questions](#how-the-chatbot-understands-questions)
- [Admin Dashboard](#admin-dashboard)
- [Known Limitations](#known-limitations)

---

## Features

- **Course search** — fuzzy matching with acronym expansion (NLP, DSA, MERN, etc.)
- **Career path recommendations** — detects 11 career goals and maps them to relevant courses
- **Fee & discount display** — shows original price and discounted price when available
- **Module extraction** — parses raw HTML course descriptions to list syllabus topics
- **Instructor profiles** — full details including education, experience, and skills
- **Certificate information** — explains General, White Belt, and Black Belt certificates
- **Session memory** — remembers last course per browser tab for contextual follow-ups
- **Admin dashboard** — view all sessions, recent exchanges, search logs, export CSV
- **PostgreSQL logging** — all Q&A exchanges stored via async background threads (non-blocking)
- **Offline fallback** — uses bundled `info.json` if the live API is unreachable

---

## Tech Stack

| Layer | Technology |
|---|---|
| UI Framework | Gradio |
| Language | Python 3.10+ |
| Fuzzy Matching | RapidFuzz |
| HTML Parsing | BeautifulSoup4 |
| Database | PostgreSQL |
| DB Driver | psycopg2 |
| Concurrency | Python `threading` |
| Deployment | Hugging Face Spaces |
| Data Source | REST API + `info.json` fallback |

---

## Project Structure

```
├── app.py          # Main chatbot logic, intent detection, Gradio UI
├── db.py           # PostgreSQL connection pool, schema, async logging
├── info.json       # Bundled course/instructor data (offline fallback)
└── requirements.txt
```

---

## Full System Workflow

### 1. Startup & Data Loading

When the Space boots, Python executes the top-level code in `app.py` in this order:

```
app.py starts
    │
    ├─► init_db()             ← creates PostgreSQL tables if they don't exist
    │
    └─► load_data()
            │
            ├─► GET https://innovativeskillsbd.com/api/courses/info  (timeout: 12s)
            │       └── success → courses[], instructors[] loaded into RAM
            │
            └─► fallback: read info.json from disk
                    └── courses[], instructors[] loaded into RAM
```

All course and instructor data lives in two global Python lists (`courses`, `instructors`) for the lifetime of the process. No database reads happen during chat — only writes.

---

### 2. Request → Response Pipeline

Every time a user sends a message, the `respond()` function in Gradio calls `chatbot_response()`. Here is the full decision pipeline:

```
User types message
        │
        ▼
detect_intents(message)
  → builds a list: ["fee", "course_details", "general", ...]

detect_career_intent(message)
  → checks CAREER_TRIGGER_PHRASES ("I want to become", "career in", ...)
  → if matched → returns career recommendations immediately

        │  (no career intent)
        ▼

 ┌──────────────────────────────────────────────┐
 │  Priority chain (first match wins):          │
 │                                              │
 │  1. Greeting / Farewell / Thanks             │
 │  2. Course comparison ("Django vs Laravel")  │
 │  3. All instructors list                     │
 │  4. Specific instructor lookup               │
 │  5. All courses list                         │
 │  6. Certificate info                         │
 │  7. Price filter ("under 5000 BDT")          │
 │  8. Course search  ◄── most common path      │
 │  9. Enrollment / contact fallback            │
 │  10. Default help message                    │
 └──────────────────────────────────────────────┘

        │  (course search path)
        ▼

search_course(message)
  │
  ├─► Acronym expansion (ALIASES dict)
  │     "nlp" → "natural language processing"
  │     "dsa" → "data structure algorithm"
  │     "research" → "deep reinforcement learning research"
  │     ... etc
  │
  ├─► RapidFuzz token_sort_ratio  (score ≥ 45)
  ├─► RapidFuzz partial_ratio     (score ≥ 55)
  │     → run on both original query AND expanded query
  │     → take whichever gives higher score
  │
  └─► keyword token overlap fallback
        → removes stop words, counts shared tokens

        │  (course found)
        ▼

Build response based on detected intents:
  "fee"          → show price + discount if available
  "duration"     → show course length
  "modules"      → extract_modules() parses HTML description
  "prerequisites"→ extract_prerequisites() scans description text
  "course_details"│
  "general"      └→ format_course_details() → full card

        │
        ▼
Return response string to Gradio → displayed in chat bubble
```

**Session memory** (`_sessions` dict, keyed by UUID per browser tab) stores `last_course` and `last_instructor` so follow-up questions like *"what about the fee?"* or *"what are its modules?"* resolve without re-searching.

---

### 3. Database Connection & Logging

#### Connection Pool

`db.py` creates a **`ThreadedConnectionPool`** (1–5 connections) on first use:

```
app starts → init_db() → _get_pool()
                │
                ├─► checks env vars: POSTGRES_URL, DATABASE_URL,
                │   NEON_DATABASE_URL, SUPABASE_DB_URL, etc.
                │
                └─► psycopg2 ThreadedConnectionPool(minconn=1, maxconn=5)
                        └── connections reused across all requests
                            (no new TCP handshake per message)
```

#### Async Non-Blocking Logging

Chat logs are written to PostgreSQL **without blocking the UI**:

```
respond() in Gradio
    │
    ├─► chatbot_response()  → reply built (pure Python, no DB)
    │
    ├─► log_message(session_id, "user", message)
    │       └── stores message in _pending dict (RAM only, instant)
    │
    ├─► log_message(session_id, "bot", reply)
    │       └── pops user message from _pending
    │           └── spawns daemon thread → _write_exchange()
    │                   │  (runs in background, UI already updated)
    │                   ├─► INSERT INTO chat_sessions ... ON CONFLICT DO NOTHING
    │                   ├─► INSERT INTO chat_exchanges (user_msg, bot_reply)
    │                   └─► UPDATE chat_sessions SET last_active = NOW()
    │                           (single connection, single transaction)
    │
    └─► returns (updated_history, "") to Gradio instantly
```

#### Database Schema

```sql
chat_sessions
  id          SERIAL PRIMARY KEY
  session_id  TEXT UNIQUE          -- UUID per browser tab
  started_at  TIMESTAMPTZ
  last_active TIMESTAMPTZ

chat_exchanges
  id          SERIAL PRIMARY KEY
  session_id  TEXT → chat_sessions(session_id) ON DELETE CASCADE
  user_msg    TEXT                 -- what the user asked
  bot_reply   TEXT                 -- what the bot replied
  asked_at    TIMESTAMPTZ
```

---

## Architecture Diagram

```
Browser Tab
    │
    │  WebSocket (Gradio)
    ▼
┌─────────────────────────────────┐
│          Gradio Server          │
│  ┌───────────────────────────┐  │
│  │        app.py             │  │
│  │  ┌─────────────────────┐  │  │
│  │  │  chatbot_response() │  │  │     ┌──────────────────────┐
│  │  │  - detect_intents   │  │  │     │  Live API            │
│  │  │  - detect_career    │◄─┼──┼─────│  innovativeskillsbd  │
│  │  │  - search_course    │  │  │     │  .com/api/courses     │
│  │  │    (RapidFuzz)      │  │  │     └──────────────────────┘
│  │  │  - format response  │  │  │
│  │  └─────────────────────┘  │  │     ┌──────────────────────┐
│  │                           │  │     │  info.json (fallback) │
│  │  log_message() ──────────►├──┼─────│  bundled in repo     │
│  └──────────┬────────────────┘  │     └──────────────────────┘
│             │ daemon thread     │
└─────────────┼───────────────────┘
              │
              ▼
┌─────────────────────────────────┐
│          db.py                  │
│  ThreadedConnectionPool (1-5)   │
│  _write_exchange() in thread    │
└──────────────┬──────────────────┘
               │
               ▼
┌──────────────────────────────────┐
│  PostgreSQL (Neon / Supabase /   │
│  Railway or any provider)        │
│                                  │
│  chat_sessions                   │
│  chat_exchanges                  │
└──────────────────────────────────┘
```

---

## Environment Variables

Set these in your Hugging Face Space under **Settings → Variables and Secrets**:

| Variable | Description |
|---|---|
| `POSTGRES_URL` | Full connection string: `postgresql://user:pass@host:5432/dbname` |
| `DATABASE_URL` | Alternative name (also checked automatically) |
| `NEON_DATABASE_URL` | Neon.tech connection string |
| `SUPABASE_DB_URL` | Supabase connection string |

Any one of these is sufficient. The app checks all of them in order and uses the first one found. If none are set, the chatbot still works — it just skips database logging.

> **Tip:** Always append `?sslmode=require` to your connection string when using cloud providers like Neon or Supabase.

---

## Local Development

```bash
# 1. Clone the repo
git clone https://github.com/your-username/your-repo.git
cd your-repo

# 2. Install dependencies
pip install -r requirements.txt

# 3. Set your database URL (optional)
export POSTGRES_URL="postgresql://user:pass@localhost:5432/chatbot"

# 4. Run
python app.py
# → opens at http://localhost:7860
```

**requirements.txt** should include:
```
gradio
rapidfuzz
beautifulsoup4
psycopg2-binary
requests
```

---

## Deploying to Hugging Face Spaces

1. Create a new Space → **Gradio** SDK
2. Push your files (`app.py`, `db.py`, `info.json`, `requirements.txt`)
3. Go to **Settings → Variables and Secrets** → add `POSTGRES_URL`
4. Click **Restart Space**
5. Open the **Admin — Dashboard** tab → click **Check DB Connection** to verify

---

## How the Chatbot Understands Questions

The chatbot uses **no ML model** — everything is rule-based:

| Technique | Used For |
|---|---|
| Keyword lists + regex `\b` | Intent detection (fee, duration, modules, etc.) |
| `CAREER_TRIGGER_PHRASES` list | Career intent detection ("I want to become...") |
| `CAREER_SYNONYMS` dict | Mapping "web dev", "frontend developer" → career category |
| RapidFuzz `token_sort_ratio` | Matching reordered queries to course titles |
| RapidFuzz `partial_ratio` | Matching short queries ("NLP") to long titles |
| `ALIASES` regex dict | Expanding acronyms before fuzzy matching |
| Token overlap scoring | Fallback keyword matching |
| BeautifulSoup HTML parser | Extracting modules and prerequisites from descriptions |
| In-memory `_sessions` dict | Contextual follow-up resolution per browser tab |

---

## Admin Dashboard

The app includes 3 admin tabs (no authentication — restrict access if needed):

| Tab | What it shows |
|---|---|
| **Admin — Dashboard** | Total exchanges, sessions, recent 50 Q&A pairs |
| **Admin — Session Explorer** | Full conversation for any session ID, CSV export |
| **Admin — Search Logs** | Keyword search across all stored messages |

---
