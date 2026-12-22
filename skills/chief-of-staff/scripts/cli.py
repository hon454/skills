"""스크립트 공통: UTF-8 출력, JSON 결과, 오류를 한 줄로."""
import json
import sys

import store


def run(main):
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        out = main()
    except store.CosError as e:
        sys.exit(str(e))
    if out is not None:
        print(json.dumps(out, ensure_ascii=False, indent=2))


def text(value):
    """'-'이면 표준 입력에서 읽는다."""
    value = sys.stdin.read() if value == "-" else value
    if not value or not value.strip():
        raise store.CosError("내용이 비어 있다.")
    return value.strip()
