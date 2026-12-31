# chore/auto-backup-off (2026-12-31, ADR 0154) 전달 사항

## 전달한 것
- `config/backup.yaml enabled: false` — 따라잡기 백업과 백업 알림이 없다. 주간 사진 점검은 원본만 본다.
- 하루 한 번 할 일 `photo_sweep`(사진 보관함 정리).

## 병합 뒤 메인이 할 일
- `docs/history/decisions/README.md` 표에 ADR 0154 을 더한다.
- 배포 뒤: 관리자 화면의 하루 한 번 할 일에 "사진 보관함 정리"가 08:00 뒤 보이는지, 04:15 뒤에도 새 사본과 알림이 없는지 본다.

## 사람이 할 일
- 없음. 다시 켜려면 `deploy/README.md` 5절.
