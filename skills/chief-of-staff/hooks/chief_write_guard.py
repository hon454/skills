"""PreToolUse 훅. chief.lock에 적힌 세션이 프로젝트 파일을 고치려 하면 막는다.

상태 폴더, Claude 메모리, 임시 폴더, 설정의 allowed_write는 통과한다.
스크립트 안에서 일어나는 쓰기는 막지 못한다.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import store  # noqa: E402

PATH_FIELDS = ("file_path", "notebook_path")


def norm(path):
    return Path(os.path.normcase(os.path.realpath(path)))


def is_memory(path):
    """~/.claude/projects/<프로젝트>/memory/ 아래인가."""
    try:
        parts = path.relative_to(norm(Path.home() / ".claude" / "projects")).parts
    except ValueError:
        return False
    return len(parts) > 2 and parts[1] == "memory"


def allowed(target, cwd, config):
    path = norm(os.path.join(cwd, os.path.expanduser(target)))
    roots = [store.home(), tempfile.gettempdir(), *map(os.path.expanduser, config["allowed_write"])]
    return is_memory(path) or any(path.is_relative_to(norm(r)) for r in roots)


def decide(event):
    """막을 이유. 통과면 None."""
    lock = store.read_lock()
    if lock is None or lock["session_id"] != event.get("session_id"):
        return None
    tool_input = event.get("tool_input") or {}
    target = next((tool_input[f] for f in PATH_FIELDS if tool_input.get(f)), None)
    if target is None:
        return "chief-of-staff의 쓰기인데 대상 경로를 알 수 없어 막았다."
    if allowed(target, event.get("cwd") or os.getcwd(), store.load_config()):
        return None
    return f"chief-of-staff는 관리만 한다. {target} 수정은 작업자에게 맡긴다."


def main():
    try:
        reason = decide(json.loads(sys.stdin.buffer.read()))
    except store.CosError as e:
        reason = f"쓰기 차단 훅이 상태를 읽지 못해 막았다. {e}"
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}))


if __name__ == "__main__":
    main()
