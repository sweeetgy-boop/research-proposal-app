# feat/report-hwpx-download (2026-12-25, ADR 0120) 전달 사항

## 전달한 것
- **보고서 [한글 파일 내려받기]**: 과제 폴더 "보고서 (중간·완료)" 패널. 받는 중 표시·중복 누름 방지, 빈 양식 안내, 원본 채움/항목 정리본 안내,
  실패 문구(칸을 못 찾은 항목 이름), 서식 없이 붙인 보고서는 까닭. 웹 `features/reports/{DownloadReport.tsx,useReportDownload.ts}`.
- 서버 `GET /v1/docs/{id}/hwpx`: 응답 머리 `x-rra-form: original|outline`, 값 칸이 없는 보고서는 빈 양식(종전 409).
- 서식 등록 `fill_style: plain`(별지 제6호만): 새로 넣은 값의 글자에서 회색·기울임을 뺀다. 다른 서식의 결과는 그대로.

## 남은 것
- 한/글로 열어 본 확인(없음) — 글이 한 쪽을 넘는 칸이 잘려 보이는지 먼저 볼 것(원본의 표가 모두 "글자처럼 취급").
