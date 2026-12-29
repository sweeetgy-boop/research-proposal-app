# refactor/inner-io (2026-12-30, ADR 0139) 전달 사항

## 전달한 것
- 포트 `ports/clock.py`(시계 넷·임의 번호), `BackupShelfPort`, `PhotoSpoolPort`, `StrategyFilesPort`. 어댑터 `adapters/system/`, `adapters/backup/shelf.py`, `adapters/photos/spool.py`, `adapters/strategy/`.
- 시계·번호의 기본값을 모두 없앰 — 유스케이스·서비스를 만들 때 꼭 넣는다.
- 막기: import-linter 금지 목록 + `tests/test_inner_layers.py`, 조립의 시계 표 `tests/test_clock_wiring.py`, 백업 결과 고정 `tests/application/test_backup_result_pinned.py`.

## 병합 뒤 메인이 할 일
- `docs/history/decisions/README.md` 에 0139, `CLAUDE.md` 단락(계약 수 36).
- 함께 도는 브랜치는 main 을 merge 한 뒤 새 필수 인자(`clock`·`today`·`now`·`new_token`)를 채운다.
- 배포 뒤: 새 백업 하나를 빈 폴더에 `rra db restore` 로 되살려 본다.

## 사람이 할 일
- 없음.
