# feat/project-folder (2026-12-19) 전달 사항 — A3 과제 폴더·작업 문서 + 백엔드 기능 확장 지점 (ADR 0092)

## 전달한 것
- **과제 폴더(도메인·저장·서비스)** — `domain/models/project.py`, `domain/rules/project_{stage,ids,deadlines,docs}.py`,
  `RunStorePort` 에 과제·작업 문서 메서드 13개(구현 3개: `adapters/runs/file_run_store.py`, `adapters/fake/project_docs.py`
  mixin → 가짜 모드 저장소·`tests/fakes.py`), `application/services/project_manager.py ProjectManager`,
  `services/run_titles.py`(저장소만으로 제안서 제목 읽기 — RunManager 와 함께 쓴다).
- **기존 제안서 옮기기** — 목록을 볼 때 자동(`adopt_orphan_runs`), `rra projects migrate [--dry-run] [--revert] [--json]`
  (건수만 출력, 제안서 파일은 읽기만). 스위치 `config/projects.yaml enabled`.
- **REST** — `entrypoints/api/project_routes.py`(`/v1/projects…`, `/v1/docs…`, `/v1/forms`, `/v1/runs/{id}/project`),
  `views_projects.py`, `schemas_projects.py`. `/healthz` 에 `features: {이름: 참/거짓}`.
- **확장 지점** — `src/rra/compose_ext/`(`WorkspaceParts`, `build(parts)`), `src/rra/entrypoints/api/ext/`(`register(app, ctx)`,
  `register_all`), `entrypoints/api/context.py ApiContext`, `composition.build_extensions`·`build_workspace_parts`·`build_ask`·
  `build_project_manager`, `config_loader.feature_config`·`feature_data_dir`, `PromptLibraryPort.named`,
  `guest_cap` 새 기능 경로 규약(`FEATURE_PREFIXES`, `ai` 구간), 본문 상한 규칙(`BodyLimitMiddleware pattern_limits`),
  `config/llm.yaml stages.workspace`, import-linter 계약 11건.
- **웹** — `web/src/features/projects/`(내 과제·과제 폴더), `features/runs/RunsEntry.tsx`(`/runs` → `/projects`), 등록 틀 보강
  (`projectPanels`·`useProjectPanels`·`menu.fallback`·`menuAt`·`useProposalList`·`useServerFeaturesState`), #215 검토 보완 3건.

## 지금 보이는 것 (이 PR 만 합친 상태)
- 메뉴: 연구작업실(새 제안서 · **내 과제 n건**) / 공통(작성 가이드 · 자료 현황).
- 내 과제: 제안서마다 과제 하나(제목 = 제안서 제목). 과제 폴더: 단계(제안→검토→계획→수행→완료), 착수일·완료예정일,
  기한(완료예정일 하나), 문서(제안서 한 건 — [열기] → 제안서 화면). 동작 버튼·패널은 뒤따르는 기능이 등록한다.

## 시험
- (검토 반영 뒤) pytest 3,887 · vitest 554 · e2e 88. 아래 수치는 첫 PR 때의 것이다.
- pytest 3,675 → 3,846(+171): `tests/domain/test_project_rules.py`(54 — 단계 표·id·기한·버전·권한),
  `tests/adapters/test_project_store.py`(56 — 구현 3개 동작 일치, 700/600, `_` 폴더, 경로 탈출, purge·백업 묶음),
  `tests/application/test_project_manager.py`(11 — 격리·멱등·되돌리기·제안서 파일 해시),
  `tests/entrypoints/test_projects_api.py`(13 — 전 경로·사번/공용/관리자·CSRF·본문 상한·hwpx 재파싱·스위치 off),
  `tests/entrypoints/test_api_extensions.py`(12 — 임시 패키지 본보기 확장), `tests/entrypoints/test_cli_projects.py`(3),
  `tests/domain/test_guest_cap.py`(+21 규약), `tests/adapters/test_port_conformance.py`(+1).
- vitest 508 → 539(+31): `features/projects/projects.test.tsx`(17), `app/registry.test.ts`(+9)·`access.test.tsx`(+4, 기존 6건은
  화면이 스위치를 기다리게 된 데 맞춰 `findBy…` 로)·`menu.test.tsx`(+1), `frame.test.tsx`(+2, 메뉴 이름).
- e2e 80 → 87(+7 `e2e/projects.spec.ts`): 제안서 → 내 과제 → 폴더 → 제안서 열기·날짜 → 다음 기한, 새 과제·제목·지우기,
  390·360px, 공용 계정, 스위치 off(응답 가로채기)·조회 실패. "내 제안서"에 기대던 11개 spec 을 "내 과제"에 맞춤.
  `keyboard.spec.ts` "Esc 로 대화상자 닫기"는 종전에 늘 건너뛰었는데(목록에서 작성 번호 링크를 찾지 못함) 최근 제안서를
  API 로 찾아 가게 고쳐 이제 돈다. `precheck-series.spec.ts` 는 이 맥에서만 실패하는 기존 문제 그대로.
- 캡처(가짜 모드): `docs/history/screens/2026-12-19-projects-list.png`·`…-project-folder.png`·`…-project-folder-mobile.png`.
- 양식 원본 모드: dev 클론 데이터의 원본 9종으로 `GET /v1/docs/{id}/hwpx` 가 200 을 내는 것을 로컬에서 한 번 확인했다
  (자동 시험은 원본 없이 정리본 모드).

## 다음 작업이 알아 둘 것
- **기능 하나를 더하는 법** — `docs/architecture.md` §4.33 의 표. 본보기는 `tests/entrypoints/test_api_extensions.py` 의
  `COMPOSE_NOTES`·`ROUTES_NOTES`(임시 패키지로 주입하는 시험 — 기능 시험도 같은 fixture 모양을 쓸 수 있다:
  `tests/entrypoints/test_projects_api.py make_settings/make_app/client_for/staff/guest`).
- **AI 를 부르는 POST 는 경로에 `/ai/` 구간** — 없으면 공용 계정 하루 상한에 세어지지 않는다(시험
  `test_api_guest_cap.test_every_post_route_is_classified_as_ai_or_plain` 은 통과하지만 분류가 "일반"이 된다).
- **파일을 올리는 경로는 `…/files` 로 끝나게** — 그 꼴만 본문 상한이 20 MB 로 풀린다. 다른 꼴이면 64 KB 에서 413.
- **알림** — `parts.notifier`/`ctx.notifier` 는 지금 아무것도 하지 않는 자리 표시(`composition.NoNotifier`,
  `await notifier.notify(n)` → `[]`). A4 가 `build_workspace_parts(notifier=…)` 로 바꿔 끼운다.
- **과제 응답에 끼어들기** — `register` 안에서 한 번, 이름은 기능 이름:
  `ctx.add_project_field("<기능>", fn(project, principal) -> 값)`(과제 응답의 `<기능>` 칸),
  `ctx.add_deadline_source("<기능>", fn(project, today) -> list[Deadline])`,
  `ctx.add_doc_access("<기능>", fn(doc, principal) -> bool)`. 이름이 기본 칸·다른 기능과 겹치면 앱이 뜰 때 오류.
  요청 중 예외는 그 훅만 건너뛰고 로그에 기능 이름이 남는다(과제 화면은 그대로 뜬다 — 자기 훅의 시험은 직접 불러서 본다).
- **문서 읽기** — 소유자·관리자만 여는 것은 `ctx.own_doc(request, doc_id, version=None)`, 공유받은 사람에게도 지금 버전을
  여는 것은 `ctx.read_doc(request, doc_id)`(→ `.owner`·`.doc`·`.shared`). 공유로 열린 문서에는 옛 버전·첨부·과제를 주지 않는다.
- **저장** — `ctx.projects.save_doc(owner, doc_id, base_version=<읽었을 때의 버전>, content=…)`. `base_version` 은 필수다.
- **과제 폴더가 꺼졌을 때** — 기능은 기본으로 함께 꺼진다. 과제·문서를 쓰지 않는 기능만 조립 모듈에
  `NEEDS_PROJECTS = False` 를 적는다(그때 `parts.projects` 는 None).
- **`parts.repository(principal)`** 은 보는 사람을 꼭 준다(None 은 오류). 사람과 무관한 전체 저장소는 `parts.repo`.
- **서식 문서** — 서식의 `doc_kind` 가 정해져 있으면 그 종류로만 만들 수 있다(REST 는 422). 자기 서식의 `doc_kind` 를
  `config/forms/<id>.yaml` 에 적어 두면 다른 종류의 문서가 그 서식에 붙지 않는다.
- **문서 종류를 더하려면** `domain/models/project.py DocKind`·`DOC_KIND_LABEL` 에 한 줄(공용 파일은 아니지만 여러 기능이
  함께 본다 — 지금 14종이면 충분할 것으로 본다). 단계 규칙은 `rules/project_stage.py` 의 세 집합.
- **가짜 모드** — `parts.fake` 면 데이터 폴더에 쓰지 않는다. AI 답은 `parts.ask(stage, fake_llm=<기능의 가짜 LLM>)`.
- 작성 가이드 화면(`features/guide/content.tsx`)과 `docs/pilot-guide.md` 의 "내 제안서" 설명은 고치지 않았다 — 마무리 단계에서.

## 남은 것·확인하지 못한 것
- 새 제안서를 이미 있는 과제에 넣는 길, 제안서를 다른 과제로 옮기는 길은 없다(제안서마다 과제 하나).
- 제안서 화면에서 과제 폴더로 가는 단추는 없다 — 경로 표시의 "내 과제"로 간다(`GET /v1/runs/{id}/project` 는 있다).
- "내 제안서" 목록(작성 번호가 보이던 화면)은 과제 폴더가 켜져 있으면 열리지 않는다(`/runs` → `/projects`). 작성 번호는
  제안서 화면의 [작성 번호 복사]로 본다.
- 운영 자료로는 돌려 보지 않았다(시험은 임시 폴더·가짜 모드). 운영 이주는 배포 때 `--dry-run` 건수부터 확인한다.
- 스마트폰 실물은 보지 않았다(Playwright 390·360px 만). 한/글로 내려받은 파일을 열어 보지 않았다(재파싱 검증만).
- 여러 프로세스가 같은 과제 파일을 동시에 고치는 경우의 잠금은 없다(API 한 프로세스 + 멱등 이주를 전제).
