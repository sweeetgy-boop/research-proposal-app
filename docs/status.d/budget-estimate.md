# feat/budget-estimate (2026-12-24, ADR 0115) 전달 사항

## 전달한 것
- **설정** `config/budget.yaml`: 근거(수행기준 제18조 제2항·별표 5 — 수행기준 최종 개정 2026. 2. 25. / 세칙 별지 제3호서식 7 — 세칙
  최종 개정 2026. 6. 19., 별표·서식 자체의 개정 표기는 없다), 세목 여섯(계산식 설명·근거·산정기준 요지·미지급 표시), 연구활동비 네
  구분, 상한율 5%·줄 수 30·금액 상한. 계산 규칙과 어긋나면 앱이 뜨지 않는다. `config/plans.yaml` 과 상한율이 다르면 조립이 멈춘다.
- **계산**: `domain/rules/plan_budget`(넓힘 — `derive`·`max_amount`·`net_total`·줄 금액 도우미, 기본값은 종전 동작)·
  `domain/rules/budget_estimate`(입력 정리·성명 비우기·설정 밖 비목 거절·두 금액·본문 금액·문서 내용·화면 문구)·
  `domain/models/budget`(설정·`EstimateResult`). 연구계획서의 `BudgetInput`·`BudgetResult` 는 그대로.
- **문서** `budget_estimate`("연구개발비 산출내역(안)") — 제안서 하나에 하나(`meta.run_id`), 표식 `budget.estimate`.
- **REST** `/v1/budget`(만들기·열기)·`/config`·`/runs/{run_id}`(요약)·`/{doc_id}`(읽기·저장)·`/{doc_id}/compute`(계산만).
- **본문 금액**: [저장] 때 고른 기준(실제 소요예산|총계)의 금액과 예산과목을 제안서 요청의 기존 칸에 — `RunManager.regenerate` 의
  "입력만 저장" 갈래(미리 보기로 양식 칸만 바뀌는지 확인한 뒤). 넣지 못하는 상태에서는 산출내역만 저장하고 까닭을 응답에.
- **웹** `web/src/features/budget/`: 과제 폴더 패널, 편집기 `/budget/:docId`, 다른 기능이 끼우는 자리 `sections.ts`.

## 다른 기능이 쓰는 법
- `ctx.services["budget"]`(= `BudgetDesk`): `estimate_for_run(owner, run_id) -> Estimate | None`(지금 버전의 입력·결과·`attach`·
  `body_basis`·`account`), `find_for_run`, `content(doc)`, `compute(raw)`, `settings`.
- 규칙: `budget_estimate.compute(inp, settings)`·`summary(result, settings)`·`config_view(settings)`·`for_plan(inp, settings)`.
- 웹: `sections.ts` 의 `sections` 에 `{ id, slot: "top" | "bottom", lazy }` 한 줄, 요약은 `useRunBudget(runId)`.

## 시험
- pytest: 규칙 76·설정 17·흐름 15·REST 21·되돌리기 3 + `test_rollback_safety.py CASES` 1.
- vitest `budget.test.tsx` 14, e2e `budget.spec.ts` 2.

## 남은 것
- 별첨 HWPX·넣기/빼기 연결(ADR 0116·0117), 유사과제 연구비 참고(0118), AI 품목·산출근거 제안·도움말(0119), 연구계획서로 넘기기.
- 본문 금액은 지금 `regenerate` 의 "입력만 저장" 갈래를 쓴다 — 별첨 틀의 전용 메서드가 들어오면 바꾼다.
- 사용 실적 탭에 이 기능의 줄은 없다(문서 종류별 표에만 센다).
- 한/글로 열어 본 것은 없다(이 PR 은 한글 파일의 모양을 바꾸지 않는다 — 소요예산 칸의 값만).
