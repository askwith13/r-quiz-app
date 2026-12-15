"""Score storage and leaderboard.

Scores go to a Supabase (PostgreSQL) table through its REST API (PostgREST), using only
`requests`. If Supabase is not configured, scores are appended to a local scores.csv so the
app still works (useful when testing on your own computer).

Secrets (Streamlit -> App settings -> Secrets, or .streamlit/secrets.toml locally):

    [supabase]
    url = "https://YOUR-PROJECT-REF.supabase.co"
    key = "YOUR-ANON-OR-PUBLISHABLE-KEY"

The key is only ever used on the server side. Use the anon/publishable key, NOT service_role:
the database policies in supabase/schema.sql allow that key to insert scores and read the
leaderboard function, and nothing else.
"""
import csv
import datetime as dt
from pathlib import Path

import requests

FIELDS = ["timestamp", "name", "score", "total", "percent", "answers", "quiz_version"]
LOCAL_PATH = Path(__file__).with_name("scores.csv")
TIMEOUT = 10


def make_row(name, score, total, answers, quiz_version):
    """answers: list of chosen letters (or None for blank) in the order shown."""
    return {
        "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
        "name": (name or "").strip()[:40] or "anonymous",
        "score": int(score),
        "total": int(total),
        "percent": round(100 * score / total, 1) if total else 0,
        "answers": "".join(a or "-" for a in answers),
        "quiz_version": quiz_version,
    }


def save_local(row, path=LOCAL_PATH):
    new = not Path(path).exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)


def supabase_config(secrets):
    """Return (url, key) if configured, else None."""
    try:
        sb = secrets["supabase"]
        url, key = str(sb["url"]).rstrip("/"), str(sb["key"])
        if url.startswith("http") and key:
            return url, key
    except Exception:
        pass
    return None


def _headers(key):
    return {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def save_supabase(row, cfg, http=requests):
    """Insert one score row. Returns (ok, message). Never raises."""
    url, key = cfg
    payload = {
        "player_name": row["name"],
        "score": row["score"],
        "total": row["total"],
        "answers": row["answers"][:600],
        "quiz_version": row["quiz_version"],
    }
    try:
        r = http.post(f"{url}/rest/v1/quiz_scores", json=payload,
                      headers={**_headers(key), "Prefer": "return=minimal"}, timeout=TIMEOUT)
        if r.status_code in (200, 201, 204):
            return True, "Score saved."
        return False, f"Could not save your score (database said {r.status_code})."
    except Exception as exc:
        return False, f"Could not save your score ({type(exc).__name__})."


def fetch_leaderboard(cfg, period="week", limit=10, http=requests):
    """Return a list of dicts (rank, player_name, percent, score, total, achieved_on, attempts), or None on failure."""
    url, key = cfg
    try:
        r = http.post(f"{url}/rest/v1/rpc/get_leaderboard", json={"period": period, "lim": limit},
                      headers=_headers(key), timeout=TIMEOUT)
        if r.status_code == 200:
            return r.json()
    except Exception:
        pass
    return None
