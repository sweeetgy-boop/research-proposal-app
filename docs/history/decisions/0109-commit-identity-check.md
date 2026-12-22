# ADR 0109 — 커밋 신원 검사: 작성자·커미터 메일은 GitHub noreply (2026-12-22, chore/commit-identity-check)

## 맥락
저장소는 공개다. 커밋의 작성자·커미터 메일은 이력에 그대로 남으므로 새 커밋은 GitHub 가 계정마다 주는 noreply 주소만 쓰기로
했지만, 지키는 방법이 "커밋하는 셸마다 환경변수를 먼저 만든다"뿐이었다. 셸 하나에서 빠뜨리면 기기 이름이 든 주소나 빈 메일이
그대로 들어간다 — 지난 묶음에도 메일 칸이 빈 커밋이 한 번 main 에 들어갔다. 소유자가 같은 요청을 세 번째로 했다.

## 선택지
1. 지금처럼 절차(문서)로만 — 사람이든 에이전트든 잊으면 막을 것이 없다.
2. 서버 쪽에서만 막는다(CI) — 이미 push 된 뒤에 알게 된다. 이력을 고쳐 쓰지 않는 저장소라 브랜치를 버리고 다시 만들어야 한다.
3. **세 겹**: 만들 때 맞추고(worktree 스크립트가 로컬 설정에 넣는다) → push 전에 거절하고(훅) → PR 에서 다시 본다(CI, 필수 검사).

## 결정
3번. 규칙은 `tools/git_identity.py` 한 곳에만 두고(표준 라이브러리만 — 앱 `.venv` 없이 돈다) 훅·CI·스크립트·시험이 그것을 부른다.

### 허용 규칙
- 작성자·커미터 모두 `(<숫자>+)?<계정 이름>@users.noreply.github.com`(숫자는 ASCII 만, 계정 이름은 영문·숫자·하이픈, 전체 일치 —
  앞뒤 공백·대문자 도메인·뒤에 덧붙인 도메인은 거절).
- 커밋 읽기는 `git log -z` 의 NUL 구분 칸만 믿는다(칸 수 3 의 배수·해시 꼴 확인, 아니면 검사 못 함으로 거절). 메일 안에 줄 바꿈
  비슷한 글자나 구분 글자를 넣어 "허용 꼴 커밋 두 개"로 보이게 하는 꾀에 속지 않는다. replace ref 는 무시한다
  (`GIT_NO_REPLACE_OBJECTS=1` — 올라가는 것은 바꿔치기 전의 커밋이다).
- 커미터에 한해 GitHub 가 웹에서 만든 커밋(병합 단추·웹 편집)의 커미터 주소도 허용.
- 빈 값·그 밖은 거절. `Co-Authored-By` 줄은 보지 않는다. 봇 계정(`…[bot]@…`)은 지금 쓰지 않아 허용하지 않는다 — 쓰게 되면
  규칙에 더한다.

### push 전 훅 `tools/git-hooks/pre-push`
- 켜기: `git config core.hooksPath tools/git-hooks`(클론마다 한 번, worktree 들은 같은 설정). 훅은 얇은 bash 이고 판정은
  `git_identity.py pre-push <원격>`.
- **보는 범위 = 새로 올라가는 커밋만**: 올리는 ref 마다 `git log <local sha> --not --remotes=<그 원격> [<remote sha>]`. 그 원격에
  이미 있는 이력(추적 브랜치 전부)은 뺀다 — 새 브랜치라 원격 쪽 해시가 0 이어도 main 의 옛 커밋을 다시 보지 않는다. 원격 쪽 끝
  커밋을 이 저장소가 알면 그것도 뺀다(추적 브랜치가 없을 때). 원격을 이름이 아니라 주소로 주면 그 주소를 가진 원격
  (`git remote get-url`)으로 좁히고, 어느 원격의 주소도 아니면 모든 원격의 추적 브랜치를 뺀다(그때는 다른 원격에만 있는 어긋난
  커밋이 그 주소로 올라갈 수 있다 — CI 가 본다). 브랜치 지우기는 통과.
- 걸리면 해시 앞 7자·어느 칸·사유("비어 있음"/"GitHub noreply 가 아님")만 찍고 종료 1(20줄까지, 넘으면 "… 외 n건").
  **메일 값은 찍지 않는다**(주소로 준 push 의 주소도 찍지 않는다). 안내 두 줄: ① 먼저 `git fetch <원격>` 뒤 다시 push — 추적
  브랜치가 낡으면 원격에 이미 있는 옛 커밋이 새 커밋으로 보인다 ② 그래도 걸리면 신원을 맞추고, 그 커밋이 든 브랜치를 버리고 새
  브랜치에서 다시 커밋(이 저장소는 이력 고쳐 쓰기·강제 푸시를 하지 않는다).
- 검사하지 못하면 거절: 파이썬 없음, 검사 파일 없음, git 오류, 입력 줄 꼴이 다름(종료 2 → 훅은 1).
- `core.hooksPath` 를 켜면 `.git/hooks` 의 훅이 돌지 않으므로, 거기 깔린 `pre-push`·`pre-commit`(gitleaks 등)은
  `tools/git-hooks/` 의 훅이 이어서 부른다(`pre-commit` 은 이어 부르기만 하는 훅).

### CI job `commit-identity`
- `pull_request` 에서만 검사한다. `actions/checkout` `fetch-depth: 0`,
  `git_identity.py range <base sha> <head sha> --exclude origin/<base 브랜치>` — head 에서 닿는 커밋 중 base sha 에도 base 브랜치
  끝에도 없는 것만. **기존 이력은 보지 않는다.**
- base 브랜치 끝까지 빼는 이유: PR 이 main 을 merge 해 맞추면 그사이 main 에 든 커밋(GitHub 병합 단추가 만든 병합 커밋 포함)이
  base sha..head 에 섞일 수 있다. 그것들은 그 PR 의 커밋이 아니다. PR 이 만든 "main 을 merge 한 커밋" 자체는 새 커밋이라 검사한다.
- checkout 은 병합 미리보기 커밋이지만 검사는 head sha 기준이라 그 가짜 병합 커밋은 보지 않는다. main push 에서는 단계를 건너뛰고 통과.
  경로 필터가 없어 문서만 바꾼 PR 에서도 돈다.
- **필수 검사에 묶기**: 보호 규칙의 필수 검사 이름은 `backend`·`detect`·`web` 그대로 둔다. 모음 job `backend` 의 `needs` 에
  `commit-identity` 를 넣고 결과가 `success` 인지 판정에 더했다 — 어긋나면 `backend` 가 실패해 병합이 막힌다. `detect` 는 다른 job 이
  기다리는 실제 일(web/ 유무)이라 건드리지 않았고, `web` 모음은 "web/ 없으면 통과" 갈래가 있어 맞지 않는다.
- **판정은 한 줄에 하나**(`test "<결과>" = "success"` 세 줄). `test A && test B` 뒤에 줄을 더하면 A 가 실패해도 `bash -e` 가 멈추지
  않아(`&&` 목록의 마지막이 아닌 실패) 뒤 줄만 통과하면 job 이 성공한다 — 첫 판에서 이 함정에 빠졌다. 시험이 `backend`·`web` 의
  run 글과 `commit-identity` 검사 단계의 run 글을 ci.yml 에서 읽어 GitHub 와 같은 방식(`bash -eo pipefail`)으로 실제로 돌린다
  (결과 값의 모든 조합, 검사 명령이 실패하면 단계도 실패).
- 이 시험 파일도 CI 에서 돈다(`backend-unit` 의 pytest 경로에 `tests/tools`).

### worktree 스크립트 `tools/new_worktree.sh`
- `tools/new_worktree.sh <이름> <브랜치> [<기준 — 기본 origin/main>] [--venv] [--web]`, 신원·훅만 맞출 때는 `--identity-only`.
- 순서: 인자·자리 확인(이미 있으면 멈춤, `RRA_WT_DIR` 는 절대 경로만) → `gh api user` 로 계정 번호·이름(실패하면 **아무것도 만들지
  않고** 멈춤 — 추측한 값을 넣지 않는다) → `git fetch origin`(실패하면 멈춤 — 낡은 기준에서 만들지 않는다) →
  `${RRA_WT_DIR:-<클론의 부모>/wt}/<이름>` 에 worktree → 클론의 로컬 설정에 `user.name`·`user.email` → `core.hooksPath` → 선택 설치 →
  끝 줄에 `git_identity.py current` 결과.
- worktree 를 만든 뒤 단계가 실패하면 "worktree 는 만들어졌습니다 — <경로>. 남은 단계: …" 를 알리고 멈춘다(만든 것은 지우지 않는다).
- `tools/git-hooks` 가 없는 worktree 가 있으면 끝에 그 경로를 알린다(아래 "막지 못하는 것").
- 새 브랜치는 기준을 따르지 않게 만든다(`--no-track` — `git push` 가 실수로 main 을 가리키지 않게). 이 클론에 이미 있는 브랜치는
  그대로, origin 에만 있는 브랜치는 그것을 따라 만든다.
- 신원 값은 저장소 파일·화면 어디에도 적지 않는다. `current` 는 `git var` 로 "지금 커밋하면 쓰일 신원"을 보므로 환경변수가 설정을
  덮고 있으면 그 자리에서 걸린다.
- bash 3.2(macOS 기본)에서 돌게 썼다(`sed -i`·`readlink -f`·bash 4 문법 없음).

## 막지 못하는 것 (알고 둔다)
- **GitHub 병합 단추가 만드는 병합 커밋의 작성자 칸**은 병합한 계정의 설정을 따른다(커미터는 GitHub 주소). 서버에서 만들어지므로 훅도
  PR 검사도 보지 못한다. main 에 있는, GitHub 웹에서 만들어진 커밋 238개(대부분 PR 병합)는 작성자 칸이 noreply 가 아니다. 막으려면 계정 설정
  "Keep my email addresses private"(+ "Block command line pushes that expose my email")를 켜야 한다 — 사람이 할 일.
- 훅은 클론마다 켜야 하고 `--no-verify` 로 건너뛸 수 있다. 그래서 CI 가 마지막 방어다.
- **`tools/git-hooks/` 가 없는 worktree(이 훅이 들어오기 전에 갈라진 브랜치)에서는 훅이 하나도 돌지 않는다.** `core.hooksPath` 는 클론
  공통인데 가리키는 폴더가 그 worktree 에 없기 때문이다 — push 전 검사뿐 아니라 `.git/hooks` 에 깔린 `pre-commit`(gitleaks 등) 이어
  부르기도 돌지 않는다. main 을 merge 하면 생기고, 스크립트가 그런 worktree 를 알려 준다. CI 의 신원 검사·gitleaks 는 그대로 돈다.
- GitHub 화면의 "Update branch"·웹 편집·"Revert" 단추가 PR 브랜치에 만드는 커밋은 계정 설정이 꺼져 있으면 작성자 칸이 어긋나
  CI 에서 걸린다(막는 쪽으로 틀리지만, 그 브랜치는 버리고 다시 만들어야 한다) — 그런 단추를 쓰지 않고 로컬에서 merge 한다.
- CI 검사는 PR 이 고친 `tools/git_identity.py`·`ci.yml` 로 돈다(`pull_request` 이벤트의 성질). 규칙을 풀어 주는 변경은 검토에서 본다.
- 기존 이력의 어긋난 커밋은 고치지 않는다(이력 고쳐 쓰기 금지).

## 되돌리기
- 훅 끄기: `git config --unset core.hooksPath`(클론마다). 신원 설정은 로컬 설정에 남는다(지워도 된다).
- CI: `ci.yml` 의 job `commit-identity` 와 `backend.needs`·판정 줄을 함께 뺀다. 앱 코드·저장 자료는 건드리지 않았으므로 운영
  버전을 되돌려도 영향이 없다.

## 확인하지 못한 것
- WSL 에서 직접 돌려 보지 못했다(macOS bash 3.2 와 CI 리눅스에서만 돌았다).
- `pre-commit` 을 실제로 깐 클론에서 이어 부르기를 확인하지 못했다(시험은 `.git/hooks` 에 둔 가짜 훅으로 했다).
