# 배포 (M6 Mac mini 32GB) — launchd 4종(+터널 1) + 127.0.0.1 바인딩 + 역프록시

처음 설치하는 사람 기준의 순서다. 모든 서비스는 사용자 launchd 에이전트(`~/Library/LaunchAgents`)로 돌고,
비밀은 `.env`(권한 600)에만 둔다. 외부 공개는 2026-10-28 시범부터 **Tailscale Funnel** `https://rra.taile5afcf.ts.net`(ADR 0047, 켜고 끄기는
사람 작업, `docs/pilot-guide.md` §1.5). Cloudflare Tunnel + Access(§6, ADR 0024)는 DNS 때문에 띄우지 못한 이전 계획이다.

## 0. 전제 (보안 G·H)

- `rra api` 와 `mlx_lm.server` 는 **127.0.0.1 에만 바인딩**한다. 포트를 외부에 직접 열지 않는다.
- 외부(동료 PC)에서 쓰려면 HTTPS 를 종단하는 역프록시 뒤에서만 — 지금은 Tailscale Funnel(이전 계획: Cloudflare Tunnel).
  앱은 그 뒤에서도 자체 로그인(직원 사번·공용 계정·관리 토큰 `RRA_API_TOKEN`, ADR 0026)을 그대로 요구한다.
- plist 에는 토큰·키를 적지 않는다. `WorkingDirectory` 의 `.env` 를 settings 가 읽는다.
- 파일 업로드 엔드포인트는 없다. 알리오·사내 자료는 로컬 폴더(`data/inbox/…`)로만.

## 1. 설치 순서 (Mac mini, 처음 한 번)

```bash
# 1) 도구
xcode-select --install                                  # git 등
curl -LsSf https://astral.sh/uv/install.sh | sh          # uv (~/.local/bin)
uv tool install mlx-lm                                   # mlx_lm.server (~/.local/bin/mlx_lm.server)

# 2) 저장소·가상환경 (경로는 plist 와 같아야 한다: /Users/<계정>/projects/research-proposal-app)
mkdir -p ~/projects && cd ~/projects
git clone <저장소 URL> research-proposal-app && cd research-proposal-app
uv venv --python 3.12 && uv pip install -e ".[server,dev]"
#    server = 운영 설치 목록(pyproject.toml 한 곳 — 임베딩 sentence-transformers·torch, API, HWPX, MCP, 화면,
#             현황 사진 HEIC 디코더 pillow-heif …). dev = 검사 도구(pytest·ruff …). 확인: .venv/bin/python tools/check_deps.py
#    pillow-heif 휠은 GPLv2 — 서버 안에서만 쓰고 재배포하지 않는다(docs/third-party-licenses.md)

#    정기 보고서 PDF 를 찍는 크로미움(약 200 MB, ADR 0147) — 이 앱 전용 폴더에 둔다. 다른 프로젝트의
#    `playwright install` 이 옛 판을 지우기 때문이다. playwright 판을 올린 배포에서는 다시 받는다
PLAYWRIGHT_BROWSERS_PATH=~/Library/Caches/rra-playwright .venv/bin/python -m playwright install --only-shell chromium

# 3) 모델 내려받기 (HF 캐시). 이후 서비스는 HF_HUB_OFFLINE=1 로 돈다
.venv/bin/python -c "from huggingface_hub import snapshot_download as d; d('mlx-community/Qwen2.5-7B-Instruct-4bit'); d('intfloat/multilingual-e5-base')"

# 4) .env — 권한 600 이 아니면 기동을 거부한다
cp .env.example .env && chmod 600 .env
#    RRA_API_TOKEN=<긴 무작위 문자열>  (openssl rand -hex 32)
#    RRA_DATA_DIR 는 주석 그대로 둔다(기본 = 이 저장소의 data/). 다른 곳에 둘 때만 절대 경로로
#    RRA_GEMINI_API_KEY=…            (검토·차별화 제안. 없으면 검토 건너뜀·차별화는 로컬 모델)
#    RRA_SCIENCEON_*·RRA_NTIS_KEY·RRA_KIPRIS_KEY (있는 것만. docs/external-apis.md)

# 5) 자료 반입 (선택): 개발기 DB 사본과 inbox 폴더를 복사
#    data/rra.sqlite, data/inbox/own/*.xls(x), data/inbox/own_docs/<연도>/…
#    양식 원본(별지 제2호서식 HWPX, 저장소에 없음): data/templates/proposal_form_original.hwpx 에 두고
#      .venv/bin/python tools/build_form_template.py      # → config/templates/proposal_korail.hwpx (미커밋)
#    원본이 없으면 내려받는 파일은 앱이 표를 직접 만든 모양(생성 모드)이다 — 원본 서식이 아니다.
#    원본·변환 도구가 바뀌면 다시 돌리고 API 를 다시 띄운다. 원본은 `rra db backup` 이 DB 사본 옆에 함께 둔다(ADR 0077).

# 6) 검사
.venv/bin/pytest -q && .venv/bin/lint-imports && .venv/bin/ruff check src tests
```

plist 의 경로는 `/Users/chan/projects/research-proposal-app` 로 채워져 있다. 계정·위치가 다르면 네 파일의
`ProgramArguments`·`WorkingDirectory`·`EnvironmentVariables`·로그 경로를 함께 바꾼다
(`sed -i '' 's#/Users/chan#/Users/<계정>#g' deploy/launchd/*.plist`).

### 정기 보고서 PDF (ADR 0147)

- `com.rra.api.plist` 의 `PLAYWRIGHT_BROWSERS_PATH` 가 위에서 받은 폴더를 가리켜야 한다. 이미 등록된 서비스에 이 값을 더할
  때는 다시 시작만으로 읽히지 않는다 — plist 를 `~/Library/LaunchAgents/` 에 다시 복사하고(다른 plist 처럼 경로의 계정을 맞춘다)
  내렸다가 다시 등록한다.
  ```bash
  launchctl bootout gui/$(id -u)/com.rra.api
  launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.rra.api.plist
  ```
- 크로미움은 PDF 를 찍을 때만 떴다가 내려간다(한 번에 하나). 없거나 뜨지 않으면 앱은 그대로 돌고, PDF 만 "프로그램이
  없습니다"로 알린다. `tools/deploy.sh` 는 스위치가 켜져 있는데 크로미움이 없으면 한 줄로 알린다(배포는 막지 않는다).
- 순서: 패키지(`uv pip install -e ".[server]"`) → 크로미움 → plist → 배포. 스위치는 `config/periodicals.yaml`.

### 알림 메일 (ADR 0093)

알림(기한·공유·오류·건의)은 앱 안 알림함에 늘 남고, 메일은 `.env` 에 아래 여섯 항목이 있을 때만 나간다. **`RRA_` 접두어 없이**
적는다(값은 소유자가 직접 넣는다 — 저장소·로그·화면 어디에도 값이 나가지 않는다).

| 항목 | 뜻 |
|---|---|
| `SMTP_HOST` · `SMTP_PORT` | 메일 서버. 암호화 필수 — 465 는 처음부터 TLS, 그 밖(587 등)은 STARTTLS. STARTTLS 가 없는 서버로는 보내지 않는다 |
| `SMTP_USER` · `SMTP_PASSWORD` | 메일 서버 로그인 |
| `SMTP_FROM` | 보내는 주소 하나(이름 없이 주소만) |
| `FEEDBACK_EMAIL_TO` | 관리자 알림(오류·건의)을 받을 주소 하나. 없으면 관리자 알림은 관리자 화면의 알림함에만 남는다 |

- SMTP 다섯 항목 가운데 하나라도 없으면 메일은 건너뛰고 앱 안 알림만 간다 — 앱은 그대로 돈다. 관리자 화면(`/admin`,
  관리자 토큰 로그인)에 "메일 설정 필요"와 빠진 항목의 **이름**이 보인다.
- 넣은 뒤 API 를 다시 띄우고 확인한다: `.venv/bin/rra notify status`(메일 설정 여부·빠진 항목 이름 — 값은 출력하지 않는다) →
  관리자 화면의 [시험 알림 보내기](관리자 주소로 한 통) → `curl -s http://127.0.0.1:8000/healthz` 의 `notify.mail` 이 `true`.
- 직원에게 가는 메일은 본인이 알림 설정에 넣은 `@korail.com` 주소로만 가고, 내용은 "확인할 것이 있습니다" + 앱 주소
  (`config/api.yaml public_origin`)뿐이다. 메일은 요청을 붙잡지 않고 뒤에서 나간다 — 실패하면 한 번 다시 보내고, 기록
  (시각·종류·오류 종류)은 관리자 화면의 "메일 실패 기록"에 보인다. 보냈는지 알 수 없는 실패(기한 초과)는 다시 보내지 않는다.
  API 를 멈출 때 보내는 중인 메일은 5초까지 기다리고, 남은 것은 "보내기 전에 서버가 꺼졌습니다"로 기록에 남는다.
- 스위치·묶음 제한·하루 한 번 보내는 알림의 시각은 `config/notify.yaml`. 하루 한 번 할 일은 API 가 떠 있는 동안 돈다
  (launchd 등록 없음). 손으로 돌리기 `.venv/bin/rra notify run-daily` — **오늘 이미 돈 일은 건너뛴다**("오늘 이미
  돌았습니다"). 같은 알림·메일을 한 번 더 내보내도 될 때만 `--force`. 정기 백업 시간대(02:30~03:30)에는 돌지 않는다.
- 지금 등록된 하루 한 번 할 일은 **기한 알림**(`deadlines`, ADR 0096 — 기한 14·7·1·0일 전, 보낸 기록 `data/deadlines/sent/<날짜>.jsonl`,
  같은 날 한 번 — `--force` 를 줘도 이미 보낸 기한은 다시 보내지 않는다)과 **사진 보관함 정리**(`photo_sweep`, ADR 0154 —
  72시간 지난 보관함 사진과 지운 제안서의 사진 폴더. 알림은 없다) 둘이다. `rra notify status` 가 일마다 마지막 결과를 보인다.
- 알림 파일은 `data/notifications/`(700/600). `rra db backup` 이 사본 옆에 `<사본 이름>.notifications.tar.gz` 로 함께
  묶고 `rra db restore` 가 `<빈 폴더>/data/notifications/` 로 되살린다(알림함·알림 설정·메일 실패 기록·하루 일 기록).

### 기능 확장 A·B·C — 데이터 폴더·스위치·명령 (2026-12-21, ADR 0090~0106)

**데이터 폴더** (모두 700/600, 저장소 밖 — 커밋하지 않는다)

| 위치 | 무엇 | 백업 묶음 |
|---|---|---|
| `runs/<소유자>/_projects/<과제 id>.json` | 과제 폴더(ADR 0092) | `.runs.tar.gz` 에 함께 |
| `runs/<소유자>/_docs/<문서 id>/`(`doc.json`·`versions/`·`files/`) | 작업 문서 — 검토서·연구계획서·동향보고서·특허 문서·발표자료·홍보문 …, 올린 원본 파일 | `.runs.tar.gz` 에 함께 |
| `data/notifications/` | 알림함·알림 설정(사내 메일 주소)·메일 실패 기록·하루 일 상태(ADR 0093) | `.notifications.tar.gz` |
| `data/feedback/reports/` | 오류·건의 접수(ADR 0098). 같은 `data/feedback/` 의 선택 기록 `*.jsonl` 은 묶지 않는다 | `.feedback.tar.gz` |
| `data/deadlines/` | 기한 알림 보낸 기록(ADR 0096) | `.deadlines.tar.gz` |
| `data/shares/` | 공유 목록·의견(ADR 0103) | `.shares.tar.gz` |
| `data/templates/<서식 id>_original.hwpx` | 서식 10종의 양식 원본(ADR 0090, 미커밋). 없으면 항목 정리본 | 양식 원본은 `extras/` 로 |
| `data/auth/retired_test_owners.json` | 지운 시험 계정의 가명(사용 실적에서 계속 제외, ADR 0101) | `data/auth/` 는 백업 묶음 밖(따로 결정) |

**기능 스위치** — 기능마다 `config/<이름>.yaml` 의 `enabled`. 끄는 법: `enabled: false` → API 재시작(`launchctl kickstart -k gui/$(id -u)/com.rra.api`)
→ `curl -s http://127.0.0.1:8000/healthz` 의 `features` 에서 그 이름이 `false`. 꺼지면 그 경로는 404, 메뉴·과제 폴더 단추·패널이 숨는다.
정식 변경은 PR → `tools/deploy.sh`(추적 파일을 손으로 고친 채로는 배포 스크립트가 멈춘다 — `docs/pilot-guide.md` §6.4 그림 끄기와 같다).
기능을 끄면 그 기능의 확인 절차가 걸린 문서(지금은 과제 문서로 만든 연구과제 홍보문)도 잠긴다 — 과제 폴더에 "잠김"으로 보이고 "이 문서를 다루는 기능이 꺼져 있어 지금은 열 수 없습니다" 안내가 나온다. 다시 켜면 그대로 열린다(ADR 0108).

| 파일 | 기능 | 과제 폴더를 끄면 |
|---|---|---|
| `config/projects.yaml` | 과제 폴더·작업 문서(메뉴 "내 과제") — 끄면 메뉴가 "내 제안서"로 돌아온다 | — |
| `config/notify.yaml` · `config/admin.yaml` | 알림(종·알림 설정·메일·하루 일) · 관리자 화면 `/admin` | 그대로 산다 |
| `config/feasibility.yaml` | 제안서 검토(타당성 검토서·제출 전 자가 점검) | 함께 꺼진다 |
| `config/plans.yaml` | 연구계획서 이어 쓰기·평가 기준 자가 점검 | 함께 꺼진다 |
| `config/deadlines.yaml` | 기한 관리·기한 알림 | 함께 꺼진다 |
| `config/outcomes.yaml` | 예상 성과 추천 | 함께 꺼진다 |
| `config/feedback.yaml` | 오류·건의 | 그대로 산다 |
| `config/refine.yaml` | 문서 다듬기 | 함께 꺼진다 |
| `config/trends.yaml` | 연구동향보고서 | 함께 꺼진다 |
| `config/usage.yaml` | 사용 실적(관리자 탭) | 그대로 산다(작업 문서 칸만 빈칸) |
| `config/shares.yaml` | 공유와 의견 | 함께 꺼진다 |
| `config/patents.yaml` | 특허 문서 3종 | 함께 꺼진다 |
| `config/slides.yaml` | 보고회 발표자료(PPTX) | 함께 꺼진다 |
| `config/promo.yaml` | 성과 홍보문 | 함께 꺼진다 |

과제 폴더를 끄고 되돌릴 때: `config/projects.yaml enabled: false` → API 재시작 → `.venv/bin/rra projects migrate --revert`(앱이 만들고 손대지 않은
과제 파일만 지운다, 제안서는 그대로). 서식 등록에는 스위치가 없다(`config/forms/<id>.yaml` 이 곧 등록).

**새 명령**

```bash
.venv/bin/rra forms list [--json]                     # 서식 10종 — 번호·이름·개정일·항목 수·양식 원본 있음/없음("양식 원본 필요")·못 찾는 칸
.venv/bin/rra projects migrate --dry-run              # 과제에 달리지 않은 제안서 → 만들 과제 건수만 (파일은 읽기만)
.venv/bin/rra projects migrate                        # 실제로 만든다(다시 실행하면 0건). 목록을 볼 때도 저절로 된다
.venv/bin/rra projects migrate --revert               # 앱이 만들고 손대지 않은 과제 파일만 지운다
.venv/bin/rra notify status                           # 알림 켜짐·메일 설정 여부(빠진 항목 이름만)·하루 일 마지막 결과
.venv/bin/rra notify run-daily [--job deadlines] [--force]   # 하루 일 손으로 — 오늘 이미 돈 일은 건너뛴다
.venv/bin/rra auth staff mark-test-owner --run <제안서 번호>  # 이미 지운 시험 계정의 제안서를 사용 실적에서 빼기(출력은 결과 낱말만)
```

**새 의존성 python-pptx** (보고회 발표자료, ADR 0105) — `pyproject.toml` `render` 묶음(→ `server`)에 들어 있다. `tools/deploy.sh` 는
패키지를 설치하지 않으므로 새 의존성은 배포 **전에** 운영 `.venv` 에 직접 설치한다(`uv pip install -e ".[server]"`) — 2026-12-21 07:05 C단계 배포 때
python-pptx 1.0.2 와 그것이 쓰는 XlsxWriter 3.3.7 을 설치했다(라이선스 `docs/third-party-licenses.md` §3). 빠져 있으면 `tools/check_deps.py server` 가
배포를 멈춘다.

## 2. launchd 등록 (2종, 공개할 때 + 터널 1종)

| 파일 | 역할 | 일정 | 바인딩 |
|---|---|---|---|
| `com.rra.mlx.plist` | 로컬 LLM (`mlx_lm.server`, Qwen2.5-7B-Instruct-4bit) — 2026-10-28 부터 주 작성은 Argon, 로컬은 오류 섹션 대체·L2 로컬 2차 검토 | 상시 (KeepAlive) | 127.0.0.1:8080 |
| `com.rra.api.plist` | REST API (`rra api`) | 상시 (KeepAlive) | 127.0.0.1:8000 |
| `com.rra.backup.plist` | DB 사본 (`rra db backup --keep 7`, VACUUM INTO, 600) + 사진·run 폴더(과제·작업 문서 포함) 묶음 (ADR 0087) + 알림·기능 데이터 묶음 (ADR 0093·0102) | **지금은 등록하지 않는다**(ADR 0154, 5절). 등록하면 매일 03:30 | — |
| `com.rra.tunnel.plist` | *(이전 계획, 등록 안 함)* Cloudflare Tunnel (`cloudflared tunnel --config ~/.cloudflared/config.yml run rra`) — rra.ai-edu-lab.co.kr → 127.0.0.1:8000 | 상시 (KeepAlive), **Access 확인 뒤에만** | 아웃바운드만 (포트 열지 않음) |

```bash
cp deploy/launchd/com.rra.{mlx,api}.plist ~/Library/LaunchAgents/
for s in mlx api; do launchctl load -w ~/Library/LaunchAgents/com.rra.$s.plist; done
launchctl list | grep com.rra            # 2개가 보이면 등록됨 (PID 가 있으면 실행 중)
# 공개(시범)까지 했을 때만 — cloudflared 설치·login·create·route dns·Access 설정이 끝난 뒤 (docs/deploy-exposure.md §5.3·5.4)
cp deploy/launchd/com.rra.tunnel.plist ~/Library/LaunchAgents/ && launchctl load -w ~/Library/LaunchAgents/com.rra.tunnel.plist
```

순서: mlx → api (api 는 mlx 없이도 뜨지만 생성은 실패한다). 해제는 `launchctl unload -w …`.

**자료 적재는 예약하지 않는다 (2026-12-14, ADR 0073)** — 야간 적재(`com.rra.ingest`, 02:30)는 없앴다. `data/inbox/` 에 자료를
넣은 사람이 그때 한 번 돌린다(실행 중인 생성이 없을 때). 논문·특허·국가 과제는 실시간 검색으로 들어온다(ADR 0066).
```bash
cd ~/projects/research-proposal-app && .venv/bin/rra ingest --source alio,alio_summary,own_projects,own_docs --skip-unavailable --limit 5000
```
`--limit` 을 빼도 소스당 5000 이다(종전 기본 200 은 사내 과제 기록을 200건에서 잘랐다). 예전에 등록해 둔 서버에서는
`launchctl bootout gui/$(id -u)/com.rra.ingest && rm ~/Library/LaunchAgents/com.rra.ingest.plist` 로 지운다.

**맥 항상 켜짐 (`com.rra.awake.plist`, 시범 2026-10-28)** — `/usr/bin/caffeinate -dimsu` 를 상시 실행(RunAtLoad·KeepAlive)해
화면·유휴·디스크·시스템 잠자기를 막는다. 덮개를 닫으면(외부 모니터 없이) 그래도 잠들 수 있으니 덮개는 열어 둔다.
```bash
cp deploy/launchd/com.rra.awake.plist ~/Library/LaunchAgents/ && launchctl load -w ~/Library/LaunchAgents/com.rra.awake.plist
launchctl list | grep com.rra.awake          # PID 가 보이면 실행 중
pmset -g assertions | grep -i caffeinate     # PreventUserIdleSystemSleep·PreventSystemSleep 가 caffeinate 로 잡혀 있어야 한다
launchctl unload -w ~/Library/LaunchAgents/com.rra.awake.plist   # 끄기 (다시 잠들 수 있게)
```
Streamlit 화면(`rra ui`, 127.0.0.1:8501)은 시연 때만 손으로 띄운다.

**정기 보고서 예약 (`com.rra.periodical.plist`, ADR 0147·0153)** — `rra periodicals run-due` 를 매일 01:00 과 로그인할 때
부른다. 주간은 월요일, 월간은 달이 끝난 뒤 첫 수요일이 차례다. 할 차례가 없거나 스위치가 꺼져 있으면 바로 끝난다.
초안까지만 만든다 — 고르기·확인·확정은 사람이 한다. 순서:

1. 설정의 스위치(`config/periodicals.yaml` 의 `schedule.weekly.enabled`·`schedule.monthly.enabled`)가 든 판을 먼저 배포한다.
2. 이 맥의 시간대가 한국인지 본다: `date +%Z` 가 `KST`. launchd 는 이 맥의 시간대로 부른다.
3. 메일: `.venv/bin/rra notify status` 로 빠진 항목의 이름을 본다(위 "알림 메일"). 없어도 앱 안 알림은 간다.
4. 전에 등록한 것이 있으면 먼저 내리고(없으면 오류가 나도 된다) 새로 등록한다. `starts_on` 앞이면 로그에 "할 차례가 없습니다"
   한 줄만 남는다.
   ```bash
   cp deploy/launchd/com.rra.periodical.plist ~/Library/LaunchAgents/   # 경로의 계정을 다른 plist 처럼 맞춘다
   launchctl bootout gui/$(id -u)/com.rra.periodical
   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.rra.periodical.plist
   launchctl print gui/$(id -u)/com.rra.periodical | grep -A6 -i calendar     # Hour 1, Minute 0
   tail -1 ~/Library/Logs/rra-periodical.log
   ```
5. 다음 시각은 화면(관리자, `GET /v1/periodicals/schedule`)에 보인다.

- 01:00~03:30 에만 시작한다(`schedule.window`). 01:00 에 자고 있었으면 깨어날 때, 꺼져 있었으면 로그인할 때 불리지만 그
  시간이 아니면 시작하지 않고 차례도 쓰지 않는다 — 다음 날 01:00 에 한 번 한다. 백업·배포·제안서나 보고서 만들기가 돌면
  끝나기를 기다리다가, 03:30 이 지나면 역시 다음 날로 미룬다. `catch_up_days`(6일)를 넘기면 만들지 않고 화면에 보인다.
- 손으로 부르기: `.venv/bin/rra periodicals run-due` — 같은 시간 규칙을 따른다. 아무 때나 만들려면 화면의 단추를 쓴다. 실패했어도
  해 본 차례는 다시 하지 않는다. 까닭과 든 비용은 화면에 보인다.
- 멈추기: 설정의 스위치를 끈다. 등록까지 지우려면 `launchctl bootout gui/$(id -u)/com.rra.periodical` 뒤 그 파일을 지운다.
- 시각을 바꾸면 plist 와 설정(`at`·`window`)을 함께 고친다(시험이 어긋남을 막는다).
- 도는 동안 `rra runs active` 가 1건으로 세므로 `tools/deploy.sh --wait` 가 기다린다. 다만 그 앞의 `git pull` 은 기다리지
  않으니 01:00~04:30 에는 배포하지 않는 편이 낫다.
- `PLAYWRIGHT_BROWSERS_PATH` 는 쪽 넘침을 재는 크로미움의 폴더다. 없거나 비어 있으면 초안은 만들어지지만 넘침을 재지 못했다는
  안내가 남는다.

**야간 평가 L1 (`com.rra.eval.plist`, ADR 0058, 2026-11-09) — 보류(설치하지 않는다, 2026-11-09 밤 방침: 평가는 하지 않고 문제가 생기면 그때 고친다. 필요 시 아래 절차로 재개)** — 매일 04:30(정기 백업 시각 03:30 뒤) 자동 생성 문제를 돌려
`eval/results/<날짜>-l1-nightly.json`(수치만)을 남긴다. `tools/with_heavy_lock.py` 를 거치므로 적재·재색인과 겹치지 않고,
Gemini 는 `config/eval.yaml daily_llm_calls`(150) 안에서만 — 카운터는 운영 예산(`llm.yaml budget`, 600)과 다른 파일이다.
통합 전에는 `python -m rra.entrypoints.cli_eval`, 통합 뒤에는 `rra eval run --suite l1` 과 같다. 절차·봉인 묶음 규칙은 `docs/eval-protocol.md`.
```bash
cp deploy/launchd/com.rra.eval.plist ~/Library/LaunchAgents/ && launchctl load -w ~/Library/LaunchAgents/com.rra.eval.plist
launchctl list | grep com.rra.eval          # 등록 확인
tail -n 20 ~/Library/Logs/rra-eval.log      # 다음 날 아침 결과 한 줄·저장 경로
launchctl unload -w ~/Library/LaunchAgents/com.rra.eval.plist   # 끄기
```

**운영 점검 (`com.rra.opscheck.plist`, 2026-11-09, 계약 `docs/contracts/healthz-status.md`, ADR 0062)** — 5분마다
`rra ops check` 가 `tailscale status --json`·`tailscale funnel status`·로컬 모델 `GET /v1/models`(5초) 를 보고
`data/cache/ops_status.json`(600) 에 열거값·시각만 적는다. `/healthz` 는 이 파일만 읽어 `tunnel: ok|down|unknown`·
`llm.local: ok|unavailable|unknown` 을 낸다(명령 실행 없음, 15분 넘은 기록은 unknown). 관리자 화면 위 띠가 down·unavailable 을
알린다. 읽기만 한다 — serve/funnel 설정·서비스를 바꾸는 명령은 없다. `tailscale` 명령 경로는 `config/api.yaml ops.tailscale_bin`.
```bash
cp deploy/launchd/com.rra.opscheck.plist ~/Library/LaunchAgents/ && launchctl load -w ~/Library/LaunchAgents/com.rra.opscheck.plist
launchctl list | grep com.rra.opscheck               # 5분마다 뜨는 작업이라 PID 는 보통 없음(마지막 종료 코드 0 이면 정상)
.venv/bin/rra ops check                              # 수동 1회 → "tunnel=ok llm_local=ok"
curl -s http://127.0.0.1:8000/healthz | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("tunnel"), d.get("llm",{}).get("local"))'
tail -n 20 ~/Library/Logs/rra-opscheck.log
launchctl unload -w ~/Library/LaunchAgents/com.rra.opscheck.plist   # 해제 → /healthz 는 15분 뒤 unknown
```
`rra llm-check` 는 2026-11-09 부터 재시도 없이 읽기 제한 1회(`--timeout`, 기본 로컬 120초·Argon 은 `llm.yaml timeout.read`)만
기다리고, 무응답이면 `llm.local = unavailable` 을 적고 사유 한 줄로 끝난다(2026-11-03 멈춤 재발 방지). 로컬 서버의 첫 요청(모델 적재)은
`llm.yaml timeout.first_request`(300초) 이상 기다린다.

## 3. 점검 명령

```bash
curl -s http://127.0.0.1:8080/v1/models | head -c 200      # mlx 서버 — Qwen 이 목록에 있어야 한다
.venv/bin/rra llm-check --stage compose                      # 로컬 모델 왕복 + served_model 확인
.venv/bin/rra llm-check --provider gemini                    # Argon 왕복 (키 있을 때)
curl -s http://127.0.0.1:8000/healthz                        # {"status":"ok"} — 인증 없이
curl -s -H "X-RRA-Token: $RRA_API_TOKEN" -H 'content-type: application/json' \
     -d '{"current_state":"…","root_cause":"…","limitation":"…","goal":"…"}' \
     http://127.0.0.1:8000/v1/precheck                      # 유사과제 알림
.venv/bin/rra sources check                                  # ScienceON·NTIS·KIPRIS 키 유무(값 없음)·왕복·record_tag 진단
.venv/bin/rra ingest --source own_projects,own_docs --skip-unavailable   # 적재는 손으로 (예약 없음, 기본 소스당 5000)
.venv/bin/rra runs purge --dry-run                            # 만료 run (security.yaml retention_days, 180일)
tail -n 50 ~/Library/Logs/rra-{mlx,api}.err.log
/Applications/Tailscale.app/Contents/MacOS/Tailscale funnel status   # 443 에 "(Funnel on)" — 공개 경로 확인은 이 맥 밖에서(pilot-guide §1.5)
# (이전 계획) curl -sI https://rra.ai-edu-lab.co.kr | head -3   # Cloudflare 터널 기동 뒤: 302 → cloudflareaccess.com
```

## 4. REST API 요약 (`rra api`)

인증: 모든 `/v1/*` 에 `X-RRA-Token: <토큰>` 또는 `Authorization: Bearer <토큰>`(401, 관리 토큰), 세션 쿠키 + CSRF 는 프론트엔드용
(`POST /v1/session {kind: token|staff|guest}`, 2026-10-28~ 직원 사번·공용 계정, ADR 0026).
본문 상한 `security.yaml input_limits.api_max_body_bytes`(기본 64KB, 초과 413). 오류는 problem+json.
응답 헤더: `Content-Security-Policy: default-src 'none'`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`,
`X-Content-Type-Options: nosniff`, `Cache-Control: no-store`. CORS 없음.

| 엔드포인트 | 설명 |
|---|---|
| `POST /v1/precheck` · `POST /v1/precheck/differentiate` | 유사과제 알림 · 차별화 제안 (기능 1·2) |
| `GET/POST /v1/search` | 하이브리드 검색 (청크 `trust: untrusted`, `similarity`) |
| `GET /v1/sources/status` | 자료원별 적재 건수·최근 적재일 |
| `POST /v1/runs` → 202, `GET /v1/runs`, `GET /v1/runs/{id}`, `GET …/events`(SSE), `POST …/resume` | 생성·조회·재개 |
| `GET …/draft`, `GET …/versions`, `POST …/revert`, `POST …/edits`, `POST …/confirm` | 초안·버전·편집·확정 |
| `POST/GET …/review` | Argon 검토 (점수·의견·전송 범위) |
| `GET …/render-check`, `POST …/finalize`, `POST …/reopen` | 렌더 전 점검 · 최종 마무리(HWPX) · 다시 열기 |
| *(아래는 2026-10-27~29 추가 — 2026-10-29 16:06 기준 전체 71 경로)* | |
| `GET/POST/DELETE /v1/session` | 로그인(직원 사번·공용 계정·관리 토큰)·상태·로그아웃 |
| `POST /v1/ideas/structure`·`/structure/merge` | ① 간편 입력 → 네 칸·보완 질문 답 합치기 |
| `POST /v1/ideas/policy-suggestions` | ① 정책 근거 추천 — 응답 `rank`(1 = 팝업 미리 체크), 요청 `exclude_doc_ids`(다시 받기), LLM 없음, 자동 삽입 없음(ADR 0052) |
| `POST /v1/ideas/policy-cards`(`/polish`), `POST …/runs/{id}/policy-cards`(`/polish`), `POST …/runs/{id}/policy-choice` | ③ 정책적 중요도 작성안·다듬기, ④ 고른 안·직접 입력 → 새 버전 |
| `POST /v1/precheck?stage=rule` → `/precheck/judgment`·`/choices`·`/recommendations`(`/more`·`/{id}/apply`)·`/comparison`·`/brief`·`/clarify`·`/ntis-outcomes`·`/plan/polish` | ② 표 먼저 → AI 판정·선택·과제안·비교표·브리핑·보강 질문(ADR 0039) |
| `GET /v1/search/docs` | 위쪽 통합 검색·자료 검색(문서 단위, 공용 계정 internal 제외, ADR 0050) |
| `GET …/sections-progress`, `GET/POST …/figures`(`/techniques`·`/{fid}`·`/{fid}/image`) | 섹션 진행, 그림(백그라운드 작업·확인·말로 고치기, ADR 0029·0045) |
| `POST …/sections/{key}/rewrite`(`/apply`), `GET/POST …/sections/{key}/questions`·`answers`, `GET …/changes` | ④ AI 다시 쓰기·보완 질문·변경 n건(ADR 0037) |
| `GET …/local-review`, `POST …/local-review/{sid}/apply`·`dismiss`·`retry` | L2 로컬 2차 검토 제안 [반영]/[무시](ADR 0040) |
| `POST/GET …/final-review`(`/cancel`), `GET …/submit-check`, `POST …/evidence-decisions`(`/bulk-approve`), `GET …/sentences/{sid}/evidence` | ⑤ 최종 검토·⑥ 제출 전 점검·근거 판단 |
| `GET …/request`, `POST …/request/preview`, `POST …/regenerate` | 입력 변경 → 관련 섹션만·전체 다시 쓰기(ADR 0035) |
| `GET …/usage`, `POST …/feedback` | 사용 기록·만족도(개인정보 없음) |
| *(2026-12-19~21 기능 확장 — 경로 목록은 `docs/openapi.json`)* | |
| `/v1/projects…`·`/v1/docs…`(`PUT` 은 `base_version` 필수)·`/v1/forms`·`GET /v1/runs/{id}/project` | 과제 폴더·작업 문서·서식 구조(ADR 0092) |
| `/v1/notifications…`, `/v1/admin/…`(관리자 토큰만) | 알림함·알림 설정, 관리자 화면(알림·설정·오류·건의·사용 실적, ADR 0093·0098·0101) |
| `/v1/feasibility`·`/v1/plans`·`/v1/deadlines`·`/v1/outcomes`·`/v1/feedback`·`/v1/refine`·`/v1/trends`·`/v1/shares`·`/v1/patents`·`/v1/slides`·`/v1/promo` | 기능별 경로(ADR 0094~0106). AI·실시간 검색을 부르는 POST 는 경로에 `/ai/` 구간 — 공용 계정 하루 AI 호출 수에 세어진다. 올리기는 `…/files`(본문 20 MB) |

전체 스키마: `docs/openapi.json` (`rra api schema`).

## 4.5 재배포 (시범 기간, 2026-10-28)

main 을 운영 API 에 반영하는 명령은 `tools/deploy.sh` 하나다 — main 최신 확인 → web 빌드(바뀐 경우) → 생성 중 run 확인
(`rra runs active`, `--wait`/`--force`) → `data/deploy/version.json` → `launchctl kickstart -k gui/$(id -u)/com.rra.api` →
healthz·로그인 화면·외부 주소 확인 → `docs/history/deploys/` 기록. 규칙(자동 재시작 금지, 반영 대기 목록, 보안·접속 오류는 즉시)은
`docs/pilot-guide.md` §6.3. 화면 하단과 `/healthz` 의 `version` 이 배포된 커밋을 보여 준다.

**배포 직전 백업** (ADR 0154) — `tools/deploy.sh` 는 백업하지 않는다. 배포하기 바로 전에 한 번 한다. 최근 5벌만 남고 더 오래된 것은 지워진다.
```bash
cd ~/projects/research-proposal-app && .venv/bin/rra db backup --out data/backups-predeploy --keep 5
```

**되돌리기** (ADR 0126) — `tools/rollback.sh [<커밋>] [--dry-run] [--wait [--wait-max 초]] [--force] [--no-external]`. 커밋을 적지 않으면 직전에
배포했던 버전. 작업 트리 전체를 그 커밋으로 바꿔 코드·`config/`·프롬프트·화면이 함께 되돌아가고, 재시작하기 전에 그 버전의 코드가 그 버전의 설정으로
실제로 뜨는지 시험한다. 실패하면 원래 버전으로 돌아간다. launchd 가 이 저장소의 `config/` 가 아닌 폴더(`RRA_CONFIG_DIR`)를 쓰면 시작하지 않는다.
쓰는 법·주의는 `docs/pilot-guide.md` §6.3 끝. 두 스크립트가 함께 쓰는 함수는 `tools/deploy_lib.sh`.

**새 의존성이 든 배포** — `tools/deploy.sh` 는 패키지를 설치하지 않는다. 대신 재시작 전에 `tools/check_deps.py server` 로
pyproject `server` 묶음이 운영 `.venv` 에 다 있는지 보고, 빠졌거나 버전이 낮으면 멈추고 설치 명령을 알린다. 그때는
```bash
cd ~/projects/research-proposal-app && uv pip install -e ".[server]" && tools/deploy.sh --wait
```
운영에 새 패키지를 들이는 PR 은 `server` 묶음(또는 거기 든 묶음)에 더한다 — 2026-12-15 현황 사진의 `pillow-heif` 를 손으로 깐 뒤 생긴 규칙.
2026-12-21 C단계의 python-pptx(발표자료, `render` 묶음)도 같다 — 07:05 배포 전에 운영 `.venv` 에 설치했다(§1 "새 의존성 python-pptx").
배포 뒤 외부 주소에서 임시 사번으로 확인할 때는 `rra auth staff add --test` 로 등록하고 끝나면 `rra auth staff remove` 로 지운다 —
그 세션의 선택 기록·과제안 측정 줄은 `test: true` 로 남아 `rra feedback stats` 집계에서 빠진다(ADR 0056 2026-11-04 덧붙임).

## 5. 보존·백업·재색인 (보안 I)

- `rra runs purge` 는 만료 run 을 지운다(주 1회 launchd 로 돌려도 된다 — 아직 plist 없음).
- **자동 백업은 하지 않는다 (2026-12-31, ADR 0154).** 남는 백업은 배포 직전 백업(`data/backups-predeploy`, 최근 5벌)뿐이다. `tools/rollback.sh` 는 되돌리기 전에
  스스로 같은 폴더에 백업한다. **되살릴 수 있는 것은 그 백업을 만든 때까지다 — 배포와 배포 사이에 생기거나 고친 자료는 백업이 없다.** 같은 디스크에 있으므로
  디스크가 고장 나면 그것도 잃는다. `data/backups` 의 옛 새벽 백업은 소유자가 말할 때까지 지우지 않는다. 앱도 배포도 그 폴더를 건드리지 않는다.
- **자동 백업을 다시 켜기** — 스위치와 launchd 등록 두 가지다. 하나만 하면 안 된다(스위치만 켜면 앱이 날마다 "정기 백업이 빠졌습니다"를 알리며 대신 백업하고,
  등록만 하면 빠져도 알리지 않는다). 순서:
  1. `data/backups` 의 옛 백업을 남겨야 하면 먼저 다른 폴더로 옮긴다 — 다시 켠 백업은 `--keep 7` 이라 7벌을 넘는 옛 사본을 지운다.
  2. `config/backup.yaml` 의 `enabled` 를 `true` 로 바꾸는 PR 을 합치고 배포한다. 백업 알림과 주간 사진 점검의 백업 쪽도 이 스위치로 함께 켜진다.
     앱이 뜨면 바로 백업을 한 번 하고, 꺼 둔 날들을 "빠진 날"로 한 번 알린다(정상이다).
  3. 같은 날 launchd 에 등록한다(plist 의 계정 경로를 다른 plist 처럼 이 맥에 맞춘다). `run_at`·`keep`·`folder` 는 `config/backup.yaml` 과 같아야 한다.
     ```bash
     cp deploy/launchd/com.rra.backup.plist ~/Library/LaunchAgents/
     launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.rra.backup.plist
     launchctl list | grep com.rra.backup
     ```
  4. 다음 날 `data/backups` 에 03:30 의 사본이 있는지 본다. 다시 끌 때는 스위치를 `false` 로 배포하고
     `launchctl bootout gui/$(id -u)/com.rra.backup` 뒤 `~/Library/LaunchAgents/com.rra.backup.plist` 를 지운다.
- `rra db backup --out <폴더> --keep <벌 수>` 는 `rra-YYYYMMDD-HHMMSS.sqlite` 사본을 만들고 그 폴더에 적은 벌 수만 남긴다
  (`tests/deploy/test_launchd_plists.py` 가 plist 의 `--keep 7` 과 회전을 함께 검사한다). 사본 옆에 같은 이름으로
  양식 원본·사진 목록(`.photos.json`, 사진은 창고 `photos/`)·run 폴더 묶음(`.runs.tar.gz`, ADR 0087 — 락·임시 파일 제외)·알림 폴더 묶음(`.notifications.tar.gz`, ADR 0093)·기능 데이터 묶음(`.feedback.tar.gz` = 오류·건의 접수 `data/feedback/reports/` — 같은 폴더의 선택 기록 `*.jsonl` 은 넣지 않는다, `.deadlines.tar.gz` = 기한 알림 보낸 기록 `data/deadlines/`, ADR 0102, `.shares.tar.gz` = 공유 목록·의견 `data/shares/`, ADR 0103 — #243)이 붙고 사본과 함께 지워진다. 폴더가 없으면 빈 묶음이다. `data/auth/` 는 아직 묶지 않는다(비밀 키와 함께 다뤄야 해서 따로 결정).
- 빠진 정기 백업(ADR 0129) — **자동 백업을 켰을 때만**: 맥이 꺼져 있던 시각의 예약은 다시 돌지 않는다. 앱이 뜨면 바로, 그 뒤 30분마다 살펴보고 빠졌으면 같은 백업을 한 번 한 뒤
  관리자 알림을 보낸다(`config/backup.yaml` — 정기 시각·보관 수는 `com.rra.backup.plist` 와 같아야 한다). 같은 폴더의 백업은 한 번에 하나만 돈다.
  "사본이 온전하지 않습니다" 알림은 DB 가 손상됐다는 뜻이다 — 온전한 옛 사본은 지워지지 않으니 자료를 점검한다. "다른 백업이 끝나지 않고 있습니다"
  는 멈춘 `rra db backup` 프로세스를 사람이 확인하라는 뜻이다(앱은 끝내지 않는다).
- 주간 사진 점검(ADR 0144): 일요일 새벽(04:30~07:00)에 원본과 백업의 사진을 처음 저장한 기록과 견주어 다르면 관리자에게 알린다. 고치지 않는다.
  자동 백업이 꺼져 있으면 원본과 처음 기록만 견주고 백업 폴더는 보지 않는다(ADR 0154)
  (`config/photo_audit.yaml`, 상태 `data/photo_audit/state.json`). 마지막 점검은 관리자 화면 알림 탭에 있다.
- 되살리기(ADR 0087): `rra db restore --from data/backups-predeploy/rra-YYYYMMDD-HHMMSS.sqlite --to <빈 폴더>` — 운영 데이터는 건드리지 않고
  `<빈 폴더>/data/rra.sqlite`·`data/photos/`·`data/notifications/`·`data/feedback/reports/`·`data/deadlines/`·`data/shares/`·`runs/`(과제 `_projects/`·작업 문서 `_docs/` 포함)·`extras/`(양식 원본 등)로 푼다. 출력의 표·행 수, run 폴더·파일 수, 사진 장수를 확인하고
  (사진이 창고에 없으면 종료 코드 1), `RRA_DATA_DIR=<빈 폴더>/data RRA_RUNS_DIR=<빈 폴더>/runs` 로 띄워 본다. 운영으로 되돌릴 때는 API 를
  멈추고(`launchctl unload`) 기존 `data/rra.sqlite`·`runs/`·`data/photos/`·`data/notifications/`·`data/feedback/reports/`·`data/deadlines/`·`data/shares/` 를 옆으로 옮긴 뒤 복원본을 그 자리로 옮기고, `extras/` 의
  양식 원본은 `data/templates/` 로 옮긴다.
- 임베딩 모델을 바꾸면 기동 때 `db.embedding_model_mismatch` 경고 → `rra reindex`.

## 6. 외부 공개

**현재(2026-10-28~)**: Tailscale Funnel `https://rra.taile5afcf.ts.net` → 127.0.0.1:8000 → 앱 로그인. `config/api.yaml public_origin` 이 이 주소,
Funnel 뒤 접속자 IP 는 127.0.0.1 peer 일 때만 `X-Forwarded-For` 맨 오른쪽(`trust_forwarded_from_loopback`, #79). `com.rra.awake`(caffeinate)로
맥이 잠들지 않게 한다. 확인·장애 대처는 `docs/pilot-guide.md` §1.5, 결정은 ADR 0047.

**이전 계획 (Cloudflare Tunnel + Access, 2026-10-27 — 띄우지 않음)**

- 공개 주소 `https://rra.ai-edu-lab.co.kr` → Cloudflare Access(이메일 일회용 코드) → 터널 → 127.0.0.1:8000 → 앱 로그인(토큰). 이중 인증.
- 앱 설정은 `config/api.yaml`(`public_origin`, `trust_cf_connecting_ip`) — 비밀 아님. `.env` 는 그대로.
- 터널 설정 초안 `deploy/cloudflared/config.example.yml`, 상시 실행 `deploy/launchd/com.rra.tunnel.plist`. 절차·막힌 점(DNS 가 Gabia,
  cloudflared 미설치)·Access 확인·Tailscale 대체 경로는 `docs/deploy-exposure.md` §5.
