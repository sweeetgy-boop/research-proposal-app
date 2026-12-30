# feat/final-report-web (2026-12-30, ADR 0140) 전달 사항

## 전달한 것
- 과제 폴더 패널과 `/final-reports/:docId` 화면(`web/src/features/finalReport/`), 타입 만들기 `npm run gen:final-report`, e2e `final-report.spec.ts`.

## 남은 일
- 본문 고치기를 편집 화면(ADR 0133·0136)과 잇기 — 서버 칸 표가 들어온 뒤 따로. 그 전에는 못 채운 문단에 "직접 고쳐 주십시오" 글만 보인다.
- 스위치 `config/final_report.yaml` 켜기는 소유자 확인 뒤 따로.

## 사람이 확인할 것
- 실물 자문·용역보고서로 처음부터 끝까지, 만든 한글 파일을 한/글로 열어 보기, 실제 휴대전화와 사파리.
