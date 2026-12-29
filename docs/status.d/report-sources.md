# feat/report-sources (2026-12-30, ADR 0135) 전달 사항

## 전달한 것
- 파일 읽기 포트 `SourceReaderPort` 와 네 형식 어댑터, 여러 파일을 읽는 `ReadSources`, 조립 도우미 `compose_ext/_sources.source_reader(parts)`, 설정 `config/source_reader.yaml`.
- 지어낸 보고서 만들기 `tools/make_sample_reports.py <폴더> [--size MB]`, 다음 기능의 시험용 가짜 `tests/fakes_sources.py`.
- import-linter 계약 3건 추가.

## 병합 뒤 메인이 할 일
- `CLAUDE.md`·`docs/status.md`·ADR 목록. API 명세는 바뀌지 않는다(새 경로 없음).

## 사람이 확인할 것
- 한글·워드가 만든 실물 보고서(HWP·HWPX·DOCX·PDF)로 읽어 보는 것 — 시험은 직접 쓴 최소한의 파일로만 했다.
