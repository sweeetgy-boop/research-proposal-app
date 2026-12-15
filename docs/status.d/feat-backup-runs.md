# feat/backup-runs (2026-12-15, ADR 0087) 전달 사항

## 전달한 것
- **백업** `rra db backup` 이 사본마다 `<stem>.runs.tar.gz`(run 폴더 전체, 600)를 함께 만든다. 링크는 따라가지 않고, 락·임시 파일은 뺀다.
  보관 수(`--keep`)는 사본 옆 파일 회전이 그대로 지킨다. 위치는 `settings.runs_dir`(`composition.build_run_archive`). 설치된 plist 는 그대로.
- **복원** `rra db restore --from <사본.sqlite> --to <빈 폴더>` → `<to>/data/rra.sqlite`·`<to>/data/photos/…`·`<to>/runs/…`·`<to>/extras/…`.
  비어 있지 않은 대상은 거절. 묶음·사진 목록 풀기는 보안 B 검사(이름·링크·특수 파일·상한 `security.yaml backup_limits`).
- **운영 시험(읽기 전용)** DB 행·run 파일 해시 일치, 합성 사진 묶음으로 사진 + 기록 정합 확인 — 수치는 ADR 0087 결과.

## 사람이 할 일
- 배포 뒤 첫 03:30 백업에서 `~/Library/Logs/rra-backup.log` 에 "run 폴더:" 줄이 있는지 본다.
- 백업 폴더 크기: run 묶음 약 22 MB × 7벌이 늘어난다.
