# ADR 0101 — 사용 실적 집계: 저장된 기록에서 건수만 센다 (2026-12-20, feat/usage-stats)

## 맥락
소유자 요구: 관리자 화면에 **기간별 사용자 수·문서 종류별 작성 건수·기능별 사용 건수·오류·건의 건수**를 보인다. **개인별 내용 없이 건수만.**

앱은 이미 많은 것을 저장한다 — 제안서 상태 파일(만든 시각·마지막 저장 시각·마무리 시각), 과제·작업 문서 파일(종류·만든 시각·마지막 저장
시각), ② 유사과제 선택 기록(`data/feedback/similar_choices.jsonl`, `rra feedback stats` 가 읽는 것), 오류·건의 접수(ADR 0098).

## 선택지
**무엇에서 세나**
1. 화면·경로마다 사용 기록을 새로 남긴다(누가 언제 무엇을 눌렀는가) — 가장 자세하지만 **사람별 행동 기록을 새로 만드는 것**이다. 기록
   파일·보존 기간·권한·백업을 새로 정해야 하고, 소유자 요구("개인별 내용 없이")보다 많이 모은다.
2. **이미 저장된 것에서 센다** — 새 기록이 없다. 셀 수 있는 것은 "만들었다·마지막으로 고쳤다·마무리했다"와 ② 선택 기록·오류·건의뿐이다.

**사용자 수를 무엇으로 세나**
1. 로그인 횟수 — 세션은 메모리에만 있고 기록이 없다(1 을 고르면 새 기록이 된다).
2. **그 기간에 제안서를 만들거나 마무리한, 또는 작업 문서를 만들거나 버전을 저장한 서로 다른 소유자 키의 수** — 소유자 키
   (`auth_policy.run_user`, run 폴더 이름)는 세기만 하고 응답·로그·화면에 내보내지 않는다.

**"고친 날"을 어느 시각으로 보나** (검토 반영)
1. 마지막 저장 시각(`updated_at`) — 앱이 사람 손 없이 고쳐 쓰는 일이 있다. `RunManager._normalize` 는 멈춘 생성(running)을
   '중단'(interrupted)으로 바꾸며 `updated_at` 을 지금 시각으로 쓴다 — 관리자가 홈을 열기만 해도 그 사람이 오늘의 사용자가 된다.
2. **만든 시각·마무리 시각·작업 문서의 버전 저장 시각만** — 버전 파일(`versions/vN.json`)은 사람이 저장해야 생긴다. 제안서를
   고친 날은 세지 않는다. 사용자 수가 **덜 잡히는 쪽**이지만 부풀지 않는다 — 이쪽을 고른다.

**시험 계정(배포 확인용 임시 사번)을 어떻게 가리나**
1. 사번 HMAC 목록(`staff.json test_hmacs`)을 사용 실적이 직접 읽는다 — 로그인 저장소의 내부 파일을 다른 기능이 읽게 된다.
2. **로그인 저장소에 공개 메서드** `FileAuthStore.is_test_owner(소유자 키) -> bool` 을 더한다 — 답은 참·거짓뿐, 다이제스트·사번이
   밖으로 나가지 않는다. 기존 `is_test_staff(digest)` 는 전체 다이제스트를 받아 소유자 키(앞 12자)로는 물을 수 없었다.

**지운 시험 계정** (검토 반영, 메인 결정) — 배포 확인 절차는 `add --test` → 확인 → `rra auth staff remove` 다. `remove_staff` 가 시험
표시도 지우므로 "지금 시험 표시된 사번"만 보면 배포할 때마다 직원 1명·제안서 1건·마무리 1건이 실제 사용으로 늘어난다.
→ 로그인 저장소가 **시험 표시된 사번을 지울 때 그 소유자 키(가명 `staff-<12자>`)를 `auth/retired_test_owners.json` 에 남긴다**
(사번·HMAC 원문이 아니라 이미 run 폴더 이름으로 쓰이는 가명만, 파일 600, 로그인에는 쓰이지 않는다). `is_test_owner` = 지금 시험
계정 ∪ 이 목록. 명부 일괄 등록의 바꾸기(`import --replace`)로 빠진 시험 계정도 같다. **일반 사번을 지울 때는 남기지 않는다.**
**같은 사번을 일반 계정으로 다시 등록하면(`add`·`import`) 목록에서 뺀다** — 그 사람이 이제 실제로 쓴다는 뜻이므로 그 뒤의
활동을 세야 한다. 소유자 키가 같아 시험 때 남긴 기록도 다시 세어지는데, 시험 사번을 실제 직원 사번으로 다시 쓰는 일은 드물어
그 정도는 받아들인다(목록에 두면 그 직원의 실제 사용이 영영 빠진다 — 그쪽이 더 나쁘다).
이 목록이 생기기 전에 지운 시험 계정은 `rra auth staff mark-test-owner --run <제안서 번호>` 로 손으로 표시한다 — 그 제안서의 소유자
키를 목록에 더한다. 출력은 "표시했습니다." / "이미 표시됨." / "없는 제안서입니다." / "사번 계정의 제안서가 아닙니다. 표시하지
않았습니다."뿐(소유자 키·사번 출력 없음). 공용 계정·관리자의 제안서는 표시하지 않는다(그 계정의 실제 사용이 모두 빠진다).

## 결정
- **새로 쌓는 사용 기록을 만들지 않는다**(선택지 2). 사람별 행동 추적을 새로 만들지 않는다는 메인의 판단이다.
- 기간은 **한국 날짜**(UTC+9, 양끝 포함, 최대 366일), 묶음 `day|week|month`(주는 월요일 시작, 월은 1일 시작, 첫·끝 칸은 기간에 맞춰 자른다).
  기본은 오늘까지 최근 30일·일 단위. 시각에 시간대가 없으면 UTC 로 본다(앱의 시계는 UTC ISO 문자열).
- 사용자 수는 작은 수(1~2)도 그대로 보인다(관리자 화면이고 사람별 내용이 없다). 대신 **계정 종류 × 문서 종류 같은 교차표는 두지 않는다**
  (몇 명뿐인 칸에서 사람이 드러날 수 있다). 계정 종류별 사용자 수(직원·공용 계정·관리자)와 문서 종류별 건수는 따로따로만 보인다.
- **시험 계정은 기본 제외** — `include_test=true` 로만 넣는다(`rra feedback stats --include-test` 와 같은 규칙). 선택 기록은 줄의
  `test: true` 로 가린다. 오류·건의 건수는 그 기능이 건수만 주므로 시험 계정을 가리지 못한다.

### 무엇에서 세는가
| 칸 | 읽는 곳(기존) | 세는 법 |
|---|---|---|
| 사용자 수(전체·직원·공용 계정·관리자) | run 저장소(`RunStorePort.list_users` → `list_runs`·`list_docs`·`doc_versions`·`load_doc_version`) | 그 칸에 제안서를 만들거나(`created_at`) 마무리한(`finalized_at`), 작업 문서를 만들거나 버전을 저장한(버전 파일의 저장 시각) 서로 다른 소유자 키. 마지막 저장 시각(`updated_at`)은 쓰지 않는다. 키 앞머리 `staff-`·`guest-`·`local` 로 계정 종류 |
| 새 제안서·제안서 마무리 | 제안서 상태 파일(`state.json`) | `created_at`·`finalized_at` 이 기간 안 |
| 문서 종류별 작성 건수 | 제안서 + 작업 문서(`_docs/<id>/doc.json`) | 종류(`kind`)별 `created_at` 이 기간 안. 이름은 `domain/models/project.DOC_KIND_LABEL`. 모르는 종류는 "기타 문서"(있을 때만) |
| 기능별 사용 건수 | 위 둘 + 선택 기록 + 과제 | 그 기능이 꺼져 있거나 아직 없으면(`ctx.features` — `/healthz features`) 0 이 아니라 빈칸(`null`). 표 `domain/rules/usage_stats.FEATURES`(기능 id·이름·세는 곳·서버 스위치 이름)·`DOC_FEATURE` 한 곳: 새 제안서·유사과제 확인·제안서 마무리·기한 관리·타당성 검토·자가 점검·연구계획서(연구계획서 + 계획서 자체평가)·예상 성과·문서 다듬기·연구동향보고서·특허 문서(선행기술 조사서·직무발명 신고서·특허 명세서 초안)·발표자료·성과 홍보문·보고서 |
| 유사과제 확인 | `data/feedback/similar_choices.jsonl`(읽기만, 형식 그대로) | 제안자가 행을 고른 [선택 적용]·생성 요청 한 번이 행마다 한 줄씩 남으므로 (시각·시점·아이디어 해시) 묶음 하나를 한 번으로. **② 실행 횟수가 아니다**(고른 행이 없으면 줄이 없다 — 화면에 안내). 문제 정의 카드 수정 줄·모르는 시점 줄은 세지 않는다. 파일이 없으면 빈칸 |
| 기한 관리 | 과제 파일(`_projects/<id>.json`) | 착수일·완료예정일을 정한 과제의 마지막 저장(`updated_at`)이 기간 안 — **대체 지표**(날짜를 정한 날을 따로 남기지 않는다 — 화면에 안내). 사용자 수에는 쓰지 않는다 |
| 오류·건의 | 오류·건의 기능 `await ctx.services["feedback"].count(since, until)` | 그대로. 기능이 꺼져 있으면(`"feedback" not in ctx.services`) 빈칸 |
| 기간별(series) | 위와 같음 | 칸마다 사용자 수·만든 제안서·만든 작업 문서 |

### 구조
- 도메인 `domain/models/usage_stats.py`(`UsageSettings`·`Period`·`UsageMark`·`UsageSummary`), 규칙 `domain/rules/usage_stats.py`(순수 —
  `kst_day`·`check_period`·`check_group`·`buckets`·`account_of`·`run_marks`·`doc_marks`·`project_marks`·`choice_marks`·
  `drop_test_owners`·`summarize`, 종류→기능 표). U8 시범운영 측정(`models/usage.py`, run 의 usage.json)과 이름이 겹치지 않게 `usage_stats`.
  `UsageMark.owner` 는 `repr` 에도 없고 `UsageSummary` 에는 자리가 없다.
- 포트 `application/ports/usage_sources.py` — `TrialAccountsPort.is_test_owner(owner)`, `FeedbackCountPort.count(since, until)`. 제안서·문서는
  기존 `RunStorePort`, 선택 기록은 기존 `FeedbackReaderPort.choice_rows` 를 그대로 쓴다.
- 유스케이스 `application/usecases/usage_stats.py UsageStats` — 파일 읽기는 `asyncio.to_thread`, 읽은 사건 목록은 `memo_seconds`(60초) 동안 다시
  읽지 않는다(기간·묶음이 달라도 같은 목록에서 센다 — 시험 계정 포함 여부만 따로). 오류·건의 읽기가 실패하면 그 칸만 빈칸.
- 어댑터 `adapters/usage/AuthTrialAccounts` — 로그인 저장소의 `is_test_owner` 만 부른다. 그 메서드는 `adapters/auth/file_store.py` 에 더했다
  (공개 메서드 하나, 기존 동작 무변경). 가짜 모드는 선택 기록 파일을 읽지 않고(그 칸 빈칸) 시험 계정도 없다.
- 조립 `compose_ext/usage.py`, 경로 `entrypoints/api/ext/usage.py`(`PREFIXES = ("/v1/admin/usage",)`), 둘 다 `NEEDS_PROJECTS = False` — 과제 폴더가
  꺼지면 작업 문서·기한 칸만 빈칸(`null`), 제안서 건수는 그대로.
- AI 호출 없음. 새 POST 없음(공용 계정 상한 표에 더할 것 없음).

### REST
`GET /v1/admin/usage?since=YYYY-MM-DD&until=YYYY-MM-DD&group=day|week|month&include_test=false` — **관리자 토큰만**(사번·공용 계정 403, 로그인 전 401).
```
{period: {since, until, group, days}, include_test, work_docs,
 users: {total, staff, guest, admin}, proposals: {created, finalized},
 documents: [{kind, label, count|null}], features: [{feature, label, count|null}],
 feedback: {bug, idea} | null, series: [{start, end, users, proposals, documents|null}]}
```
시작 > 끝·최대 기간 초과·모르는 묶음·날짜 꼴 아님·참거짓 아님은 422(한국어 화면 문구 — 날짜·참거짓은 글자로 받아
도메인 규칙 `parse_day`·`parse_flag` 가 확인한다. FastAPI 의 영어 검증 오류가 나가지 않는다). 스위치 off 는 404·`/healthz features.usage` false. 응답에 소유자 키·사번·제목·
과제명·본문이 없다(시험이 지어낸 제목 문자열로 확인한다).

### 웹 (`web/src/features/usage/`)
manifest `{id: "usage", adminTabs: [{id: "usage", label: "사용 실적", order: 20}]}` — 메뉴·경로 없음. 탭: 시작일·끝일(날짜 칸, **치는 동안 묻지 않고
[조회] 때만**)·묶음(일·주·월, 처음 값은 서버 `default_group`)·[최근 7일·30일·90일·1년](누르면 바로 조회)·"시험 계정 포함", 요약 숫자 카드 4개(사용자 수·새 제안서·작업 문서·
오류·건의), 칸별 작성 건수 막대(CSS, 한 계열, 새 의존성 없음 — 같은 숫자는 아래 "기간별" 표), 기능별·문서 종류별 표. 셀 수 없는 칸은 "—".
기능별 표 아래에 "유사과제 확인"·"기한 관리"의 세는 법 한 줄씩. 기간이 해를 넘기면 일·주 칸 이름에도 연도.
캐시 키 끝에 로그인 꼬리표(`useSessionEpoch`).

## 결과
- 사람별 행동 기록을 새로 만들지 않고 요구한 네 가지를 보인다. **제안서를 고친 날은 세지 않는다**(마지막 저장 시각은 앱이 고쳐
  쓸 수 있다) — 만들지도 마무리하지도 않고 제안서만 고친 날의 사용자는 빠진다. 작업 문서는 버전을 저장한 날마다 센다. 사용자 수는
  적게 나올 수 있지만 부풀지 않는다.
- 보존 기간이 지나 지운 제안서(`rra runs purge`)·지운 문서는 세지 않는다. 과제만 만들고 문서를 만들지 않은 사람은 사용자 수에 없다.
- 운영 저장소 크기(사용자 폴더 수십·제안서 수백)에서는 한 번 읽는 데 파일 수백 개 — 60초 메모로 탭을 오가도 다시 읽지 않는다.

## 되돌리기
- `config/usage.yaml enabled: false` 한 줄 + API 재시작 — 탭이 숨고 주소는 404. 읽기만 하므로 지울 데이터가 없다.
- `FileAuthStore.is_test_owner`·`mark_test_owner`·`retired_test_owners.json` 은 다른 곳이 쓰지 않는다 — 기능을 빼도 남겨 둬도 된다
  (파일을 지우면 지운 시험 계정이 다시 실제 사용으로 세어진다).

## 남긴 것
- 오류·건의 건수에서는 시험 계정을 뺄 수 없다(그 기능이 건수만 준다).
- 가짜 모드(e2e)에서는 선택 기록 파일을 읽지 않아 "유사과제 확인"이 늘 빈칸이다.
- 제안서 버전(`versions/draft_vN.json`)의 저장 시각으로 제안서를 고친 날도 셀 수 있다 — 버전 모델에 사람이 저장했는지와 앱이
  만들었는지(1차 검토 보완 등)가 섞여 있어 지금은 하지 않았다.
- `retired_test_owners.json` 은 `rra db backup` 의 묶음에 들지 않는다 — `auth/` 폴더(`staff.json` 포함)가 통째로 묶음 밖이다(같은 처지).
  잃으면 지운 시험 계정을 `mark-test-owner` 로 다시 표시해야 한다.
