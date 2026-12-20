# feat/patents (2026-12-21, ADR 0104) 전달 사항

## 전달한 것
- **특허 문서 3종** — 메뉴 "연구작업실 › 특허 문서"(`/patents`, `/patents/:id`), 과제 폴더 동작 [특허 문서 만들기], 문서 종류
  `prior_art`·`invention_disclosure`·`patent_spec`(공용 경로 저장 규칙 — 만들기 거절, 사람 칸만 고치기, 발명자·기여도 늘 빈칸).
- REST `/v1/patents…`: `ai/prior-art`·`{id}/ai/disclosure`·`{id}/ai/spec`(AI), `{id}/check`(점검 — AI 없음), 목록·한 건·`{id}/hwpx`.
- 도면 부호·용어 일치 점검 `domain/rules/patent_terms.py`(순수) — 만든 뒤·저장할 때마다·[다시 점검](저장 전 글).
- 한글 파일: 기능 전용 정리본 렌더러(`adapters/rendering/patent_draft.py`) — 첫 줄 "변리사 검토용 초안".

## 남은 것 (사람 입력)
- **사내 직무발명 신고서 양식 원본 필요** — 지금은 일반 항목 정리본(화면에 "사내 양식과 다를 수 있습니다").
- 공개 특허 작성 스킬·템플릿은 참고하지 않았다(라이선스 문제 회피 — 메인 결정).

## 시험
- pytest +124, vitest +7 (`web/src/features/patents/patents.test.tsx`), e2e +1 (`web/e2e/patents.spec.ts` — 한 자씩 입력·한글 파일 3개 첫 줄·390px).
