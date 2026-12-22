#!/usr/bin/env bash
# 새 작업 worktree 를 만들고 커밋 신원(GitHub noreply)과 push 전 검사 훅을 맞춘다 (ADR 0109).
#
#   tools/new_worktree.sh <이름> <브랜치> [<기준 — 기본 origin/main>] [--venv] [--web]
#   tools/new_worktree.sh --identity-only      # worktree 없이 이 클론의 신원·훅만 맞춘다
#
# 순서:
#   1. gh 로 로그인한 GitHub 계정을 읽는다(`gh api user`) — gh 가 없거나 로그인이 안 됐으면 아무것도 만들지 않고
#      멈춘다. 신원을 추측해서 넣지 않는다.
#   2. `git fetch origin`
#   3. worktree 를 `${RRA_WT_DIR:-<클론의 부모>/wt}/<이름>` 에 만든다(이미 있으면 멈춘다). 브랜치가 이 클론에
#      있으면 그것을, origin 에만 있으면 그것을 따라, 없으면 <기준> 에서 새로 만든다.
#   4. 이 클론의 로컬 설정에 user.name·user.email(`<id>+<login>@users.noreply.github.com`)을 넣는다 —
#      worktree 들은 같은 설정을 쓴다. 값은 저장소 파일 어디에도 적지 않는다.
#   5. `core.hooksPath tools/git-hooks` 를 켠다(push 전 검사 훅).
#   6. 선택: --venv (uv venv + `uv pip install -e ".[dev,embedding]"`), --web (`npm ci`)
#   7. 지금 커밋하면 쓰일 신원이 허용 꼴인지 `tools/git_identity.py current` 로 확인해 한 줄로 알린다.
#
# 개발용 클론에서만 돌린다 — launchd 가 쓰는 운영 폴더에서는 돌리지 않는다.
# macOS(bash 3.2)·WSL 양쪽에서 돌게 썼다(배열 확장·sed -i·readlink -f 를 쓰지 않는다).
set -euo pipefail

usage() {
  cat >&2 <<'USAGE'
사용법:
  tools/new_worktree.sh <이름> <브랜치> [<기준 — 기본 origin/main>] [--venv] [--web]
  tools/new_worktree.sh --identity-only
USAGE
}

die() {
  echo "new_worktree: $*" >&2
  exit 1
}

want_venv=0
want_web=0
identity_only=0
name=""
branch=""
base=""
npos=0
while [ $# -gt 0 ]; do
  case "$1" in
    --venv) want_venv=1 ;;
    --web) want_web=1 ;;
    --identity-only) identity_only=1 ;;
    -h | --help)
      usage
      exit 0
      ;;
    -*)
      usage
      die "모르는 옵션입니다: $1"
      ;;
    *)
      npos=$((npos + 1))
      case "$npos" in
        1) name="$1" ;;
        2) branch="$1" ;;
        3) base="$1" ;;
        *)
          usage
          die "인자가 너무 많습니다."
          ;;
      esac
      ;;
  esac
  shift
done

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
checkout="$(cd "$script_dir/.." && pwd)"
common="$(cd "$checkout" && cd "$(git rev-parse --git-common-dir)" && pwd)"
clone="$(dirname "$common")"
[ -d "$clone/.git" ] || die "클론 폴더를 찾지 못했습니다(일반 클론에서만 돕니다)."

if [ "$identity_only" -eq 1 ]; then
  [ "$npos" -eq 0 ] || die "--identity-only 는 이름·브랜치 없이 씁니다."
  [ "$want_venv" -eq 0 ] && [ "$want_web" -eq 0 ] || die "--identity-only 는 --venv·--web 과 함께 쓰지 않습니다."
else
  if [ "$npos" -lt 2 ]; then
    usage
    exit 1
  fi
  [ -n "$base" ] || base="origin/main"
  printf '%s' "$name" | LC_ALL=C grep -Eq '^[A-Za-z0-9][A-Za-z0-9._-]*$' \
    || die "worktree 이름은 영문·숫자·점·밑줄·하이픈만 씁니다."
  git -C "$clone" check-ref-format --branch "$branch" >/dev/null 2>&1 \
    || die "브랜치 이름이 맞지 않습니다."
  wt_root="${RRA_WT_DIR:-$(dirname "$clone")/wt}"
  wt="$wt_root/$name"
  [ ! -e "$wt" ] || die "이미 있습니다: $wt — 다른 이름을 쓰거나 그 worktree 를 먼저 정리하십시오."
  if [ "$want_venv" -eq 1 ]; then
    command -v uv >/dev/null 2>&1 || die "--venv 에는 uv 가 필요합니다."
  fi
  if [ "$want_web" -eq 1 ]; then
    command -v npm >/dev/null 2>&1 || die "--web 에는 npm 이 필요합니다."
  fi
fi

py=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1; then
    py="$candidate"
    break
  fi
done
[ -n "$py" ] || die "python3 를 찾지 못했습니다(신원 확인에 씁니다)."

# 1. GitHub 계정 — 만들기 전에 먼저 읽는다(실패하면 아무것도 남기지 않는다).
command -v gh >/dev/null 2>&1 \
  || die "gh(GitHub CLI)가 없습니다 — 설치하고 'gh auth login' 을 한 뒤 다시 돌리십시오. 신원은 추측해서 넣지 않습니다."
if ! account="$(gh api user --jq '"\(.id) \(.login)"' 2>/dev/null)"; then
  die "gh 로 GitHub 계정을 읽지 못했습니다 — 'gh auth login' 을 한 뒤 다시 돌리십시오. 신원은 추측해서 넣지 않습니다."
fi
gh_id="${account%% *}"
gh_login="${account#* }"
printf '%s' "$gh_id" | LC_ALL=C grep -Eq '^[0-9]+$' \
  || die "gh 가 준 계정 번호를 알아보지 못했습니다 — 신원을 넣지 않고 멈춥니다."
printf '%s' "$gh_login" | LC_ALL=C grep -Eq '^[A-Za-z0-9-]+$' \
  || die "gh 가 준 계정 이름을 알아보지 못했습니다 — 신원을 넣지 않고 멈춥니다."
identity_email="${gh_id}+${gh_login}@users.noreply.github.com"

# 2~3. worktree
if [ "$identity_only" -eq 0 ]; then
  git -C "$clone" fetch --quiet origin || die "git fetch origin 이 실패했습니다."
  mkdir -p "$wt_root"
  if git -C "$clone" show-ref --verify --quiet "refs/heads/$branch"; then
    echo "브랜치가 이미 있습니다 — 그 브랜치를 그대로 씁니다(기준은 쓰지 않음)."
    git -C "$clone" worktree add "$wt" "$branch"
  elif git -C "$clone" show-ref --verify --quiet "refs/remotes/origin/$branch"; then
    echo "origin 에 같은 이름의 브랜치가 있습니다 — 그것을 따라 만듭니다(기준은 쓰지 않음)."
    git -C "$clone" worktree add --track -b "$branch" "$wt" "origin/$branch"
  else
    git -C "$clone" rev-parse --verify --quiet "$base^{commit}" >/dev/null \
      || die "기준을 찾지 못했습니다: $base"
    git -C "$clone" worktree add --no-track -b "$branch" "$wt" "$base"
  fi
  target="$wt"
else
  target="$clone"
fi

# 4. 신원 — 이 클론의 로컬 설정(worktree 공통). 값은 화면에 찍지 않는다.
git -C "$clone" config --local user.name "$gh_login"
git -C "$clone" config --local user.email "$identity_email"
echo "커밋 신원을 이 클론의 로컬 설정에 넣었습니다(GitHub 계정의 noreply 주소 — 모든 worktree 공통)."

# 5. push 전 검사 훅
git -C "$clone" config --local core.hooksPath tools/git-hooks
if [ -x "$target/tools/git-hooks/pre-push" ]; then
  echo "push 전 검사 훅을 켰습니다(core.hooksPath = tools/git-hooks)."
else
  echo "주의: 이 브랜치에는 tools/git-hooks/pre-push 가 없어 push 전 검사가 돌지 않습니다 — main 을 merge 하면 생깁니다(CI 검사는 그대로 돕니다)." >&2
fi

# 7(먼저 확인). 지금 커밋하면 쓰일 신원 — 환경변수가 설정을 덮고 있으면 여기서 걸린다.
if ! check_line="$(cd "$target" && "$py" -I "$script_dir/git_identity.py" current)"; then
  die "신원을 넣었지만 확인에서 걸렸습니다 — 환경변수 GIT_AUTHOR_EMAIL·GIT_COMMITTER_EMAIL 이 설정을 덮고 있는지 보십시오."
fi

# 6. 선택 설치
if [ "$want_venv" -eq 1 ]; then
  (cd "$wt" && uv venv --python 3.12 && uv pip install -e ".[dev,embedding]")
fi
if [ "$want_web" -eq 1 ]; then
  if [ -f "$wt/web/package.json" ]; then
    (cd "$wt/web" && npm ci)
  else
    echo "주의: web/package.json 이 없어 --web 은 건너뜁니다." >&2
  fi
fi

if [ "$identity_only" -eq 0 ]; then
  echo "worktree: $wt"
fi
echo "$check_line"
