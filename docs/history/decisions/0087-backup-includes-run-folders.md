# ADR 0087 — 새벽 백업이 run 폴더도 묶고, 사본 하나로 되살리는 명령을 둔다 (2026-12-15, feat/backup-runs)

## 배경
- `rra db backup`(launchd `com.rra.backup`, 매일 03:30, `--keep 7`)은 DB 사본·작은 기록 파일(양식 원본·공사 홈페이지 스냅샷 목록)·
  현황 사진(창고 `photos/` + 사본별 `<stem>.photos.json`, ADR 0086)을 남긴다. run 폴더(`runs/`, 운영은 저장소 뿌리, 약 28 MB —
  상태·입력·초안 버전·검토·manifest·그림 파일·사진 묶음 기록)는 백업에 없었다.
- 사진 파일은 백업되는데 그 사진을 가리키는 묶음 기록(`request.json`·`versions/draft_vN.json` 의 `photos`)은 백업되지 않아, 둘을 같은
  시점으로 되살릴 수 없었다. 되살리는 절차도 문서로만 있었다(실제로 해 본 적 없음).

## 선택지
1. **사본마다 run 폴더를 tar.gz 한 파일로**(`<stem>.runs.tar.gz`) — 사본 옆 파일이라 기존 회전(`<stem>.*` 를 사본과 함께 지움)이 그대로
   보관 수를 지킨다. 한 파일이라 옮기기 쉽다. 날마다 전체를 다시 묶는다(운영 실측 28 MB → 21.7 MB, 7벌 약 150 MB).
2. 하드 링크 스냅샷(rsync --link-dest 식) — 바뀌지 않은 파일은 공간을 쓰지 않지만, 폴더 7벌의 회전·권한·링크 처리와 복원 검사가
   더 복잡하다. run 파일은 대부분 원자적 rename 으로 바뀌므로 링크가 깨질 일은 적지만 구조가 커진다.
3. 문서 절차만 — 재현할 수 없고 시험할 수 없다.

## 결정
- **1번 + 복원 명령.** `BackupDatabase` 에 `runs: RunArchivePort` 를 더해 사본마다 `<stem>.runs.tar.gz`(600)를 만든다
  (`adapters/runs/archive.TarRunArchive`). 위치는 `settings.runs_dir`(`RRA_RUNS_DIR`, 상대면 cwd 기준 — launchd 의 WorkingDirectory 가
  저장소 뿌리)를 `composition.build_run_archive` 가 정한다. 설치된 plist 인자는 그대로.
- **묶기**: 링크(파일·폴더)는 따라가지 않고 건너뛴다. 락(`*.lock`)·원자적 쓰기의 임시 파일(`*.tmp`)은 넣지 않는다
  (`domain/rules/backup_archive.is_scratch`). 파일은 메모리로 읽어 넣는다(백업 중 바뀌어도 머리글 크기와 본문이 어긋나지 않게).
  묶음 안 권한은 폴더 700·파일 600, 소유자 정보는 지운다.
- **되살리기** `rra db restore --from <사본.sqlite> --to <빈 폴더>`(`usecases/maintain_db.RestoreBackup`, `adapters/persistence/restore`):
  대상이 비어 있지 않으면 거절하고(덮어쓰지 않음, 파일은 O_EXCL), 운영 저장소와 같은 모양으로 푼다 — `<to>/data/rra.sqlite`,
  `<to>/data/photos/…`(이 사본의 목록에 있는 것만, 크기 대조), `<to>/runs/…`, 그 밖의 사본 옆 파일은 `<to>/extras/`. DB 는 읽기 전용으로
  열어 `quick_check` 와 표별 행 수를 낸다. 사진이 창고에 없거나 run 묶음이 없는 옛 사본이면 종료 코드 1.
  그대로 쓰려면 `RRA_DATA_DIR=<to>/data RRA_RUNS_DIR=<to>/runs`.
- **풀기 검사(보안 B)**: 묶음 안 이름과 사진 목록 경로는 `safe_relpath`(절대 경로·`..`·빈 조각·역슬래시·드라이브·NUL 거절)를 지나야 한다.
  링크·하드링크·장치·FIFO 거절, 같은 이름 두 번 거절, 대상 폴더 밖으로 나가면 거절, 전체 크기·항목 수 상한
  (`config/security.yaml backup_limits` 4096 MB·200,000). `tarfile.extract` 대신 직접 쓴다.

## 결과
- 운영 데이터 읽기 전용 시험(2026-12-15, 운영 저장소 코드·데이터 무변경, 사본은 임시 폴더): 백업 0.9초, DB 사본 93.4 MB + run 묶음 21.7 MB.
  되살린 DB 표 15개·행 수 모두 같음, run 폴더 13개·파일 384개·28,027,495 바이트·해시 모두 같음(락·임시 파일 30개 제외).
  운영 run 에 사진 묶음이 없어(시험 사진은 앞서 지웠다) run 폴더 사본에 합성 사진 묶음 1개·사진 1장을 넣어 같은 시험 — 되살린 기록이
  가리키는 id 의 파일이 `<to>/data/photos/<소유자>/runs/<run>/<id>.jpg` 에 같은 바이트·600 으로 있었다.
- 시험 +41 (도메인 규칙 18·어댑터 13·유스케이스 9·CLI 1), 조립 시험 1건에 run 묶음 위치 확인을 더함.
