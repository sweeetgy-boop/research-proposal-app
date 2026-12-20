# ADR 0092 — 과제 폴더·작업 문서와 기능 확장 지점 (2026-12-19, feat/project-folder)

## 맥락
지금까지 앱이 다루는 문서는 제안서(run) 하나였다. 기능 확장으로 한 연구과제에 타당성 검토서·연구계획서·예상 성과·
특허 문서·발표자료·보고서가 붙는다. 소유자 지시:

- "내 제안서"를 "내 과제"로 넓힌다. 한 과제 아래에 문서를 묶고 현재 단계와 다음 기한을 한 화면에 보인다.
- 기존 제안서는 각각 과제 하나로 자동으로 옮긴다 — 백업 후, 자료 손실 없이, 되돌릴 수 있게. 옮긴 건수를 보고한다.
- 과제·단계·문서 연결은 도메인 모델로 두고 저장은 기존 저장소 포트를 넓혀 쓴다.

그리고 뒤따르는 기능 열두 개(B1~B8, C1~C4)가 병렬로 들어온다. 조립(`composition.build_api`)·REST(`app.py`)·공용 계정
호출 분류표(`guest_cap`)·설정 로더를 기능마다 고치면 매번 충돌이 난다(웹 쪽은 ADR 0091 이 같은 문제를 풀었다).

## 선택지
**저장 위치**
1. SQLite 에 새 표 — 조회는 편하지만 DB 는 수집 문서 전용이고(마이그레이션 번호·백업 경로가 따로), 제안서는 파일이다.
   과제만 DB 에 두면 백업·복원·소유자 격리 규칙이 두 벌이 된다.
2. **run 저장소 포트를 넓혀 같은 폴더에** — `runs/<소유자>/_projects/`, `_docs/`. 소유자 격리(폴더 = 소유자)·권한(700/600)·
   백업 묶음(ADR 0087)이 그대로 따라온다.

**기존 제안서 옮기기**
1. 제안서 파일(state.json)에 `project_id` 를 적는다 — 제안서 파일을 고쳐야 하고 되돌리기가 "고친 것을 다시 고치기"가 된다.
2. **과제 파일이 제안서를 가리킨다** — 제안서 파일은 읽기만 한다. 되돌리기 = 과제 파일을 지우는 것.

**기능을 꽂는 방식**
1. 기능마다 `build_api`·`create_app` 인자를 늘린다(지금까지의 방식) — 열두 번의 충돌.
2. **모듈 찾기** — 정해진 패키지에 모듈 하나를 두면 조립·경로가 찾아서 부른다(웹의 `features/*/feature.tsx` 와 같은 생각).

## 결정
### 과제 폴더
- **모델**(`domain/models/project.py`) `Project{id, user, title, started_on, due_on, documents: DocLink[], origin, edited,
  title_edited …}`, `DocLink{doc_id, kind, title, status, source: run|doc, updated_at}`, `WorkDoc{id, user, project_id, kind,
  form_id, title, status: draft|done, content, version, meta …}`, `DocKind`(14종), `ProjectStage`(제안→검토→계획→수행→완료),
  `Deadline{key, label, date, basis}`. 문서 종류는 **읽을 때는 꼴만 보고 만들 때만 목록을 본다** — 나중 버전이 더한 종류가
  저장돼 있어도(배포를 되돌린 뒤에도) 과제가 열린다.
- **규칙**(순수 함수) `rules/project_stage.stage_of`(표는 아래), `rules/project_ids`(`p-`/`d-` + 12자, 첨부 파일 이름),
  `rules/project_deadlines`(날짜순 합치기·다음 기한, 같은 key 는 오류), `rules/project_docs`(문서 달기·떼기, 읽을 때 채우기,
  같은 내용 저장은 새 버전 없음, 소유자만 읽고 고침, 되돌리기 대상 판정).

  | 단계 | 조건 (위에서부터 먼저 맞는 것) |
  |---|---|
  | 완료 | 완료예정일이 있고 오늘이 그 날을 지났다 |
  | 수행 | 착수일이 있고 오늘이 그 날이거나 지났다, 또는 보고서가 달려 있다 |
  | 계획 | 연구계획서·계획서 자체평가가 달려 있다 |
  | 검토 | 타당성 검토서가 달려 있다 |
  | 제안 | 그 밖 |

- **저장** `RunStorePort` 에 `save/create/load/list/delete_project`·`project_ids`, `save/load/list/delete_doc`,
  `doc_versions`, `load_doc_version`, `save/load/list_doc_file(s)` 를 더했다(구현 3개: 파일·가짜 모드·시험 대역).
  `create_project` 는 **없을 때만** 쓴다 — 새 과제(자동 편입 포함)는 이것으로만 만든다. 파일은 있는데 읽을 수 없으면
  (`ProjectUnreadable`·`DocUnreadable` — 깨진 JSON, 뒤 버전이 쓴 모양) 목록에서 빠지되 **건드리지 않는다**. 파일 배치
  `runs/<소유자>/_projects/<id>.json`, `runs/<소유자>/_docs/<id>/{doc.json, versions/vN.json, files/<이름>}`.
  `_` 로 시작하는 폴더는 run 이 아니다: run 목록·`rra runs active`·보존 기간 삭제(`rra runs purge`)는 보지 않고, 백업
  묶음·복원에는 함께 들어간다(run 수에는 세지 않는다).
- **서비스** `application/services/project_manager.py ProjectManager` — RunManager 와 따로. 메서드는 모두 동기 함수다
  (한 요청 안에서 읽고 쓰는 사이에 다른 요청이 끼어들지 않는다).
- **기존 제안서** 과제에 달리지 않은 제안서는 **목록을 볼 때**(`GET /v1/projects`) 과제 하나씩에 들어간다
  (`adopt_orphan_runs`). 어느 진입점(웹·CLI·MCP·Streamlit)에서 만든 제안서든 같은 길이다. 과제 id 는 제안서 번호에서
  정해져(`project_id_for_run`) 두 번 옮겨도, 여러 프로세스가 동시에 옮겨도 과제가 하나다. 만든 과제에는 `origin: "auto"`.
  제목은 제안서 제목 — 사용자가 과제 제목을 고치기 전까지는 제안서 제목을 따라간다(가제 → 연구과제명).
  그 id 의 과제 파일이 이미 있으면(읽을 수 없어도) 쓰지 않는다 — 뒤 버전을 배포했다 되돌린 뒤 사용자가 고친 과제를
  새 과제로 덮어쓰지 않게. 읽지 못한 파일은 건수만 로그(`runs.projects.unreadable count=n`)와 이주 보고에 남긴다.
  `rra projects migrate [--dry-run] [--revert]` 는 전 사용자에 대해 같은 일을 미리 하고 **건수만** 출력한다.
  `--revert` 는 `origin: "auto"` 이고 손대지 않은(제목·날짜를 고치지 않았고 문서가 그 제안서 하나뿐) 과제 파일만 지운다.
  명령은 스스로 백업하지 않는다 — 운영자가 `rra db backup` 을 먼저 한다.
- **스위치** `config/projects.yaml enabled` — 끄면 `/v1/projects`·`/v1/docs`·`/v1/forms` 는 어떤 메서드로 와도 404,
  `/healthz features.projects` 는 false, 웹 메뉴는 종전 "내 제안서"(`/runs`)로 돌아간다. 되돌리기 = 스위치 끄기 + `--revert`.
- **상한·검증** `max_projects` 는 직접 만든 과제만 센다(자동 과제는 세지 않는다). 착수일·완료예정일은 2000-01-01 ~
  2100-12-31, 완료예정일은 착수일보다 앞설 수 없다(`project_docs.check_dates` — 만들 때·고칠 때만 보고, 이미 저장된 값은
  읽을 때 따지지 않는다). 문서 내용은 크기(1 MB)와 겹침 깊이(32)를 본다. 서식의 문서 종류가 정해져 있으면 그 종류로만
  만든다(`check_form_kind`). 첨부 이름은 글자 수 120·UTF-8 200바이트, 백업이 임시 파일로 보는 끝말(`.tmp`·`.lock`)은
  받지 않는다. 작업 문서 저장(`PUT /v1/docs/{id}`·`save_doc`)은 `base_version` 이 필수다(충돌 검사 없는 덮어쓰기 없음).
- **권한** 판정은 `domain/rules/project_docs.access(owner, user, admin=, shared=)`·`allows(level, 무엇)` 한 곳. 소유자와
  관리자는 전부, 공유받은 사람(`ctx.add_doc_access`)은 **지금 버전의 본문과 한글 파일만**(옛 버전·버전 목록·첨부 이름·
  소유자의 과제는 아니다).
- **지우기** 문서가 남아 있는 과제는 지울 수 없다(제안서는 지우지 않는다). 보존 기간이 지나 제안서가 지워지면 그 줄은
  과제 폴더에서 빠지고(과제 파일은 그대로) 빈 과제는 사용자가 지울 수 있다.
- **REST** `GET/POST /v1/projects`, `GET/PATCH/DELETE /v1/projects/{id}`, `POST /v1/projects/{id}/docs`,
  `GET/PUT/DELETE /v1/docs/{id}`, `GET /v1/docs/{id}/versions`, `GET /v1/docs/{id}/hwpx`, `GET /v1/forms`,
  `GET /v1/runs/{id}/project`. 남의 과제·문서·없는 것은 같은 404. 관리자(토큰)는 제안서와 같은 규칙(전부 볼 수 있다).
  작업 문서 저장의 본문 상한은 `max_doc_bytes`(1 MB) + 여유 — 다른 경로는 종전 64 KB 그대로.
  읽을 수 없는 과제·문서를 직접 열면 500 이 아니라 409 안내(`code: project_unreadable|doc_unreadable`, 내부 파일 이름
  없음). 422 문구에는 서식 이름·항목 제목만 쓴다(서식 id·항목 key 같은 내부 이름은 내보내지 않는다).

### 기능 확장 지점 (백엔드)
- **조립** `src/rra/compose_ext/<기능>.py` 의 `build(parts: WorkspaceParts) -> object | None`. `composition.build_extensions`
  가 이름순으로 부른다. None = 꺼짐. `WorkspaceParts` 는 `build_api` 가 이미 만든 부품(RunManager·ProjectManager·저장소·
  서식·알림 자리·프롬프트·실시간 검색·저장소·시계 …)과 `ask(stage)`·`repository(principal)`·`data_dir(key)`·
  `feature_config(name, Model)` 을 담는다. `ask(stage)` 는 `config/llm.yaml stages.<stage>` 가 없으면 `workspace` 단계.
- **경로** `src/rra/entrypoints/api/ext/<기능>.py` 의 `register(app, ctx: ApiContext)`. `ApiContext` 는 `who`·`owner_key`·
  `require_login/staff/admin`·`own_run/own_project/own_doc/read_doc`·`clean`·`problem`·`services`·`projects`·`notifier` 를 준다.
  `app.py` 는 `register_all(app, ctx)` 한 줄.
- **과제 응답에 끼어들기** `ctx.add_project_field(name, fn)`(과제 응답에 `name` 칸)·`ctx.add_deadline_source(name, fn)`
  (과제의 기한)·`ctx.add_doc_access(name, fn)`(공유). 이름은 기능 이름 — 기본 칸이나 다른 기능과 겹치면 **등록할 때**
  (앱이 뜰 때) 오류다. 요청 중에 훅이 예외를 내면 그 훅만 건너뛰고(공유는 "열지 않음", 겹친 기한 key 는 버림) 기능 이름을
  로그에 남긴다 — 한 기능의 잘못이 과제 목록·폴더·만들기를 500 으로 만들지 않는다. 시작할 때의 오류(모듈 import 실패,
  `build`/`register` 없음, 설정의 모르는 키, 예약된 이름 `projects`)는 앱이 뜨지 않는다.
- **과제 폴더가 꺼졌을 때** 과제·문서에 기대는 기능은 조립되지 않고 `features` 도 false 다. 기능은 기본으로 과제에
  기대는 것으로 보고, 기대지 않는 기능(알림·오류·건의·사용 실적 같은 것)만 모듈에 `NEEDS_PROJECTS = False` 를 적는다
  (조립 확장 모듈에, 경로만 있는 기능은 경로 모듈에). 그때 `parts.projects`·`ctx.projects` 는 None 이다.
- **스위치** 조립 확장이 None 을 돌려준 기능은 경로를 등록하지 않고 그 주소(`PREFIXES`, 기본 `/v1/<모듈 이름>`)를 404 로
  막는다. `/healthz features` 에 `{이름: 참/거짓}` 으로 나간다 — 로그인 없이 열리는 응답이라 이름과 참/거짓만.
- **POST 분류 규약** `domain/rules/guest_cap.FEATURE_PREFIXES` 의 접두어 아래 POST 는 경로에 `ai` 구간이 있으면 AI 호출,
  없으면 일반 요청. 표(`AI_POST`·`PLAIN_POST`)를 고치지 않는다. AI·실시간 검색을 부르는 POST 는 반드시 `ai` 구간을 둔다.
- **파일 올리기 규약** 같은 접두어 아래 `files` 구간으로 끝나는 POST·PUT 의 본문 상한은 `max_file_bytes`(20 MB) + 여유.
- **설정** `config_loader.feature_config(settings, name, Model)` — `config/<name>.yaml`, 모르는 키 거절, `enabled` 칸 필수.
  데이터 폴더는 `feature_data_dir`(위치 표에 없으면 `<데이터 폴더>/<name>`).
- **프롬프트** `PromptLibraryPort.named(name)` — 메서드를 더하지 않고 이름으로 읽는다(소문자·숫자·밑줄만).
- **import-linter** `rra.compose_ext` 는 composition 과 같은 금지 목록에 더했고(domain·application·adapters·config_loader 가
  import 금지), 새 계약 "compose_ext builds services and never imports entrypoints" 로 진입점을 직접 import 하지 못하게
  했다. `entrypoints/api/ext` 는 기존 계약(어댑터 직접 import 금지)이 그대로 걸린다. 계약은 11건.

### 웹
- `features/projects/` — `/projects`(내 과제), `/projects/:id`(과제 폴더). 메뉴 자리 `projects`. `/runs` 는 `/projects` 로 넘긴다.
  단계 표시는 지금 단계만 강조한다 — 지나온 단계(`state: past`)에 완료 표시를 붙이지 않는다(착수일만 넣어도 "수행"이
  되므로 하지 않은 검토·계획이 끝난 것처럼 읽히면 안 된다). 날짜 칸은 치는 동안 저장하지 않고 칸을 벗어나거나 Enter 를
  누를 때 서버 값과 다르면 한 번 저장한다(덜 적은 날짜·범위 밖은 보내지 않고 안내, 저장 중에도 칸을 막지 않는다).
  패널과 등록된 화면은 오류를 그 자리에 가둔다(`app/ErrorBoundary`).
- 등록 틀 보강: `projectPanels`(과제 폴더 안의 패널)·`useProjectPanels`, `menu.fallback`(자리를 차지한 기능이 꺼졌을 때
  대신 보일 항목 — "내 제안서"), `DocRef`·`ProjectRef` 를 실제 응답에 맞춤.
- #215 검토 보완: 경로 표시가 라우터와 같은 주소를 고른다(`matchRoutes` — `/trends/new` 는 `/trends/:id` 보다 먼저),
  앱이 직접 가진 주소와 매개변수 이름만 다른 주소의 충돌 검사(예약 주소 목록은 `App.tsx` 와 견주는 시험이 지킨다),
  서버 스위치를 받는 동안 화면 보류(조회 실패·3초 안에 답이 없으면 종전처럼 켠다, `/healthz` 호출은 한 번 그대로). 메뉴의 건수 훅도 스위치를 받은 뒤에 부른다(꺼진 기능의 API 를 응답 전에 부르지 않는다).

## 결과
- 제안서 파일은 한 글자도 바뀌지 않는다(시험이 해시로 견준다). 옮기기·되돌리기는 과제 파일만 만들고 지운다.
- B·C 기능은 `compose_ext/<기능>.py` + `entrypoints/api/ext/<기능>.py` + `config/<기능>.yaml` + 자기 도메인·유스케이스·
  어댑터 + `web/src/features/<기능>/` 만 더한다. 공용 파일(`app.py`·`composition.py`·`guest_cap.py`·`config_loader.py`)은
  고치지 않는다.
- `/healthz` 응답에 `features` 칸이 생겼다(종전 칸은 그대로).

## 남긴 것
- 새 제안서를 이미 있는 과제에 넣는 길은 없다(제안서마다 과제 하나). 제안서를 다른 과제로 옮기는 기능도 없다.
- 과제를 "보관"하는 화면은 없다(`archived` 칸만 있다).
- 단계의 "완료"는 완료예정일이 지났는지만 본다 — 실제 종료 여부(최종 보고·평가)는 그 기능이 들어올 때 규칙을 넓힌다.
- 첨부 파일(`files/`)의 REST 는 없다 — 파일을 올리는 기능이 자기 경로에서 `ProjectManager.save_file` 을 부른다.
- 제안서 화면에서 과제 폴더로 가는 단추는 없다(경로 표시의 "내 과제"로 간다). `GET /v1/runs/{id}/project` 는 있다.
- 여러 프로세스가 같은 과제 파일을 동시에 고치는 경우의 잠금은 없다(API 는 한 프로세스, 이주는 멱등).

## 덧붙임 — 문서 저장 규칙 훅 (2026-12-20)

B7(연구동향보고서) 검토에서, 기능이 자기 경로(`PUT /v1/trends/{id}`)에서 지키는 규칙(출처 없는 문장 금지)을
공용 `PUT /v1/docs/{id}` 로 건너뛰어 지어낸 출처와 문장을 넣을 수 있다는 것이 드러났다. 공용 경로는 문서 종류를
모른 채 `content` 를 통째로 받기 때문이다.

- `ctx.add_doc_guard(name, kind, fn)` — `fn(doc | None, content, principal) -> 저장할 content`. 공용 만들기
  (`POST /v1/projects/{id}/docs`, doc 은 None)와 공용 저장(`PUT /v1/docs/{id}`, 내용을 바꿀 때만)이 그 종류의
  규칙을 거친다. 받지 않으면 `ValueError(화면 문구)` → 422, 저장하지 않는다.
- 종류마다 규칙은 하나(두 번 걸면 앱이 뜰 때 오류), 한 기능이 여러 종류에 걸 수 있다. 모르는 종류·제안서
  (`proposal`)·async 함수는 앱이 뜰 때 오류.
- 화면 문구는 `domain.rules.project_docs.GuardRejected` 로만 낸다(제어 문자 제거·300자). 그 밖의 예외(다른
  `ValueError`·검증 오류 포함)나 dict 가 아닌 값은 **받지 않음**(422 일반 문구, 로그
  `api.projects.hook_failed kind=doc_guard`) — 다른 훅(칸·기한·공유)은 깨지면 그 훅만 건너뛰지만, 저장 규칙은
  건너뛰면 검사 없이 저장되므로 반대로 닫는다. 규칙이 돌려준 값도 저장 전에 같은 정리를 거친다.
- 확장 모듈의 `DOC_KINDS = ("<종류>", …)`: 켜진 기능은 그 종류마다 규칙을 걸어야 앱이 뜨고, 꺼진 기능의 종류는
  공용 경로로 내용을 만들거나 고칠 수 없다(422 "이 기능이 꺼져 있어…"). 읽기(본문·한글 파일·버전 목록)·
  제목·상태만 바꾸기·지우기는 막지 않는다 — 저장 규칙은 **내용**에 대한 것이다.
- 기능은 자기 문서 종류의 사람 편집 규칙을 이 훅에 건다(B7 `trend_report`). 기능 전용 저장 경로가 있어도
  같은 규칙 함수를 쓴다.
