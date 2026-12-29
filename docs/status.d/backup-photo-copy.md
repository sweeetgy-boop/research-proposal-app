# fix/backup-photo-copy (2026-12-30, ADR 0139 덧붙임) 전달 사항

## 전달한 것
- `adapters/backup/shelf.py` 임시 이름 → 제 이름, 끊긴 창고 사진 다시 복사, 죽은 조각 치우기. 판정은 `domain/rules/backup_archive.is_torn`·`restorable`.
- `rra db restore`: 목록과 크기가 다른 사진을 오류 출력에 알림(작음 = 되살리지 않음, 큼 = 되살림).
- 막기 시험 `tests/test_inner_layers.py` 보강.

## 병합 뒤 메인이 할 일
- 배포 뒤 첫 백업의 "사진: 새로 복사 n장"이 새 사진 수보다 많으면 끊겼던 사진을 고친 것이다.

## 사람이 할 일
- 없음.
