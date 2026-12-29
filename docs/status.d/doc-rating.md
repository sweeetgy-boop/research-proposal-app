# feat/doc-rating (2026-12-29, ADR 0131) 전달 사항

## 전달한 것
- 문서 한 줄 평가: `POST /v1/ratings/ask`·`/answer`, `GET /v1/admin/ratings`, 설정 `config/ratings.yaml`, 저장 `data/ratings/`(백업 묶음 `ratings`), 지문 비밀 `data/ratings_key/`(처음 쓸 때 생김, 백업에 넣지 않음).
- 웹 `features/ratings`(물음 상자 하나 + 관리자 탭), 내려받기 자리 10곳에 `askRating(…)` 한 줄.
- import-linter 계약 2건 추가.

## 병합 뒤 메인이 할 일
- `docs/openapi.json`·`web/src/api/schema.d.ts` 다시 만들기(새 경로 3), `CLAUDE.md`·`docs/status.md`·ADR 목록·`pending.md`.
- 작성 가이드·시범 안내에 한 줄(내려받은 뒤 한 번 묻는다, 누가 답했는지는 저장하지 않는다).
