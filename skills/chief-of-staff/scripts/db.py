"""tracker.db. 요청, 작업, 세션, 보고의 유일한 원본."""
import contextlib
import hashlib
import hmac
import os
import re
import sqlite3
from datetime import datetime, timezone

import store

STAGES = ("intent", "spec", "build", "merge", "verify", "done")
APPROVAL = {"intent", "spec", "verify"}  # 이 단계를 떠나려면 사용자의 말이 필요하다
TASK_OPEN = ("queued", "working", "waiting", "needs_user", "reported")
REPORT_STATES = ("working", "waiting", "needs_user", "done", "failed")

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests(
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, text TEXT NOT NULL,
  size TEXT NOT NULL CHECK(size IN ('small','large')), stage TEXT NOT NULL,
  lead TEXT, question TEXT, created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tasks(
  id INTEGER PRIMARY KEY, request INTEGER NOT NULL REFERENCES requests(id), title TEXT NOT NULL,
  repo TEXT NOT NULL, lead TEXT NOT NULL, worker TEXT, branch TEXT, workdir TEXT,
  state TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(
  name TEXT PRIMARY KEY, role TEXT NOT NULL CHECK(role IN ('lead','worker')), task INTEGER REFERENCES tasks(id),
  pane TEXT, tab TEXT, proof TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('starting','live','stopped')), created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reports(
  id INTEGER PRIMARY KEY, sender TEXT NOT NULL, recipient TEXT NOT NULL,
  request INTEGER NOT NULL REFERENCES requests(id), task INTEGER REFERENCES tasks(id),
  state TEXT NOT NULL, body TEXT NOT NULL, evidence TEXT, created TEXT NOT NULL, acked TEXT);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY, request INTEGER NOT NULL REFERENCES requests(id), task INTEGER,
  actor TEXT NOT NULL, kind TEXT NOT NULL, detail TEXT NOT NULL, created TEXT NOT NULL);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextlib.contextmanager
def open_db():
    """쓰기를 한 묶음으로 처리한다. 예외가 나면 모두 되돌린다."""
    store.home().mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(store.home() / "tracker.db", timeout=15, isolation_level=None)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA foreign_keys=ON")
        if con.execute("PRAGMA user_version").fetchone()[0] == 0:
            con.executescript("BEGIN IMMEDIATE;" + SCHEMA + "PRAGMA user_version=1; COMMIT;")
        con.execute("BEGIN IMMEDIATE")
        try:
            yield con
        except BaseException:
            con.execute("ROLLBACK")
            raise
        con.execute("COMMIT")
    finally:
        con.close()


def rid(n):
    return f"R-{n:04d}"


def tid(n):
    return f"T-{n:04d}"


def parse(text, letter):
    m = re.fullmatch(rf"(?:{letter}-)?0*(\d+)", text, re.I)
    if not m:
        raise store.CosError(f"번호 형식이 아니다: {text} (예: {letter}-0001)")
    return int(m[1])


def get(con, table, n, label):
    row = con.execute(f"SELECT * FROM {table} WHERE id=?", (n,)).fetchone()
    if row is None:
        raise store.CosError(f"{label}이(가) 없다.")
    return row


def request(con, text):
    n = parse(text, "R")
    return get(con, "requests", n, rid(n))


def task(con, text):
    n = parse(text, "T")
    return get(con, "tasks", n, tid(n))


def event(con, req, actor, kind, detail, task_id=None):
    con.execute("INSERT INTO events(request,task,actor,kind,detail,created) VALUES(?,?,?,?,?,?)",
                (req, task_id, actor, kind, detail, now()))


def hashed(proof):
    return hashlib.sha256(proof.encode()).hexdigest()


def whoami(con):
    """이 명령을 부른 세션. 리드와 작업자는 탭에 심은 값으로 증명하고, 값이 없으면 chief다."""
    name = os.environ.get("COS_SESSION")
    if not name:
        return {"name": "chief", "role": "chief", "task": None}
    row = con.execute("SELECT * FROM sessions WHERE name=?", (name,)).fetchone()
    if row is None or not hmac.compare_digest(row["proof"], hashed(os.environ.get("COS_PROOF", ""))):
        raise store.CosError(f"등록되지 않은 세션이다: {name}")
    if row["status"] == "stopped":
        raise store.CosError(f"{name}은(는) 중지된 세션이다. 이 일은 더 하지 않는다.")
    return dict(row)


def need(me, *roles):
    if me["role"] not in roles:
        raise store.CosError(f"{me['name']}({me['role']})은(는) 할 수 없는 명령이다.")


def task_dir(n):
    return store.home() / "tasks" / tid(n)
