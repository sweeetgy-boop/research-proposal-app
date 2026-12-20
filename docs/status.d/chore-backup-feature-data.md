# chore/backup-feature-data — 백업 묶음에 기능 데이터 폴더 (2026-12-20)

- `rra db backup` 사본 옆에 `<stem>.feedback.tar.gz`(오류·건의 접수 `data/feedback/reports/`)·`<stem>.deadlines.tar.gz`(기한 알림 보낸 기록 `data/deadlines/`), `rra db restore` 가 `<대상>/data/<상대 경로>/` 로 되살린다. ADR 0102.
- 조립 `composition.build_feature_archives`·`_FEATURE_BACKUP_DIRS`, 유스케이스 `maintain_db.FeatureArchive`·`feature_archives=`. 남은 일: `data/auth/` 묶음 여부(비밀 키와 함께 결정).
