#!/usr/bin/env bash
# 시범 운영 배포 (2026-10-28) — main 의 현재 커밋을 운영 API(launchd com.rra.api)에 반영한다.
#
#   tools/deploy.sh [--wait [--wait-max SEC]] [--force] [--no-build] [--no-external] [--dry-run]
#
# 순서:
#   1. main 최신 확인 — 브랜치 main, 추적 파일 변경 없음, origin/main 과 같은 커밋 (아니면 중단)
#   1b. 운영 의존성 점검 — pyproject server 묶음이 .venv 에 다 있는지(tools/check_deps.py). 빠지면 중단·설치 명령 안내
#   2. web/ 이 지난 배포 이후 바뀌었으면(또는 web/dist 가 없으면) `npm run build`
#   3. 대기·실행 중인 생성 run 확인 (`rra runs active --json`) — 있으면 --wait 는 끝날 때까지 기다리고,
#      --force 는 무시하고, 둘 다 없으면 중단
#   4. data/deploy/version.json 기록 (커밋·시각·반영 PR) → `launchctl kickstart -k gui/$(id -u)/com.rra.api`
#   5. 확인 — 127.0.0.1:8000/healthz 의 version.commit 이 HEAD 인지, /login 이 200 인지, 외부 주소 /healthz,
#      Tailscale `funnel status` 에 "(Funnel on)" 이 있는지(읽기만 — serve/funnel 설정은 절대 바꾸지 않는다).
#      주의: 이 맥은 tailnet 안이라 외부 주소 확인은 내부 경로로 간다 — Funnel 이 꺼져도 ok 로 보일 수 있어
#      Funnel 확인을 따로 한다. 인터넷 쪽 확인은 docs/pilot-guide.md "접속이 안 될 때".
#   6. docs/history/deploys/<시각>.md 기록, pending.md(반영 대기 PR 목록) 비움
#
# 규칙(docs/pilot-guide.md §6.3): 시범 기간에는 PR 을 합쳐도 자동으로 재시작하지 않는다. 반영할 PR 은
# docs/history/deploys/pending.md 에 쌓아 두고 운영자가 "배포해" 하면 이 스크립트로 반영한다. 보안 수정·
# 로그인/접속이 막히는 오류 수정은 바로 반영한다.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
RRA="$ROOT/.venv/bin/rra"
PY="$ROOT/.venv/bin/python"
DATA_DIR="${RRA_DATA_DIR:-$ROOT/data}"
VERSION_FILE="$DATA_DIR/deploy/version.json"
LABEL="com.rra.api"
LOCAL_URL="${RRA_DEPLOY_LOCAL_URL:-http://127.0.0.1:8000}"
EXTERNAL_URL="${RRA_DEPLOY_EXTERNAL_URL:-https://rra.taile5afcf.ts.net}"
TAILSCALE="${RRA_TAILSCALE_BIN:-/Applications/Tailscale.app/Contents/MacOS/Tailscale}"
DEPLOY_DIR="$ROOT/docs/history/deploys"
PENDING="$DEPLOY_DIR/pending.md"

WAIT=0; WAIT_MAX=1800; FORCE=0; BUILD=1; EXTERNAL=1; DRY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --wait) WAIT=1 ;;
    --wait-max) WAIT_MAX="$2"; shift ;;
    --force) FORCE=1 ;;
    --no-build) BUILD=0 ;;
    --no-external) EXTERNAL=0 ;;
    --dry-run) DRY=1 ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "알 수 없는 옵션: $1" >&2; exit 2 ;;
  esac
  shift
done

log() { printf '[deploy] %s\n' "$*"; }
fail() { printf '[deploy] 중단: %s\n' "$*" >&2; exit 1; }
# 버전 기록·생성 확인·재시작·확인은 tools/rollback.sh 와 같은 함수를 쓴다 (ADR 0126)
. "$ROOT/tools/deploy_lib.sh"
if [ "$DRY" = 0 ]; then trap drop_lock EXIT; take_lock; fi  # 되돌리기와 겹치지 않게

# ── 1. main 최신 확인 ─────────────────────────────────────
BRANCH="$(git rev-parse --abbrev-ref HEAD)"
[ "$BRANCH" = "main" ] || fail "main 이 아닙니다 (현재 $BRANCH). git checkout main 뒤 다시."
[ -z "$(git status --porcelain --untracked-files=no)" ] || fail "추적 파일에 변경이 있습니다. 커밋하거나 되돌린 뒤 다시."
git fetch -q origin main
HEAD_SHA="$(git rev-parse HEAD)"
REMOTE_SHA="$(git rev-parse origin/main)"
[ "$HEAD_SHA" = "$REMOTE_SHA" ] || fail "main 이 origin/main 과 다릅니다 (local ${HEAD_SHA:0:7}, origin ${REMOTE_SHA:0:7}). git pull 뒤 다시."
SHORT="${HEAD_SHA:0:7}"
PREV_SHA="$(version_field commit)"
# 되돌리기의 기본 대상(직전에 떠 있던 버전). 같은 커밋을 다시 배포하면 전에 적은 값을 이어 적는다
ROLLBACK_SHA="$PREV_SHA"
[ "$PREV_SHA" != "$HEAD_SHA" ] || ROLLBACK_SHA="$(version_field previous)"
PREV_SHORT="${PREV_SHA:0:7}"
log "main $SHORT (지난 배포: ${PREV_SHORT:-없음})"
if [ -n "$PREV_SHA" ] && [ "$PREV_SHA" = "$HEAD_SHA" ]; then
  log "지난 배포와 같은 커밋입니다 — 재시작만 합니다."
fi

# 반영 PR 목록: 지난 배포 이후 병합 커밋 제목의 #번호 + pending.md
PRS=""
if [ -n "$PREV_SHA" ] && git cat-file -e "$PREV_SHA" 2>/dev/null; then
  PRS="$(git log --merges --format=%s "$PREV_SHA..HEAD" | { grep -oE '#[0-9]+' || true; } | sort -u | tr '\n' ' ')"
fi
PENDING_LINES=""
if [ -f "$PENDING" ]; then
  PENDING_LINES="$(grep -E '^- ' "$PENDING" || true)"
fi

# ── 1b. 운영 의존성 점검 ──────────────────────────────────
# 이 스크립트는 패키지를 설치하지 않는다. 새 의존성이 든 PR 이면 재시작 전에 멈추고 설치 명령을 알린다
# (pyproject 의 server 묶음, tools/check_deps.py — 2026-12-15 pillow-heif 를 손으로 깐 뒤 더함)
if ! "$PY" "$ROOT/tools/check_deps.py" server; then
  fail "운영 가상환경에 빠진 패키지가 있습니다. 위 설치 명령(uv pip install -e \".[server]\")을 실행한 뒤 다시."
fi

# ── 1c. 정기 보고서 PDF 의 크로미움 (ADR 0147) — 켜져 있는데 없으면 알리기만 한다. 배포는 막지 않는다
"$PY" "$ROOT/tools/check_browser.py" || true

# ── 2. web 빌드 ───────────────────────────────────────────
NEED_BUILD=0
if [ "$BUILD" = 1 ]; then
  if [ ! -f "$ROOT/web/dist/index.html" ]; then
    NEED_BUILD=1; log "web/dist 가 없어 빌드합니다."
  elif [ -z "$PREV_SHA" ] || ! git cat-file -e "$PREV_SHA" 2>/dev/null; then
    NEED_BUILD=1; log "지난 배포 커밋을 알 수 없어 web 을 빌드합니다."
  elif [ -n "$(git diff --name-only "$PREV_SHA" HEAD -- web/ docs/openapi.json)" ]; then
    NEED_BUILD=1; log "web/ 이 바뀌어 빌드합니다."
  else
    log "web/ 변경 없음 — 빌드 생략."
  fi
fi
if [ "$NEED_BUILD" = 1 ] && [ "$DRY" = 0 ]; then
  [ -d "$ROOT/web/node_modules" ] || (cd "$ROOT/web" && npm ci --no-audit --no-fund)
  (cd "$ROOT/web" && npm run build) || fail "npm run build 실패"
fi

# ── 3. 대기·실행 중인 생성 run ────────────────────────────
wait_idle

if [ "$DRY" = 1 ]; then
  log "--dry-run: 여기까지 (빌드 필요: $NEED_BUILD, 반영 PR: ${PRS:-없음}). 재시작·기록 없음."
  exit 0
fi

# ── 4. 버전 기록 → 재시작 ─────────────────────────────────
STAMP="$(date +%Y-%m-%dT%H:%M:%S%z)"
write_version "$HEAD_SHA" "$STAMP" "$PRS" "$ROLLBACK_SHA"
log "version.json 기록 ($SHORT, $STAMP)."
restart_api || fail "launchctl kickstart 실패 — launchctl list | grep $LABEL 확인."
log "$LABEL 재시작."

# ── 5. 확인 ───────────────────────────────────────────────
verify_running "$HEAD_SHA"

# ── 6. 기록 ───────────────────────────────────────────────
mkdir -p "$DEPLOY_DIR"
RECORD="$(new_record "$DEPLOY_DIR")"
{
  echo "# 배포 $STAMP — $SHORT"
  echo
  echo "| 항목 | 값 |"
  echo "|---|---|"
  echo "| 커밋 | \`$HEAD_SHA\` (이전 \`${PREV_SHA:-없음}\`) |"
  echo "| 반영 PR | ${PRS:-없음} |"
  echo "| web 빌드 | $([ "$NEED_BUILD" = 1 ] && echo 실행 || echo 생략) |"
  record_checks
  if [ -n "$PENDING_LINES" ]; then
    echo
    echo "## 반영 대기 목록(pending.md)에서 옮김"
    echo
    echo "$PENDING_LINES"
  fi
} > "$RECORD"
if [ -f "$PENDING" ]; then
  "$PY" - "$PENDING" <<'EOF'
import sys
path = sys.argv[1]
lines = open(path, encoding="utf-8").read().splitlines()
kept = [l for l in lines if not l.startswith("- ")]
open(path, "w", encoding="utf-8").write("\n".join(kept).rstrip("\n") + "\n")
EOF
fi
log "기록: ${RECORD#$ROOT/} (pending.md 비움). 이 파일은 docs PR 로 커밋한다."
log "외부 주소를 임시 사번으로 확인하려면: rra auth staff add --test (끝나면 rra auth staff remove) — 그 세션 기록은 test: true 로 집계 제외."
[ "$HEALTH_OK" = 1 ] && [ "$LOGIN_OK" = 1 ] && [ "$FUNNEL_OK" != "꺼짐" ] || exit 1
