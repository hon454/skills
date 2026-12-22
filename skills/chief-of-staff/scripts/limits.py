"""SKILL.md가 짧게 유지되는지 검사한다. 넘으면 종료 코드 1."""
import sys
from pathlib import Path

MAX_LINES = 80

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    n = len((Path(__file__).resolve().parent.parent / "SKILL.md").read_text(encoding="utf-8").splitlines())
    print(f"SKILL.md {n}줄 / 상한 {MAX_LINES}줄")
    sys.exit(n > MAX_LINES)
