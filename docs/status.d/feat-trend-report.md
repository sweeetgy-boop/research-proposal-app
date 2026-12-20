# feat/trend-report (2026-12-19, ADR 0100) 전달 사항

## 전달한 것
- **연구동향보고서** — 메뉴 "연구정보실 › 연구동향보고서"(`/trends`, `/trends/:id`), 과제 폴더 동작 [연구동향보고서 만들기], 문서 종류 `trend_report`.
- **요청 때만 검색**: `POST /v1/trends/ai/report`·`/v1/trends/{id}/ai/refresh` 를 받았을 때만 기존 `LiveSearch.prepare` + 보는 사람 기준
  저장소 `hybrid_search` → 관련도 하한(`overlap.yaml evidence_floor`) → 자료원별 보충 검색. 예약·하루 일·구독 없음.
- **출처 있는 문장만**: AI 는 표식(`D1`…)으로 출처를 단 JSON 만, 서버가 검증(출처 없음·검색 집합 밖·지어낸 수치·근거 없는 정책·계획류 이름과 두 자리 이상 숫자 → 버림, 이유별 수. 지어낸 기관 이름·한글 수사는 걸리지 않는다).
  출처 목록 = 본문에서 인용된 자료만, 화면 순서 번호. 사람 편집은 `PUT /v1/trends/{id}` 에서 같은 규칙(422).
- **AI 실패**: 서술을 비우고 갈래별 자료 목록 + 사유. 자료가 없으면 AI 를 부르지 않는다.
- **한글 파일**: `GET /v1/trends/{id}/hwpx` — 서식 등록 없이 정리본 렌더러에 코드 안 서식(`rules.trend_report.REPORT_FORM`)을 준다
  (`config/forms/` 에 넣으면 서식 10종 고정 시험이 깨진다).

## 시험
- pytest +60 (`tests/domain/test_trend_report.py` 37, `tests/application/test_trend_report.py` 11, `tests/entrypoints/test_trends_api.py` 12).
- vitest +10 (`web/src/features/trends/trends.test.tsx`), e2e +2 (`web/e2e/trends.spec.ts` — 한 자씩 입력·한글 파일·390px).

## 검토 반영 (2026-12-20)
- 보이는 쪽은 `rules.verified` 하나 — 원본 출처 목록(문서 `meta.trends_catalog`, 공용 저장 경로가 바꿀 수 없음)과 지문으로 대조, 표시 글은 원본에서.
  자료 목록은 `materials_shown`(AI 를 불렀고 실패, 그 구획이 AI 실패)일 때만. 사람 편집은 글과 기존 번호 고르기만(출처는 만들 수 없음), 글 안 `[7]` 지움.
- 자료 범위는 문서·과제 소유자 기준(`rules.owner_principal`) — 관리자가 공용 계정 보고서를 다시 만들거나 공용 계정 과제에 만들어도 internal 0건.
- 국내·국외는 자료원·기관 태그·국가 정보로(언어 안 봄). 외부 전송 범위는 `llm.yaml external_llm.include_internal`.

## 공용 문서 경로 저장 규칙 (메인 #227 반영)
- `ext/trends.py` `DOC_KINDS = ("trend_report",)` + `ctx.add_doc_guard("trends", "trend_report", guard)`. 공용 경로로 만들기는 거절,
  공용 `PUT /v1/docs/{id}` 는 `rules.apply_full_content` — 문장 글·기존 출처 번호만 받고(전용 경로와 같은 `apply_edit`) 앱이 정한 칸
  (출처·자료 목록·검색 요약·AI 상태·주제 등)은 지금 문서 값을 둔다. 출처 없는 문장·없는 번호는 422(화면 문구).

## 남은 것
- 사람이 고친 문장 **글**은 출처 번호 규칙만 통하고 글 자체(수치·이름)는 검사하지 않는다(어느 경로든 같다).
- OpenAlex 문서에 국가 정보가 저장되지 않아 국내 기관 태그가 없는 OpenAlex 자료는 국외로 분류된다.
