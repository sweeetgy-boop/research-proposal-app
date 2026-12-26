# feat/rollback-script (2026-12-26, ADR 0126) 전달 사항

## 전달한 것
- `tools/rollback.sh`, 판정 `tools/rollback_check.py`, `deploy.sh` 와 함께 쓰는 `tools/deploy_lib.sh`. 시험 `tests/deploy/test_rollback_script.py`.
- `version.json` 의 새 칸 `previous`(되돌리기의 기본 대상). `/healthz`·배포 기록의 꼴은 그대로.
- `docs/pilot-guide.md` §6.3, `deploy/README.md` §4.5, `docs/history/deploys/README.md`.

## 병합 뒤 메인이 할 일
- `docs/history/decisions/README.md` 에 0126, `CLAUDE.md` 단락.
- 배포 뒤 운영 폴더에서 `tools/rollback.sh --dry-run` 한 번(바꾸는 것 없음) — launchd 등록 파일·가상환경 확인.

## 사람이 할 일
- 없음.
