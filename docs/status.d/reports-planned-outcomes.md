# feat/reports-planned-outcomes (2026-12-25, ADR 0124) 전달 사항

## 전달한 것
- "계획했던 성과": `domain/rules/planned_outcomes`, `ports/planned_outcomes`, `usecases/planned_outcomes`, `GET /v1/reports/projects/{project_id}/planned`,
  웹 `features/reports/{planned.ts,PlannedOutcomes.tsx}`.
- 분야 칸: `report_phase.with_confirmed_field`(한글 파일), 웹 `planned.fieldToShow`·`withField`(고치는 화면).
- 공용 파일의 최소 변경: `project_routes.doc_hwpx_route` 한 자리.

## 병합 뒤 메인이 할 일
- `rra api schema` → `npm run gen:api`(새 읽기 경로 1개 — 화면은 손으로 적은 타입을 쓰므로 없어도 돈다).
- `CLAUDE.md`·`docs/status.md`·ADR 목록·`pending.md` 한 줄씩.
