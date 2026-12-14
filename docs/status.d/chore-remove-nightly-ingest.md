# chore/remove-nightly-ingest (2026-12-14) 전달 사항

## 전달한 것
- **예약 적재 없음** `deploy/launchd/com.rra.ingest.plist` 삭제(운영 서버는 `launchctl bootout` + 설치 파일 삭제). `tests/deploy` 는
  예약 작업 가운데 `rra ingest` 를 부르는 것이 없는지 본다 (ADR 0073).
- **손 적재 명령** `rra ingest --source alio,alio_summary,own_projects,own_docs --skip-unavailable --limit 5000` — `deploy/README.md` §2.
- **기본 상한 5000** `application/usecases/ingest_sources.DEFAULT_LIMIT`. CLI `--limit` 기본 None → `composition.build_ingest` 가 기본값을 넣는다.
- 자료 현황 화면(`web/src/routes/Sources.tsx`) 안내 문구에서 "야간 배치(02:30)" 를 뺐다.

## 남은 것
- 남은 예약 작업: 백업 `com.rra.backup`(매일 03:30), 운영 점검 `com.rra.opscheck`(5분마다). 상시: api·mlx·awake.
- 자료를 넣고 적재를 잊어도 알려 주는 장치는 없다.
- 지난 문서(architecture §4.12, status.md P6 행)의 야간 적재 설명은 "이전 방식" 으로 남겼다.
