# shellcheck shell=bash
# tools/deploy.sh 와 tools/rollback.sh 가 함께 쓰는 조각 (ADR 0126). 직접 실행하지 않는다 — 불러 쓰기만(source).
#
# 부르는 쪽이 먼저 정하는 값: ROOT RRA PY VERSION_FILE LABEL LOCAL_URL EXTERNAL_URL TAILSCALE EXTERNAL,
# DATA_DIR, log·fail 함수. wait_idle 은 WAIT·WAIT_MAX·FORCE 도 본다. macOS bash 3.2 에서 돈다.

# ── 한 번에 하나만 ────────────────────────────────────────
# 배포와 되돌리기가 겹치면 서로의 작업 트리·화면·version.json 을 바꾼다. 폴더 만들기(mkdir)로 잠근다.
LOCKED=0
lock_owner() { cat "$1/pid" 2>/dev/null || true; }
lock_alive() {  # $1 = pid → 그 번호로 배포·되돌리기가 정말 돌고 있는가(재부팅 뒤 번호가 다시 쓰일 수 있다)
  [ -n "$1" ] && ps -o args= -p "$1" 2>/dev/null | grep -Eq '(deploy|rollback)\.sh'
}
take_lock() {
  local dir="$DATA_DIR/deploy/.lock" pid stale="$DATA_DIR/deploy/.lock.$$"
  mkdir -p "$DATA_DIR/deploy"
  if ! mkdir "$dir" 2>/dev/null; then
    pid="$(lock_owner "$dir")"
    # 번호가 아직 없으면 방금 만든 것일 수 있다 — 지우지 않고 사람에게 묻는다
    if [ -z "$pid" ] || lock_alive "$pid"; then
      fail "다른 배포나 되돌리기가 돌고 있습니다${pid:+ (pid $pid)}. 끝난 뒤 다시. 도는 것이 없으면 이 폴더를 지우십시오: $dir"
    fi
    mv "$dir" "$stale" 2>/dev/null || fail "다른 배포나 되돌리기가 방금 시작했습니다. 끝난 뒤 다시."
    if [ "$(lock_owner "$stale")" != "$pid" ]; then  # 그 사이에 다른 쪽이 새로 잡은 것 — 돌려놓는다
      mv "$stale" "$dir" 2>/dev/null || true
      fail "다른 배포나 되돌리기가 방금 시작했습니다. 끝난 뒤 다시."
    fi
    rm -rf "$stale"
    mkdir "$dir" 2>/dev/null || fail "다른 배포나 되돌리기가 방금 시작했습니다. 끝난 뒤 다시."
  fi
  LOCKED=1
  echo "$$" > "$dir/pid"
}
drop_lock() { if [ "$LOCKED" = 1 ]; then rm -rf "$DATA_DIR/deploy/.lock"; LOCKED=0; fi; }

# ── 버전 기록 (data/deploy/version.json) ──────────────────
version_field() {  # $1 = 칸 이름 → 값(없거나 읽지 못하면 빈 문자열)
  "$PY" - "$VERSION_FILE" "$1" <<'PYEOF'
import json, sys
try:
    print(json.load(open(sys.argv[1], encoding="utf-8")).get(sys.argv[2], "") or "")
except Exception:
    print("")
PYEOF
}

write_version() {  # $1 = 커밋, $2 = 시각, $3 = "#1 #2 …", $4 = 직전에 떠 있던 커밋(되돌리기의 기본 대상)
  mkdir -p "$(dirname "$VERSION_FILE")"
  "$PY" - "$VERSION_FILE" "$1" "$2" "$3" "$4" <<'PYEOF'
import json, os, sys
path, commit, stamp, prs, previous = sys.argv[1:6]
data = {"commit": commit, "short": commit[:7], "deployed_at": stamp, "prs": prs.split()}
if previous:
    data["previous"] = previous
tmp = path + ".tmp"
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)
os.replace(tmp, path)
PYEOF
}

# ── 대기·실행 중인 생성 run ───────────────────────────────
active_count() { "$RRA" runs active --json 2>/dev/null | "$PY" -c 'import json,sys; print(json.load(sys.stdin)["count"])' 2>/dev/null || echo "?"; }

WAITED=0
wait_idle() {  # 생성이 0건이 될 때까지 — --wait 는 기다리고, --force 는 무시하고, 둘 다 없으면 중단
  local active
  active="$(active_count)"
  if [ "$active" = "?" ]; then
    [ "$FORCE" = 1 ] || fail "생성 작업이 있는지 확인하지 못했습니다 — rra runs active 가 실패했습니다(앱이 고장 난 때도 그렇습니다). 생성 중인 사람이 없는 것을 확인했으면 --force 를 붙여 다시 실행하십시오(생성 중이던 것은 interrupted 가 됩니다)."
    log "경고: 생성 작업이 있는지 확인하지 못했지만 --force 로 진행합니다."
  elif [ "$active" != "0" ]; then
    if [ "$WAIT" = 1 ]; then
      log "대기·실행 중인 생성 ${active}건 — 끝날 때까지 기다립니다 (최대 ${WAIT_MAX}초)."
      while [ "$active" != "0" ] && [ "$WAITED" -lt "$WAIT_MAX" ]; do
        sleep 20; WAITED=$((WAITED + 20)); active="$(active_count)"
      done
      [ "$active" = "0" ] || fail "${WAIT_MAX}초가 지나도 생성 ${active}건이 남아 있습니다. --force 또는 나중에 다시."
      log "생성이 모두 끝났습니다 (${WAITED}초 대기)."
    elif [ "$FORCE" = 1 ]; then
      log "경고: 대기·실행 중인 생성 ${active}건이 있지만 --force 로 재시작합니다 (그 run 은 interrupted 가 됩니다)."
    else
      fail "대기·실행 중인 생성이 ${active}건 있습니다. 끝날 때까지 기다리려면 --wait, 무시하려면 --force."
    fi
  else
    log "대기·실행 중인 생성 0건."
  fi
}

# ── 재시작 ────────────────────────────────────────────────
restart_api() { launchctl kickstart -k "gui/$(id -u)/$LABEL"; }

# ── 확인 ──────────────────────────────────────────────────
check_health() {  # $1 = base url, $2 = timeout sec → 배포된 commit 을 출력(실패면 빈 문자열)
  curl -s -m "$2" "$1/healthz" 2>/dev/null | "$PY" -c 'import json,sys
try:
    d = json.load(sys.stdin); print(d.get("version", {}).get("commit", "") if d.get("status") == "ok" else "")
except Exception:
    print("")' 2>/dev/null || echo ""
}

# 운영 상태 칸(계약 docs/contracts/healthz-status.md): tunnel ok|down|unknown · llm.local ok|unavailable|unknown.
# 값이 나빠도 배포를 막지 않는다 — 기록 표에 두 줄만. 처음 배포(상태 파일 없음)·opscheck 미등록이면 unknown.
health_field() {  # $1 = python 식 (d 가 healthz JSON) → 값 또는 unknown
  curl -s -m 3 "$LOCAL_URL/healthz" 2>/dev/null | "$PY" -c "import json,sys
try:
    d = json.load(sys.stdin); v = $1; print(v if isinstance(v, str) and v else 'unknown')
except Exception:
    print('unknown')" 2>/dev/null || echo unknown
}

wait_health() {  # $1 = 커밋 → 그 커밋이 뜰 때까지(최대 30번), GOT 에 마지막으로 받은 값
  local tries=0
  GOT=""
  while [ "$tries" -lt 30 ]; do
    GOT="$(check_health "$LOCAL_URL" 3)"
    [ "$GOT" = "$1" ] && return 0
    sleep 2; tries=$((tries + 1))
  done
  return 1
}

HEALTH_OK=0; LOGIN_OK=0; LOGIN_CODE="000"; EXT_OK="생략"; FUNNEL_OK="생략"
OPS_TUNNEL="unknown"; OPS_LOCAL="unknown"
verify_running() {  # $1 = 떠 있어야 할 커밋 → 위 값들을 채운다(판정은 부르는 쪽)
  local sha="$1" ext
  HEALTH_OK=0; LOGIN_OK=0; EXT_OK="생략"; FUNNEL_OK="생략"
  if wait_health "$sha"; then HEALTH_OK=1; log "healthz ok — 버전 ${sha:0:7}."; else log "경고: healthz 가 ${sha:0:7} 를 보고하지 않습니다 (받은 값: ${GOT:0:7}). ~/Library/Logs/rra-api.err.log 확인."; fi
  OPS_TUNNEL="$(health_field 'd.get("tunnel")')"
  OPS_LOCAL="$(health_field '(d.get("llm") or {}).get("local")')"
  log "healthz tunnel=$OPS_TUNNEL llm.local=$OPS_LOCAL (표시만, 배포는 막지 않음)."
  LOGIN_CODE="$(curl -s -m 5 -o /dev/null -w '%{http_code}' "$LOCAL_URL/login" || echo 000)"
  if [ "$LOGIN_CODE" = "200" ]; then LOGIN_OK=1; log "로그인 화면 200."; else log "경고: /login 이 $LOGIN_CODE 입니다 (web/dist 확인)."; fi
  if [ "$EXTERNAL" = 1 ]; then
    ext="$(check_health "$EXTERNAL_URL" 10)"
    if [ "$ext" = "$sha" ]; then EXT_OK="ok"; log "외부 주소 $EXTERNAL_URL ok."; else EXT_OK="실패"; log "경고: 외부 주소 $EXTERNAL_URL 확인 실패 (Tailscale/Funnel 상태 확인)."; fi
    # 읽기 전용 — funnel/serve 설정을 바꾸는 명령은 이 스크립트들에 없다
    if [ -x "$TAILSCALE" ] && "$TAILSCALE" funnel status 2>/dev/null | grep -q "(Funnel on)"; then
      FUNNEL_OK="on"; log "Tailscale Funnel on."
    else
      FUNNEL_OK="꺼짐"
      log "경고: Tailscale Funnel 이 꺼져 있습니다 — 외부에서 접속할 수 없습니다. 운영자가 직접:"
      log "  $TAILSCALE funnel --bg --https=443 http://127.0.0.1:8000"
    fi
  fi
}

new_record() {  # $1 = 기록 폴더 → 새 기록 파일 이름. 같은 분의 기록이 있으면 덮지 않고 -2, -3 …
  local base n=2 path
  base="$1/$(date +%Y-%m-%d-%H%M)"; path="$base.md"
  while [ -e "$path" ]; do path="$base-$n.md"; n=$((n + 1)); done
  echo "$path"
}

record_checks() {  # 기록 표의 확인 줄들 (두 스크립트가 같은 꼴)
  echo "| 생성 run 대기 | ${WAITED}초 (force=$FORCE) |"
  echo "| healthz | $([ "$HEALTH_OK" = 1 ] && echo ok || echo 실패) |"
  echo "| 로그인 화면 | $([ "$LOGIN_OK" = 1 ] && echo ok || echo "실패($LOGIN_CODE)") |"
  echo "| 외부 주소 | $EXT_OK ($EXTERNAL_URL, 이 맥에서는 tailnet 경로) |"
  echo "| Funnel on | $FUNNEL_OK |"
  echo "| healthz tunnel | $OPS_TUNNEL |"
  echo "| healthz llm.local | $OPS_LOCAL |"
}
