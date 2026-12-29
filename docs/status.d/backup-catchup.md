# feat/backup-catchup (2026-12-29, ADR 0129) 전달 사항

## 전달한 것
- 빠진 정기 백업 따라잡기: 규칙 `domain/rules/backup_schedule`, 흐름 `application/services/backup_watch`, 바깥 연결 `adapters/backup/`,
  조립 `compose_ext/_backup.build_backup_watch`, 설정 `config/backup.yaml`, 상태 `data/backup_watch/state.json`.
- `rra db backup`: 끝까지 된 뒤에만 `.sqlite` 이름, 폴더 잠금, `--skip-if-busy`, 정리는 잘못된 사본부터(새 사본이 온전하지 않으면 온전한 옛 사본은 지우지 않는다).
- import-linter 계약 2건(어댑터가 다른 저장소·AI 를 모름, 흐름·규칙이 파일을 직접 만지지 않음), 포트 계약 시험 `tests/contracts/test_backup_ports.py`.

## 병합 뒤 메인이 할 일
- `docs/history/decisions/README.md` 에 0129, `CLAUDE.md` 단락.
- 배포 뒤: 그날 정기 백업이 있으면 새 사본도 알림도 없어야 한다.

## 사람이 할 일
- 없음.
