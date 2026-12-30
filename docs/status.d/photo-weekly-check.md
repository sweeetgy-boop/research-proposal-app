# feat/photo-weekly-check (2026-12-30, ADR 0144) 전달 사항

## 전달한 것
- 주간 사진 점검: `domain/rules/photo_audit`·`ports/photo_audit`·`adapters/backup/photo_audit`·`services/photo_audit_watch`, 조립 `compose_ext/_photo_audit`, 설정 `config/photo_audit.yaml`(켜짐).
- 관리자 화면 알림 탭 "사진 점검" 한 줄, `GET /v1/admin/overview` 의 `photo_check`(꺼져 있으면 null).
- 매일 백업의 "기록과 맞지 않는 사진" 건수를 관리자 알림으로(`<백업 폴더>/.photo-check.json`).

## 병합 뒤 메인이 할 일
- CLAUDE.md 단락과 `docs/history/decisions/README.md` 표에 ADR 0144 를 더한다(import-linter 계약 49건).
- 배포한 다음 새벽(04:30~07:00) 뒤 관리자 화면에 점검 시각이 보이는지 확인한다 — 첫 점검은 일요일을 기다리지 않는다.

## 사람이 할 일
- 없음.
