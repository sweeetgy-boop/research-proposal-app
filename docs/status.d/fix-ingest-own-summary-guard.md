# fix/ingest-own-summary-guard (2026-12-24, ADR 0111) 전달 사항

## 전달한 것
- **사내 공시 요약문 보호**: `domain/rules/dedup.py` — `is_own_summary`·`overwrites_own_summary`·`dedup_guarded`(`Deduped(kept, refused)`),
  `should_replace` 도 같은 판정을 먼저 본다. 기준은 문서 번호 — 저장된 사내 요약문은 같은 번호의 다른 문서가 근거 수준과 무관하게 덮지
  못하고, 같은 묶음에서 사내 요약문과 번호가 같은 다른 문서는 거절, 번호가 다른 문서는 제목이 같아도 합치지 않고 둘 다 저장한다
  (원문이어도 — 함께 적재 = 따로 적재).
- **같은 번호·다른 제목 충돌**(기존 문제): 같은 묶음에 번호는 같고 제목이 다른 문서가 있으면 저장소에서 번호가 부딪혀 적재 전체가
  예외로 끝났다 — 이제 하나만 남긴다(사내 요약문이 끼면 다른 쪽은 거절, 아니면 근거 수준이 높은 쪽).
- **거절 + 보고**: `application/usecases/ingest_sources.py` — 거절된 문서는 저장하지 않고 처리 완료로 넘기지 않는다(inbox 에 남아 다음
  적재에서도 다시 보고). `IngestReport.refused`(소스별 건수)·`refusals`(`IngestRefusal` — 번호·가리킴·파일 이름, 제목 없음). `rra ingest`
  출력에 건수·항목별 한 줄·넣는 법, `--json` 에 같은 칸. 종료 코드는 그대로.
- 적재 진입점은 CLI 하나(REST·MCP·Streamlit 없음). `dedup`·`should_replace` 를 쓰는 곳은 적재뿐 — 실시간 검색·차단 판정 무관.

## 시험
- `tests/domain/test_dedup_own_summary.py`(규칙 표), `tests/application/test_ingest_own_summary_guard.py`(가짜 저장소·소스),
  `tests/adapters/alio/test_own_summary_guard.py`(실제 정규화 함수 + SQLite + inbox 폴더로 재현), `tests/entrypoints/test_cli_ingest_refusals.py`.

## 남은 것
- 이미 덮인 문서는 되살리지 않는다(공시완료 폴더를 다시 적재하면 사내 요약문이 덮는다).
- 사내 요약문과 제목이 같은 다른 번호의 문서(알리오 원문·짝이 맞은 알리오 요약)는 중복 제거되지 않고 나란히 저장된다.
- 작은 `--limit` 에서는 거절된 파일이 줄을 막는다(기본 5000 은 문제없음 — 치우거나 이름을 바꾸면 풀린다).
- 실제 알리오 자료·실제 공시완료 폴더로 확인한 적 없음(지어낸 자료).
- CLAUDE.md 의 "공시 목록 없이 알리오 요약 글만 적재하면 같은 제목의 사내 요약문이 덮인다" 문장은 메인이 고친다(이제 거절된다).
