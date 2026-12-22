# skills

여러 레포에서 함께 쓰는 스킬을 담은 **공개** 레포다. 플러그인 `hon454-skills` 하나로 배포한다.

- 스킬은 `skills/<이름>/SKILL.md`에 둔다. 이름은 영어 kebab-case로 쓴다.
- 여기 있는 모든 줄은 누구나 읽는다. 스킬은 어느 컴퓨터, 어느 레포에서도 통하게 쓴다. 개인 경로, 비공개 프로젝트 이름, 비밀값이 필요하면 설정이나 인자로 받는다.
- 스킬을 추가하거나 이름을 바꾸면 `README.md`의 목록도 고친다.
- 매니페스트를 고친 뒤에는 `claude plugin validate . --strict`를 통과시킨다.
- 스킬이 바뀌면 `.claude-plugin/plugin.json`의 `version`을 올린다. 올려야 설치한 쪽에 업데이트가 간다.
