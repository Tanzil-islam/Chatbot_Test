"""
db.py — PostgreSQL chat log for Innovative Skills BD Chatbot
-------------------------------------------------------------
OPTIMISED VERSION:
  • Uses psycopg2 connection pool (ThreadedConnectionPool)
  • DB writes happen in a background thread — zero UI blocking
  • One connection, one transaction per Q&A pair (was 2 round-trips)
  • Graceful no-op when DB is unavailable

DATABASE SCHEMA
───────────────
  chat_sessions          (one row per browser tab / UUID)
  chat_exchanges         (one row = one complete Q&A turn)

ENVIRONMENT VARIABLES (set as HF Secrets)
──────────────────────────────────────────
  POSTGRES_URL   full DSN  e.g. postgresql://user:pass@host:5432/dbname
  — OR individual vars —
  PGHOST / PGPORT / PGUSER / PGPASSWORD / PGDATABASE
"""

import os
import threading
import psycopg2
import psycopg2.extras
from psycopg2 import pool as pg_pool

# ── DSN resolution ────────────────────────────────────────────────────────────

_DSN_CANDIDATES = [
    "POSTGRES_URL",
    "DATABASE_URL",
    "POSTGRESQL_URL",
    "DB_URL",
    "NEON_DATABASE_URL",
    "SUPABASE_DB_URL",
]

def _get_dsn() -> str:
    for key in _DSN_CANDIDATES:
        val = os.environ.get(key, "").strip()
        if val:
            return val
    return ""

def _which_dsn_key() -> str:
    for key in _DSN_CANDIDATES:
        if os.environ.get(key, "").strip():
            return key
    return "none"

def _safe_db_label() -> str:
    dsn = _get_dsn()
    if not dsn:
        return "⚠️  No DB URL found in env vars"
    return dsn.split("@")[-1] if "@" in dsn else dsn

DB_PATH = _safe_db_label()

# ── Connection pool (created once at startup) ─────────────────────────────────

_pool: pg_pool.ThreadedConnectionPool | None = None
_pool_lock = threading.Lock()


def _get_pool() -> pg_pool.ThreadedConnectionPool | None:
    """
    Return the shared connection pool, creating it on first call.
    Returns None if no DB credentials are configured.
    """
    global _pool
    if _pool is not None:
        return _pool
    with _pool_lock:
        if _pool is not None:          # double-checked locking
            return _pool
        dsn = _get_dsn()
        try:
            if dsn:
                _pool = pg_pool.ThreadedConnectionPool(
                    minconn=1, maxconn=5,
                    dsn=dsn,
                    cursor_factory=psycopg2.extras.RealDictCursor,
                )
            else:
                _pool = pg_pool.ThreadedConnectionPool(
                    minconn=1, maxconn=5,
                    host     = os.environ.get("PGHOST",     "localhost"),
                    port     = int(os.environ.get("PGPORT", "5432")),
                    user     = os.environ.get("PGUSER",     "postgres"),
                    password = os.environ.get("PGPASSWORD", ""),
                    dbname   = os.environ.get("PGDATABASE", "chatbot"),
                    cursor_factory=psycopg2.extras.RealDictCursor,
                )
            print(f"✅ PostgreSQL connection pool created → {_safe_db_label()}")
        except Exception as e:
            print(f"⚠️  Could not create connection pool: {e}")
            _pool = None
    return _pool


def _get_conn():
    """Borrow a connection from the pool."""
    p = _get_pool()
    if p is None:
        raise RuntimeError("No DB pool available")
    conn = p.getconn()
    conn.autocommit = False
    return conn


def _put_conn(conn, discard: bool = False):
    """Return a connection to the pool."""
    p = _get_pool()
    if p is not None:
        p.putconn(conn, close=discard)


# ── Diagnostics ───────────────────────────────────────────────────────────────

def check_connection() -> tuple:
    found_keys = [k for k in _DSN_CANDIDATES if os.environ.get(k, "").strip()]
    pg_keys    = {k: v for k, v in os.environ.items()
                  if k.startswith("PG") and v.strip()}
    dsn = _get_dsn()

    if not dsn and not pg_keys:
        candidates_list = "\n".join(f"  - `{k}`" for k in _DSN_CANDIDATES)
        return False, (
            "❌ **No database credentials found in environment variables.**\n\n"
            "**Step 1** — Go to your HF Space:\n"
            "`Settings` → `Variables and Secrets` → `New Secret`\n\n"
            "**Step 2** — Add your connection string:\n"
            "| Name | Value |\n"
            "|------|-------|\n"
            "| `POSTGRES_URL` | `postgresql://user:pass@host:5432/dbname` |\n\n"
            "**Step 3** — Click **Restart Space** (top of Settings page)\n\n"
            "---\n"
            f"_Checked for these variable names:_\n{candidates_list}"
        )

    try:
        conn = _get_conn()
        cur  = conn.cursor()
        cur.execute("SELECT version()")
        ver  = cur.fetchone()["version"]
        cur.execute(
            "SELECT COUNT(*) AS n FROM information_schema.tables "
            "WHERE table_name IN ('chat_sessions','chat_exchanges')"
        )
        tbl_count = cur.fetchone()["n"]
        _put_conn(conn)

        key_used  = _which_dsn_key() if dsn else "PG* vars"
        tables_ok = (
            "✅ Tables exist"
            if tbl_count == 2
            else "⚠️  Tables not yet created (will be created on next restart)"
        )
        return True, (
            f"✅ **Connected successfully!**\n\n"
            f"- **Env var used:** `{key_used}`\n"
            f"- **Host:** `{_safe_db_label()}`\n"
            f"- **PostgreSQL:** {ver[:70]}\n"
            f"- **Tables:** {tables_ok}\n\n"
            "Now send a message in the Chatbot tab, then click **Refresh Stats**."
        )

    except Exception as e:
        key_used = _which_dsn_key() if found_keys else ("PG* vars" if pg_keys else "none found")
        return False, (
            f"❌ **Connection failed**\n\n"
            f"**Error:** `{type(e).__name__}: {e}`\n\n"
            f"**Env var used:** `{key_used}`\n"
            f"**Host shown:** `{_safe_db_label()}`\n\n"
            "**Common fixes:**\n"
            "- Add `?sslmode=require` to the end of your URL\n"
            "- Make sure the Space was **restarted** after adding the secret\n"
            "- Confirm the URL is correct in your provider dashboard\n"
            "- Check the Space **Logs** tab for the full traceback"
        )


# ── Schema ────────────────────────────────────────────────────────────────────

_DDL = [
    """
    CREATE TABLE IF NOT EXISTS chat_sessions (
        id          SERIAL      PRIMARY KEY,
        session_id  TEXT        UNIQUE NOT NULL,
        started_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        last_active TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_sess_sid    ON chat_sessions(session_id);",
    "CREATE INDEX IF NOT EXISTS idx_sess_active ON chat_sessions(last_active DESC);",
    """
    CREATE TABLE IF NOT EXISTS chat_exchanges (
        id          SERIAL      PRIMARY KEY,
        session_id  TEXT        NOT NULL
                    REFERENCES  chat_sessions(session_id) ON DELETE CASCADE,
        user_msg    TEXT        NOT NULL,
        bot_reply   TEXT        NOT NULL,
        asked_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_exc_sid   ON chat_exchanges(session_id);",
    "CREATE INDEX IF NOT EXISTS idx_exc_asked ON chat_exchanges(asked_at DESC);",
]


def init_db() -> None:
    """Create tables & indexes. Safe to call every startup."""
    ok, msg = check_connection()
    if not ok:
        print(f"⚠️  DB init skipped — {msg}")
        return
    conn = discard = None
    try:
        conn = _get_conn()
        cur  = conn.cursor()
        for stmt in _DDL:
            cur.execute(stmt)
        conn.commit()
        _put_conn(conn)
        print(f"✅ PostgreSQL chat log ready → {_safe_db_label()}")
    except Exception as e:
        print(f"⚠️  DB init failed: {e}")
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
            _put_conn(conn, discard=True)


# ── Background writer ─────────────────────────────────────────────────────────
# app.py calls log_message("user", ...) then log_message("bot", ...).
# We buffer the user message and fire a single background thread after the
# bot message arrives — the UI is never blocked waiting for the DB.

_pending: dict = {}          # session_id → user_msg


def _write_exchange(session_id: str, user_msg: str, bot_reply: str) -> None:
    """
    Runs in a daemon thread.
    One connection, one transaction:
      1. Upsert the session row
      2. Insert the exchange row
      3. Update last_active
    """
    conn = None
    try:
        conn = _get_conn()
        cur  = conn.cursor()

        # 1. Ensure session exists
        cur.execute(
            """
            INSERT INTO chat_sessions (session_id)
            VALUES (%s)
            ON CONFLICT (session_id) DO NOTHING
            """,
            (session_id,),
        )

        # 2. Log the Q&A pair
        cur.execute(
            """
            INSERT INTO chat_exchanges (session_id, user_msg, bot_reply)
            VALUES (%s, %s, %s)
            """,
            (session_id, user_msg, bot_reply),
        )

        # 3. Touch last_active
        cur.execute(
            "UPDATE chat_sessions SET last_active = NOW() WHERE session_id = %s",
            (session_id,),
        )

        conn.commit()
        _put_conn(conn)

    except Exception as e:
        print(f"⚠️  _write_exchange failed: {type(e).__name__}: {e}")
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
            _put_conn(conn, discard=True)


def log_message(session_id: str, role: str, content: str) -> None:
    """
    Public API — called by app.py respond():
        log_message(session_id, "user", user_text)   ← called first
        log_message(session_id, "bot",  bot_reply)   ← called second

    'user' call: buffer message in RAM (no DB hit, no delay).
    'bot'  call: spawn daemon thread to write both to DB.
                 Returns immediately → UI updates instantly.
    """
    if role == "user":
        _pending[session_id] = content

    elif role == "bot":
        user_msg = _pending.pop(session_id, "")
        # Fire-and-forget background write — does NOT block the UI
        t = threading.Thread(
            target=_write_exchange,
            args=(session_id, user_msg, content),
            daemon=True,
        )
        t.start()


# ── Read helpers ──────────────────────────────────────────────────────────────

def get_all_sessions() -> list:
    try:
        conn = _get_conn()
        cur  = conn.cursor()
        cur.execute("""
            SELECT
                s.session_id,
                COUNT(e.id)                                      AS message_count,
                TO_CHAR(s.started_at,  'YYYY-MM-DD HH24:MI:SS') AS first_seen,
                TO_CHAR(s.last_active, 'YYYY-MM-DD HH24:MI:SS') AS last_seen
            FROM      chat_sessions  s
            LEFT JOIN chat_exchanges e USING (session_id)
            GROUP BY  s.session_id, s.started_at, s.last_active
            ORDER BY  s.last_active DESC
        """)
        rows = cur.fetchall()
        _put_conn(conn)
        return [dict(r) for r in rows]
    except Exception as e:
        print(f"⚠️  get_all_sessions failed: {e}")
        return []


def get_session_logs(session_id: str) -> list:
    try:
        conn = _get_conn()
        cur  = conn.cursor()
        cur.execute(
            """
            SELECT
                TO_CHAR(asked_at, 'YYYY-MM-DD HH24:MI:SS') AS timestamp,
                user_msg,
                bot_reply
            FROM  chat_exchanges
            WHERE session_id = %s
            ORDER BY id ASC
            """,
            (session_id,),
        )
        rows = cur.fetchall()
        _put_conn(conn)
        return [dict(r) for r in rows]
    except Exception as e:
        print(f"⚠️  get_session_logs failed: {e}")
        return []


def get_recent_logs(limit: int = 200) -> list:
    try:
        conn = _get_conn()
        cur  = conn.cursor()
        cur.execute(
            """
            SELECT
                TO_CHAR(asked_at, 'YYYY-MM-DD HH24:MI:SS') AS timestamp,
                session_id,
                user_msg,
                bot_reply
            FROM  chat_exchanges
            ORDER BY id DESC
            LIMIT %s
            """,
            (limit,),
        )
        rows = cur.fetchall()
        _put_conn(conn)
        return [dict(r) for r in rows]
    except Exception as e:
        print(f"⚠️  get_recent_logs failed: {e}")
        return []


def get_stats() -> dict:
    try:
        conn = _get_conn()
        cur  = conn.cursor()
        cur.execute("SELECT COUNT(*) AS n FROM chat_exchanges")
        total_exchanges = cur.fetchone()["n"]
        cur.execute("SELECT COUNT(*) AS n FROM chat_sessions")
        total_sessions = cur.fetchone()["n"]
        cur.execute(
            "SELECT TO_CHAR(MIN(started_at),'YYYY-MM-DD HH24:MI:SS') AS t FROM chat_sessions"
        )
        first_ever = cur.fetchone()["t"]
        _put_conn(conn)
        return {
            "total_messages": total_exchanges,
            "total_sessions": total_sessions,
            "user_messages":  total_exchanges,
            "first_message":  first_ever or "—",
        }
    except Exception as e:
        print(f"⚠️  get_stats failed: {e}")
        return {"total_messages": 0, "total_sessions": 0, "user_messages": 0, "first_message": "—"}


def search_logs(keyword: str, limit: int = 100) -> list:
    try:
        conn = _get_conn()
        cur  = conn.cursor()
        pattern = f"%{keyword}%"
        cur.execute(
            """
            SELECT
                TO_CHAR(asked_at, 'YYYY-MM-DD HH24:MI:SS') AS timestamp,
                session_id,
                user_msg,
                bot_reply
            FROM  chat_exchanges
            WHERE LOWER(user_msg)  LIKE LOWER(%s)
               OR LOWER(bot_reply) LIKE LOWER(%s)
            ORDER BY id DESC
            LIMIT %s
            """,
            (pattern, pattern, limit),
        )
        rows = cur.fetchall()
        _put_conn(conn)
        return [dict(r) for r in rows]
    except Exception as e:
        print(f"⚠️  search_logs failed: {e}")
        return []


def export_session_csv(session_id: str) -> str:
    logs = get_session_logs(session_id)
    if not logs:
        return "timestamp,user_question,bot_reply\n"

    def esc(s: str) -> str:
        return '"' + str(s).replace('"', '""') + '"'

    lines = ["timestamp,user_question,bot_reply"]
    for row in logs:
        lines.append(
            f"{esc(row['timestamp'])},{esc(row['user_msg'])},{esc(row['bot_reply'])}"
        )
    return "\n".join(lines)