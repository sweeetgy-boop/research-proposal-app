# feat/budget-appendix (2026-12-24, ADR 0117) 전달 사항

## 전달한 것
- 별첨 "연구개발비 산출내역(안)": `domain/rules/budget_appendix.appendix_of` → `BudgetAppendixSource` → 별첨 틀(ADR 0116).
- 넣기·빼기: `PUT /v1/budget/{doc_id}/attach`, ⑥ 마무리 패널 `FinalizePanel.tsx`, 편집기의 "별첨을 만들 수 없습니다" 안내.
- 본문 금액을 `RunManager.set_budget` 으로(쓰는 중·검토 중·이전 양식에서만 넣지 못한다).
- 연구계획서로 이어 쓰기: `PlanBudgetPort.budget_for_plan`, 안내는 `plan.notices`.

## 남은 것
- 한/글로 열어 확인(쪽 나눔·칸 폭), CLI·MCP·Streamlit 마무리에는 별첨 없음.
