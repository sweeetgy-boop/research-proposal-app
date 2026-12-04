# chore/nightly-ingest-local-only (2026-12-04) 전달 사항

## 전달한 것
- **야간 적재 대상** `deploy/launchd/com.rra.ingest.plist` 의 `--source` 를 `alio,alio_summary,own_projects,own_docs` 로 줄였다.
  운영 설치본(`~/Library/LaunchAgents`)은 2026-12-04 에 같은 값으로 바꿔 다시 등록했다(이 PR 은 저장소 사본을 맞춘다 — 배포 불필요).
- **시험** `tests/deploy/test_launchd_plists.py` — 대상이 로컬 inbox 네 가지뿐이고 OpenAlex·ScienceON·NTIS·KIPRIS 가 없음.
- **문서** `deploy/README.md` §2 표, `config/live_search.yaml` 머리말, ADR 0066, `CLAUDE.md` 한 줄.

## 남은 것
- `docs/status.md` ④ "사전 적재·갱신" 행과 `docs/architecture.md` §4.12·§4.13 의 야간 적재 설명은 통합 때 ADR 0066 에 맞춘다.
- KIPRIS Plus 무료 한도의 실제 값(활용신청 기준)은 아직 확인하지 않았다 — `live_search.yaml kipris_kr.daily_cap` 500 은 보수값.
- 정책 자료(국토부·정부 R&D 공고·공사 홈페이지) 수동 적재 결과는 운영 기록에 따로 적는다.
