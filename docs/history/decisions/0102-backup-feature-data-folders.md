# ADR 0102 — 백업 묶음에 기능 데이터 폴더(오류·건의 접수·기한 알림 기록)를 더한다 (2026-12-20, chore/backup-feature-data)

## 맥락
`rra db backup` 사본 옆에는 DB 사본·양식 원본·사진 목록·run 폴더 묶음(ADR 0087)·알림 폴더 묶음(ADR 0093)만 붙었다.
B단계 기능이 새로 쓰는 폴더 둘이 빠져 있었다.

- `data/feedback/reports/` — 오류·건의 접수(ADR 0098). 빠지면 복원 뒤 관리자 접수 목록이 빈다.
- `data/deadlines/` — 기한 알림 보낸 기록(ADR 0096). 빠지면 같은 날로 되살렸을 때 같은 기한 알림이 한 번 더 나갈 수 있다.

## 선택지
1. 알림 묶음처럼 `feedback=`·`deadlines=` 칸을 하나씩 더한다 — 기능이 늘 때마다 유스케이스·보고서·분류 규칙·CLI 를 모두 고친다.
2. **이름 붙은 묶음 여러 개**(`feature_archives: {이름: FeatureArchive(archive, rel)}`)를 받는다 — 이름과 데이터 폴더 안 상대
   경로는 조립(`composition._FEATURE_BACKUP_DIRS`)이 정하고, 유스케이스는 이름마다 같은 일을 한다.

## 결정
2번. 기존 `runs`·`notifications` 칸은 그대로 둔다(기존 호출·시험·사본 이름이 바뀌지 않게).

- 사본마다 `<stem>.<이름>.tar.gz`(`domain/rules/backup_archive.feature_archive_file`). 이름은 소문자로 시작하는 소문자·숫자·밑줄,
  `runs`·`notifications`·`photos`·`sqlite` 는 쓸 수 없다. 복원 위치 `rel` 은 `safe_relpath` 를 지나야 한다.
- 분류 `sidecar(stem, name, features)` — 조립이 아는 이름의 `.tar.gz` 만 `feature`, 모르는 묶음은 종전대로 `extra`(복원 때
  `extras/` 에 그대로 — 잃지 않는다).
- 묶기·풀기는 같은 `TarRunArchive`(링크 따라가지 않음·잠금·임시 파일 제외·경로 검사·700/600). 풀 때 없는 윗폴더
  (`data/feedback`)도 700 으로 만든다.
- 회전(`--keep`)은 종전대로 `<old stem>.*` 를 지우므로 새 묶음도 함께 지워진다. 폴더가 없으면 빈 묶음으로 성공, 옛 사본(묶음
  없음)은 그 묶음 없이 복원된다(`complete` 판정은 바뀌지 않는다).
- 현재 묶음: `feedback` → `data/feedback/reports/`(**하위 `reports/` 만** — 같은 폴더의 선택 기록·카드 수정 기록 `*.jsonl` 은
  넣지 않는다), `deadlines` → `data/deadlines/`.
- CLI 출력은 묶음마다 "오류·건의 접수: 파일 n개, n바이트" / "기한 알림 기록: 파일 n개, n바이트" 한 줄(내용·파일 이름 없음).

## 하지 않은 것
- `data/auth/`(사번 HMAC·`retired_test_owners.json`)는 넣지 않았다 — HMAC 은 `.env` 의 비밀 키와 짝이라 사본에 함께 둘지,
  키와 떼어 둘지를 따로 정해야 한다.
- `data/feedback/*.jsonl`(선택 기록·카드 수정 기록)은 평가 기록이라 이번 범위 밖이다.
