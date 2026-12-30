# 기여 방법

## 흐름
1. `main` 에서 기능 단위의 짧은 브랜치를 만든다. 이름 규칙: `feat/<무엇>`, `fix/<무엇>`, `chore/<무엇>`, `docs/<무엇>`.
   작업 폴더는 `tools/new_worktree.sh <이름> <브랜치>` 로 만든다 — 커밋 신원과 push 전 검사 훅을 함께 맞춘다(아래 "커밋 신원").
2. 로컬 검사 통과 → 커밋 → push → PR. PR 템플릿(`.github/pull_request_template.md`)을 채운다.
   ```bash
   pytest -q && lint-imports && ruff check src tests      # backend
   cd web && npm run lint && npm run typecheck && npm test  # web (있을 때)
   ```
3. CI(`.github/workflows/ci.yml`: `backend`, `web`)가 통과하면 합친다(squash 금지, merge commit). 합친 뒤 브랜치는 지운다.
4. 다음 작업이 앞 PR 에 의존하면 앞 PR 이 합쳐진 뒤 `main` 에서 새 브랜치를 만든다.
5. **경과 기록(`docs/history/`)** — 합치기 전에 반드시:
   - `docs/history/timeline.md` 에 항목 하나(날짜, 무엇을, 왜, PR 번호, 핵심 수치).
   - 수치(테스트 수·자료원 건수·생성 시간·점수 등)가 바뀌었으면 `docs/history/metrics.csv` 에 행 추가
     (`tools/history_charts.py` 로 그래프 재생성).
   - 주요 결정(모델·구조·임계치·흐름)은 `docs/history/decisions/NNNN-<slug>.md` 에 ADR(배경·선택지·결정·이유·결과).
   - 화면이 바뀌었으면 `docs/history/screens/<YYYY-MM-DD>-<화면>.png` 캡처.

## 커밋 신원 (2026-12-22, ADR 0109)
이 저장소의 새 커밋은 **작성자·커미터 메일이 모두 GitHub noreply**(`<번호>+<계정>@users.noreply.github.com`)여야 한다.
규칙은 `tools/git_identity.py` 한 곳에 있고 세 군데가 같은 규칙을 쓴다.

- **맞추기(클론마다 한 번)**: `tools/new_worktree.sh --identity-only` — `gh` 로 로그인한 계정의 noreply 주소를 이 클론의 로컬 설정
  (`user.name`·`user.email`)에 넣고 훅을 켠다(`git config core.hooksPath tools/git-hooks`). worktree 들은 같은 설정을 쓴다.
  `gh` 가 없거나 로그인이 안 됐으면 멈춘다(추측한 값을 넣지 않는다). 값은 저장소 파일에 적지 않는다.
- **작업 폴더 만들기**: `tools/new_worktree.sh <이름> <브랜치> [<기준 — 기본 origin/main>] [--venv] [--web]` — `git fetch origin` →
  `${RRA_WT_DIR:-<클론의 부모>/wt}/<이름>` 에 worktree(이미 있으면 멈춤, `RRA_WT_DIR` 는 절대 경로만) → 신원·훅 → 선택 설치 →
  끝 줄에 신원 확인 결과. worktree 를 만든 뒤 단계가 실패하면 만들어진 자리와 남은 단계를 알리고 멈춘다.
  개발용 클론에서만 돌린다(launchd 가 쓰는 운영 폴더에서는 돌리지 않는다).
- **push 전 훅** `tools/git-hooks/pre-push`: 새로 올라가는 커밋(그 원격에 이미 있는 이력은 빼고)의 작성자·커미터 메일이 허용 꼴이
  아니면 push 를 거절한다. 어느 커밋·어느 칸인지만 알려 준다. 걸리면 **먼저 `git fetch <원격>` 뒤 다시 push** 해 본다(추적 브랜치가
  낡으면 원격에 이미 있는 옛 커밋이 걸린 것일 수 있다). 그래도 걸리면 신원을 맞추고 **그 커밋이 든 브랜치를 버리고 새 브랜치에서 다시
  커밋**한다(이력 고쳐 쓰기·강제 푸시는 하지 않는다). `--no-verify` 로 건너뛰지 않는다. 지금 쓰일 신원은
  `python3 tools/git_identity.py current` 로 미리 볼 수 있다(환경변수 `GIT_AUTHOR_EMAIL`·`GIT_COMMITTER_EMAIL` 이 설정을 덮는다).
- **CI** job `commit-identity`: PR 이 새로 더하는 커밋만 본다(기존 이력은 보지 않는다). 모음 job `backend` 가 이 job 을 기다리므로
  어긋나면 필수 검사가 실패한다. main 을 merge 해 맞춘 커밋도 새 커밋이다 — 같은 신원으로 만든다.
- **GitHub 화면의 단추로 커밋을 만들지 않는다**: PR 의 "Update branch"·웹 편집·"Revert" 단추가 만드는 커밋은 계정 설정
  "Keep my email addresses private" 가 꺼져 있으면 작성자 칸에 계정 메일이 들어가 이 검사에 걸린다. main 을 맞출 때는 로컬에서
  `git fetch origin && git merge origin/main` 으로 한다.
- 커미터 칸에 한해 GitHub 가 웹에서 만든 커밋의 주소도 허용한다. `Co-Authored-By` 줄은 검사하지 않는다.
- `core.hooksPath` 를 켜면 `.git/hooks` 의 훅은 돌지 않는다 — 거기 깔린 `pre-commit`·`pre-push` 는 `tools/git-hooks/` 의 훅이 이어서
  부른다. `pre-commit install` 은 `core.hooksPath` 가 켜져 있으면 거절하므로, 새로 깔 때는 잠깐 끄고(`git config --unset
  core.hooksPath`) 깐 뒤 다시 켠다.
- **`tools/git-hooks/` 가 없는 worktree(이 훅이 들어오기 전에 갈라진 브랜치)에서는 훅이 하나도 돌지 않는다** — 설정은 클론 공통인데
  가리키는 폴더가 그 worktree 에 없기 때문이다. push 전 검사도, `.git/hooks` 의 `pre-commit`(gitleaks 등) 이어 부르기도 돌지 않는다.
  main 을 merge 하면 생긴다. `tools/new_worktree.sh` 가 그런 worktree 를 끝에 알려 준다(CI 의 신원 검사·gitleaks 는 그대로 돈다).

## 동료 PC 준비 (백엔드 없이 프론트엔드만 개발할 때)
```bash
git clone <저장소> && cd research-proposal-app
uv venv --python 3.12 && uv pip install -e ".[dev]"     # 임베딩·모델 없이 돈다
cp .env.example .env && chmod 600 .env                   # RRA_API_TOKEN 만 채운다 (openssl rand -hex 32)
RRA_FAKE_LLM=1 .venv/bin/rra api                         # 가짜 LLM·메모리 저장소. 127.0.0.1:8000
cd web && npm install && npm run dev                      # 프론트엔드 (있을 때)
```
가짜 모드에서는 precheck·생성·검토·마무리가 모두 가짜 응답으로 즉시 돌아온다. 실제 모델·DB 는 Mac mini 에만 있다.
REST 스키마는 `docs/openapi.json` (`rra api schema` 로 생성), 세션 쿠키·CSRF 는 `deploy/README.md` §4.

## API 변경
- 요청·응답 필드가 바뀌어야 하면 **먼저 Issue** 로 올린다(어느 화면이 무엇을 필요로 하는지).
- 백엔드 PR 이 `docs/openapi.json` 을 바꾸면 PR 본문 "프론트엔드 영향" 에 **명시**한다. 프론트엔드는 그 PR 이 합쳐진 뒤 맞춘다.
- 청크·제안서 본문·검토 의견은 수집 자료·LLM 출력(비신뢰 텍스트)이다. 화면에 그대로 HTML 로 넣지 않는다.

## 비밀·데이터
- `.env`, 접속 토큰, API 키(Gemini·ScienceON·NTIS·KIPRIS), 기기 MAC 은 **공유 금지** — 채팅·이슈·PR·커밋에 넣지 않는다.
- `data/`(DB·inbox)·`runs/`·실물 양식 `config/templates/proposal_korail.hwpx` 는 커밋하지 않는다(.gitignore).
- PR 본문·이슈에 사내 과제명·제안자 이름을 적지 않는다(건수·구조만).

## 데이터 위치 (2026-10-27)
- **모든 실행 데이터는 `RRA_DATA_DIR` 한 곳에**: 적재 DB(`data/rra.sqlite`)·크롤 스냅샷(`korail_web`·`rnd_notice`·`bai`)·받은 파일
  (`molit`·`mofe`·`datago`)·캐시(`cache/ntis`, `ocr/`, `vision_cache/`, `vision_log.jsonl`)·inbox(`inbox/own`·`own_docs`·`alio`·
  `catalog`)·측정(`eval`·`bench`)·백업(`backups`). 기본값은 **원 저장소의 `data/` 절대 경로** — `git rev-parse --git-common-dir`
  의 부모(`config_loader.resolve_data_dir`). 연결 worktree 에서 돌려도 같은 곳을 쓴다. git 이 없으면 `cwd/data`.
- **worktree 는 데이터를 갖지 않는다.** 합쳐진 브랜치의 worktree 를 지울 때 그 안의 미커밋 스냅샷이 함께 사라진 일(2026-10-27)이 계기다.
  지우기 전에 `git -C <worktree> status --ignored --short | grep '^!! data/'` 로 데이터가 남아 있는지 본다. 남아 있으면 원 저장소
  `data/` 로 옮긴 뒤 지운다.
- **코드 규칙**: 상대 데이터 경로(`settings.db_path` 기본값, `config/*.yaml` 의 `snapshot_dir`·`store_dir`·`cache_dir`·`*_inbox`)는
  `config_loader.data_path`/`data_location` 이 데이터 폴더 기준 절대 경로로 바꾸고 조립(`composition.build_*`)이 어댑터에 절대 경로를
  준다. 어댑터·유스케이스·진입점에 `"data/…"` 리터럴이나 cwd 기준 기본값을 두지 않는다(`tests/test_data_dir.py` 가 막는다 —
  새 데이터 경로는 `config_loader._DATA_LOCATIONS` 표에 더한다). `runs/` 는 그대로(`data/` 아래로 지정했을 때만 옮긴다).
- **덮어쓰기**: `.env` 또는 환경변수 `RRA_DATA_DIR=/절대/경로` (상대면 cwd 기준). 기동 로그에 `데이터 폴더: <경로>` 한 줄이 남는다.
  `RRA_DB_PATH` 가 상대 경로면 `RRA_DATA_DIR` 기준이다.
- **자료를 모으는 서브에이전트·레인**은 시작할 때 `PYTHONPATH=src .venv/bin/python -c "from rra.composition import
  load_settings, resolve_data_dir; print(resolve_data_dir(load_settings()))"` 로 원 저장소 `data/` 가 찍히는지 확인하고, 다른 곳에
  모아야 하면 `RRA_DATA_DIR` 를 명시한다.

## 코드 규칙 (백엔드)
- 헥사고날 계층(`CLAUDE.md`, `docs/architecture.md` §1). `lint-imports` 계약 8건이 강제한다.
- 새 기능은 domain → ports → usecase(fake 로 테스트) → adapter. 테스트는 LLM·임베딩·네트워크 없이 돌아야 한다(`tests/fakes.py`).
- 키 값·원문은 로그·manifest·테스트 fixture 에 남기지 않는다(보안 D·I).

## 되돌리기 안전 — 새 문서 종류·새 규칙을 더할 때 (2026-12-22, ADR 0108)
코드를 직전 버전으로 되돌리면 새 버전이 만든 문서가 남는다. 옛 코드가 그 문서의 확인 절차·저장 규칙을 모른 채 열지 않게:

- 작업 문서에 **새 확인 절차·저장 규칙**(확인 뒤에만 내려받기, 고칠 수 없는 칸 …)을 걸면 그 문서를 만들 때 표식을 단다 —
  `meta = doc_lock.with_needs(meta, "<기능>.<규칙>")`(`domain/rules/doc_lock`). 경로 모듈에 `CAPS = ("<기능>.<규칙>", …)` 를 적는다.
  그 규칙을 모르는 코드(되돌린 코드·꺼진 기능)에서는 문서가 잠긴다(읽기·고치기·내려받기 409, 과제 폴더에 "잠김", 지우기만 됨).
- `tests/entrypoints/test_rollback_safety.py` 의 `CASES` 에 한 줄을 더한다(`rollback_app(tmp_path, forget=("<기능>.<규칙>",))`).
- `WorkDoc`·`Project` 에 최상위 칸을 더하지 않는다 — 옛 코드는 모르는 최상위 칸을 버리고 다시 저장한다. 새 정보는 `meta`·`content`
  안이나 새 파일에. 이미 있는 저장 파일의 꼴은 바꾸지 않는다.
- 문서는 `ctx.own_doc`·`ctx.read_doc`·`ProjectManager.get_doc`·`list_docs` 로만 얻는다(저장소를 직접 읽지 않는다) — 잠금이 거기서 걸린다.
- 기존 문서에 표식을 뒤늦게 달지 않는다(읽을 때 고쳐 쓰지 않는다). 표식은 줄일 수 없다 — 저장할 때 `meta` 를 이어 쓴다.

## 병렬 작업 — 조각 파일과 공유 파일 (2026-10-27)

여러 브랜치가 동시에 진행될 때 공유 파일의 충돌을 막는 규칙.

- **공유 파일은 통합 담당(메인 세션)만 고친다**: `docs/openapi.json`, `docs/status.md`, `docs/history/timeline.md`·`metrics.csv`,
  `README.md`, `docs/presentation*/`, `CONTRIBUTING.md`, `config/retrieval_mix.yaml`.
- **작업 브랜치는 조각 파일만 쓴다**: `docs/history/timeline.d/<날짜>-<브랜치>.md`(연표 행), `docs/history/metrics.d/<브랜치>.csv`
  (metrics.csv 와 같은 머리글), `docs/status.d/<브랜치>.md`(현황 행·납품 목록), `docs/history/decisions/`(새 ADR 파일만),
  `docs/history/screens/`(새 캡처만), `docs/history/progress.d/<브랜치>.md`(30분마다 진행 메모). API 변경은 PR 본문
  "프론트엔드 영향" 에 경로 목록으로 적는다.
- **합칠 때** 통합 담당이 조각을 공유 파일에 모으고 `rra api schema` 로 `docs/openapi.json` 을 다시 만든다. 모은 조각 파일은
  지우지 않고 남긴다(이력).
- `config/*.yaml` 과 `composition.py` 는 최소한으로 고치고, 새 항목은 가능하면 새 파일·새 함수로 추가한다.
- **무거운 작업은 한 번에 하나**(mlx 서버 사용·임베딩·재색인·대량 파싱·OCR·적재·측정): `tools/with_heavy_lock.py -- <명령>` 으로
  `runs/.heavy.lock` 을 잡고 돌린다. mlx 서버는 한 번에 하나만 띄운다.
- **테스트는 병렬**: `pytest -q -n auto`(pytest-xdist). 병렬에서 깨지는 테스트는 임시 디렉터리·포트·전역 상태를 분리해 고친다.
  CI 는 backend-unit / backend-api-1 / backend-api-2, web-check / web-build → web-e2e-1·2·3 으로 나눠 돌고, 보호 규칙의 필수 검사 이름 `backend`·`detect`·`web` 은
  나눈 job 이 모두 통과해야 성공하는 모음 job 이다. **main 보호 규칙은 켜져 있다**(2026-12-25): PR 로만 병합, 필수 검사 셋 통과,
  main 최신 포함, 강제 푸시·브랜치 삭제 금지, 관리자에게도 적용, 승인 0명. 이 세 job 의 이름을 바꾸거나 `name:` 을 붙이면 모든 PR 이 막힌다.
  `backend-api-count`·`web-e2e-count` 만 빨갛고 로그가 결과 파일 내려받기 오류면 실패한 job 만 다시 돌리고, 그래도 안 되면 모두 다시 돌린다.
- **CI 의 API 시험 나누기**(ADR 0121): `tests/entrypoints` 는 파일 단위로, 저장소에 둔 시간 표 `tests/ci_durations.json`
  (파일 → CI 에서 잰 초)에 따라 둘로 나눈다(`tools/ci_split.py`). 시험 파일을 더하거나 지울 때 표를 고칠 필요는 없다 — 새 파일은
  평균으로 배분하고 지운 파일은 무시한다. job `backend-api-count` 가 매번 두 조각이 돌린 수의 합 = 나누지 않고 모은 수인지 본다.
  **표를 다시 만들 때**: 두 job 의 pytest 시간이 3분 넘게 벌어진 일이 이어지거나, `python3 tools/ci_split.py plan` 의 새 파일이 10개를
  넘을 때. 명령(최근 CI 실행 **두 번 이상**의 결과를 함께 — 러너마다 빠르기가 1.5배 넘게 달라 한 번만 재면
  느린 러너가 맡은 파일이 부풀려진다. 도구가 겹치는 파일로 배율을 맞춘다. 로컬에서 잰 값을 섞지 않는다, 결과 파일은 14일 보관):
  ```bash
  gh run download <CI run 번호> -p 'backend-api-junit-*' -D <임시 폴더>/<번호>     # 실행마다 한 번씩
  python3 tools/ci_split.py durations <임시 폴더>/*/*/api-junit-*.xml && python3 tools/ci_split.py plan
  ```
- **CI 의 화면 시험(e2e) 나누기**(ADR 0141): `web/e2e` 의 spec 파일을 같은 도구로 셋으로 나눈다(`--suite web`, 시간 표
  `tests/ci_durations_web.json`). 새 spec 은 표를 고치지 않아도 평균으로 배분된다. 화면은 `web-build` 가 한 번 만들고, 조각마다 새 서버를
  띄운다. `web-e2e-count` 가 파일마다 돌린 수 = `playwright test --list` 의 수인지 본다.
  **spec 은 다른 spec 이 남긴 자료에 기대지 않는다** — 어느 조각에서 어떤 spec 뒤에 돌지 정해져 있지 않다. 필요한 제안서·문서는 그 시험이
  만들고, 차례가 필요한 시험은 한 파일 안에 둔다(파일은 나뉘지 않는다). "앞 시험의 자료가 없으면 건너뜀"은 쓰지 않는다.
  표를 다시 만드는 때는 위와 같다(가장 긴 조각과 짧은 조각이 3분 넘게 벌어진 일이 이어지거나 새 파일이 10개를 넘을 때):
  ```bash
  gh run download <CI run 번호> -p 'web-e2e-junit-*' -D <임시 폴더>/<번호>         # 실행마다 한 번씩
  python3 tools/ci_split.py durations --suite web <임시 폴더>/*/*/e2e-junit-*.xml && python3 tools/ci_split.py plan --suite web
  ```
