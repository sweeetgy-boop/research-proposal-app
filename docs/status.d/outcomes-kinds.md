# feat/outcomes-kinds (2026-12-25, ADR 0122) 전달 사항

## 전달한 것
- 종류 설정 `config/outcomes.yaml kinds`(모델 `domain/models/outcome_kinds.OutcomeKind`), 규칙 `domain/rules/outcome_kinds`·`outcome_facts`·`outcome_text`,
  지시문 `prompts/outcomes_kinds.md`, 저장 칸 `more`·`more_chosen`·`asked`·`field_guess`.
- 과제 분야: `domain/{models,rules}/research_field`, `application/services/outcome_fields`, `adapters/outcomes`(`data/outcomes/fields/`),
  REST `GET·PUT /v1/outcomes/projects/{project_id}/field`, 과제 응답 칸 `outcomes = {field, field_label}`.
- 공용 파일의 최소 변경: 백업 묶음 `composition._FEATURE_BACKUP_DIRS`, 그 이름표 `cli._FEATURE_ARCHIVE_LABELS`, import-linter 계약 한 건에 `rra.adapters.outcomes`.

## 다음 PR 이 쓸 것
- 실용화 계획 체크·반영: `OutcomeKind.checks`, `rules.outcome_kinds.kind_lines(settings, key, title, label=)`, 문서의 `more_chosen`.
  화면의 "넣기는 지금 특허·논문만" 안내(`OutcomesCard` `outcomes-saved-only`, 응답 `applies`)와 `rules.ONLY_OTHERS` 를 함께 없앤다.
- 보고서 패널: `OutcomeKind.report_group`, `ctx.services["outcomes"].project_field(owner, project_id)`(확인한 값만, 예외 없음).

## 병합 뒤 메인이 할 일
- `CLAUDE.md`·`docs/status.md`·ADR 목록·`pending.md` 한 줄씩. 배포 뒤 추천 한 번의 호출 수·응답 시간·토큰 실측.
