# feat/outcomes-utilization (2026-12-25, ADR 0123) 전달 사항

## 전달한 것
- 마무리 자동 채움에서 실용화 계획 제외(`domain/rules/utilization`, `RunManager._confirm_for_finalize`), 점검 응답 `unchecked`, "차"는 AI 제안에서 제외.
- 체크 제안·본문 넣기: `domain/rules/outcome_checks`, `usecases/outcome_use.OutcomeUse`(`desk.use`), `RunManager.add_confirmed`(더하기만),
  REST `GET·POST /v1/outcomes/{id}/checks`·`POST /v1/outcomes/{id}/apply-proposal`, 예상 성과 문서의 새 칸 `checked`.
- 웹: `features/outcomes/UtilizationChecks`(과제 폴더·연구계획서·⑥ 최종 마무리), 연구계획서의 체크 칸 편집.
- 공유 본문은 고른 것만(`domain/rules/outcomes_share`). J1 의 임시 안내(`applies`·`outcomes-saved-only`·`ONLY_OTHERS`)는 없앴다.

## 다음 PR 이 쓸 것
- "예상 성과(안):" 줄을 실적으로 읽지 않으려면 `domain/rules/planned_lines.without_planned(글)`.
- 고른 성과 목록은 `rules.outcome_checks.picked(settings, content)`.

## 병합 뒤 메인이 할 일
- `CLAUDE.md`·`docs/status.md`·ADR 목록·`pending.md` 한 줄씩. 동료 안내(pilot-guide·작성 가이드)에 "실용화 계획은 직접 체크" 한 줄.
