# fix/ingest-own-summary-guard (2026-12-24, ADR 0111) 전달 사항

## 전달한 것
- **사내 공시 요약문 보호**: `domain/rules/dedup.py` — `is_own_summary`·`overwrites_own_summary`·`dedup_guarded`(`Deduped(kept, refused)`),
  `should_replace` 도 같은 판정을 먼저 본다. 저장된 사내 요약문은 같은 번호의 다른 문서가 근거 수준과 무관하게 덮지 못하고, 같은 묶음에서는
  근거 수준이 같거나 낮은 다른 문서가 밀려난다(원문 > 요약 은 그대로).
- **거절 + 보고**: `application/usecases/ingest_sources.py` — 거절된 문서는 저장하지 않고 처리 완료로 넘기지 않는다(inbox 에 남아 다음
  적재에서도 다시 보고). `IngestReport.refused`(소스별 건수)·`refusals`(`IngestRefusal` — 번호·가리킴·파일 이름, 제목 없음). `rra ingest`
  출력에 건수·항목별 한 줄·넣는 법, `--json` 에 같은 칸. 종료 코드는 그대로.
- 적재 진입점은 CLI 하나(REST·MCP·Streamlit 없음). `dedup`·`should_replace` 를 쓰는 곳은 적재뿐 — 실시간 검색·차단 판정 무관.

## 시험
- `tests/domain/test_dedup_own_summary.py`(규칙 표), `tests/application/test_ingest_own_summary_guard.py`(가짜 저장소·소스),
  `tests/adapters/alio/test_own_summary_guard.py`(실제 정규화 함수 + SQLite + inbox 폴더로 재현), `tests/entrypoints/test_cli_ingest_refusals.py`.

## 남은 것
- 이미 덮인 문서는 되살리지 않는다(공시완료 폴더를 다시 적재하면 사내 요약문이 덮는다).
- 같은 묶음에 같은 제목의 알리오 원문이 있으면 사내 요약문은 그 묶음에서 저장되지 않는다(원문 > 요약, 종전 그대로).
- 실제 알리오 자료·실제 공시완료 폴더로 확인한 적 없음(지어낸 자료).
- CLAUDE.md 의 "공시 목록 없이 알리오 요약 글만 적재하면 같은 제목의 사내 요약문이 덮인다" 문장은 메인이 고친다(이제 거절된다).
