# ADR 0139 — 안쪽 층은 파일·현재 시각·임의 번호를 직접 만지지 않는다 (2026-12-30, refactor/inner-io)

## 맥락
계층 규칙은 "application 은 domain 만, 외부 일은 어댑터에서"인데 import-linter 가 표준 라이브러리를 보지 않아 새는 곳이 있었다. 백업·복원(`maintain_db`), 현황 사진 올리기
(`photos`), 전략체계 확정(`strategy_catalog`)이 `os`·`shutil`·`tempfile`·`yaml` 로 파일을 직접 다뤘고, 서비스·유스케이스 30여 곳이 `datetime.now`·`date.today`·`uuid4`·`secrets` 를
(기본값으로든 본문에서든) 불렀으며, 모델 세 개는 번호를 스스로 만들었다. 옛 코드를 이번 검사로 훑으면 36개 파일 81곳이다.

## 결정
- **동작은 그대로** — 저장 파일의 이름·꼴·권한, 명령의 출력·종료 코드, REST 스키마, 설정은 바꾸지 않는다. 옛 코드와 새 코드를 같은 자료로 돌려 견줬다(아래).
- **파일 일은 포트 셋으로** — `BackupShelfPort`(사본 옆 파일·사진 창고·보관 정리, `adapters/backup/shelf.py`), `PhotoSpoolPort`(올리는 동안의 임시 파일), `StrategyFilesPort`.
  복원은 있던 `BackupRestorePort` 에 읽기 셋(`has_file`·`names`·`size_of`)을 더했다. `BackupFilesPort`(ADR 0129)에 합치지 않은 것은 맡은 일이 달라서다 — 저쪽은 잠금·제 이름 주기·온전함이고
  빠진 백업 따라잡기도 쓴다. 이름과 "무엇이 남는 사진인가"는 `domain/rules/backup_archive`, 유스케이스에는 차례와 판단만 남는다.
- **시각·번호는 넣어 준다** — 꼴 다섯(`ports/clock.py`: `Clock`·`Today`·`Stamp`·`UnixTime`·`NewToken`), 구현은 `adapters/system`. **기본값을 두지 않는다** — `clock=datetime.now` 도 직접 부르는
  것이고, 조립에서 빠뜨려도 모른다. 시계마다 꼴이 달라(백업 이름은 서버의 벽시계, 기록은 UTC 글자) 뒤바뀌면 저장된 글이 달라지므로 조립이 넣는 표를 시험이 고정한다(`tests/test_clock_wiring.py`).
- **모델은 번호를 받는다** — `Share`·`ShareComment`·`FeedbackReport` 의 id 는 필수. `Notification` 은 비워 두면 `NotifyRouter` 가 채운다(`created_at` 과 같은 방식 — 알림을 만드는 기능마다 번호를
  받게 하지 않는다). 저장된 파일에는 늘 id 가 있으므로 옛 파일은 그대로 읽힌다.
- **막기는 둘** — import-linter 두 계약의 금지 목록에 파일·프로세스·네트워크·임의 번호 모듈을 더하고, 모듈로는 가를 수 없는 `pathlib`·`datetime`·`random` 은 구문 트리 시험
  (`tests/test_inner_layers.py`)이 본다. 안쪽 층이 쓰는 모듈 목록 밖은 모두 거절하고 별칭·기본값·`from x import y`·변수에 담은 것·`getattr` 까지 잡는다. 봐주는 파일 목록은 없다.

## 남겨 둔 것과 이유
- **application 의 `time.monotonic`·`perf_counter`** — 걸린 시간·기다릴 상한을 재는 것이고 날짜를 알 수 없어 "현재 시각"이 아니다. 파일 예외가 아니라 규칙이다(그 둘만 되고, domain 은 `time` 전체 금지).
  `asyncio` 가 이미 단조 시계로 기다리므로 이것만 빼도 안쪽 층이 시간에서 자유로워지지 않는다.
- **`asyncio.to_thread`·`logging`** — 차례를 맡은 application 의 일이다. 파일에 쓰는 로그 핸들러와 `asyncio` 의 프로세스·소켓은 막는다.
- **`pathlib.Path` 값** — 경로를 이어 붙이는 것은 순수하다. 읽기·쓰기·있는지 보기·지우기는 막는다.
- 오류·건의 접수의 "시계 글을 못 읽으면 지금 시각" 갈래는 없앴다. 시계는 조립이 넣는 하나라 닿을 수 없는 길이었다.

## 확인
- 옛 코드(7478b355)와 새 코드로 같은 자리·같은 지어낸 자료를 돌려 결과(파일 목록·권한·내용·묶음 안의 항목·출력·종료 코드)를 견줌: 백업 18가지(보관 정리, 못 읽는 목록, 손상된 DB, 꽉 찬 디스크 4가지,
  쓸 수 없는 폴더, 링크 …), 복원 26가지(옛 백업·새 백업 × 13), 전략체계 확정 9가지, 사진 정리 1가지 — 54가지 모두 같음. 옛 백업을 새 코드가, 새 백업을 옛 코드가 되살린 결과도 같음.
- 남는 시험: 결과 고정 `tests/application/test_backup_result_pinned.py`, 진짜·가짜가 함께 지나는 계약 `tests/contracts/test_file_ports.py`.

## 결과
- 새 유스케이스·서비스는 시계를 필수 인자로 받고 조립이 `system.*` 을 넣는다. 파일이 필요하면 포트부터 만든다. 순수한 표준 라이브러리를 새로 쓰면 시험의 모듈 목록에 한 줄 더한다.
- 시험은 시계를 늘 적는다. 시각이 상관없으면 `rra.adapters.system` 의 것을, 번호는 `tests/ids.py` 를 쓴다.
- 되돌리기: 저장된 것이 바뀌지 않아 앞뒤 어느 버전으로 가도 된다.
