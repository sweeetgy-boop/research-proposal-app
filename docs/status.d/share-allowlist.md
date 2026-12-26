# fix/share-allowlist (2026-12-26, ADR 0125) 전달 사항

## 전달한 것
- `domain/rules/shared_view`(종류별 허용 목록 `RULES`·`NOT_SHARED`, 응답 바깥 칸 `RESPONSES`), `ctx.read_doc` 이 늘 적용. 훅 `ctx.add_shared_content` 제거.
- 기능 화면 6개의 공유 응답과 공용 `GET /v1/docs/{id}`, 동향보고서·특허 한글 파일, 공유 만들기 거절(규칙 없는 종류).
- 전수 시험 `tests/shared_samples.py`·`tests/entrypoints/{shared_crawl,test_shared_view_api}.py`·`tests/domain/test_shared_view.py`, 웹 `features/shares/responses.test.tsx`.

## 병합 뒤 메인이 할 일
- `CLAUDE.md`(훅 `add_shared_content` 문장 고치기 포함)·`docs/status.md`·ADR 목록·`pending.md` 한 줄씩. 새 경로·설정·의존성 없음.
