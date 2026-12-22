import json
import os
import time
import unittest
from pathlib import Path

from helpers import CosCase

CHIEF, OTHER = "chief-session-1", "other-session-2"


class Lock(CosCase):
    def start(self, sid, *args):
        return self.ok("scripts/session.py", "start", "--session", sid, *args)

    def test_second_session_is_refused_until_takeover(self):
        self.start(CHIEF)
        self.start(CHIEF)
        self.assertIn(CHIEF, self.fails("scripts/session.py", "start", "--session", OTHER))
        self.assertEqual(self.start(OTHER, "--takeover")["chief"], OTHER)

    def test_stale_lock_is_replaced(self):
        (self.home / "chief.lock").write_text(json.dumps({"session_id": CHIEF, "seen": time.time() - 3600}))
        self.assertEqual(self.start(OTHER)["chief"], OTHER)

    def test_only_owner_releases(self):
        self.start(CHIEF)
        self.assertFalse(self.ok("scripts/session.py", "stop", "--session", OTHER)["released"])
        self.run_py("hooks/chief_session_end.py", stdin=json.dumps({"session_id": OTHER}))
        self.assertTrue((self.home / "chief.lock").exists())
        self.run_py("hooks/chief_session_end.py", stdin=json.dumps({"session_id": CHIEF}))
        self.assertFalse((self.home / "chief.lock").exists())

    def test_unreplaced_placeholder_is_refused(self):
        self.fails("scripts/session.py", "start", "--session", "${CLAUDE_SESSION_ID}")


class Guard(CosCase):
    def setUp(self):
        super().setUp()
        self.ok("scripts/session.py", "start", "--session", CHIEF)

    def denied(self, path, sid=CHIEF, field="file_path", tool="Write"):
        event = {"session_id": sid, "cwd": str(self.repo), "tool_name": tool, "tool_input": {field: str(path)}}
        r = self.run_py("hooks/chief_write_guard.py", stdin=json.dumps(event))
        self.assertEqual(r.returncode, 0, r.stderr)
        if not r.stdout:
            return False
        out = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertTrue(out["permissionDecisionReason"])
        return out["permissionDecision"] == "deny"

    def test_chief_cannot_edit_projects(self):
        self.assertTrue(self.denied(self.repo / "a.txt"))
        self.assertTrue(self.denied("a.txt"))
        self.assertTrue(self.denied(self.repo / "한글 이름.md"))
        self.assertTrue(self.denied(self.repo / "a.ipynb", field="notebook_path", tool="NotebookEdit"))

    def test_escape_from_allowed_folder_is_blocked(self):
        self.assertTrue(self.denied(self.home / ".." / "repo" / "a.txt"))
        self.assertTrue(self.denied(str(self.home) + "-other/a.txt"))

    def test_chief_can_write_state_temp_memory(self):
        self.assertFalse(self.denied(self.home / "decisions" / "a.md"))
        self.assertFalse(self.denied(self.temp / "a.md"))
        self.assertFalse(self.denied(Path.home() / ".claude/projects/x/memory/a.md"))
        self.assertTrue(self.denied(Path.home() / ".claude/projects/x/other.md"))
        self.assertTrue(self.denied(Path.home() / ".claude/settings.json"))

    @unittest.skipUnless(os.name == "nt", "Windows 경로")
    def test_case_is_ignored_on_windows(self):
        self.assertFalse(self.denied(str(self.home).upper() + "\\a.md"))

    def test_allowed_write_setting(self):
        (self.home / "config.json").write_text(json.dumps({"allowed_write": [str(self.repo / "ok")]}))
        self.assertFalse(self.denied(self.repo / "ok" / "a.md"))
        self.assertTrue(self.denied(self.repo / "a.md"))

    def test_other_sessions_pass(self):
        self.assertFalse(self.denied(self.repo / "a.txt", sid=OTHER))
        (self.home / "chief.lock").unlink()
        self.assertFalse(self.denied(self.repo / "a.txt"))

    def test_broken_state_blocks(self):
        (self.home / "config.json").write_text("{")
        self.assertTrue(self.denied(self.repo / "a.txt"))
        (self.home / "chief.lock").write_text("{")
        self.assertTrue(self.denied(self.repo / "a.txt"))


if __name__ == "__main__":
    unittest.main()
