"""리드와 작업자가 위로 보고한다. 작업자는 리드에게, 리드는 chief-of-staff에게 간다.

  작업자: report.py --state working|waiting|needs_user|done|failed --body 요약 [--evidence 근거]
  리드:   report.py --request R-1 --state ... --body 요약 [--evidence 근거]

보고는 tracker.db에 남고, lead-inbox.jsonl에 한 줄이 붙어 받는 쪽의 감시를 깨운다.
done에는 근거가 필요하다(실행한 명령과 종료 코드, PR 주소 등). needs_user의 body에는 질문과 추천을 쓴다.
"""
import argparse
import json

import cli
import db
import store


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--request")
    p.add_argument("--state", required=True, choices=db.REPORT_STATES)
    p.add_argument("--body", required=True)
    p.add_argument("--evidence")
    a = p.parse_args()
    body = cli.text(a.body)
    if a.state == "done" and not (a.evidence or "").strip():
        raise store.CosError("done에는 --evidence가 필요하다.")
    with db.open_db() as con:
        me = db.whoami(con)
        db.need(me, "lead", "worker")
        if me["role"] == "worker":
            t = db.get(con, "tasks", me["task"], "작업")
            if t["state"] not in db.TASK_OPEN:
                raise store.CosError(f"이미 닫힌 작업이다({t['state']}).")
            req, to, task_id = t["request"], t["lead"], t["id"]
            con.execute("UPDATE tasks SET state=?, updated=? WHERE id=?",
                        ("reported" if a.state == "done" else a.state, db.now(), t["id"]))
        else:
            if not a.request:
                raise store.CosError("리드는 --request가 필요하다.")
            r = db.request(con, a.request)
            if r["lead"] != me["name"]:
                raise store.CosError(f"{db.rid(r['id'])}은(는) {me['name']}에게 배정되지 않았다.")
            left = [f"{db.tid(t['id'])}({t['state']})" for t in con.execute("SELECT * FROM tasks WHERE request=?", (r["id"],))
                    if t["state"] in db.TASK_OPEN]
            if a.state == "done" and left:
                raise store.CosError(f"끝나지 않은 작업이 있어 완료로 보고할 수 없다: {', '.join(left)}")
            if a.state == "needs_user":
                if r["question"]:
                    raise store.CosError(f"먼저 답을 받을 질문이 있다: {r['question']}")
                con.execute("UPDATE requests SET question=?, updated=? WHERE id=?", (body, db.now(), r["id"]))
            req, to, task_id = r["id"], "chief", None
        cur = con.execute("INSERT INTO reports(sender,recipient,request,task,state,body,evidence,created) VALUES(?,?,?,?,?,?,?,?)",
                          (me["name"], to, req, task_id, a.state, body, a.evidence, db.now()))
        db.event(con, req, me["name"], f"report:{a.state}", body + (f"\n근거: {a.evidence}" if a.evidence else ""), task_id)
        out = {"report": cur.lastrowid, "to": to, "state": a.state}
    with open(store.inbox_path(), "a", encoding="utf-8", newline="\n") as f:  # 커밋된 뒤에 알린다
        f.write(json.dumps({**out, "from": me["name"]}, ensure_ascii=False) + "\n")
    return out


if __name__ == "__main__":
    cli.run(main)
