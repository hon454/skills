# chief-of-staff

세션 하나를 관리자로 두고, 사용자는 그 세션하고만 대화하는 스킬. chief-of-staff가 요청을 리드에게 맡기고, 리드는 작업자에게 지시서를 주고, 결과는 보고 수신함을 거쳐 돌아온다.

[실밸개발자의 chief-of-staff](https://github.com/jha0313/skills_repo)가 보여 준 구성을 참고해 새로 작성한다.

## 진행 상황

| 단계 | 만드는 것 | 상태 |
|---|---|---|
| 1. 핵심 흐름 | 시작과 잠금, 쓰기 차단 훅, 요청 기록, 지시와 보고, 수신함 감시 | 완료 |
| 2. 화면 | GitHub 이슈 동기화, 대시보드 | 시작 전 |
| 3. 검사와 배정 | 안전 머지, 유출 검사, 메모리와 사용량 확인, 모델 배정 | 시작 전 |
| 4. 운영 | 멈춘 세션 찾기, 워크트리와 유휴 세션 정리, 예약 실행 | 시작 전 |

## 필요한 것

Claude Code, [herdr](https://herdr.dev), Python 3, git. Windows 11과 Python 3.15에서 시험했다.

## 설치

1. 이 폴더를 `~/.claude/skills/chief-of-staff`에 링크한다.
2. chief-of-staff를 시작할 폴더의 `.claude/settings.json`에 훅을 등록한다. 파일이 없으면 건너뛰게 써야 링크가 끊겼을 때 다른 세션까지 막히지 않는다.

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Edit|Write|MultiEdit|NotebookEdit",
        "hooks": [
          {
            "type": "command",
            "command": "f=\"$HOME/.claude/skills/chief-of-staff/hooks/chief_write_guard.py\"; [ ! -f \"$f\" ] || python \"$f\""
          }
        ]
      }
    ],
    "SessionEnd": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "f=\"$HOME/.claude/skills/chief-of-staff/hooks/chief_session_end.py\"; [ ! -f \"$f\" ] || python \"$f\""
          }
        ]
      }
    ]
  }
}
```

3. herdr의 첫 탭에서 그 폴더의 Claude Code를 열고 `/chief-of-staff`를 실행한다.

처음 여는 레포에서는 Claude Code가 폴더를 신뢰하는지 묻는다. 리드나 작업자 탭이 여기서 멈추면 사용자가 직접 답한다. 이미 신뢰한 레포에서 만든 워크트리는 다시 묻지 않는다.

## 개인 설정과 상태

이 폴더에는 누구나 쓸 수 있는 코드와 지침만 있다. 개인 설정과 요청, 결정, 보고는 `~/.chief-of-staff/`에 둔다. `COS_HOME`으로 바꿀 수 있다.

| 자리 | 내용 |
|---|---|
| `config.json` | 개인 설정. 없으면 기본값을 쓴다 |
| `tracker.db` | 요청, 작업, 세션, 보고의 원본 |
| `lead-inbox.jsonl` | 새 보고를 알려 감시를 깨우는 통로 |
| `chief.lock` | 지금 chief-of-staff인 세션 |
| `tasks/`, `messages/`, `worktrees/` | 지시서, 전한 말, 작업자의 작업 폴더 |

`config.json`에 쓸 수 있는 값과 기본값은 `scripts/store.py`의 `DEFAULTS`에 있다.

## 막지 못하는 것

쓰기 차단 훅은 Edit와 Write 같은 편집 도구만 막는다. 셸 명령이나 스크립트 안에서 일어나는 쓰기, 머지, 게시는 막지 못한다.

## 시험

```
cd tests
python -m unittest
```

실제 herdr나 Claude를 띄우지 않고 가짜 herdr로 돈다.
