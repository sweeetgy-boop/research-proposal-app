# feat/example-project (2026-12-29, ADR 0130) 전달 사항

## 전달한 것
- 홈 [예시 보기] → `/examples`(문서 4종 탭, 읽기만), `GET /v1/examples`·`GET /v1/examples/{example_id}`, 스위치 `config/examples.yaml`.
- 자료 `config/examples/platform-lighting/` — 모두 지어낸 글. 맞물림은 `tests/test_example_content.py` 가 앱의 규칙으로 확인.
- import-linter 계약 2건 추가(기존 21건 그대로), 예외 없음.

## 병합 뒤 메인이 할 일
- `rra api schema` → `docs/openapi.json`, `npm run gen:api`(새 GET 2건).
- CLAUDE.md·`docs/architecture.md`·`docs/status.md`·timeline 합치기, 결정 목록에 0130.
- 서식 등록(제2·3호, 수행기준 제2호)이나 연구개발비·예상 성과 규칙을 고치면 예시 자료도 함께 고친다(시험이 알린다).
