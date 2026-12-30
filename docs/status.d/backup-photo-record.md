# fix/backup-photo-record (2026-12-30, ADR 0139 덧붙임 2) 전달 사항

## 전달한 것
- 판정 `domain/rules/backup_archive.py`(`stored_photo_action`·`restorable`·`photo_record`). 백업은 기록과 맞는 쪽을 믿고, 복원은 모든 사진을 기록과 견준다.
- `rra db backup`: 기록과 맞지 않는 사진 건수를 오류 출력에(종료 코드 0 그대로). `rra db restore`: 내용이 다른 사진을 되살리고 알림, 종료 코드 1.

## 병합 뒤 메인이 할 일
- 배포 뒤 첫 백업에 "기록과 맞지 않는 사진"이 나오는지 본다.

## 사람이 할 일
- 없음.
