#!/usr/bin/env bash
# 운영 되돌리기 (ADR 0126) — 코드·설정(config/)·프롬프트·화면을 이전에 배포했던 버전으로 함께 바꾼다.
#
#   tools/rollback.sh [<커밋>] [--dry-run] [--wait [--wait-max SEC]] [--force] [--no-external]
#
#   커밋을 적지 않으면 직전에 배포했던 버전. --dry-run 은 확인만 하고 아무것도 바꾸지 않는다.
#
# 순서:
#   1. 점검 — 추적 파일에 손댄 것 없음 · 대상이 origin/main 의 조상이고 지금 버전보다 앞 · launchd 가 이 저장소의
#      config/ 를 쓰는지. 이어서 대상 버전을 임시 폴더에 풀어 그 코드가 그 설정으로 뜨는지 시험하고 화면을 빌드한다.
#   2. 생성 작업 0건 확인(deploy.sh 와 같은 --wait/--force) → DB 백업(data/backups-predeploy, 5벌)
#   3. 작업 트리 전체를 대상 커밋으로(git switch --detach) → 제자리에서 다시 확인(config/ 대조·패키지·뜨는지)
#   4. version.json → launchctl kickstart → healthz·로그인·외부 주소 확인
#   5. docs/history/deploys/<시각>.md 기록, 다음 할 일 안내
#
# 3 이나 4 가 실패하면(중간에 끊어도) 원래 버전으로 돌아간다. 브랜치·이력·DB·추적하지 않는 파일(양식 원본,
# .env)은 건드리지 않는다. 종료 코드: 0 되돌림, 1 멈춤 또는 원래 버전으로 복귀(끊었으면 130·143),
# 2 옵션 오류, 3 복귀도 실패(손으로).
set -euo pipefail

# 작업 트리를 바꾸면 이 파일도 바뀌거나 없어진다 — 임시 사본으로 옮겨 실행한다.
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
if [ -z "${RRA_ROLLBACK_TMP:-}" ] || [ "$SRC" != "$RRA_ROLLBACK_TMP/tools" ]; then
  case " $* " in *" -h "*|*" --help "*) sed -n '2,18p' "$0"; exit 0 ;; esac
  RRA_ROLLBACK_ROOT="$(cd "$SRC/.." && pwd)"
  RRA_ROLLBACK_TMP="$(cd "$(mktemp -d "${TMPDIR:-/tmp}/rra-rollback.XXXXXX")" && pwd -P)"
  export RRA_ROLLBACK_ROOT RRA_ROLLBACK_TMP
  mkdir "$RRA_ROLLBACK_TMP/tools"
  cp "$SRC/rollback.sh" "$SRC/deploy_lib.sh" "$SRC/rollback_check.py" "$SRC/check_deps.py" "$RRA_ROLLBACK_TMP/tools/"
  exec bash "$RRA_ROLLBACK_TMP/tools/rollback.sh" "$@"
fi

ROOT="$RRA_ROLLBACK_ROOT"
TMP="$RRA_ROLLBACK_TMP"
unset RRA_ROLLBACK_ROOT RRA_ROLLBACK_TMP
cd "$ROOT"
RRA="$ROOT/.venv/bin/rra"
PY="$ROOT/.venv/bin/python"
DATA_DIR="${RRA_DATA_DIR:-$ROOT/data}"
VERSION_FILE="$DATA_DIR/deploy/version.json"
LABEL="com.rra.api"
PLIST="${RRA_DEPLOY_PLIST:-$HOME/Library/LaunchAgents/$LABEL.plist}"
LOCAL_URL="${RRA_DEPLOY_LOCAL_URL:-http://127.0.0.1:8000}"
EXTERNAL_URL="${RRA_DEPLOY_EXTERNAL_URL:-https://rra.taile5afcf.ts.net}"
TAILSCALE="${RRA_TAILSCALE_BIN:-/Applications/Tailscale.app/Contents/MacOS/Tailscale}"
DEPLOY_DIR="$ROOT/docs/history/deploys"
PENDING="docs/history/deploys/pending.md"

log() { printf '[rollback] %s\n' "$*"; }
fail() { printf '[rollback] 중단: %s\n' "$*" >&2; exit 1; }
. "$TMP/tools/deploy_lib.sh"
check() { "$PY" -B "$TMP/tools/rollback_check.py" "$@"; }

# ── 끝날 때 — 바꾸는 중이었으면 원래 버전으로 ─────────────
PHASE="before"   # before → switched(트리를 바꿈) → restarted(재시작함) → done
KEEP_TMP=0
VERSION_WRITTEN=0; DIST_SWAPPED=0; PENDING_SAVED=0
DIST="$ROOT/web/dist"
DIST_OLD="$ROOT/web/.dist-before-rollback"   # 같은 폴더 안의 이름 바꾸기라 반쯤 옮겨진 화면이 생기지 않는다
DIST_NEW="$ROOT/web/.dist-new-rollback"

code_same() {  # $1 $2 두 커밋이 문서 말고는 같은가 (프롬프트 .md 는 src/ 안이라 코드로 친다)
  git diff --quiet "$1" "$2" -- . ':(exclude,top)docs' ':(exclude,top,glob)*.md'
}
changed_files() { git -c core.quotePath=false status --porcelain --untracked-files=no | cut -c4-; }
stray_files() {  # config/·src/ 에서 저장소가 모르는 파일 — 옛 버전이든 새 버전이든 읽을 수 있다
  git -c core.quotePath=false ls-files -o --exclude-standard -- config src | grep -v '\.DS_Store$' || true
}
at_original() { [ "$(git rev-parse HEAD)" = "$ORIG_SHA" ] && [ "$(git symbolic-ref -q --short HEAD || true)" = "$ORIG_BRANCH" ]; }
clean_at() {  # $1 = 커밋 → 정확히 그 커밋인가. pending.md 는 지난 배포가 비운 그 모습이면 괜찮다
  local left
  [ "$(git rev-parse HEAD)" = "$1" ] || return 1
  left="$(changed_files)" || return 1
  if [ "$left" = "$PENDING" ] && [ "$PENDING_SAVED" = 1 ] && cmp -s "$TMP/pending.now" "$ROOT/$PENDING"; then left=""; fi
  [ -z "$left" ] && [ -z "$(stray_files)" ]
}

restore_tree() {  # $1 = 돌아갈 브랜치나 커밋
  local back="$1" left file
  left="$(changed_files)" || return 1
  if [ "$PHASE" = "switched" ] && at_original && [ -z "$(stray_files)" ] && { [ -z "$left" ] || [ "$left" = "$PENDING" ]; }; then
    # git 이 시작도 못 했다(다른 git 이 도는 중 등) — 비운 pending.md 만 제자리에
    if [ "$PENDING_SAVED" = 1 ]; then cp "$TMP/pending.now" "$ROOT/$PENDING" || return 1; fi
    clean_at "$ORIG_SHA"; return
  fi
  if [ -n "$left" ] && [ "$(git rev-parse HEAD)" = "$TARGET_SHA" ]; then
    # 다 바꾼 뒤에 생긴 고침은 우리가 만든 것이 아니다 — 버리기 전에 적어 둔다
    file="$DATA_DIR/deploy/rollback-discarded-$(date +%Y%m%d-%H%M%S).patch"
    (umask 077; git diff --binary HEAD > "$file") || return 1
    log "되돌린 사이에 누가 고친 것이 있어 따로 두었습니다: $file"
  fi
  # 중간에 끊겼으면 두 버전이 섞여 있다. 바꾸기 직전에 손댄 것이 없음을 다시 보았으므로 버려도 된다
  if [ "$back" = "$ORIG_BRANCH" ]; then
    git switch -q --discard-changes "$back" || return 1
  else
    git switch -q --discard-changes --detach "$back" || return 1
  fi
  if [ "$back" = "$ORIG_REF" ]; then
    while IFS= read -r -d '' file; do  # 끊긴 git 이 만들다 만 대상 버전의 파일
      if [ -e "$file" ]; then rm -f "$file"; rmdir -p "$(dirname "$file")" 2>/dev/null; fi
    done < "$TMP/new-files"
    if [ "$PENDING_SAVED" = 1 ]; then cp "$TMP/pending.now" "$ROOT/$PENDING" || return 1; fi
  elif [ "$PENDING_SAVED" = 1 ]; then
    log "pending.md 는 그 커밋의 모습입니다 — 다음 배포 기록에 이미 반영한 PR 이 다시 적힐 수 있습니다."
  fi
  clean_at "$(git rev-parse "$back^{commit}")"
}

restore_dist() {
  [ "$DIST_SWAPPED" = 1 ] || return 0
  if [ -d "$DIST_OLD" ]; then
    rm -rf "$DIST" && mv "$DIST_OLD" "$DIST" || return 1
  elif [ "$HAD_DIST" = 0 ]; then
    rm -rf "$DIST" || return 1
  fi  # 옛 화면을 아직 옮기지 않았다 — web/dist 가 그것이다
  rm -rf "$DIST_NEW"
}

restore_version() {
  [ "$VERSION_WRITTEN" = 1 ] || return 0
  if [ -f "$TMP/version.before" ]; then
    cp "$TMP/version.before" "$VERSION_FILE.tmp" && mv -f "$VERSION_FILE.tmp" "$VERSION_FILE"
  else
    rm -f "$VERSION_FILE"
  fi
}

restore() {
  local bad=0 tree_bad=0 back="$ORIG_REF" expect="$DEPLOYED_SHA"
  log "원래 버전으로 돌아갑니다."
  # 배포하지 않은 커밋이 main 에 더 있었으면, 다시 띄울 것은 그 main 이 아니라 떠 있던 버전이다
  if [ "$PHASE" = "restarted" ] && ! code_same "$DEPLOYED_SHA" "$ORIG_SHA"; then back="$DEPLOYED_SHA"; fi
  restore_tree "$back" || { tree_bad=1; bad=1; }
  restore_dist || bad=1
  restore_version || bad=1
  if [ "$bad" = 0 ] && [ "$PHASE" = "restarted" ]; then
    [ -f "$TMP/version.before" ] || expect="$(git rev-parse HEAD)"
    { restart_api && wait_health "$expect"; } || bad=1
  fi
  if [ "$bad" = 0 ]; then
    log "원래대로 돌아왔습니다 — $(git rev-parse --short=7 HEAD)$([ "$PHASE" = restarted ] && echo ', 다시 떠서 healthz ok')."
    [ "$back" = "$ORIG_REF" ] || log "main 에 배포하지 않은 커밋이 있어 떠 있던 버전에 두었습니다. 배포할 때 git switch main."
    RESTORED="원래 버전(${DEPLOYED_SHA:0:7})으로 자동 복귀, healthz ok"
    return 0
  fi
  KEEP_TMP=1
  RESTORED="자동 복귀 실패 — 손으로 확인"
  {
    echo "자동으로 돌아오지 못했습니다. 손으로:"
    echo "  cd $ROOT && git status"
    if [ "$tree_bad" = 1 ]; then
      echo "  git switch --discard-changes $([ "$back" = "$ORIG_BRANCH" ] && echo "$back" || echo "--detach $back")   # .git/index.lock 때문에 안 되면 도는 git 이 없는지 본 뒤 그 파일을 지운다"
      echo "  # \"would be overwritten\" 로 거절되면 git 이 적은 파일을 다른 곳으로 옮긴 뒤 다시"
      echo "  git status --short config src        # ?? 로 나오는 파일을 보고 옮기거나 지운다"
    fi
    [ ! -d "$DIST_OLD" ] || echo "  rm -rf $DIST && mv $DIST_OLD $DIST"
    if [ "$VERSION_WRITTEN" = 1 ] && [ -f "$TMP/version.before" ]; then echo "  cp $TMP/version.before $VERSION_FILE"; fi
    [ "$PHASE" != "restarted" ] || echo "  launchctl kickstart -k gui/$(id -u)/$LABEL   # 로그: ~/Library/Logs/rra-api.err.log"
  } | sed 's/^/[rollback] /' >&2
  return 1
}

on_exit() {
  local status=$?
  trap - EXIT; trap '' INT TERM HUP
  set +e
  if [ "$PHASE" = "switched" ] || [ "$PHASE" = "restarted" ]; then
    [ "$status" -ne 0 ] || status=1
    restore || status=3
    [ "$PHASE" != "restarted" ] || write_record "실패 — $RESTORED"
  fi
  [ "$KEEP_TMP" = 1 ] || rm -rf "$TMP"
  drop_lock
  exit "$status"
}
trap on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

write_record() {  # $1 = 결과
  local record
  mkdir -p "$DEPLOY_DIR"
  record="$(new_record "$DEPLOY_DIR")"
  {
    echo "# 되돌리기 $STAMP — ${TARGET_SHA:0:7}"
    echo
    echo "| 항목 | 값 |"
    echo "|---|---|"
    if [ "$PHASE" = "done" ]; then
      echo "| 커밋 | \`$TARGET_SHA\` (이전 \`$DEPLOYED_SHA\`) |"
      echo "| 함께 되돌린 것 | 코드·config/·프롬프트·화면 (작업 트리 전체) |"
    else
      echo "| 되돌리려던 커밋 | \`$TARGET_SHA\` (떠 있던 \`$DEPLOYED_SHA\`) |"
    fi
    echo "| 결과 | $1 |"
    echo "| DB 백업 | $BACKUP |"
    [ -z "$SHARE_WARNING" ] || echo "| 공유 응답 | $SHARE_WARNING |"
    echo "| web 빌드 | $([ "$NEED_BUILD" = 1 ] && echo 실행 || echo 생략) |"
    record_checks
  } > "$record"
  log "기록: ${record#"$ROOT"/} (pending.md 는 그대로). 이 파일은 docs PR 로 커밋한다."
}

# ── 옵션 ──────────────────────────────────────────────────
WAIT=0; WAIT_MAX=1800; FORCE=0; EXTERNAL=1; DRY=0; TARGET=""
while [ $# -gt 0 ]; do
  case "$1" in
    --wait) WAIT=1 ;;
    --wait-max) [ $# -ge 2 ] || { echo "--wait-max 에 초를 적어 주십시오." >&2; exit 2; }; WAIT_MAX="$2"; shift ;;
    --force) FORCE=1 ;;
    --no-external) EXTERNAL=0 ;;
    --dry-run) DRY=1 ;;
    -*) echo "알 수 없는 옵션: $1" >&2; exit 2 ;;
    *) [ -z "$TARGET" ] || { echo "커밋은 하나만 적어 주십시오." >&2; exit 2; }; TARGET="$1" ;;
  esac
  shift
done

# ── 1. 점검 (아무것도 바꾸지 않는다) ──────────────────────
[ "$DRY" = 1 ] || take_lock  # 배포와 겹치지 않게
[ ! -e "$DIST_OLD" ] || fail "지난번 되돌리기가 중간에 끊겨 화면이 남아 있습니다: $DIST_OLD
web/dist 가 없으면 이것을 web/dist 로 옮기고, 있으면 이것을 지운 뒤 다시."
ORIG_SHA="$(git rev-parse HEAD)"
ORIG_BRANCH="$(git symbolic-ref -q --short HEAD || true)"
ORIG_REF="${ORIG_BRANCH:-$ORIG_SHA}"
git fetch -q origin main || log "경고: origin 에서 새로 받지 못했습니다 — 지난번에 받은 origin/main 으로 봅니다."

DEPLOYED_SHA="$(version_field commit)"
if [ -z "$DEPLOYED_SHA" ] || ! git cat-file -e "$DEPLOYED_SHA^{commit}" 2>/dev/null; then
  DEPLOYED_SHA="$ORIG_SHA"
  log "떠 있는 버전 기록이 없어 지금 폴더의 커밋(${ORIG_SHA:0:7})을 떠 있는 버전으로 봅니다."
fi
if [ -z "$TARGET" ]; then
  TARGET="$(check previous "$VERSION_FILE" "$ROOT")" || fail "되돌릴 버전을 정하지 못했습니다."
fi
TARGET_SHA="$(git rev-parse -q --verify "$TARGET^{commit}")" || fail "그런 커밋이 없습니다: $TARGET"
SHORT="${TARGET_SHA:0:7}"
log "떠 있는 버전 ${DEPLOYED_SHA:0:7} → 되돌릴 버전 $SHORT ($(git log -1 --format=%cd --date=format:'%Y-%m-%d %H:%M' "$TARGET_SHA"))"
[ "$TARGET_SHA" != "$DEPLOYED_SHA" ] || [ "$TARGET_SHA" != "$ORIG_SHA" ] || fail "이미 그 버전입니다."
git merge-base --is-ancestor "$TARGET_SHA" origin/main || fail "$SHORT 는 origin/main 에 들어 있던 버전이 아닙니다."
git merge-base --is-ancestor "$TARGET_SHA" "$DEPLOYED_SHA" || fail "$SHORT 는 떠 있는 버전보다 앞선 버전이 아닙니다. 앞으로 갈 때는 git switch main 뒤 tools/deploy.sh."

check_tree() {  # 손댄 것이 없는가 — 처음과, 빌드·대기 뒤 바꾸기 직전에 두 번 본다
  local dirty stray
  PENDING_SAVED=0
  at_original || fail "확인하는 사이에 이 폴더의 커밋이나 브랜치가 바뀌었습니다. 다시 실행하십시오."
  dirty="$(changed_files)"
  if [ "$dirty" = "$PENDING" ]; then
    # 배포 직후의 보통 모습 — deploy.sh 가 목록을 비웠고 아직 커밋하지 않았다
    git show "HEAD:$PENDING" > "$TMP/pending.head"
    if check emptied "$TMP/pending.head" "$ROOT/$PENDING"; then
      cp "$ROOT/$PENDING" "$TMP/pending.now"; PENDING_SAVED=1; dirty=""
    fi
  fi
  [ -z "$dirty" ] || fail "추적 파일에 손댄 것이 있습니다. 커밋하거나 되돌린 뒤 다시:
$dirty"
  stray="$(stray_files)"
  [ -z "$stray" ] || fail "config/·src/ 에 저장소에 없는 파일이 있습니다(옛 버전이 읽을 수 있습니다). 옮긴 뒤 다시:
$stray"
}
check_tree
[ "$PENDING_SAVED" = 0 ] || log "pending.md 는 지난 배포가 비운 것뿐이라 그대로 진행합니다."
check service "$PLIST" "$ROOT" || fail "launchd 가 쓰는 폴더를 확인하지 못했습니다."

# 미리 시험 — 대상 버전을 임시 폴더에 풀어 그 코드가 그 설정으로 뜨는지
mkdir "$TMP/tree"
# 파이프로 잇지 않는다 — tar 가 끝 표시를 보고 먼저 닫으면 git 이 SIGPIPE 로 죽어 가끔 141 로 끝난다
git archive -o "$TMP/tree.tar" "$TARGET_SHA"
tar -xf "$TMP/tree.tar" -C "$TMP/tree"
rm -f "$TMP/tree.tar"
deps_ok() {  # 대상 버전의 pyproject 로 지금 가상환경을 본다. server 묶음이 없던 옛 버전은 뜨는지 시험이 대신한다
  cp "$TMP/tree/pyproject.toml" "$TMP/pyproject.toml"
  "$PY" -B "$TMP/tools/check_deps.py" server || [ $? = 2 ]
}
deps_ok || fail "그 버전에 필요한 패키지가 운영 가상환경에 없습니다. 위에 적힌 패키지를 설치한 뒤 다시."
check probe "$PLIST" "$ROOT" "$TMP/tree" "$TMP/probe-1" || fail "아무것도 바꾸지 않았습니다."
log "미리 시험: $SHORT 의 코드가 $SHORT 의 설정으로 뜹니다."

if ! git diff --quiet "$TARGET_SHA" "$DEPLOYED_SHA" -- src/rra/adapters/persistence/migrations; then
  log "경고: 그 사이에 DB 의 틀이 바뀌었습니다 — DB 는 되돌리지 않습니다. 옛 코드가 지금 DB 로 도는지 확인한 뒤 진행하십시오."
fi

# 공유 응답을 허용한 항목만 골라 보내는 규칙(ADR 0125)이 없던 버전인가 — 막지는 않는다
SHARE_WARNING=""
SHARE_RULE="src/rra/domain/rules/shared_view.py"
if git cat-file -e "$DEPLOYED_SHA:$SHARE_RULE" 2>/dev/null && ! git cat-file -e "$TARGET_SHA:$SHARE_RULE" 2>/dev/null; then
  SHARE_WARNING="경고: 이 버전은 공유받은 사람에게 화면에 없는 내용까지 보냅니다(ADR 0125 이전). 되도록 빨리 다시 앞으로 가십시오."
  log "$SHARE_WARNING"
fi

NEED_BUILD=0
if [ ! -f "$ROOT/web/dist/index.html" ] || ! git diff --quiet "$DEPLOYED_SHA" "$TARGET_SHA" -- web/ docs/openapi.json; then
  NEED_BUILD=1
fi

if [ "$DRY" = 1 ]; then
  ACTIVE="$(active_count)"
  log "대기·실행 중인 생성: ${ACTIVE}건."
  log "바뀌는 설정 파일:"
  git diff --stat "$ORIG_SHA" "$TARGET_SHA" -- config | sed 's/^/[rollback]  /'
  log "--dry-run: 여기까지 (화면 빌드 필요: $NEED_BUILD). 바꾼 것 없음."
  exit 0
fi

if [ "$NEED_BUILD" = 1 ]; then
  # 임시 폴더에서 빌드한다 — 실패해도 지금 화면과 web/node_modules 는 그대로다
  log "화면(web/)을 $SHORT 버전으로 빌드합니다."
  if [ -d "$ROOT/web/node_modules" ] && git diff --quiet "$ORIG_SHA" "$TARGET_SHA" -- web/package.json web/package-lock.json; then
    cp -Rc "$ROOT/web/node_modules" "$TMP/tree/web/node_modules" 2>/dev/null \
      || { rm -rf "$TMP/tree/web/node_modules"; cp -R "$ROOT/web/node_modules" "$TMP/tree/web/node_modules"; }
    rm -rf "$TMP/tree/web/node_modules/.tmp"
  else
    (cd "$TMP/tree/web" && npm ci --no-audit --no-fund) || fail "npm ci 실패. 아무것도 바꾸지 않았습니다."
  fi
  (cd "$TMP/tree/web" && npm run build) || fail "npm run build 실패. 아무것도 바꾸지 않았습니다."
  [ -f "$TMP/tree/web/dist/index.html" ] || fail "빌드 결과가 없습니다. 아무것도 바꾸지 않았습니다."
fi

EXT_BEFORE=""
[ "$EXTERNAL" = 0 ] || EXT_BEFORE="$(check_health "$EXTERNAL_URL" 10)"

# ── 2. 생성 0건 → DB 백업 ─────────────────────────────────
wait_idle
BACKUP="rra db backup"
if ! "$RRA" db backup --out data/backups-predeploy --keep 5; then
  # 지금 버전의 앱이 고장 나서 되돌리는 것일 수 있다 — 앱 없이 DB 만이라도 옮겨 둔다
  log "rra db backup 이 실패했습니다 — 앱을 쓰지 않고 DB 파일만 직접 백업합니다."
  COPY="$(check dbcopy "$PLIST" "$ROOT")" || fail "DB 백업 실패. 아무것도 바꾸지 않았습니다."
  BACKUP="rra db backup 실패 → DB 만 직접 복사(제안서 폴더·사진·기능 자료는 없음): $(basename "$COPY")"
  log "대신한 백업: $COPY (quick_check ok). 제안서 폴더·사진·기능 자료는 들어 있지 않습니다."
fi
wait_idle  # 백업하는 사이에 시작된 생성

# ── 3. 바꾸기 → 제자리에서 다시 확인 ──────────────────────
STAMP="$(date +%Y-%m-%dT%H:%M:%S%z)"
if [ -f "$VERSION_FILE" ]; then cp "$VERSION_FILE" "$TMP/version.before"; fi
HAD_DIST=0; [ ! -d "$DIST" ] || HAD_DIST=1
check_tree  # 빌드하고 기다리는 사이에 누가 고쳤을 수 있다
git diff --name-only -z --no-renames --diff-filter=A "$ORIG_SHA" "$TARGET_SHA" | while IFS= read -r -d '' FILE; do
  [ -e "$FILE" ] || printf '%s\0' "$FILE"
done > "$TMP/new-files"
PHASE="switched"
BUSY="다른 git 이 도는 중이면 끝난 뒤 다시 실행하십시오."
if [ "$PENDING_SAVED" = 1 ]; then git checkout -q -- "$PENDING" || fail "pending.md 를 제자리로 돌리지 못했습니다. $BUSY"; fi
git switch -q --detach --no-overwrite-ignore "$TARGET_SHA" || fail "작업 트리를 $SHORT 로 바꾸지 못했습니다. $BUSY"
clean_at "$TARGET_SHA" || fail "작업 트리가 $SHORT 과 다릅니다:
$(changed_files; stray_files)"
check config "$ROOT" "$TARGET_SHA" || fail "설정이 함께 되돌아가지 않았습니다."
deps_ok || fail "패키지 점검 실패."
check probe "$PLIST" "$ROOT" "$ROOT" "$TMP/probe-2" "$TARGET_SHA" || fail "재시작하지 않았습니다."
log "코드와 설정(config/)이 모두 $SHORT 입니다."
if [ "$NEED_BUILD" = 1 ]; then
  DIST_SWAPPED=1
  rm -rf "$DIST_NEW"
  mv "$TMP/tree/web/dist" "$DIST_NEW" || fail "새 화면을 옮기지 못했습니다."
  if [ "$HAD_DIST" = 1 ]; then mv "$DIST" "$DIST_OLD" || fail "지금 화면을 옮겨 두지 못했습니다."; fi
  mv "$DIST_NEW" "$DIST" || fail "새 화면을 놓지 못했습니다."
fi

# ── 4. 버전 기록 → 재시작 → 확인 ──────────────────────────
VERSION_WRITTEN=1
write_version "$TARGET_SHA" "$STAMP" "" "$DEPLOYED_SHA"
PHASE="restarted"
restart_api || fail "launchctl kickstart 실패."
log "$LABEL 재시작."
verify_running "$TARGET_SHA"
[ "$HEALTH_OK" = 1 ] || fail "되돌린 버전이 뜨지 않았습니다."
[ "$LOGIN_OK" = 1 ] || fail "로그인 화면이 열리지 않습니다."
# 되돌리기 전에도 닿지 않던 외부 주소는 버전 탓이 아니다 — 그때는 알리기만 한다
TRIES=0
while [ "$EXT_OK" = "실패" ] && [ -n "$EXT_BEFORE" ] && [ "$TRIES" -lt 5 ]; do  # 잠깐 끊긴 것일 수 있다
  sleep 5; TRIES=$((TRIES + 1))
  if [ "$(check_health "$EXTERNAL_URL" 10)" = "$TARGET_SHA" ]; then EXT_OK="ok"; log "외부 주소 $EXTERNAL_URL ok (다시 확인 ${TRIES}번째)."; fi
done
if [ "$EXT_OK" = "실패" ] && [ -n "$EXT_BEFORE" ]; then fail "되돌리기 전에는 되던 외부 주소가 열리지 않습니다."; fi

# ── 5. 기록·다음 할 일 ────────────────────────────────────
PHASE="done"
rm -rf "$DIST_OLD"
write_record "되돌림"
log "되돌렸습니다: ${DEPLOYED_SHA:0:7} → $SHORT (코드·설정·화면)."
log "다음 할 일: main 에 되돌리는 PR(revert)이나 고치는 PR 을 합친 뒤"
log "  git switch main && git pull && tools/deploy.sh --wait      # 배포 직전에만 — 그 전에는 이 폴더를 그대로 둔다"
log "새 버전에서 만든 문서 가운데 $SHORT 이 모르는 것은 과제 폴더에 \"잠김\"으로 보입니다. 지워지지 않으며 다시 앞으로 가면 열립니다."
[ -z "$SHARE_WARNING" ] || log "$SHARE_WARNING"
