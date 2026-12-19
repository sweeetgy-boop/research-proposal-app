# ADR 0093 — 알림 포트(앱 안 알림·사내 업무메일·관리자 알림)와 관리자 화면 틀 (2026-12-19, feat/notify)

## 맥락
뒤따르는 기능 셋이 "누군가에게 알려야" 한다 — 기한 알림(B3), 오류·건의(B5), 공유(C1). 기능마다 알림함과 메일을 따로 만들면
받는 사람 설정·메일 문구·실패 처리가 세 벌이 되고, 메일에 무엇이 실리는지 한 곳에서 지킬 수 없다. 소유자 지시:

- 알림 포트 하나에 어댑터 셋: 앱 안 알림, 사내 업무메일, 관리자 알림. 뒤에 오는 기능은 **이 포트만** 부른다.
- 메일 설정은 `.env` 의 `SMTP_HOST`·`SMTP_PORT`·`SMTP_USER`·`SMTP_PASSWORD`·`SMTP_FROM`·`FEEDBACK_EMAIL_TO`. 값이 없으면
  메일은 건너뛰고 앱 안 알림만 보내며, 관리자 화면에 "메일 설정 필요"를 보인다.
- 직원 알림 메일은 별도 동의 절차 없이 보내되 **사내 업무메일(@korail.com)로만**, 본문에는 문서 내용 없이
  "확인할 것이 있습니다" + 앱 주소만. **받지 않기 설정**을 둔다.
- 문자·카카오톡 알림은 만들지 않는다.

관리자 화면도 지금까지 없었다(관리자 토큰으로 로그인해도 보는 화면은 같았다). 오류·건의(B5)와 사용 실적(B8)이 관리자 탭을
더하려면 틀이 먼저 있어야 한다.

## 선택지
**메일에 문서 내용이 실리지 않게 하는 방법**
1. 메일 문구를 호출하는 기능이 정한다(제목·본문을 인자로) — 기능마다 "넣지 않겠다"를 지켜야 한다. 열두 기능 가운데 하나만
   실수해도 과제명이 사외 메일함 미리보기에 뜬다.
2. **직원 메일의 문구를 규칙 한 곳에 고정**하고, 그 함수가 알림을 인자로 받지 않게 한다 — 넣을 길이 없다.
   관리자에게 가는 메일(오류·건의)만 호출자가 제목·본문 줄을 준다(받는 사람은 서버 설정의 한 주소).

**메일 보내기와 호출한 요청의 관계**
1. **전부 뒤에서 보낸다**(요청은 바로 끝난다) — 결과를 호출자가 알 수 없고(`Delivery` 가 "맡겼다"까지), 시험이 발송을
   끝까지 기다려야 한다(`drain`).
2. 한 번은 그 자리에서 보내고(시간 제한 안), 실패하면 기록하고 뒤에서 한 번만 다시 보낸다 — 결과가 `Delivery` 에 그대로
   담기지만, 메일 서버가 죽어 있으면 그 요청이 수십 초 붙잡히고 받는 사람 수만큼 곱해진다. (처음에는 이것을 골랐다가
   검토에서 바꿨다.)

**저장**
1. SQLite 표 — DB 는 수집 문서 전용이고 마이그레이션 번호가 병렬 작업과 부딪힌다.
2. **파일**(`data/notifications/`) — 계정·사진·선택 기록과 같은 방식(700/600, 원자적 쓰기).

## 결정
### 알림 포트
- **모델**(`domain/models/notification.py`) `Notification{id, audience: user|admin, user, kind: deadline|share|feedback|system,
  title, link, actor, created_at, read_at, mail: MailNote|None}`. `title` 은 **앱 안 알림함에만** 보이는 한 줄(줄바꿈·제어
  문자 제거, 200자). `link` 는 앱 안 경로만. `user`·`actor` 는 소유자 키(가명) — 사번·이름·주소는 알림에 들어가지 않는다.
  `MailNote{subject, lines}` 는 관리자 알림 메일에만 쓰인다. `NotifyPrefs{email, mail_off}`, `Delivery{channel: inapp|mail|admin,
  status: sent|skipped|failed, reason}`, `MailFailure`, `JobRun`.
- **규칙**(`domain/rules/notify.py`, 순수 함수)
  - `is_work_mail`·`normalize_work_mail` — 앞뒤 빈칸을 떼고 소문자로 만든 뒤 `<이름>@korail.com` 과 **전체가** 맞을 때만.
    줄바꿈·탭 같은 제어 문자가 어디에든 있으면 거절한다(지우고 받지 않는다). 하위 도메인·뒤에 붙인 도메인·여러 주소·
    표시 이름·`+` 꼬리표는 거절.
  - `user_mail(app_url) -> (제목, 본문)` — **고정 문구 + 앱 주소**. 알림을 인자로 받지 않는다. 제목
    "[Research Studio] 확인할 것이 있습니다", 본문은 "확인할 것이 있습니다." + 앱 주소**만**(받지 않는 방법 같은 안내 줄도
    넣지 않는다 — 받지 않기는 앱의 알림 설정에 있다).
    앱 주소는 `https://호스트[:포트]` 꼴만(`clean_app_url` — 경로·쿼리·빈칸이 있으면 빈 값).
  - `admin_mail(note, app_url)` — 제목·본문 줄을 한 줄씩으로 정리(줄바꿈·제어 문자 → 빈칸, 헤더 주입 차단), 제목 120자·
    본문 40줄·줄당 500자. 제목은 늘 `[Research Studio]` 로 시작한다.
  - `mail_setup(...) -> MailSetup{ready, admin_ready, missing, invalid}` — 값이 아니라 **이름**만 담는다.
    `missing_mail_settings` 가 관리자 화면에 보일 이름 목록.
  - `mail_route(알림, 설정, MailSetup, is_throttled)` — 보낼지와 건너뛴 사유(열거값). `throttled(last, now, 60)`.
  - `safe_link`(`/` 로 시작하는 앱 안 경로만), `problem`(받을 수 없는 알림), `trim`(알림함 보존),
    권한 `may_open_inbox`(본인만 — 관리자도 남의 알림함은 열지 않는다)·`may_open_admin`(관리자 토큰)·`may_set_address`(사번 계정).
- **포트**(`application/ports/notifier.py`, 전부 runtime_checkable) `NotifierPort.notify(알림) -> list[Delivery]` — 기능이 부르는
  유일한 입구, **예외를 내지 않는다**. 갈래 포트 `InboxPort`·`PrefsPort`·`MailSenderPort`·`MailFailureLogPort`, 그리고
  `JobStatePort`.
- **갈래 정하기**(`application/services/notify_router.py NotifyRouter`)

  | 알림 | 늘 | 메일 조건 (모두 참일 때) |
  |---|---|---|
  | 사용자 알림 | 앱 안 알림함 | 메일 설정 있음 · 사번 계정 · 주소 등록 · 받지 않기 아님 · 묶음 제한 통과 |
  | 관리자 알림 | 관리자 알림함 | 메일 설정 있음 · `FEEDBACK_EMAIL_TO` 있음 · 묶음 제한 통과 |

  묶음 제한은 메일만 건너뛴다(알림함에는 다 남는다) — 관리자 알림은 **보낸 쪽**(`actor`)마다, 사용자 알림은 **받는 사람**마다
  1분에 1통.

  **메일은 전부 뒤에서 보낸다.** `notify` 는 알림함에 넣고 보낼지만 정한 뒤 바로 돌아온다 — 메일 `Delivery.status` 는
  `queued`("맡겼다"). 메일 서버가 죽어 있어도, 받는 사람이 여럿이어도 요청은 기다리지 않는다. 뒤에서(`TaskRunner`, 한꺼번에
  `mail_concurrency` 통) 한 번 보내고, 실패하면 기록(시각·알림 종류·오류 종류·몇 번째 — **주소·본문 없음**)한 뒤 한 번만
  다시 보낸다(그 사이 받지 않기를 켰거나, 같은 받는 쪽에 다른 메일이 실제로 갔으면 보내지 않는다 — 1분 1통이 다시 보내기에도
  지켜진다). 다시 보내기까지 실패하면 기록만 남는다. 실제 결과는 메일 실패 기록(관리자 화면)에서 본다.
  - **보냈는지 알 수 없는 실패는 다시 보내지 않는다.** 한 번의 시도 전체에 기한이 있고(`mail_timeout_seconds` 의 두 배 +
    여유), 본문을 보내기 시작한 뒤 기한을 넘기거나 연결이 끊기면 서버가 받았는지 알 수 없다 — `unknown` 으로 기록하고
    끝낸다. 같은 메일이 두 통 가는 것보다 한 통 빠지는 쪽을 고른다(문구가 고정이고 알림함에는 남아 있다).
  - **끝날 때**(`NotifyRouter.close`, API 의 lifespan 이 부른다) 보내는 중인 메일은 `shutdown_grace_seconds`(5초)까지
    기다리고, 그래도 남은 것(다시 보내기를 기다리던 것 포함)은 취소하며 실패 기록에 `cancelled` 로 남긴다.
    한 번 돌고 끝나는 명령(`rra notify run-daily`)은 `drain` 으로 다시 보내기까지 끝난 뒤에 나간다.
- **어댑터**(`adapters/notify/`) `inapp.FileInbox`(사용자 알림함 + 알림 설정), `admin.FileAdminInbox`(관리자 알림함 + 메일 실패
  기록), `mail.SmtpMailSender`(표준 라이브러리 `smtplib` — 새 의존성 없음), `jobs.FileJobState`, `null.NoNotifier`.
  메모리 구현은 `adapters/fake/notify.py`(가짜 모드·시험) — 가짜 모드는 **실제 메일을 보내지 않는다**.
  - 파일: `data/notifications/<소유자 키>/{inbox.jsonl, prefs.json}`, `admin/inbox.jsonl`, `mail_failures.jsonl`, `jobs.json`.
    폴더 700·파일 600, 임시 파일 → 바꿔치기, 폴더 잠금(flock). 소유자 키는 꼴이 맞을 때만 경로 조각이 된다.
    이 버전이 모르는 모양의 줄(나중 버전이 더한 종류)은 목록에서만 빠지고 지워지지 않는다.
  - 메일: **암호화 필수** — 465 는 처음부터 TLS, 그 밖은 STARTTLS 를 맺은 뒤에만 로그인(서버가 STARTTLS 를 내놓지 않으면
    보내지 않고, 거절하면 `tls` 오류다), 인증서 검증 켬. 받는 사람 한 명, 헤더는 `EmailMessage`(줄바꿈이 든 값 거절),
    `Date`·`Message-ID`(도메인은 보내는 주소의 것). 연결·응답 시간 제한, 한 번의 시도 전체에도 기한 — 보내기를 시작하기
    전에 기한이 지나면 보내지 않고 `timeout`, 시작한 뒤라면 `unknown`(일하는 스레드는 소켓 제한 시간까지 남을 수 있어
    **뒤늦게 갈 수 있다** — 그래서 다시 보내지 않는다). 기다리던 쪽이 취소돼도 포기 표시가 남아 아직 보내기 전이면
    보내지 않는다.
    실패는 `MailSendError(종류)` 로만 — 로그·예외에 주소·본문·비밀번호·서버 응답 문구가 없다.
- **import-linter** 새 계약 "notification adapters never read documents" — `rra.adapters.notify` 는 `adapters.runs`·
  `persistence`·`llm`·`rendering`·`sources`·`photos`·`auth`·`httpx` 를 import 할 수 없다. 메일에 문서 내용이 실릴 길이
  구조로 없고, 계정 저장소를 읽을 수 없으니 사번에서 주소를 추측할 길도 없다.
  계약은 12건.
- **설정** `.env` 여섯 항목은 `settings.py` 가 `RRA_` 접두어 없이 읽는다(`AliasChoices`, 빈 값은 "없음"). 여섯 값 모두
  `SecretStr` 로 둔다(서버 이름·포트·계정·비밀번호·보내는 주소·관리자 주소 — 로그·repr 에 찍히지 않게). `config/notify.yaml` 은 스위치·묶음 제한·
  다시 보내기 지연·보존 건수·하루 일 시각. SMTP 다섯 항목이 **모두** 있어야 메일을 보낸다(인증 없는 중계는 받지 않는다).
  `SMTP_PORT` 는 글자로 읽는다 — 숫자가 아닌 값(오타)이 앱을 멈추지 않고 "꼴이 맞지 않는 항목"으로 이름만 보인다.

### REST·화면
- 기능 모듈 둘(ADR 0092 확장 지점, 둘 다 `NEEDS_PROJECTS = False` — 과제 폴더가 꺼져도 산다)
  - `notifications`(`config/notify.yaml enabled`): `GET /v1/notifications`, `POST /v1/notifications/{id}/read`,
    `POST /v1/notifications/read-all`, `GET·PUT /v1/notifications/prefs`. 남의 알림 번호는 404. 주소는 사번 계정만(공용 계정·
    관리자 토큰은 403), `@korail.com` 만(422). 응답에는 본인의 주소만 있다.
  - `admin`(`config/admin.yaml enabled`): `GET /v1/admin/overview`(메일 설정 여부·빠진 항목 **이름**·관리자 알림함·메일 실패
    건수와 최근 기록·하루 한 번 할 일), `POST /v1/admin/notifications/{id}/read`·`/read-all`·`/test`(시험 알림 — 배포 뒤 메일
    설정을 확인하는 단추). 관리자 토큰만(그 밖은 403).
- `/healthz` 에 `notify: {mail: 참/거짓}` — 로그인 없이 열리는 응답이라 설정 이름도 값도 없다.
- 웹의 알림·관리자 조회는 캐시 키 끝에 로그인마다 달라지는 꼬리표를 붙이고 세션이 바뀌면 앞사람의 캐시를 지운다
  (`features/notifications/sessionTag.ts`) — 한 탭에서 사람이 바뀌어도 앞사람의 알림 제목·메일 주소가 보이지 않는다.
  종과 관리자 단추가 뒤에서 읽다가 401 을 받아도 화면을 로그인 창으로 바꾸지 않는다(쓰던 글을 지키려고).
- 웹: `features/notifications`(위쪽 막대의 종 `topBarItems`, `/notifications/settings`), `features/admin`(`/admin` `auth: "admin"`
  — 탭 틀 `useAdminTabs()` + 기본 탭 "알림·설정", 관리자에게만 보이는 위쪽 막대 진입점). 주소 칸은 치는 동안 저장하지 않고
  [저장] 으로 저장한다. 공용 계정에는 "공용 계정은 메일 알림을 받지 않습니다".

### 하루 한 번 할 일
- `ctx.add_daily_job("<기능>", async fn(today), label="…")` → `application/services/daily_jobs.py DailyJobs`. API 가 떠 있는 동안
  10분마다 확인해, 그 일이 오늘 아직 돌지 않았고 지금이 설정 시각(기본 08:00, 서버 로컬 시각) 이후면 한 번 돌린다.
  02:30~03:30(백업)에는 돌리지 않는다(일마다 그때의 시각으로 다시 본다, 손으로도 돌리지 않는다). 마지막 실행은
  `jobs.json`(날짜·결과·예외 종류). 돌리기 **전에** "오늘 시작함"을 적고(`JobStatePort.claim` — 읽고 쓰기를 한 번에),
  적지 못하면 돌리지 않는다: 기록을 못 쓴 날·도는 중에 API 가 꺼진 날·주기 확인과 명령이 겹친 날에도 같은 알림이 두 번
  나가지 않는다. 일 하나의 예외는 그 일만 실패로 남는다. 일마다 시간 제한(`daily.job_timeout_minutes`, 10분)이 있어
  끝나지 않는 일 하나가 나머지 일과 다음 날의 확인을 막지 못한다. 실패했거나 중간에 멈춘 일도 그날은 다시 돌리지 않는다
  (반쯤 보낸 알림을 되풀이하지 않게).
- CLI `rra notify status`(메일 설정 여부·빠진 항목 이름·마지막 실행 — 값 없음), `rra notify run-daily [--job 이름]
  [--force]`. **명령도 오늘 이미 돈 일은 건너뛴다**(같은 `claim` — "오늘 이미 돌았습니다"로 알린다). 같은 알림·메일을
  다시 내보내도 되는 때만 `--force`.
- **알림용이다** — 자료 자동 수집에 쓰지 않는다(예약 적재는 없다, ADR 0073).

### 백업
- `rra db backup` 이 사본 옆에 `<stem>.notifications.tar.gz`(알림 폴더 묶음)를 둔다 — run 폴더 묶음(ADR 0087)과 같은
  구현(`TarRunArchive`: 링크는 따라가지 않고 잠금·임시 파일은 뺀다, 풀 때 경로 검사·700/600)이고 사본과 함께 지워진다.
  `rra db restore` 는 `<대상>/data/notifications/` 로 푼다. 알림함·알림 설정(직원이 넣은 주소)이 복원 뒤 비지 않는다.
- 폴더를 통째로 묶는다 — 메일 실패 기록과 하루 일의 마지막 실행(`jobs.json`)도 든다. 둘 다 작고 주소·본문이 없으며,
  하루 일 기록이 있어야 같은 날의 사본으로 되살렸을 때 알림이 한 번 더 나가지 않는다.

## 결과
- B·C 기능은 `Notification` 을 만들어 `await ctx.notifier.notify(n)`(또는 `parts.notifier`)만 부른다. 알림이 꺼져 있거나
  갈래가 실패해도 기능은 그대로 돈다.
- `create_app` 을 직접 부른 앱(조립 확장을 거치지 않은 시험)에는 기능 경로를 달지 않는다 — 기능의 서비스가 없기 때문이다.
  (지금까지는 경로 확장 모듈이 없어 드러나지 않았다.)
- 위쪽 막대에 단추가 늘어도 좁은 화면(360px)에서 검색칸과 겹치지 않게 `TopBar` 의 오른쪽 묶음에 최소 폭을 줬다.

## 남긴 것
- 사용자 알림함은 건수(최근 200건)로만 줄인다. 날짜로 지우는 정리는 없다.
- 인증 없는 사내 중계 서버·STARTTLS 가 없는 서버로는 보내지 않는다(암호화 필수).
- 실제 메일 서버로 보낸 적은 없다 — 시험은 가짜 SMTP 객체까지다. 배포 뒤 관리자 화면의 [시험 알림 보내기] 로 확인한다.
- 뒤에서 보내려고 맡긴 메일은 프로세스 메모리에만 있다 — API 가 갑자기 죽으면(정상 종료가 아니면) 기록 없이 빠진다.
  알림함에는 남아 있다.
- 알림 전체 목록 화면은 없다(종의 최근 50건).
- 묶음 제한의 기억은 프로세스 안에만 있다(API 를 다시 띄우면 잊는다).
