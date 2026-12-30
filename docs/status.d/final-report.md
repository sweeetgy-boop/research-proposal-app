# feat/final-report (2026-12-30, ADR 0137) 전달 사항

## 전달한 것
- 문서 종류 `final_report`, 주소 `/v1/final-reports…`, 설정 `config/final_report.yaml`(꺼짐), AI 단계 `llm.yaml stages.final_report`.
- `projects.yaml max_doc_bytes_by_kind`, `rra runs active` 의 `final_reports`.
- import-linter 계약 3건 추가.

## 병합 뒤 메인이 할 일
- `CLAUDE.md`·`docs/status.md`·ADR 목록.
- 편집 화면(#304, 병합됨)의 표에 `final_report` 의 칸을 더한다 — 따로 PR(`feat/final-report-edit`). 켜기 전에 한다.

## 켜기 전에 사람이 확인할 것
- 실제 보고서와 실제 AI 로 한 건 만들어 버려진 문장(`missing`)과 확인할 숫자의 수를 본다.
- 옳은 문장 살림 90% 이상·나쁜 문장 알림 없이 남음 10% 아래(ADR 0137 덧붙임 — 정식 측정 `f3b79835`: 흐름 95.2%·1/6, 처음 보는 묶음 86.7%·0/60. 살림이 모자라 고쳤고, 새 묶음으로 다시 재야 한다). 채우기 전에는 켜지 않는다.
- 셋째 정식 측정(`25d82b21`)은 새 묶음 살림 88.3%·놓침 0 — 살림이 모자라 다시 고쳤다(35·36번). **새 묶음으로 다시 재야 한다.**
- 값이 같아도 숫자·단위를 다른 글자로 적으면 표시한다(`writing.same_value_mark: true`). 푸는 것은 소유자가 정한다.
- 검토 뒤 고친 것(38~41번): 말로 적은 수·세는 단위 없는 수, 대상이 다른 셈, 최고·최대, 계획 이름, 까닭의 차례. 실제 AI 로는 아직 재지 않았다.
- 화면(K2-D): 응답의 `object_notices`·`title_notices`(K2_CONTRACT 18번).
- 올린 원본(보고서 하나에 150 MB 까지)이 매일 백업에 드는 크기와 시간.
