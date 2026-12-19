# feat/notify (2026-12-19) 전달 사항 — A4 알림 포트 + 관리자 화면 틀 (ADR 0093)

## 전달한 것
- **알림 포트** — `domain/models/notification.py`, `domain/rules/notify.py`, `application/ports/notifier.py`,
  `application/services/{notify_router,notification_center,daily_jobs}.py`, `adapters/notify/{inapp,admin,mail,jobs,null}.py`,
  메모리 구현 `adapters/fake/notify.py`, 시험 대역 `tests/fakes.FakeMailSender`.
- **조립·설정** — `settings.py`(SMTP 여섯 항목), `config_loader._DATA_LOCATIONS["notifications"]`, `composition.build_notifier` 등
  일곱 함수, `WorkspaceParts.notifier`(실제 구현)·`daily_jobs`, `config/notify.yaml`·`config/admin.yaml`, `.env.example`(이름만),
  import-linter 계약 12건.
- **REST** — 기능 모듈 `notifications`·`admin`(`compose_ext/` + `entrypoints/api/ext/`), `/healthz notify.mail`,
  `ApiContext.add_daily_job`, CLI `rra notify status|run-daily`(`entrypoints/cli_notify.py`).
- **웹** — `features/notifications/`(종·알림 설정), `features/admin/`(관리자 화면 틀·"알림·설정" 탭·진입점).

## 지금 보이는 것 (이 PR 만 합친 상태)
- 로그인하면 위쪽 막대에 종. 알림을 보내는 기능이 아직 없어 "새 알림이 없습니다." — 종 아래 [알림 설정].
- 알림 설정: 사번 계정은 사내 업무메일 주소·받지 않기, 공용 계정·관리자는 안내만. 메일 설정 전에는
  "메일 알림은 아직 준비되지 않았습니다."
- 관리자 토큰으로 로그인하면 위쪽 막대에 관리자 화면 단추 → `/admin` "알림·설정" 탭: 메일 설정 필요(빠진 항목 이름),
  관리자 알림함, [시험 알림 보내기], 메일 실패 기록.

## 기능이 알림을 부르는 법 (B3·B5·C1)
```python
from rra.domain.models.notification import MailNote, Notification

# 사용자 알림 — 앱 안 알림함 + (조건이 맞으면) 고정 문구 메일. title 은 알림함에만 보인다
await ctx.notifier.notify(Notification(
    audience="user", user=owner,            # owner = 소유자 키 (ctx.owner_key(request)·project.user)
    kind="deadline",                        # deadline | share | feedback | system
    title="착수보고회 7일 전입니다",         # 한 줄(200자) — 메일에는 실리지 않는다
    link=f"/projects/{project.id}",         # 앱 안 경로만
    actor=None,                             # 보낸 쪽 소유자 키(공유한 사람 등) — 없으면 None
))
# 관리자 알림 — 관리자 알림함 + FEEDBACK_EMAIL_TO 메일(제목·본문 줄은 규칙이 한 줄씩 정리한다)
await ctx.notifier.notify(Notification(
    audience="admin", kind="feedback", title="오류 또는 건의 — 초안 화면", link="/admin?tab=feedback",
    actor=ctx.owner_key(request),           # 같은 사람의 메일은 1분에 1통(알림함에는 다 남는다)
    mail=MailNote(subject="[Research Studio] 오류 또는 건의 — 초안 화면", lines=["…", "…"]),
))
# 하루 한 번 할 일 (register 안에서 한 번, 이름 = 기능 이름) — 알림용
ctx.add_daily_job("deadlines", send_deadline_notices, label="기한 알림")   # async def send_deadline_notices(today: date)
```
- `notify` 는 예외를 내지 않는다 — 돌려주는 `list[Delivery]`(`channel`·`status`·`reason`)는 필요할 때만 본다.
- **메일은 뒤에서 나간다** — `notify` 는 알림함에 넣고 바로 돌아온다. 메일 `Delivery.status` 는 `queued`(맡겼다)·
  `skipped`(사유 `reason`)·`failed`(맡기지 못함) 가운데 하나고, `sent` 는 알림함 갈래(`inapp`·`admin`)에만 나온다.
  실제로 갔는지는 호출한 기능이 알 수 없다(메일 실패 기록·관리자 화면). 받는 사람이 여럿이어도 요청 시간은 늘지 않는다.
- 조립 확장에서는 `parts.notifier`(같은 객체). 알림이 꺼져 있으면 `notify` 는 `[]` 를 돌려준다.
- 시험(가짜 모드 `build_api`): `ctx = app.state.api_context` → 알림함 `ctx.notifier.inbox.items(owner)`·
  `ctx.notifier.admin_inbox.items("admin")`(알림함은 `notify` 가 돌아오면 이미 들어 있다). 보낸 메일은 **먼저
  `await ctx.notifier.drain()`**(뒤에서 보내는 것이 다시 보내기까지 끝날 때까지 기다린다 — 기다린 건수를 돌려준다) 한 뒤
  `ctx.notifier.mail.sent`(가짜 모드는 보내지 않고 기억만 — `[{to, subject, body}]`). 남은 수 `ctx.notifier.pending`,
  하루 일 `await ctx.daily_jobs.run_due(datetime(2026, 12, 19, 9, 0))`. 메일 설정은 `monkeypatch.setenv("SMTP_HOST", …)` 여섯 개
  (본보기 `tests/entrypoints/test_notifications_api.py SMTP_ENV`). 유스케이스 시험은 `NotifyRouter` 에
  `adapters/fake/notify` 의 메모리 구현과 `tests/fakes.FakeMailSender` 를 끼운다(`tests/application/test_notify_router.py Kit`).
- 웹: 관리자 탭 `adminTabs: [{ id: "feedback", label: "오류·건의", lazy: () => import("./AdminTab"), order: 10 }]`,
  경로는 `/v1/admin/<기능>/…` + `ctx.require_admin(request)`. 위쪽 막대 단추는 `topBarItems`.
  알림의 `link` 를 `/admin?tab=<탭 id>` 로 주면 그 탭이 열린다.

## 시험
- pytest 3,887 → 4,129(+242, 검토 두 번 반영 포함 — `test_notify_composition`·`test_notify_lifespan`·`test_backup_notifications` 등. 아래 건수는 첫 묶음 기준): `tests/domain/test_notify_rules.py`(74), `tests/application/test_notify_router.py`(20)·
  `test_notification_center.py`(6)·`test_daily_jobs.py`(6), `tests/adapters/test_notify_adapters.py`(61 — 파일·메모리 구현이
  같은 시험, 700/600, 가짜 SMTP 로 암호화 경로·평문 거절·시간 제한·로그), `tests/entrypoints/test_notifications_api.py`(9)·
  `test_admin_api.py`(7)·`test_cli_notify.py`(4).
- vitest 554 → 586(+32), e2e 88 → 94(+6 `e2e/notifications.spec.ts`).

## 메인이 할 일
- `docs/openapi.json` 다시 만들기(`rra api schema`) — 새 경로 9개. 웹은 생성 타입을 쓰지 않는다(`features/*/api.ts`).
- `CLAUDE.md` 현재 단계에 단락 추가, `docs/status.md`·`timeline.md`·`decisions/README.md` 모으기.
- 운영: 소유자가 `.env` 에 `SMTP_HOST`·`SMTP_PORT`·`SMTP_USER`·`SMTP_PASSWORD`·`SMTP_FROM`·`FEEDBACK_EMAIL_TO` 를 넣고 API 를
  다시 띄운다 → `rra notify status` → 관리자 화면 [시험 알림 보내기]. 넣기 전에도 앱은 그대로 돈다(메일만 건너뜀).

## 남긴 것
- 실제 메일 서버로 보내 본 적 없음(가짜 SMTP 객체까지). 한/글·메일 클라이언트에서 본문이 어떻게 보이는지도 미확인.
- 알림함 화면(전체 목록 페이지)은 없다 — 종의 목록(최근 50건)뿐.
