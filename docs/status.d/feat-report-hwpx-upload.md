# feat/report-hwpx-upload (2026-12-22, ADR 0110) 전달 사항

## 전달한 것
- **보고서 한글 파일 올리기**(`reports`, `/v1/reports`, `config/reports.yaml`): 과제 폴더 "보고서 (중간·완료)" 패널 [한글 파일 올리기] —
  중간·완료 고르기 → 파일 고르기 → 올림 → "읽은 칸 n개 · 못 읽은 칸 n개 · 길어서 비운 칸 n개" + 칸별 결과 → [내용 넣기·고치기]로 이어짐.
  붙인 보고서에는 [한글 파일 다시 올리기](적힌 내용이 있으면 덮어쓰기 확인). 칸별 붙여넣기는 그대로.
- 읽기: 포트 `ReportReaderPort` → 유스케이스 `ReadReportHwpx` → 어댑터 `SandboxReportReader`(격리 자식 파서 `report_hwpx` — 단락·표
  짜임 + **칸 찾기까지 자식 안에서**, 부모는 `rules.checked` 로 결과만 다시 맞춘다), 규칙 `domain/rules/report_upload`(서식 등록 anchor 를
  거꾸로 읽는다). 양식 원본을 채운 파일과 항목 정리본 둘 다 읽는다.
- 인쇄된 안내 글은 서버의 양식 원본을 같은 규칙으로 읽은 것과 견줘 거른다(문구를 저장소에 옮기지 않는다).
- 보고서 문서는 종전 꼴 그대로(`report`·`{values, report_phase}`), 읽은 결과는 `meta.report_upload`, 원본은 `files/original.hwpx`(보관만).

## 시험
- pytest: 규칙 77·유스케이스 11·어댑터 41(실제 자식 프로세스 — 가짜 양식 왕복·정리본 왕복·행 끼움/삭제·깨진 zip·zip 폭탄·DTD·XML 외부
  엔티티·자식 시간 상한·동시 실행 상한·실물 원본 왕복 skipif)·REST 20. vitest 6, e2e `reports.spec.ts` 3건(앱이 내려 준 파일 올리기·한 자씩 입력·다시
  올리기 확인·390/360px).

## 남은 것
- **한/글로 직접 저장한 실물 파일**을 올려 본 확인(없음).
- 운영 서버에 양식 원본(`data/templates/bylaw_annex06_original.hwpx`)이 있는지 확인 — 없으면 안내 글을 거르지 못한다(ADR 0110).
- 선택 칸·표는 읽어 값에 넣지만 패널의 내용 화면은 글 칸만 보인다(종전 그대로).
- openapi·웹 타입 재생성, CLAUDE.md 단락, import-linter 계약(읽기 어댑터가 AI·HTTP 를 import 하지 않음)은 메인 통합 때.
