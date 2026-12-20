# feat/trend-report (2026-12-19, ADR 0100) 전달 사항

## 전달한 것
- **연구동향보고서** — 메뉴 "연구정보실 › 연구동향보고서"(`/trends`, `/trends/:id`), 과제 폴더 동작 [연구동향보고서 만들기], 문서 종류 `trend_report`.
- **요청 때만 검색**: `POST /v1/trends/ai/report`·`/v1/trends/{id}/ai/refresh` 를 받았을 때만 기존 `LiveSearch.prepare` + 보는 사람 기준
  저장소 `hybrid_search` → 관련도 하한(`overlap.yaml evidence_floor`) → 자료원별 보충 검색. 예약·하루 일·구독 없음.
- **출처 있는 문장만**: AI 는 표식(`D1`…)으로 출처를 단 JSON 만, 서버가 검증(출처 없음·검색 집합 밖·지어낸 수치·근거 없는 이름 → 버림, 이유별 수).
  출처 목록 = 본문에서 인용된 자료만, 화면 순서 번호. 사람 편집은 `PUT /v1/trends/{id}` 에서 같은 규칙(422).
- **AI 실패**: 서술을 비우고 갈래별 자료 목록 + 사유. 자료가 없으면 AI 를 부르지 않는다.
- **한글 파일**: `GET /v1/trends/{id}/hwpx` — 서식 등록 없이 정리본 렌더러에 코드 안 서식(`rules.trend_report.REPORT_FORM`)을 준다
  (`config/forms/` 에 넣으면 서식 10종 고정 시험이 깨진다).

## 시험
- pytest +60 (`tests/domain/test_trend_report.py` 37, `tests/application/test_trend_report.py` 11, `tests/entrypoints/test_trends_api.py` 12).
- vitest +10 (`web/src/features/trends/trends.test.tsx`), e2e +2 (`web/e2e/trends.spec.ts` — 한 자씩 입력·한글 파일·390px).

## 남은 것
- 공용 `PUT /v1/docs/{id}` 는 이 문서의 내용을 출처 검사 없이 바꿀 수 있다(기능별 저장 검증 훅이 없음) — 화면·한글 파일은 출처가 맞는 문장만
  그린다. 공용 경로에 문서 종류별 검증 훅이 생기면 `rules.trend_report.apply_edit` 를 건다.
- 기존 웹 시험 `src/app/registry.test.ts`·`src/components/frame/frame.test.tsx` 가 "지금 보이는 메뉴는 연구작업실뿐" 으로 고정돼 있어 이 기능의
  메뉴 때문에 4건이 깨진다(지시대로 고치지 않음 — 메인이 menu.spec 처럼 부분열 검사로 일반화).
