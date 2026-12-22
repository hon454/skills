"""시험마다 상태 폴더와 임시 폴더를 따로 둔다."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class CosCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.home, self.temp, self.repo = (self.base / n for n in ("state", "temp", "repo"))
        for d in (self.home, self.temp, self.repo):
            d.mkdir()
        self.env = {**os.environ, "COS_HOME": str(self.home), "TEMP": str(self.temp), "TMP": str(self.temp),
                    "TMPDIR": str(self.temp), "PYTHONUTF8": "1"}

    def run_py(self, script, *args, stdin=None, env=None):
        return subprocess.run([sys.executable, str(ROOT / script), *args], input=stdin, capture_output=True,
                              text=True, encoding="utf-8", env={**self.env, **(env or {})}, timeout=30)

    def ok(self, script, *args, **kw):
        r = self.run_py(script, *args, **kw)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def fails(self, script, *args, **kw):
        r = self.run_py(script, *args, **kw)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        return r.stderr
