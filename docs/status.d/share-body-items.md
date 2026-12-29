# feat/share-body-items (2026-12-29, ADR 0127) 전달 사항

## 전달한 것
- `domain/rules/share_items`(종류별 읽는 규칙 `READERS`, 줄임·항목 상한), `ShareDesk.body`(늘 허용 목록을 지난 문서), 응답 `notices`(머리 안내), 웹 `SharedDoc` 의 안내 상자.
- `rules/shares.body_items` 와 임시 읽기는 없앴다. 예상 성과(안)의 비슷한 기존 건·바탕 글도 보인다.
- 시험 `tests/domain/test_share_items.py`·`tests/entrypoints/test_share_items_api.py`·`web/e2e/shares-body.spec.ts`(14종).

## 병합 뒤 메인이 할 일
- `CLAUDE.md`·`docs/status.md`·ADR 목록·`pending.md` 한 줄씩. 새 경로·설정·의존성·이주 없음.
