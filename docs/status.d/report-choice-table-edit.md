# feat/report-choice-table-edit (2026-12-24, ADR 0114) 전달 사항

## 전달한 것
- **보고서 선택 칸·표 고치기**: 과제 폴더 "보고서 (중간·완료)" 패널 [내용 넣기·고치기] — 서식(세칙 별지 제6호) 순서대로 글 칸·선택 칸·표.
  선택 칸은 서식의 선택지 그대로(하나 고르기 + "고르지 않음", 여럿은 체크), 표는 줄마다 카드(줄 더하기·지우기, 200줄·칸 5,000자).
  올린 한글 파일의 "못 읽은 칸"·"확인할 칸" 안내가 선택·표에도 붙고 손대면 사라진다. [저장]에서 한 번, 고친 칸만 바꿔 보낸다.
- 웹: `web/src/features/reports/ContentEditor.tsx`(화면)·`model.ts`(값의 꼴 — 순수 함수), `api.ts`(서식 항목에 선택지·열·행).
- 서버: 서식이 붙은 보고서의 선택·표 값은 공용 경로가 이미 서식 규칙으로 본다(그대로). `domain/rules/report_phase.report_content` 에
  표 칸 5,000자(`check_table_cells`)와 서식 없이 붙인 보고서의 값 모양 확인(`check_shapes`)을 더했다 — 둘 다 새로 넣거나 바꾼 값만.
  공용 파일 `project_routes.py` 는 `spec=` 을 넘기는 최소 변경.
- 시험 표 `tests/fixtures/reports/edit_cases.json` — 화면이 만드는 값과 서버 서식 규칙·상한을 파이썬·웹 시험이 함께 맞춘다.

## 시험
- pytest: `tests/domain/test_report_edit_rules.py` 34, `tests/entrypoints/test_reports_edit_api.py` 8(틀린 선택지·초과 행·모르는 열 422,
  손대지 않은 왕복, 고친 값이 한글 파일에 실림(정리본·가짜 양식), 서식 없는 보고서, 표 칸 상한, 홍보문 자료 판정 그대로, 남의 문서 404·잠긴 문서 409).
- vitest `editor.test.tsx` 35, e2e `reports-edit.spec.ts` 2(올리기 → 선택·표 고침 → 저장 → 다시 열기 → 내려받기, 390px).

## 남은 것
- 한/글로 저장한 실물 보고서 파일로 올려 고쳐 본 확인(없음).
- 올리기는 표 칸 길이를 보지 않는다(읽은 대로 저장) — 긴 표 칸을 "길어서 비운 칸"으로 돌릴지는 다음에.
