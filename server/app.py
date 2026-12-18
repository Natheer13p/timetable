"""Tiny exams service for the Timetable Android app.

Single Flask worker + SQLite on a Railway volume. No Redis, no PostgreSQL,
no extra services. Endpoints:
    GET    /healthz
    GET    /api/exams?version=...   (public, ETag/304 supported)
    POST   /api/exams               (X-Admin-Pin required)
    DELETE /api/exams/<id>          (X-Admin-Pin required)
"""
import hmac
import json
import os
import re
import sqlite3
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import Flask, g, jsonify, make_response, request

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024  # 2 MB is plenty

# The PWA (GitHub Pages) calls this API from another origin, so allow CORS.
# Admin routes stay protected by X-Admin-Pin (not cookies).
CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, X-Admin-Pin, Authorization, If-None-Match",
    "Access-Control-Max-Age": "86400",
}


@app.before_request
def _cors_preflight():
    if request.method == "OPTIONS":
        resp = make_response("", 204)
        for key, value in CORS_HEADERS.items():
            resp.headers[key] = value
        return resp


@app.after_request
def _cors_headers(resp):
    for key, value in CORS_HEADERS.items():
        resp.headers.setdefault(key, value)
    return resp

DB_PATH = os.environ.get("DB_PATH", os.path.join(os.path.dirname(__file__), "exams.db"))
# رمز الإدارة 612466 — مثبّت بالكود حتى يعمل فوراً بعد النشر مهما كانت قيمة EXAMS_ADMIN_PIN القديمة على Railway
ADMIN_PIN = "612466"
# Iraq is UTC+3 all year (no DST).
IRAQ_TZ = timezone(timedelta(hours=3))
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Simple in-memory brute-force guard (single gunicorn worker).
ADMIN_FAILS = defaultdict(list)
ADMIN_WINDOW_SECONDS = 60.0
ADMIN_MAX_FAILS = 5


def client_ip() -> str:
    fwd = request.headers.get("X-Forwarded-For", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.remote_addr or "?"


def recent_failures(ip: str):
    now = time.time()
    rows = [t for t in ADMIN_FAILS.get(ip, []) if now - t < ADMIN_WINDOW_SECONDS]
    if rows:
        ADMIN_FAILS[ip] = rows
    else:
        ADMIN_FAILS.pop(ip, None)
    return rows


def today_iraq() -> str:
    return datetime.now(IRAQ_TZ).date().isoformat()


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def db() -> sqlite3.Connection:
    conn = getattr(g, "_db", None)
    if conn is None:
        Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(DB_PATH, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000")
        g._db = conn
    return conn


@app.teardown_appcontext
def close_db(_exc=None):
    conn = g.pop("_db", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass


def init_db() -> None:
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=5.0)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS exams (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                class_names TEXT NOT NULL,
                period INTEGER NOT NULL,
                subject TEXT NOT NULL,
                overrides_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS ix_exams_date ON exams(date)")
        conn.commit()
    finally:
        conn.close()


def version_for(conn: sqlite3.Connection, today: str) -> str:
    """Cheap change token for the active (today+) set. No extra table."""
    row = conn.execute(
        "SELECT COUNT(*) AS c, COALESCE(MAX(id), 0) AS m, "
        "COALESCE(MAX(created_at), '') AS t FROM exams WHERE date >= ?",
        (today,),
    ).fetchone()
    raw = f"{row['c']}|{row['m']}|{row['t']}"
    return raw  # short, unique enough; stored/compared as opaque string


def etag_of(version: str) -> str:
    return '"' + version.replace('"', "") + '"'


def json_response(payload, status=200, version=None):
    resp = make_response(json.dumps(payload, ensure_ascii=False), status)
    resp.headers["Content-Type"] = "application/json; charset=utf-8"
    resp.headers["Cache-Control"] = "no-store"
    if version is not None:
        resp.headers["ETag"] = etag_of(version)
    return resp


def row_to_exam(row) -> dict:
    try:
        classes = json.loads(row["class_names"])
    except Exception:
        classes = []
    try:
        overrides = json.loads(row["overrides_json"])
    except Exception:
        overrides = {}
    return {
        "id": row["id"],
        "date": row["date"],
        "class_names": classes,
        "period": row["period"],
        "subject": row["subject"],
        "overrides": overrides,
        "created_at": row["created_at"],
    }


def check_admin():
    """Return None if allowed, otherwise an error response."""
    if not ADMIN_PIN:
        return json_response({"error": "admin pin not configured"}, 503)
    ip = client_ip()
    if len(recent_failures(ip)) >= ADMIN_MAX_FAILS:
        return json_response({"error": "too many attempts, try later"}, 429)
    given = (request.headers.get("X-Admin-Pin") or "").strip()
    auth = request.headers.get("Authorization", "")
    if not given and auth.lower().startswith("bearer "):
        given = auth[7:].strip()
    if not given or not hmac.compare_digest(given, ADMIN_PIN):
        ADMIN_FAILS[ip].append(time.time())
        return json_response({"error": "unauthorized"}, 401)
    ADMIN_FAILS.pop(ip, None)
    return None


@app.get("/healthz")
def healthz():
    return jsonify({"status": "ok"})


@app.post("/api/admin/verify")
def verify_admin():
    """Used by the app/PWA to unlock the exam page before showing it."""
    denied = check_admin()
    if denied is not None:
        return denied
    return json_response({"ok": True})


@app.get("/api/exams")
def list_exams():
    today = today_iraq()
    conn = db()
    # Drop exams whose day already passed so the DB does not grow forever.
    stale = conn.execute(
        "SELECT 1 FROM exams WHERE date < ? LIMIT 1", (today,)
    ).fetchone()
    if stale:
        conn.execute("DELETE FROM exams WHERE date < ?", (today,))
        conn.commit()
    version = version_for(conn, today)
    client_version = (request.args.get("version") or "").strip()
    if_none_match = (request.headers.get("If-None-Match") or "").strip()
    if (client_version and client_version == version) or (
        if_none_match and if_none_match in (etag_of(version), version)
    ):
        resp = make_response("", 304)
        resp.headers["ETag"] = etag_of(version)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    rows = conn.execute(
        "SELECT id, date, class_names, period, subject, overrides_json, created_at "
        "FROM exams WHERE date >= ? ORDER BY date, period, id",
        (today,),
    ).fetchall()
    return json_response(
        {"version": version, "exams": [row_to_exam(r) for r in rows]},
        200,
        version=version,
    )


def _bad(msg):
    return json_response({"error": msg}, 400)


def _clean_exam(data):
    """Validate one exam object. Returns (exam_dict, error_message)."""
    if not isinstance(data, dict):
        return None, "invalid exam"
    date = str(data.get("date") or "").strip()
    if not DATE_RE.match(date):
        return None, "invalid date"
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        return None, "invalid date"

    classes = data.get("class_names")
    if isinstance(classes, str):
        classes = [classes]
    if (
        not isinstance(classes, list)
        or not classes
        or len(classes) > 60
        or any(not isinstance(c, str) or not c.strip() or len(c) > 120 for c in classes)
    ):
        return None, "invalid class_names"
    classes = list(dict.fromkeys(c.strip() for c in classes))

    try:
        period = int(data.get("period"))
    except (TypeError, ValueError):
        return None, "invalid period"
    if period < 1 or period > 12:
        return None, "invalid period"

    subject = str(data.get("subject") or "").strip()
    if not subject or len(subject) > 120:
        return None, "invalid subject"

    overrides = data.get("overrides")
    if overrides is None:
        overrides = {}
    if not isinstance(overrides, dict):
        return None, "invalid overrides"
    overrides_text = json.dumps(overrides, ensure_ascii=False, separators=(",", ":"))
    if len(overrides_text.encode("utf-8")) > 1_500_000:
        return None, "overrides too large"

    return {
        "date": date,
        "class_names": classes,
        "period": period,
        "subject": subject,
        "overrides": overrides,
        "overrides_text": overrides_text,
        "classes_text": json.dumps(classes, ensure_ascii=False),
    }, None


@app.post("/api/exams")
def create_exam():
    """Create one exam, or a batch of up to 3 exams atomically.

    Body: a single exam object, or {"exams": [exam, exam, ...]}.
    """
    denied = check_admin()
    if denied is not None:
        return denied
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _bad("invalid json")

    items = data.get("exams")
    if items is None:
        items = [data]
    if not isinstance(items, list) or not items:
        return _bad("invalid exams")
    if len(items) > 3:
        return _bad("too many exams (max 3)")

    seen_classes = set()
    cleaned = []
    for item in items:
        exam, err = _clean_exam(item)
        if err:
            return _bad(err)
        for cls in exam["class_names"]:
            if cls in seen_classes:
                return _bad("class appears in more than one exam: " + cls)
            seen_classes.add(cls)
        cleaned.append(exam)

    created = now_iso()
    conn = db()
    try:
        for exam in cleaned:
            cur = conn.execute(
                "INSERT INTO exams (date, class_names, period, subject, overrides_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    exam["date"],
                    exam["classes_text"],
                    exam["period"],
                    exam["subject"],
                    exam["overrides_text"],
                    created,
                ),
            )
            exam["id"] = cur.lastrowid
            exam["created_at"] = created
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    version = version_for(conn, today_iraq())
    exams = []
    for exam in cleaned:
        exams.append(
            {
                "id": exam["id"],
                "date": exam["date"],
                "class_names": exam["class_names"],
                "period": exam["period"],
                "subject": exam["subject"],
                "overrides": exam["overrides"],
                "created_at": exam["created_at"],
            }
        )
    payload = {"version": version, "exams": exams}
    if len(exams) == 1:
        payload["exam"] = exams[0]
    return json_response(payload, 201, version=version)


@app.delete("/api/exams/<int:exam_id>")
def delete_exam(exam_id: int):
    denied = check_admin()
    if denied is not None:
        return denied
    conn = db()
    cur = conn.execute("DELETE FROM exams WHERE id = ?", (exam_id,))
    conn.commit()
    if cur.rowcount == 0:
        return json_response({"error": "not found"}, 404)
    version = version_for(conn, today_iraq())
    return json_response({"ok": True, "id": exam_id, "version": version}, 200, version=version)


@app.errorhandler(413)
def too_large(_e):
    return json_response({"error": "payload too large"}, 413)


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
