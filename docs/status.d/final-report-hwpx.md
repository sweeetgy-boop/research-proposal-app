# feat/final-report-hwpx (2026-12-30, ADR 0138) 전달 사항

## 전달한 것
- 포트 `FinalReportRendererPort`, 구현 `adapters/rendering/final_report_hwpx.py`, 알림 문구·출처 표기 `domain/rules/report_notices.py`, 표지 설정 `config/final_report.yaml layout.cover`.
- 시험용 가짜 `tests/fakes_final_report.py`, 지어낸 견본 `python -m tests.final_report_sample <파일.hwpx>`.

## 사람이 확인할 것
- 한/글로 견본을 열어 표지·쪽 번호·목차 새로 고침을 보는 것.
- 표지 색조, 로고 파일과 사용 기준, 제출문·주의사항에 적을 문장(설정 `notes`).
