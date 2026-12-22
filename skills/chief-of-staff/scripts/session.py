"""chief-of-staff 세션을 하나로 유지한다.

  session.py start --session ID [--takeover]   이 세션을 chief로 등록한다
  session.py status                            누가 chief인지 본다
  session.py stop --session ID                 등록을 푼다
"""
import argparse
import json
import re
import sys
import time

import store


def start(sid, takeover=False):
    lock = store.read_lock()
    if lock and lock["session_id"] != sid and store.lock_is_fresh(lock) and not takeover:
        ago = int(time.time() - lock["seen"])
        raise store.CosError(
            f"다른 chief-of-staff 세션이 있다({lock['session_id']}, {ago}초 전 활동). "
            "그 세션을 쓰거나, 사용자가 확인하면 start --takeover로 넘겨받는다.")
    store.write_lock(sid)
    return {"chief": sid, "home": str(store.home()), "config": store.load_config()}


def stop(sid):
    lock = store.read_lock()
    if lock and lock["session_id"] == sid:
        store.lock_path().unlink(missing_ok=True)
        return {"released": True}
    return {"released": False}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["start", "status", "stop"])
    p.add_argument("--takeover", action="store_true")
    p.add_argument("--session", help="SKILL.md의 ${CLAUDE_SESSION_ID}")
    a = p.parse_args(argv)
    if a.command != "status" and not re.fullmatch(r"[0-9A-Za-z-]{8,64}", a.session or ""):
        p.error("--session에 세션 ID가 필요하다")
    if a.command == "start":
        out = start(a.session, a.takeover)
    elif a.command == "stop":
        out = stop(a.session)
    else:
        lock = store.read_lock()
        out = {"chief": lock and lock["session_id"], "fresh": bool(lock and store.lock_is_fresh(lock))}
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        main()
    except store.CosError as e:
        sys.exit(str(e))
