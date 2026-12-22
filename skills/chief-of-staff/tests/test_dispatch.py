import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import CosCase

TRACK, DISPATCH, REPORT = "scripts/track.py", "scripts/dispatch.py", "scripts/report.py"

FAKE = '''
import json, os, pathlib, sys
base = pathlib.Path(__file__).parent
args = sys.argv[1:]
with open(base / "calls.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps(args, ensure_ascii=False) + "\\n")
def out(v, code=0):
    print(json.dumps(v)); sys.exit(code)
def flag(name):
    p = base / name
    if p.exists():
        n = int(p.read_text()); p.write_text(str(n - 1))
        if n <= 1: p.unlink()
        return True
if args[:2] == ["tab", "create"]:
    n = str(sum(1 for l in open(base / "calls.jsonl", encoding="utf-8") if '"create"' in l))
    out({"result": {"tab": {"tab_id": "w1:t" + n}, "root_pane": {"pane_id": "w1:p" + n}}})
if args[:2] == ["agent", "start"] and flag("not_ready"):
    out({"error": {"code": "agent_not_ready", "message": "trust"}}, 1)
if args[:2] == ["agent", "prompt"] and flag("stalled"):
    out({"error": {"code": "agent_prompt_stalled", "message": "x"}}, 1)
if args[:2] == ["agent", "read"]:
    print((base / "screen").read_text() if (base / "screen").exists() else "empty"); sys.exit(0)
out({"result": {}})
'''


class Dispatch(CosCase):
    def setUp(self):
        super().setUp()
        self.fake = self.base / "bin"
        self.fake.mkdir()
        (self.fake / "fake.py").write_text(FAKE, encoding="utf-8")
        if os.name == "nt":
            (self.fake / "herdr.cmd").write_text(f'@"{sys.executable}" "%~dp0fake.py" %*\n')
        else:
            (self.fake / "herdr").write_text(f'#!/bin/sh\nexec "{sys.executable}" "$(dirname "$0")/fake.py" "$@"\n')
            (self.fake / "herdr").chmod(0o755)
        self.env["PATH"] = str(self.fake) + os.pathsep + self.env["PATH"]
        for k in ("HERDR_WORKSPACE_ID", "COS_SESSION", "COS_PROOF"):
            self.env.pop(k, None)
        self.git("init", "-q", "-b", "main")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "init")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True, text=True).stdout

    def calls(self, *head):
        p = self.fake / "calls.jsonl"
        rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []
        return [r for r in rows if r[:len(head)] == list(head)]

    def env_of_last_tab(self):
        c = self.calls("tab", "create")[-1]
        return dict(c[i + 1].split("=", 1) for i, x in enumerate(c) if x == "--env")

    def with_lead(self):
        self.ok(TRACK, "new", "--title", "t", "--text", "x", "--size", "small")
        self.ok(DISPATCH, "lead", "--cwd", str(self.repo))
        env = self.env_of_last_tab()
        self.ok(DISPATCH, "assign", "R-1", "--lead", "lead-1")
        return env

    def add_task(self, lead, brief="할 일"):
        t = self.ok(TRACK, "task", "R-1", "--repo", str(self.repo), "--title", "t", env=lead)
        Path(t["brief"]).write_text(brief, encoding="utf-8")
        return t["task"]

    def test_request_goes_to_worker_in_its_own_worktree(self):
        lead = self.with_lead()
        t = self.ok(TRACK, "task", "R-1", "--repo", str(self.repo), "--title", "t", env=lead)
        self.assertIn("지시서", self.fails(DISPATCH, "worker", "T-1", env=lead))
        Path(t["brief"]).write_text("할 일", encoding="utf-8")
        self.fails(DISPATCH, "worker", "T-1")  # chief는 작업자를 띄우지 않는다
        w = self.ok(DISPATCH, "worker", "T-1", env=lead)
        self.assertEqual(w["branch"], "cos/t-0001")
        self.assertTrue(Path(w["cwd"], ".git").exists())
        self.assertNotEqual(Path(w["cwd"]), self.repo)
        self.assertEqual(self.ok(TRACK, "show", "R-1")["tasks"][0]["state"], "working")
        self.assertIn("이미", self.fails(DISPATCH, "worker", "T-1", env=lead))

        worker = self.env_of_last_tab()
        self.fails(DISPATCH, "list", env=worker)
        self.fails(DISPATCH, "tell", "t-0001", "--text", "x")  # chief는 리드에게만 말한다
        m = self.ok(DISPATCH, "tell", "t-0001", "--text", "-", env=lead, stdin="여러\n줄 \"말\"")
        self.assertEqual(Path(m["message"]).read_text(encoding="utf-8"), "여러\n줄 \"말\"\n")
        self.assertIn("t-0001", self.fails(DISPATCH, "stop", "lead-1"))

        self.ok(DISPATCH, "stop", "t-0001", env=lead)
        self.assertEqual(len(self.calls("tab", "close")), 1)
        self.assertTrue(Path(w["cwd"]).exists())
        self.assertIn("중지", self.fails(REPORT, "--state", "working", "--body", "x", env=worker))
        # 다시 띄우면 같은 폴더를 쓰고, 이전 세션의 증명은 통하지 않는다
        self.assertEqual(self.ok(DISPATCH, "worker", "T-1", env=lead)["cwd"], w["cwd"])
        self.assertIn("등록되지", self.fails(REPORT, "--state", "working", "--body", "x", env=worker))
        self.ok(REPORT, "--state", "working", "--body", "x", env=self.env_of_last_tab())

    def test_trust_dialog_then_same_command_continues(self):
        (self.fake / "not_ready").write_text("1")
        self.assertIn("신뢰", self.fails(DISPATCH, "lead", "--cwd", str(self.repo)))
        self.assertEqual(self.ok(DISPATCH, "lead", "--cwd", str(self.repo))["session"], "lead-1")
        self.assertEqual(len(self.calls("tab", "create")), 1)

    def test_lost_prompt_is_resent_only_when_not_on_screen(self):
        (self.fake / "stalled").write_text("1")
        self.ok(DISPATCH, "lead", "--cwd", str(self.repo))
        self.assertEqual(len(self.calls("agent", "prompt")), 2)
        self.ok(TRACK, "new", "--title", "t", "--text", "x", "--size", "small")
        (self.fake / "stalled").write_text("1")
        (self.fake / "screen").write_text("R-0001")
        self.ok(DISPATCH, "assign", "R-1", "--lead", "lead-1")
        self.assertEqual(len(self.calls("agent", "prompt")), 3)

    def test_second_lead_needs_approval_and_stops_at_limit(self):
        self.ok(DISPATCH, "lead", "--cwd", str(self.repo))
        self.assertIn("승인", self.fails(DISPATCH, "lead", "--cwd", str(self.repo)))
        self.assertEqual(self.ok(DISPATCH, "lead", "--approved", "응")["session"], "lead-2")
        self.ok(DISPATCH, "lead", "--approved", "응")
        self.assertIn("최대", self.fails(DISPATCH, "lead", "--approved", "응"))

    def test_worker_limit_keeps_task_queued(self):
        (self.home / "config.json").write_text(json.dumps({"workers_per_lead": 1}))
        lead = self.with_lead()
        self.ok(DISPATCH, "worker", self.add_task(lead), env=lead)
        second = self.add_task(lead)
        self.assertIn("대기열", self.fails(DISPATCH, "worker", second, env=lead))
        self.assertEqual(self.ok(TRACK, "show", "R-1")["tasks"][1]["state"], "queued")
        self.ok(DISPATCH, "stop", "t-0001", env=lead)
        self.ok(DISPATCH, "worker", second, env=lead)

    def test_folder_without_git_needs_in_place(self):
        lead = self.with_lead()
        plain = self.base / "plain"
        plain.mkdir()
        t = self.ok(TRACK, "task", "R-1", "--repo", str(plain), "--title", "t", env=lead)
        Path(t["brief"]).write_text("x", encoding="utf-8")
        self.assertIn("in-place", self.fails(DISPATCH, "worker", t["task"], env=lead))
        self.assertEqual(Path(self.ok(DISPATCH, "worker", t["task"], "--in-place", env=lead)["cwd"]), plain.resolve())


if __name__ == "__main__":
    unittest.main()
