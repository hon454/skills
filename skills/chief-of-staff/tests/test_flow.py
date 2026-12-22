import subprocess
import sys
import unittest

from helpers import ROOT, CosCase

TRACK, REPORT, INBOX = "scripts/track.py", "scripts/report.py", "scripts/inbox.py"


class Flow(CosCase):
    def session(self, name, role, task=None):
        """dispatch.py가 등록하는 것과 같은 세션을 만들고 그 환경 변수를 준다."""
        code = ("import sys;sys.path.insert(0,sys.argv[1]);import db\n"
                "with db.open_db() as c: c.execute(\"INSERT INTO sessions VALUES(?,?,?,NULL,NULL,?,'live','x')\","
                "(sys.argv[2],sys.argv[3],sys.argv[4] or None,db.hashed('p')))")
        subprocess.run([sys.executable, "-c", code, str(ROOT / "scripts"), name, role, str(task or "")],
                       env=self.env, check=True)
        return {"COS_SESSION": name, "COS_PROOF": "p"}

    def sql(self, q):
        code = "import sys;sys.path.insert(0,sys.argv[1]);import db\nwith db.open_db() as c: c.execute(sys.argv[2])"
        subprocess.run([sys.executable, "-c", code, str(ROOT / "scripts"), q], env=self.env, check=True)

    def new(self, size="small"):
        return self.ok(TRACK, "new", "--title", "오타", "--text", "-", "--size", size, stdin="README 오타 고쳐줘 \"따옴표\"\n둘째 줄")

    def test_small_request_end_to_end(self):
        r = self.new()
        self.assertEqual((r["id"], r["stage"], r["text"]), ("R-0001", "build", "README 오타 고쳐줘 \"따옴표\"\n둘째 줄"))
        lead = self.session("lead-1", "lead")
        self.fails(TRACK, "task", "R-1", "--repo", str(self.repo), "--title", "t", env=lead)  # 배정 전
        self.sql("UPDATE requests SET lead='lead-1'")
        t = self.ok(TRACK, "task", "R-1", "--repo", str(self.repo), "--title", "t", env=lead)
        self.assertEqual(t["task"], "T-0001")
        worker = self.session("t-0001", "worker", 1)

        self.assertIn("evidence", self.fails(REPORT, "--state", "done", "--body", "끝", env=worker))
        self.assertIn("T-0001", self.fails(REPORT, "--request", "R-1", "--state", "done", "--body", "끝", "--evidence", "e", env=lead))
        self.assertEqual(self.ok(REPORT, "--state", "done", "--body", "끝", "--evidence", "exit 0", env=worker)["to"], "lead-1")
        self.assertEqual(self.ok(INBOX), [])  # chief에게 바로 가지 않는다
        self.fails(INBOX, "ack", "1")
        self.assertIn("T-0001", self.fails(TRACK, "stage", "R-1", "merge", "--evidence", "e"))

        self.assertEqual(self.ok(INBOX, "ack", "1", "--reject", "시험 없음", env=lead)["task_state"], "working")
        self.ok(REPORT, "--state", "done", "--body", "끝", "--evidence", "exit 0", env=worker)
        self.assertEqual(self.ok(INBOX, "ack", "2", env=lead)["task_state"], "done")
        self.assertIn("닫힌", self.fails(REPORT, "--state", "working", "--body", "x", env=worker))

        self.ok(REPORT, "--request", "R-1", "--state", "done", "--body", "끝", "--evidence", "PR 1", env=lead)
        self.assertEqual(self.ok(INBOX)[0]["sender"], "lead-1")
        self.ok(INBOX, "ack", "3")
        self.assertIn("evidence", self.fails(TRACK, "stage", "R-1", "merge"))
        self.assertIn("merge", self.fails(TRACK, "stage", "R-1", "done", "--evidence", "e"))
        self.ok(TRACK, "stage", "R-1", "merge", "--evidence", "PR 1")
        self.ok(TRACK, "stage", "R-1", "verify")
        self.assertIn("approved", self.fails(TRACK, "stage", "R-1", "done", "--evidence", "e"))
        self.ok(TRACK, "stage", "R-1", "done", "--evidence", "e", "--approved", "좋아")
        self.assertEqual(self.ok(TRACK, "list"), [])
        self.assertIn("좋아", str(self.ok(TRACK, "show", "R-1")["events"]))

    def test_large_request_waits_for_user(self):
        self.assertEqual(self.new("large")["stage"], "intent")
        self.assertIn("approved", self.fails(TRACK, "stage", "R-1", "spec"))
        self.ok(TRACK, "ask", "R-1", "--question", "이 목표가 맞나?")
        self.assertIn("이 목표", self.fails(TRACK, "stage", "R-1", "spec", "--approved", "응"))
        self.ok(TRACK, "answer", "R-1", "--text", "응")
        self.assertEqual(self.ok(TRACK, "stage", "R-1", "spec", "--approved", "응")["stage"], "spec")
        self.fails(TRACK, "stage", "R-1", "intent")
        self.assertEqual(self.ok(TRACK, "stage", "R-1", "intent", "--reason", "범위 변경")["stage"], "intent")

    def test_lead_question_reaches_request(self):
        self.new()
        lead = self.session("lead-1", "lead")
        self.sql("UPDATE requests SET lead='lead-1'")
        self.ok(REPORT, "--request", "R-1", "--state", "needs_user", "--body", "A와 B 중 무엇?", env=lead)
        self.assertEqual(self.ok(TRACK, "list")[0]["question"], "A와 B 중 무엇?")
        self.assertIn("lead-1", self.ok(TRACK, "answer", "R-1", "--text", "A")["tell"])

    def test_identity(self):
        self.new()
        lead = self.session("lead-1", "lead")
        self.assertIn("등록되지", self.fails(TRACK, "list", env={**lead, "COS_PROOF": "x"}))
        self.fails(TRACK, "stage", "R-1", "merge", "--evidence", "e", env=lead)
        self.fails(REPORT, "--request", "R-1", "--state", "working", "--body", "x")
        self.sql("UPDATE sessions SET status='stopped'")
        self.assertIn("중지", self.fails(TRACK, "list", env=lead))

    def test_watch_prints_each_report_once_and_keeps_lock_fresh(self):
        self.new()
        lead = self.session("lead-1", "lead")
        self.sql("UPDATE requests SET lead='lead-1'")
        self.ok("scripts/session.py", "start", "--session", "chief-session-1")
        self.ok(REPORT, "--request", "R-1", "--state", "working", "--body", "여러\n줄", env=lead)
        before = (self.home / "chief.lock").read_text()
        out = self.run_py(INBOX, "watch", "--session", "chief-session-1", "--seconds", "5").stdout.splitlines()
        self.assertEqual(len(out), 2, out)
        self.assertIn("여러 줄", out[0])
        self.assertNotEqual(before, (self.home / "chief.lock").read_text())
        out = self.run_py(INBOX, "watch", "--session", "chief-session-2", "--seconds", "5").stdout
        self.assertIn("멈춘다", out)

    def test_parallel_writes_are_all_kept(self):
        procs = [subprocess.Popen([sys.executable, str(ROOT / TRACK), "new", "--title", str(i), "--text", "x", "--size", "small"],
                                  env=self.env, stdout=subprocess.DEVNULL) for i in range(8)]
        self.assertEqual([p.wait(30) for p in procs], [0] * 8)
        self.assertEqual(len(self.ok(TRACK, "list")), 8)


if __name__ == "__main__":
    unittest.main()
