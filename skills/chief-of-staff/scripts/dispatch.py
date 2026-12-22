"""리드와 작업자를 herdr 탭에서 띄우고 지시를 전한다.

  chief-of-staff:
    dispatch.py lead [--cwd 폴더] [--approved 사용자의 말]   리드를 띄운다. 둘째부터는 사용자의 승인이 필요하다
    dispatch.py assign R-1 --lead lead-1                요청을 리드에게 맡긴다
  리드:
    dispatch.py worker T-1 [--in-place]                 brief.md를 다 쓴 작업에 작업자를 띄운다
  둘 다:
    dispatch.py tell 이름 --text 내용                   아래 세션에 말을 전한다. -는 표준 입력
    dispatch.py screen 이름                             화면을 읽는다
    dispatch.py stop 이름                               탭을 닫는다. 작업 폴더와 브랜치는 남긴다
    dispatch.py list

폴더 신뢰 확인에서 멈추면 사용자가 그 탭에서 직접 답한 뒤 같은 명령을 다시 실행한다.
"""
import argparse
import os
import secrets
import subprocess
from pathlib import Path

import cli
import db
import herdr
import store

SKILL = Path(__file__).resolve().parent.parent


def git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise store.CosError(f"git {args[0]}: {r.stderr.strip()}")
    return r.stdout.strip()


def session(con, name):
    row = con.execute("SELECT * FROM sessions WHERE name=?", (name,)).fetchone()
    if row is None:
        raise store.CosError(f"세션이 없다: {name}")
    return dict(row)


def below(con, me, name):
    """me가 다룰 수 있는, 살아 있는 아래 세션."""
    s = session(con, name)
    if me["role"] == "chief":
        mine = s["role"] == "lead"
    else:
        mine = me["role"] == "lead" and s["role"] == "worker" and \
            db.get(con, "tasks", s["task"], "작업")["lead"] == me["name"]
    if not mine:
        raise store.CosError(f"{name}은(는) {me['name']} 아래의 세션이 아니다.")
    return s


def register(con, name, role, task=None):
    """새 증명 값을 준다. 같은 이름의 이전 세션은 그 순간부터 보고할 수 없다."""
    proof = secrets.token_hex(16)
    con.execute("INSERT INTO sessions(name,role,task,proof,status,created) VALUES(?,?,?,?,'starting',?) "
                "ON CONFLICT(name) DO UPDATE SET proof=excluded.proof, status='starting', tab=NULL, pane=NULL, created=excluded.created",
                (name, role, task, db.hashed(proof), db.now()))
    return proof


def launch(name, role, cwd, proof, text, marker):
    """탭을 열고, Claude를 띄우고, 첫 지시를 넣는다. proof가 없으면 멈췄던 탭에서 이어 간다."""
    settings = store.load_config()[role]
    if proof:
        env = {"COS_HOME": str(store.home()), "COS_SESSION": name, "COS_PROOF": proof}
        try:
            tab, pane = herdr.open_tab(cwd, name, env)
        except store.CosError:
            with db.open_db() as con:
                con.execute("UPDATE sessions SET status='stopped' WHERE name=?", (name,))
            raise
        with db.open_db() as con:
            con.execute("UPDATE sessions SET tab=?, pane=? WHERE name=?", (tab, pane, name))
        try:
            herdr.start_claude(name, pane, settings)
        except herdr.HerdrError as e:
            raise store.CosError(f"{name}이(가) 아직 준비되지 않았다({e.code}). herdr의 {name} 탭에서 폴더 신뢰 확인이 "
                                 "떠 있으면 사용자가 직접 답하고, 같은 명령을 다시 실행한다.")
    herdr.prompt(name, text, marker)
    with db.open_db() as con:
        con.execute("UPDATE sessions SET status='live' WHERE name=?", (name,))
    return {"session": name, "status": "live", "cwd": str(cwd)}


def lead(me, a):
    with db.open_db() as con:
        db.need(me, "chief")
        leads = [dict(r) for r in con.execute("SELECT * FROM sessions WHERE role='lead' AND status!='stopped' ORDER BY name")]
        waiting = next((s for s in leads if s["status"] == "starting" and s["pane"]), None)
        proof = None
        if waiting:
            name = waiting["name"]
        else:
            limit = store.load_config()["max_leads"]
            if len(leads) >= limit:
                raise store.CosError(f"리드는 최대 {limit}명이다.")
            if leads and not a.approved:
                raise store.CosError("리드를 더 띄우려면 사용자의 승인이 필요하다. --approved에 사용자의 말을 그대로 넣는다.")
            used = {s["name"] for s in leads}
            name = next(f"lead-{i}" for i in range(1, limit + 1) if f"lead-{i}" not in used)
            proof = register(con, name, "lead")
    guide = SKILL / "references" / "lead.md"
    return launch(name, "lead", Path(a.cwd).resolve(), proof,
                  f"너는 {name}, 범용 리드다. {guide} 를 읽고 '시작할 때'를 실행한 뒤 배정을 기다린다.", "lead.md")


def assign(me, a):
    with db.open_db() as con:
        db.need(me, "chief")
        r = db.request(con, a.id)
        s = below(con, me, a.lead)
        if s["status"] != "live":
            raise store.CosError(f"{a.lead}은(는) 일을 받을 수 없다({s['status']}).")
        if r["stage"] not in ("spec", "build", "verify"):
            raise store.CosError(f"{r['stage']} 단계에서는 맡기지 않는다.")
        if r["lead"] and r["lead"] != a.lead:
            raise store.CosError(f"이미 {r['lead']}에게 맡겼다.")
        con.execute("UPDATE requests SET lead=?, updated=? WHERE id=?", (a.lead, db.now(), r["id"]))
        db.event(con, r["id"], me["name"], "assign", a.lead)
    n = db.rid(r["id"])
    herdr.prompt(a.lead, f"새 배정: {n} ({r['stage']} 단계). track.py show {n} 로 원문을 읽고 lead.md의 '배정을 받으면'을 따른다.", n)
    return {"request": n, "lead": a.lead}


def workspace(t, in_place):
    """작업자가 일할 폴더와 브랜치. git 레포면 워크트리를 따로 만든다."""
    repo = Path(t["repo"])
    if t["workdir"]:
        return Path(t["workdir"]), t["branch"]
    if in_place:
        return repo, None
    try:
        git(repo, "rev-parse", "HEAD")
    except store.CosError:
        raise store.CosError(f"커밋이 있는 git 레포가 아니다: {repo}. 그 폴더에서 바로 일하려면 --in-place를 붙인다.")
    name = db.tid(t["id"])
    path, branch = store.home() / "worktrees" / name, f"cos/{name.lower()}"
    git(repo, "worktree", "add", "-b", branch, str(path), "HEAD")
    return path, branch


def worker(me, a):
    config = store.load_config()
    with db.open_db() as con:
        db.need(me, "lead")
        t = db.task(con, a.id)
        if t["lead"] != me["name"]:
            raise store.CosError(f"{t['lead']}의 작업이다.")
        if t["state"] not in db.TASK_OPEN:
            raise store.CosError(f"닫힌 작업이다({t['state']}).")
        folder, name = db.task_dir(t["id"]), db.tid(t["id"]).lower()
        brief = folder / "brief.md"
        if not brief.is_file() or not brief.read_text(encoding="utf-8").strip():
            raise store.CosError(f"먼저 지시서를 쓴다: {brief}")
        old = con.execute("SELECT * FROM sessions WHERE name=?", (name,)).fetchone()
        proof = None
        if old and old["status"] == "live":
            raise store.CosError(f"{name}이(가) 이미 일하고 있다. tell로 말을 전하거나 stop한 뒤 다시 띄운다.")
        if not (old and old["status"] == "starting" and old["pane"]):
            busy = con.execute("SELECT COUNT(*) FROM sessions s JOIN tasks t ON s.task=t.id "
                               "WHERE s.status!='stopped' AND t.lead=?", (me["name"],)).fetchone()[0]
            if busy >= config["workers_per_lead"]:
                raise store.CosError(f"작업자가 이미 {busy}명이다. {db.tid(t['id'])}은(는) 대기열에 두고, "
                                     "계속 밀리면 chief-of-staff에게 리드 추가를 제안한다.")
            proof = register(con, name, "worker", t["id"])
    try:
        path, branch = workspace(t, a.in_place)
    except store.CosError:
        with db.open_db() as con:
            con.execute("UPDATE sessions SET status='stopped' WHERE name=?", (name,))
        raise
    with db.open_db() as con:
        con.execute("UPDATE tasks SET worker=?, workdir=?, branch=?, updated=? WHERE id=?",
                    (name, str(path), branch, db.now(), t["id"]))
    out = launch(name, "worker", path, proof,
                 f"너는 작업자 {name}이다. {SKILL / 'references' / 'worker.md'} 를 읽고, 지시서 {brief} 를 수행한다.", "worker.md")
    with db.open_db() as con:
        con.execute("UPDATE tasks SET state='working', updated=? WHERE id=? AND state='queued'", (db.now(), t["id"]))
        db.event(con, t["request"], me["name"], "worker", f"{name} {path}", t["id"])
    return {**out, "branch": branch}


def tell(me, a):
    body = cli.text(a.text)
    with db.open_db() as con:
        s = below(con, me, a.name)
        if s["status"] != "live":
            raise store.CosError(f"{a.name}은(는) 일하고 있지 않다({s['status']}).")
    name = f"{db.now()[:19].replace(':', '')}-{secrets.token_hex(2)}.md"
    path = store.home() / "messages" / a.name / name
    store.write_atomic(path, body + "\n")
    herdr.prompt(a.name, f"{me['name']}의 새 메시지: {path} 를 읽고 따른다.", name)
    return {"to": a.name, "message": str(path)}


def screen(me, a):
    with db.open_db() as con:
        below(con, me, a.name)
    print(herdr.screen(a.name))


def stop(me, a):
    with db.open_db() as con:
        s = below(con, me, a.name)
        if s["role"] == "lead":
            live = [r[0] for r in con.execute("SELECT s.name FROM sessions s JOIN tasks t ON s.task=t.id "
                                              "WHERE t.lead=? AND s.status!='stopped'", (a.name,))]
            if live:
                raise store.CosError(f"{a.name} 아래의 작업자를 먼저 멈춘다: {', '.join(live)}")
        con.execute("UPDATE sessions SET status='stopped' WHERE name=?", (a.name,))
    if s["tab"]:
        herdr.close_tab(s["tab"])
    return {"stopped": a.name}


def listing(me, a):
    with db.open_db() as con:
        return [{**dict(r), "task": r["task"] and db.tid(r["task"])} for r in con.execute(
            "SELECT name,role,status,task,tab,created FROM sessions WHERE status!='stopped' ORDER BY role,name")]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(required=True)

    def add(name, fn):
        s = sub.add_parser(name)
        s.set_defaults(fn=fn)
        return s

    s = add("lead", lead)
    s.add_argument("--cwd", default=os.getcwd())
    s.add_argument("--approved")
    s = add("assign", assign)
    s.add_argument("id")
    s.add_argument("--lead", required=True)
    s = add("worker", worker)
    s.add_argument("id")
    s.add_argument("--in-place", action="store_true")
    s = add("tell", tell)
    s.add_argument("name")
    s.add_argument("--text", required=True)
    add("screen", screen).add_argument("name")
    add("stop", stop).add_argument("name")
    add("list", listing)
    a = p.parse_args()
    with db.open_db() as con:
        me = db.whoami(con)
    db.need(me, "chief", "lead")
    return a.fn(me, a)


if __name__ == "__main__":
    cli.run(main)
