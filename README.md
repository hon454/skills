# skills

여러 레포에서 함께 쓰는 에이전트 스킬 모음. Claude Code 플러그인 마켓플레이스로 설치한다.

| 스킬 | 하는 일 | 상태 |
|---|---|---|
| [chief-of-staff](skills/chief-of-staff/README.md) | 관리 세션 하나가 요청을 맡기고 확인하고 보고한다 | 구축 중 |

## 설치

```
claude plugin marketplace add hon454/skills
claude plugin install hon454-skills@hon454
```

스킬 하나만 쓰려면 레포를 클론하고 `skills/<이름>` 폴더를 `~/.claude/skills/<이름>`에 링크한다.

## 구조

스킬은 `skills/<이름>/SKILL.md`에 둔다.

## 라이선스

[MIT](LICENSE)
