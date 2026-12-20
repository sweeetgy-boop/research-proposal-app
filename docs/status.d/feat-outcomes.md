# feat/outcomes (2026-12-21, ADR 0097) 전달 사항

## 전달한 것
- **예상 성과 추천**(`outcomes`, `/v1/outcomes`, `config/outcomes.yaml`): 특허명·논문명 후보(안) 갈래마다 0~5개, 제목(안)·나온 항목·비슷한 기존 건 1~3건·차이점.
  검색은 요청할 때만(실시간 검색 + 저장 자료 검색, 문서 소유자 기준 범위), 같은 내용 제외·"확인된 유사 건 없음"·근거 부족 안내·AI 실패 안내.
- **고른 것만 넣기**: `POST /v1/outcomes/{id}/apply` → 연구계획서 `effect_technical`·`dissemination` 끝에 규칙 문장, B2 저장 규칙(`ctx.guard_content`)을 지난다.
- **공용 패널 자리**: `FeatureManifest.panels`(slot `precheck`·`plan`) + `app/FeaturePanels.tsx`, ② 화면·연구계획서 화면에 한 줄씩.
- 문서 종류 `expected_outcomes` 저장 규칙(공용 만들기 422, 공용 고치기는 고르기만).

## 시험
- pytest +55, vitest +11(패널 자리 5·기능 6), e2e `outcomes.spec.ts` 2건(과제 폴더 → 계획서 넣기, ② 패널, 390px).

## 남은 것
- 제안서(run) 본문 반영, 같은 내용 기준 값 표본 재측정, openapi 재생성(메인).
