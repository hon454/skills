"""요청과 작업을 기록한다. 내용 인자에 -를 주면 표준 입력에서 읽는다.

  track.py new --title 제목 --text 원문 --size small|large
  track.py ask R-1 --question 질문          사용자에게 물을 것을 남긴다
  track.py answer R-1 --text 답             사용자의 답을 원문대로 남긴다
  track.py stage R-1 spec [--approved 사용자의 말] [--evidence 근거] [--reason 되돌리는 이유]
  track.py drop R-1 --reason 이유
  track.py task R-1 --repo 경로 --title 제목 리드가 작업을 만든다
  track.py list [--all] | show R-1
"""
import argparse
from pathlib import Path

import cli
import db
import store


def new(con, me, a):
    db.need(me, "chief")
    stage = "intent" if a.size == "large" else "build"
    cur = con.execute("INSERT INTO requests(title,text,size,stage,created,updated) VALUES(?,?,?,?,?,?)",
                      (a.title, cli.text(a.text), a.size, stage, db.now(), db.now()))
    db.event(con, cur.lastrowid, me["name"], "new", stage)
    return view(con, cur.lastrowid)


def update(con, n, **fields):
    sets = ",".join(f"{k}=?" for k in fields)
    con.execute(f"UPDATE requests SET {sets}, updated=? WHERE id=?", (*fields.values(), db.now(), n))


def ask(con, me, a):
    db.need(me, "chief")
    r = db.request(con, a.id)
    if r["question"]:
        raise store.CosError(f"먼저 답을 받을 질문이 있다: {r['question']}")
    q = cli.text(a.question)
    update(con, r["id"], question=q)
    db.event(con, r["id"], me["name"], "ask", q)
    return view(con, r["id"])


def answer(con, me, a):
    db.need(me, "chief")
    r = db.request(con, a.id)
    if not r["question"]:
        raise store.CosError("열린 질문이 없다.")
    body = cli.text(a.text)
    update(con, r["id"], question=None)
    db.event(con, r["id"], "user", "answer", f"{r['question']}\n→ {body}")
    return {**view(con, r["id"]), "tell": r["lead"] and f"{r['lead']}에게 dispatch.py tell로 답을 전한다"}


def stage(con, me, a):
    db.need(me, "chief")
    r = db.request(con, a.id)
    if r["stage"] in ("done", "dropped"):
        raise store.CosError(f"이미 끝난 요청이다({r['stage']}).")
    here, there = db.STAGES.index(r["stage"]), db.STAGES.index(a.stage)
    if there <= here:
        if not a.reason:
            raise store.CosError("앞 단계로 되돌리려면 --reason이 필요하다.")
    else:
        if there != here + 1:
            raise store.CosError(f"{r['stage']} 다음은 {db.STAGES[here + 1]}이다. 건너뛰지 않는다.")
        if r["question"]:
            raise store.CosError(f"사용자의 답을 기다리는 질문이 있다: {r['question']}")
        if r["stage"] in db.APPROVAL and not a.approved:
            raise store.CosError(f"{r['stage']} 단계는 사용자가 확인해야 넘어간다. --approved에 사용자의 말을 그대로 넣는다.")
        if a.stage in ("merge", "done") and not a.evidence:
            raise store.CosError("직접 확인한 근거를 --evidence에 넣는다(명령과 종료 코드, PR 주소 등).")
        left = [db.tid(t["id"]) for t in con.execute("SELECT id,state FROM tasks WHERE request=?", (r["id"],))
                if t["state"] in db.TASK_OPEN]
        if a.stage in ("merge", "done") and left:
            raise store.CosError(f"끝나지 않은 작업이 있다: {', '.join(left)}")
    update(con, r["id"], stage=a.stage)
    detail = "\n".join(f"{k}: {v}" for k, v in (("승인", a.approved), ("근거", a.evidence), ("이유", a.reason)) if v)
    db.event(con, r["id"], me["name"], "stage", f"{r['stage']} → {a.stage}\n{detail}".strip())
    return view(con, r["id"])


def drop(con, me, a):
    db.need(me, "chief")
    r = db.request(con, a.id)
    live = con.execute("SELECT s.name FROM sessions s JOIN tasks t ON s.task=t.id WHERE t.request=? AND s.status!='stopped'",
                       (r["id"],)).fetchall()
    if live:
        raise store.CosError(f"먼저 작업자를 멈춘다: {', '.join(x['name'] for x in live)}")
    con.execute("UPDATE tasks SET state='stopped', updated=? WHERE request=? AND state NOT IN ('done','failed')",
                (db.now(), r["id"]))
    update(con, r["id"], stage="dropped", question=None)
    db.event(con, r["id"], me["name"], "drop", a.reason)
    return view(con, r["id"])


def task(con, me, a):
    db.need(me, "lead")
    r = db.request(con, a.id)
    if r["lead"] != me["name"]:
        raise store.CosError(f"{db.rid(r['id'])}은(는) {me['name']}에게 배정되지 않았다.")
    if r["stage"] not in ("spec", "build", "verify"):
        raise store.CosError(f"{r['stage']} 단계에서는 작업을 만들지 않는다.")
    repo = Path(a.repo).expanduser().resolve()
    if not repo.is_dir():
        raise store.CosError(f"폴더가 없다: {repo}")
    cur = con.execute("INSERT INTO tasks(request,title,repo,lead,state,created,updated) VALUES(?,?,?,?,'queued',?,?)",
                      (r["id"], a.title, str(repo), me["name"], db.now(), db.now()))
    folder = db.task_dir(cur.lastrowid)
    folder.mkdir(parents=True, exist_ok=True)
    db.event(con, r["id"], me["name"], "task", a.title, cur.lastrowid)
    return {"task": db.tid(cur.lastrowid), "brief": str(folder / "brief.md")}


def view(con, n, full=False):
    r = dict(db.get(con, "requests", n, db.rid(n)))
    r["id"] = db.rid(n)
    r["tasks"] = [{**dict(t), "id": db.tid(t["id"]), "request": r["id"]}
                  for t in con.execute("SELECT * FROM tasks WHERE request=? ORDER BY id", (n,))]
    if full:
        r["events"] = [dict(e) for e in con.execute(
            "SELECT created,actor,kind,detail,task FROM events WHERE request=? ORDER BY id", (n,))]
    return r


def show(con, me, a):
    return view(con, db.request(con, a.id)["id"], full=True)


def listing(con, me, a):
    where = "" if a.all else "WHERE stage NOT IN ('done','dropped')"
    return [{"id": db.rid(r["id"]), "title": r["title"], "stage": r["stage"], "lead": r["lead"], "question": r["question"]}
            for r in con.execute(f"SELECT * FROM requests {where} ORDER BY question IS NULL, id")]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(required=True)

    def add(name, fn, *args, id=True):
        s = sub.add_parser(name)
        s.set_defaults(fn=fn)
        if id:
            s.add_argument("id")
        for flag, kw in args:
            s.add_argument(flag, **kw)

    req = {"required": True}
    add("new", new, ("--title", req), ("--text", req), ("--size", {**req, "choices": ["small", "large"]}), id=False)
    add("ask", ask, ("--question", req))
    add("answer", answer, ("--text", req))
    add("stage", stage, ("stage", {"choices": db.STAGES}), ("--approved", {}), ("--evidence", {}), ("--reason", {}))
    add("drop", drop, ("--reason", req))
    add("task", task, ("--repo", req), ("--title", req))
    add("show", show)
    add("list", listing, ("--all", {"action": "store_true"}), id=False)
    a = p.parse_args()
    with db.open_db() as con:
        return a.fn(con, db.whoami(con), a)


if __name__ == "__main__":
    cli.run(main)
