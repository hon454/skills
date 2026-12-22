"""상태 폴더, 개인 설정, chief.lock을 다룬다. 표준 라이브러리만 쓴다."""
import contextlib
import json
import os
import tempfile
import time
from pathlib import Path

LOCK_STALE_SECONDS = 600

DEFAULTS = {
    "issues_repo": None,
    "workers_per_lead": 5,
    "max_leads": 3,
    "allowed_write": [],
    "herdr_session": None,
    "lead": {"model": "opus", "effort": "medium", "permission_mode": "auto"},
    "worker": {"model": "opus", "effort": "medium", "permission_mode": "auto"},
}


class CosError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 오류."""


def home():
    return Path(os.environ.get("COS_HOME") or Path.home() / ".chief-of-staff")


def write_atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        for attempt in range(20):  # Windows는 다른 프로세스가 읽는 순간 교체를 거절한다
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == 19:
                    raise
                time.sleep(0.05)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)


def load_config():
    path = home() / "config.json"
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        saved = {}
    except ValueError as e:
        raise CosError(f"설정 파일을 읽을 수 없다: {path}: {e}")
    unknown = set(saved) - set(DEFAULTS)
    if unknown:
        raise CosError(f"모르는 설정이다: {', '.join(sorted(unknown))} ({path})")
    config = {**DEFAULTS, **saved}
    for role in ("lead", "worker"):
        config[role] = {**DEFAULTS[role], **saved.get(role, {})}
    return config


def lock_path():
    return home() / "chief.lock"


def inbox_path():
    return home() / "lead-inbox.jsonl"


def read_lock():
    """잠금 내용. 없으면 None, 깨졌으면 CosError."""
    try:
        data = json.loads(lock_path().read_text(encoding="utf-8"))
        return {"session_id": str(data["session_id"]), "seen": float(data["seen"])}
    except FileNotFoundError:
        return None
    except (ValueError, KeyError, TypeError):
        raise CosError(f"잠금 파일이 깨졌다: {lock_path()}")


def write_lock(session_id):
    write_atomic(lock_path(), json.dumps({"session_id": session_id, "seen": time.time()}))


def lock_is_fresh(lock):
    return time.time() - lock["seen"] < LOCK_STALE_SECONDS


def touch_lock(session_id):
    """이 세션이 chief일 때만 살아 있음을 남긴다."""
    lock = read_lock()
    if lock is None or lock["session_id"] != session_id:
        return False
    write_lock(session_id)
    return True
