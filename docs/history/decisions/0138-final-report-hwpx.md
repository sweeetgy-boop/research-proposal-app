# ADR 0138 — 연구보고서(최종보고서) 한글 파일 (2026-12-30, feat/final-report-hwpx)

## 배치
| 자리 | 것 |
|---|---|
| domain/models | (K2-B) `final_report` · `final_report_settings` — 이 PR 은 표지 구획(`CoverSettings`·`CoverGeometry`)만 고친다 |
| domain/rules | (K2-B) `report_layout` 의 번호 · **`report_notices`** 알림 문구와 출처 표기 |
| application/ports | **`final_report_renderer`** `FinalReportRendererPort.render(report, layout, numbered, images) -> RenderedReport(data, notices)` |
| application/usecases | 없음 — 부르는 흐름은 K2-B |
| adapters/rendering | **`final_report_hwpx`** 렌더러(구성의 차례) · `_report_parts` 구성별 내용 · `_report_cover` 표지 도형 · `_report_table` 표 격자 · `_report_xml` 글자·단락 모양과 조각 · `_report_package` 파일 묶음·쪽 어림 |
| compose_ext · api/ext · web | 없음 — K2-B · K2-D |
| config | `final_report.yaml` 의 `layout` 을 읽는다. 표지의 글꼴·색·치수(mm)도 여기 |
