"""herdr CLI를 부르는 얇은 층."""
import json
import os
import shutil
import subprocess
import time

import store


class HerdrError(store.CosError):
    def __init__(self, code, message):
        super().__init__(f"herdr: {message} ({code})")
        self.code = code


def call(*args, timeout=60):
    exe = shutil.which("herdr")
    if not exe:
        raise store.CosError("herdr가 PATH에 없다.")
    session = store.load_config()["herdr_session"]
    cmd = [exe, *(["--session", session] if session else []), *args]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    text = r.stdout.strip() or r.stderr.strip()
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if r.returncode or (isinstance(data, dict) and data.get("error")):
        err = (data or {}).get("error") if isinstance(data, dict) else None
        err = err if isinstance(err, dict) else {"code": f"exit {r.returncode}", "message": text or "출력 없음"}
        raise HerdrError(err.get("code"), err.get("message"))
    return data["result"] if isinstance(data, dict) and "result" in data else text


def open_tab(cwd, label, env):
    """탭을 만들고 (tab_id, pane_id)를 돌려준다."""
    flags = [x for k, v in env.items() for x in ("--env", f"{k}={v}")]
    here = os.environ.get("HERDR_WORKSPACE_ID")
    if here:  # 부른 세션과 같은 작업 공간에 연다
        flags += ["--workspace", here]
    made = call("tab", "create", "--cwd", str(cwd), "--label", label, "--no-focus", *flags)
    return made["tab"]["tab_id"], made["root_pane"]["pane_id"]


def close_tab(tab):
    try:
        call("tab", "close", tab)
    except HerdrError as e:
        if "not_found" not in str(e.code):
            raise


def start_claude(name, pane, settings):
    args = ["--model", settings["model"], "--effort", settings["effort"],
            "--permission-mode", settings["permission_mode"], "--name", name]
    call("agent", "start", name, "--kind", "claude", "--pane", pane, "--timeout", "45000", "--", *args)


def screen(name):
    """지금 보이는 화면. 일하는 중에는 지난 화면을 읽을 수 없다."""
    out = call("agent", "read", name, "--source", "visible")
    return out if isinstance(out, str) else out.get("text") or json.dumps(out, ensure_ascii=False)


def prompt(name, text, marker):
    """지시를 넣고 일을 시작했는지 확인한다. 막 뜬 Claude는 첫 지시를 놓칠 수 있어,
    화면에 marker가 없을 때만 다시 보낸다."""
    for _ in range(3):
        try:
            call("agent", "prompt", name, text, "--wait", "--until", "working", "--timeout", "15000")
            return
        except HerdrError as e:
            if e.code not in ("agent_prompt_stalled", "timeout"):
                raise
        time.sleep(2)
        if marker in screen(name):
            return
    raise store.CosError(f"{name}이(가) 지시를 받지 못했다. dispatch.py screen {name}으로 화면을 확인한다.")
