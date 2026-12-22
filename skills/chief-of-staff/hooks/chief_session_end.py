"""SessionEnd 훅. chief 세션이 끝나거나 /clear되면 chief.lock을 푼다."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import store  # noqa: E402

if __name__ == "__main__":
    event = json.loads(sys.stdin.buffer.read())
    try:
        lock = store.read_lock()
    except store.CosError:
        lock = None
    if lock and lock["session_id"] == event.get("session_id"):
        store.lock_path().unlink(missing_ok=True)
