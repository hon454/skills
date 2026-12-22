"""나에게 온 보고를 읽고 처리한다.

  inbox.py                          확인하지 않은 보고
  inbox.py ack 3                    근거를 확인했다. 작업자의 done이면 작업이 끝난다
  inbox.py ack 3 --reject 이유       받아들이지 않는다. 작업은 다시 진행 중이 된다
  inbox.py watch [--session ID]     새 보고가 오면 한 줄씩 출력한다. Monitor로 실행한다
"""
import argparse
import time

import cli
import db
import store

POLL_SECONDS = 2
WATCH_SECONDS = 29 * 60  # Monitor의 상한은 30분이다


def pending(con, me):
    rows = con.execute("SELECT * FROM reports WHERE recipient=? AND acked IS NULL ORDER BY id", (me["name"],))
    return [{**dict(r), "request": db.rid(r["request"]), "task": r["task"] and db.tid(r["task"])} for r in rows]


def ack(con, me, n, reject):
    r = db.get(con, "reports", n, f"보고 {n}")
    if r["recipient"] != me["name"]:
        raise store.CosError(f"{r['recipient']}에게 온 보고다.")
    if r["acked"]:
        raise store.CosError("이미 처리한 보고다.")
    con.execute("UPDATE reports SET acked=? WHERE id=?", (db.now(), n))
    state = None
    if r["task"]:
        t = db.get(con, "tasks", r["task"], db.tid(r["task"]))
        state = t["state"]
        if r["state"] == "done" and state == "reported":
            state = "working" if reject else "done"
            con.execute("UPDATE tasks SET state=?, updated=? WHERE id=?", (state, db.now(), t["id"]))
    db.event(con, r["request"], me["name"], "reject" if reject else "ack", reject or f"보고 {n}", r["task"])
    return {"report": n, "rejected": bool(reject), "task_state": state}


def watch(session, seconds):
    with db.open_db() as con:
        me = db.whoami(con)
    last, touched, seen, end = 0, 0, None, time.monotonic() + seconds
    while time.monotonic() < end:
        if session and time.monotonic() - touched > 30:
            if not store.touch_lock(session):
                print("chief.lock이 이 세션의 것이 아니다. 감시를 멈춘다.", flush=True)
                return
            touched = time.monotonic()
        try:
            size = store.inbox_path().stat().st_size
        except FileNotFoundError:
            size = 0
        fresh = []
        if size != seen:  # 처음 한 번은 밀린 보고도 읽는다
            seen = size
            with db.open_db() as con:
                fresh = [r for r in pending(con, me) if r["id"] > last]
        for r in fresh:
            last = r["id"]
            body = " ".join(r["body"].split())
            print(f"보고 {r['id']} | {r['sender']} | {r['task'] or r['request']} | {r['state']} | {body[:300]}", flush=True)
        time.sleep(POLL_SECONDS)
    print("감시 시간이 끝났다. inbox.py watch를 다시 건다.", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", nargs="?", choices=["list", "ack", "watch"], default="list")
    p.add_argument("id", nargs="?", type=int)
    p.add_argument("--reject")
    p.add_argument("--session")
    p.add_argument("--seconds", type=int, default=WATCH_SECONDS)
    a = p.parse_args()
    if a.command == "watch":
        return watch(a.session, a.seconds)
    if a.command == "ack" and a.id is None:
        p.error("ack에는 보고 번호가 필요하다")
    with db.open_db() as con:
        me = db.whoami(con)
        return ack(con, me, a.id, a.reject) if a.command == "ack" else pending(con, me)


if __name__ == "__main__":
    cli.run(main)
