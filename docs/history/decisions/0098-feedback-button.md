# ADR 0098 — 오류·건의 버튼: 접수·관리자 목록·관리자 알림 메일 (2026-12-20, feat/feedback)

## 맥락
시범 운영에서 오류·건의는 지금까지 말이나 메신저로 왔다 — 어느 화면이었는지, 어떤 버전이었는지가 빠지고 쌓이지 않는다.
소유자 요구:

- **모든 화면에 버튼**을 둔다.
- **내용·화면 위치·계정 종류·시각·앱 버전**을 저장하고 **관리자 화면에 목록**으로 보인다.
- 접수되면 **알림 포트를 통해 `FEEDBACK_EMAIL_TO` 로 메일** — 제목 "[Research Studio] 오류 또는 건의 + 화면 이름", 본문에
  **사번·제안서 본문·첨부를 넣지 않는다**(사번 계정은 **"직원"**으로만).
- **메일 발송이 실패해도 접수는 성공**, 실패 기록을 남겨 **1회 재시도**. 같은 사용자의 메일은 **1분에 1통 이하**.

알림 포트(ADR 0093)가 관리자 알림 메일·1분 1통(같은 `actor`)·실패 기록·한 번 다시 보내기를 이미 한다. 이 기능은 알림을 만들어
넘기기만 한다.

## 선택지
**화면 위치를 무엇으로 남기나**
1. 주소 그대로 — 제안서 번호·과제 번호·검색어(물음표 뒤)가 남는다. 메일 미리보기에 번호가 뜬다.
2. 화면 이름만 — 같은 이름의 화면이 여럿이라(초안 보기·직접 수정은 제안서마다) 어디였는지 좁히기 어렵다.
3. **화면 이름 + 번호를 가린 경로**(`/runs/:id/draft`) — 어느 화면인지는 남고 번호는 남지 않는다. 경로는 서버가 다시 가린다
   (웹을 믿지 않는다).

**화면 이름을 어디서 얻나**
1. 화면마다 이름을 적어 둔다 — 기능이 늘 때마다 표를 고쳐야 한다.
2. **위쪽 경로 표시(crumbs)의 칸 이름** — 이미 모든 화면에 있다. 단, 화면이 정한 제목(`useCrumbTitle` — 문서·과제 제목)과
   제안서 제목 칸은 넣지 않는다.

**떠 있는 단추를 아래 막대와 겹치지 않게**
1. 막대마다 높이를 알린다(`--stepnav-h` 처럼) — 저장 막대·요약 막대·앞으로 생길 막대를 다 고쳐야 한다(공용 파일·남의 기능).
2. 늘 높이 띄운다 — 막대가 없는 화면에서 어색하게 떠 있다.
3. **단추 자리의 세로줄을 아래에서부터 짚어, `position: fixed|sticky` 인 것이 덮는 동안 올라간다** — 막대 이름을 몰라도 되고
   앞으로 생길 막대도 피한다. 스크롤·크기·화면 바뀜마다 한 프레임에 한 번만 잰다.

**저장**
1. SQLite 표 — DB 는 수집 문서 전용이고 마이그레이션 번호가 병렬 작업과 부딪힌다.
2. **파일**(`data/feedback/reports/reports.jsonl`) — 알림·계정·선택 기록과 같은 방식.

## 결정
### 도메인
- **모델**(`domain/models/feedback.py`) `FeedbackReport{id, kind: bug|idea, text, screen, path, account_kind: staff|guest|admin,
  created_at, app_version, status: new|seen|done, owner}` 와 밖으로 나가는 `FeedbackView`(= `owner` 를 뺀 것, `extra="forbid"`
  라 `owner` 를 넣으면 거절). `owner` 는 보낸 사람의 소유자 키(가명 — `auth_policy.run_user`)로, **접수 간격 판정과 메일 묶음
  제한(`actor`)에만** 쓴다. 사번·이름·메일 주소·제안서 제목·번호·본문·첨부는 어떤 칸에도 없다.
- **규칙**(`domain/rules/feedback.py`, 순수 함수)
  - `clean_text(text, max_chars)` — 제어 문자·보이지 않는 서식 문자 제거, 줄 안 빈칸 하나로, 빈 줄은 하나까지. 빈 글은 `empty`,
    상한(기본 2000자, 양끝 포함)을 넘으면 `too_long` 으로 거절한다(조용히 자르지 않는다 — 잘린 건의는 뜻이 달라질 수 있다).
  - `mask_path(path)` — `/` 로 시작하는 앱 안 경로만. 물음표·`#` 뒤는 버리고, 조각마다 소문자 낱말(과 `-`)이면 그대로, 아니면
    `:id`(숫자·대문자·밑줄·한글·`%` 가 하나라도 있으면). 낱말 꼴이어도 `p-`·`d-` + 12자는 번호로 본다. 조각 8개까지·200자.
    바깥 주소(`//host`·`https:`)·역슬래시·제어 문자·2000자 넘는 값은 빈 값.
  - `screen_name(screen, masked_path)` — 한 줄, 제어 문자·번호 꼴(제안서 번호, `p-…`·`d-…`) 제거, 60자. 비면 가린 경로.
  - `account_label(kind)` "직원"·"공용 계정"·"관리자". 모르는 로그인 종류는 가장 낮은 쪽(공용 계정).
  - `mail_note(view: FeedbackView) -> MailNote` — 인자는 `FeedbackView` **하나뿐**(소유자 키가 없는 값). 제목
    "[Research Studio] 오류 또는 건의 — <화면 이름>"(한 줄 — 헤더 주입 문자는 빈칸), 본문 줄: 종류·화면·위치(가린 경로)·
    계정(종류 이름)·시각(한국 시각)·앱 버전·빈 줄·"내용:"·사용자가 쓴 글(줄마다 한 줄, 500자씩 나눔, 28줄 넘으면 줄임)·
    관리자 화면 안내. 알림 규칙(`notify.admin_mail`)이 줄 수·길이를 한 번 더 자른다.
  - `inbox_title(view)` — 관리자 알림함 한 줄 "오류 접수 — <화면 이름>"(쓴 글은 넣지 않는다).
  - `intake_block(sent_at, now, settings)` — 같은 사람의 **접수 자체**의 도배 방지: 마지막 접수 뒤 `min_interval_seconds`(10초)가
    지나야(딱 그 시각이면 받는다), 지난 24시간 `per_day`(50건) 미만일 때. 읽을 수 없는 시각·앞으로의 시각은 "방금"으로 치지
    않는다(시계가 뒤로 가도 막히지 않는다). `retry_after` 는 10초 또는 3600초. 하루 상한 안내는 규칙과 같게 "지난 24시간 …
    한 시간쯤 뒤에 다시"("내일"이 아니다).
  - `intake_key(owner, account, session)` — 간격·하루 건수를 세는 키. 사번·관리자는 소유자 키, **공용 계정은 소유자 키 +
    세션 쿠키의 SHA-256 앞 16자**(여럿이 한 계정을 쓰므로 — 보낸 적 없는 사람이 "방금 보낸 것이 접수됐습니다"를 받지 않게).
    세션 원문은 저장하지 않고 접속 주소는 쓰지 않는다. 저장 칸 `FeedbackReport.intake`(밖으로 내보내지 않는다).
  - `guest_block(guest_sent, now, settings)` — 공용 계정 **전체**의 지난 24시간 접수가 `guest_per_day`(200건)면 `guest_cap`
    (세션을 새로 열어 간격을 피하는 도배를 막는다). 메일 묶음(`actor`, 1분 1통)은 계속 계정 기준이다.
  - `count_by_kind(reports, since, until)` — 한국 날짜 기준 양끝 포함 `{"bug": n, "idea": n}`.
- **설정** `config/feedback.yaml` → `FeedbackSettings{enabled, max_chars, min_interval_seconds, per_day, guest_per_day, keep, list_limit}`
  (모르는 키는 시작할 때 오류).

### 흐름·저장
- **포트**(`application/ports/feedback_store.py`, runtime_checkable) `FeedbackStorePort{add(report, keep), items(), set_status(id, status),
  times_of(key), guest_times()}`.
- **서비스**(`application/services/feedback_desk.py FeedbackDesk`) `submit` — 종류·내용 확인 → 경로 가리기·화면 이름 정리 →
  (프로세스 안 잠금 안에서) 접수 간격 판정 → 저장 → **알림 포트에 관리자 알림 한 건**
  `Notification(audience="admin", kind="feedback", title=inbox_title, link="/admin?tab=feedback", actor=<소유자 키>, mail=mail_note)`.
  알림이 예외를 내거나 꺼져 있거나(`NoNotifier` — 빈 목록) 알림 포트가 없어도 접수는 성공이다. `reports(status, limit)`·
  `totals()`·`set_status`·`count(since, until)` 는 모두 **async**(파일 읽기·쓰기는 `asyncio.to_thread`)이고 `FeedbackView`
  로 내보낸다. AI 를 부르지 않는다.
- **어댑터** `adapters/feedback/file_store.py FileFeedbackStore` — `parts.data_dir("feedback") / "reports"`(= `data/feedback/reports/`).
  `data/feedback/` 에 이미 있는 선택 기록(`similar_choices.jsonl`)·카드 수정 짝(`card_edits.jsonl`)과 섞이지 않게 **하위 폴더만**
  쓰고 그 밖의 파일은 건드리지 않는다. 폴더 700·파일 600, 같은 폴더의 임시 파일 → 바꿔치기, 폴더 잠금(flock). 최근 `keep`(5000)건.
  이 버전이 읽지 못하는 줄은 목록에서만 빠지고 지워지지 않는다. 가짜 모드는 `adapters/fake/feedback.py MemoryFeedbackStore`.
- **조립** `compose_ext/feedback.py`(`NEEDS_PROJECTS = False` — 과제 폴더가 꺼져도 산다). 앱 버전은 `parts.version["short"]`
  (배포 커밋 앞 7자, `/healthz version` 과 같다).

### REST (`entrypoints/api/ext/feedback.py`, `PREFIXES = ("/v1/feedback", "/v1/admin/feedback")`)
| 경로 | 누가 | 하는 일 |
|---|---|---|
| `POST /v1/feedback` | 로그인한 누구나(사번·공용 계정·관리자) | `{kind, text, path, screen}` → **201** `{id}`. 빈 글·긴 글·모르는 종류 422(화면 문구), 간격·하루 상한 429 + `Retry-After` |
| `GET /v1/admin/feedback?status=&limit=` | 관리자 토큰만 | 최근순 `{items: [{id, kind, kind_label, text, screen, path, account_kind, account_label, created_at, app_version, status, status_label}], counts: {new, seen, done, total}}` — **소유자 키 없음** |
| `POST /v1/admin/feedback/{id}/status` | 관리자 토큰만 | `{status: seen|done}` → 바뀐 한 줄, 없는 번호 404 |
| `GET /v1/admin/feedback/summary?since=&until=` | 관리자 토큰만 | `{bug: n, idea: n}`(한국 날짜, 양끝 포함) — 사용 실적(B8)이 쓴다. since > until 이면 422 |

- 로그인 전 401, 관리자가 아닌 사람의 관리자 경로 403, 스위치 off 면 두 접두어 아래 전부 404(`/healthz features.feedback` false).
- 공용 계정 AI 상한: `feedback`·`admin` 은 `guest_cap.FEATURE_PREFIXES` 에 있고 경로에 `/ai/` 가 없다 — 세지 않는다(AI 호출 없음).
- 관리자 화면 틀(`config/admin.yaml`)이 꺼지면 `/v1/admin/…` 전체가 404 다 — 그때는 접수만 산다.

### 웹 (`web/src/features/feedback/`)
- manifest `{id: "feedback", menu: {slot: "feedback", label: "오류·건의", onSelect}, globalButtons: [FeedbackButton],
  adminTabs: [{id: "feedback", label: "오류·건의", order: 10}]}`. 단추·대화상자는 나눠 받는다(`LazyButton` — 첫 화면 묶음에는
  껍데기만).
- **단추**: 오른쪽 아래, 좁은 화면은 아이콘만(40px), 넓은 화면은 "오류·건의" 글자. 자리 계산은 `clearance.ts`(위 선택지 3).
  로그인 전에 누르면 로그인 창 → 로그인하면 대화상자가 이어서 열린다. 메뉴의 "오류·건의"는 `openBus.openFeedback` 으로 같은 대화상자.
- **대화상자**: 종류(오류·건의)·내용(2000자, 글자 수)·"사번·비밀번호·제안서 본문은 적지 마십시오." 안내·"함께 보내는 것: 지금 화면
  <이름>, 계정 종류, 시각, 앱 버전" → [보내기] → "접수했습니다.". 쓰는 동안은 보내지 않는다. 열면 글 칸에 포커스, 끝에서 Tab 이
  브라우저로 나가지 않게 돌리고(네이티브 `<dialog>` 는 뒤 화면만 막는다), Esc 로 닫는다. 보내기 전에 닫은 글은 다시 열어도 남는다.
- **화면 이름** `screenNameFor(pathname, registry, features)` — `crumbsFor(pathname, null, {title: null})` 에서 앱 이름·제안서
  제목 칸(`/runs/<번호>` 로 가는 칸)을 빼고, 앞의 "연구작업실"은 뒤에 칸이 있으면 뺀다. 예: 홈 "연구작업실", ③ 초안
  "내 과제 › ③ 초안 보기", 과제 폴더 "내 과제 › 과제 폴더". 경로는 `location.pathname`(물음표 뒤 없음).
- **관리자 탭** 목록(종류·상태·화면 이름·시각, 내용(글자로만 — HTML 로 넣지 않는다), 위치·계정·시각·앱 버전), 상태로 거르기
  (전체·새 접수·확인함·처리함), [확인함으로]·[처리함으로]. 캐시 키 끝에 로그인 꼬리표(`useSessionEpoch`).

## 결과
- 메일은 알림 포트가 뒤에서 보낸다 — 접수 응답은 메일을 기다리지 않는다. 같은 사람이 1분 안에 두 번 접수하면 접수·관리자 알림함은
  2건, 메일은 1통. 메일이 실패하면 실패 기록(시각·종류·오류 종류) + 한 번 다시.
- 공용 계정은 접수 간격(10초)·하루 상한(50건)을 **세션마다** 세고, 계정 전체에 하루 200건 상한이 있다. 메일 1분 1통은 계정 기준.
- B8(사용 실적)은 `await ctx.services["feedback"].count(since, until)`(또는 `GET /v1/admin/feedback/summary`)로 건수를 읽는다.

## 되돌리기
- `config/feedback.yaml enabled: false` 한 줄 + API 재시작 — 단추·메뉴·관리자 탭이 숨고 두 접두어는 404. 남은 접수 파일은 그대로.

## 남긴 것
- **백업 묶음에 들지 않는다**(→ ADR 0102 로 해결: `<사본>.feedback.tar.gz`) — `rra db backup` 은 run 폴더·사진·알림 폴더만 묶는다. `data/feedback/reports/` 를 넣으려면 백업
  조립에 묶음 하나를 더해야 한다(메인 몫, 공용 파일).
- 접수 간격 판정은 한 프로세스 안의 잠금이다(API 는 한 프로세스). 여러 프로세스가 동시에 접수하면 간격 판정이 겹칠 수 있다(저장은
  파일 잠금으로 안전).
- 접수 기록은 건수(최근 5000건)로만 줄인다. 날짜로 지우는 정리는 없다.
- 실제 메일 서버로 보낸 적은 없다(시험은 가짜 메일까지). 한/글·제안서와는 무관하다.

## 덧붙임 (2026-12-21) — 좁은 화면에서 본문 조작 요소 피하기 (PR #246)
- 390·360px 주요 화면 점검: 단추가 아래 막대·고정 요소와 겹친 곳은 없었고, 스크롤을 멈춘 자리에서 오른쪽 끝의 입력 칸·글 칸(크기
  조절 모서리)·단추·고르기 칸을 가린 곳이 있었다(① 입력·① 입력 다시 보기·제출 전 점검·연구계획서·발표자료·특허 조사서·공유 문서 등).
- 바뀐 동작(`web/src/features/feedback/clearance.ts restBottom`, `FeedbackButton.tsx`):
  - 스크롤하는 동안은 종전처럼 막대만 피한다(직전에 멈춘 자리보다 낮추지 않아 본문을 따라 뛰지 않는다).
  - 스크롤·크기 바뀜·화면 바뀜이 멈추고 180ms 뒤, **기본 자리(막대 위)에서 위로 최대 160px(`REST_RANGE`) 안에서만** 단추 폭 전체
    (왼쪽·가운데·오른쪽 세로줄)로 본문 조작 요소(버튼·링크·입력·글 칸·고르기 칸·summary·role 컨트롤)도 피한 빈자리를 찾는다.
  - 그 안에 빈자리가 없으면 **기본 자리에 그대로 둔다 — 숨기거나 밀어내지 않는다.** 단추가 조작 요소의 오른쪽 끝 몇 px 를 가리는
    것은 받아들인다(같은 일은 메뉴의 "오류·건의"로도 된다). 화면 가장자리로 밀어 숨기는 방식은 검토에서 뺐다(10px 띠만 남아
    찌꺼기처럼 보이고 누르기 어렵고, 멈출 때마다 멀리 옮겨 다녔다).
- 시험: vitest(`feedback.test.tsx` — 범위 안 빈자리·가장자리 세로줄·범위 밖이면 기본 자리), e2e `mobile-layout.spec.ts`(390·360 ×
  주요 화면 × 맨 위·가운데·맨 아래 — 단추가 늘 다 보이고 기본 자리 또는 한정 범위 안, 막대와 겹침 0, 조작 요소 가림은 `MAY_COVER`
  화면(홈·① 입력·연구계획서)에서만).
