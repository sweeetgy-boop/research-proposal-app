# ADR 0113 — 제안서 HWPX 읽기에도 격리 자식 동시 실행 상한: 차례 기다리기는 한 곳에 (2026-12-24, fix/proposal-read-cap)

## 맥락
보고서 한글 파일 올리기(ADR 0110)는 격리 자식 파서를 동시에 2개까지만 띄우고, 넘는 올리기는 20초까지 차례를 기다리다 503 을
준다. 같은 길(격리 자식 `adapters/sources/_sandbox.run_parser`)로 파일을 여는 **제안서 HWPX 읽기**
(`adapters/parsing/proposal_hwpx.SandboxProposalReader` — 유스케이스 `ReadProposalHwpx`)에는 상한이 없었다. 쓰는 곳은 둘이다:
타당성 검토서 올리기(`POST /v1/feasibility/files`)와 문서 다듬기 올리기(`POST /v1/refine/files`). 올리기 요청이 몰리면 요청 수만큼
자식(자식 하나에 시간 30초·메모리 512 MB 상한)이 한꺼번에 뜬다.

소유자 요구: 타당성 검토서와 문서 다듬기의 파일 읽기에도 **보고서 올리기와 같은 동시 실행 상한**을 둘 것.

## 선택지
1. 보고서 어댑터의 세마포어 코드를 제안서 어댑터에 베낀다 — 같은 규칙이 두 곳에서 따로 바뀐다.
2. 세 기능을 묶는 공용 상한 하나 — 설정이 세 파일에 흩어지고 조립 공용 파일을 고쳐야 하며, 한 기능의 몰림이 다른 기능을 막는다.
3. **차례 기다리기를 작은 도우미 하나로 빼고, 읽기 객체마다 문 하나**(기능마다 설정 따로). ← 채택

## 결정
### 도우미 `adapters/parsing/_gate.py` — `ParseGate(max_parallel, queue_wait_sec)`
```python
gate = ParseGate(max_parallel=2, queue_wait_sec=20.0)
try:
    async with gate.slot():        # 자리가 날 때까지 기다린다 (온 차례대로)
        out = await run_parser(…)
except GateBusy:                   # queue_wait_sec 안에 차례가 오지 않았다
    raise …Unreadable("busy")      # 어댑터가 자기 포트의 오류로 바꾼다
```
- 표준 라이브러리만 쓴다(`asyncio.Semaphore`·`asyncio.wait_for`). 다른 `rra` 모듈을 import 하지 않는다 — 계약 "report file reader
  never calls AI, HTTP or the stores" 가 그대로 지켜진다.
- 자리는 `async with` 를 나갈 때 꼭 반납한다(정상 끝·예외·취소). `GateBusy` 는 **차례를 기다리다** 시간을 넘긴 것만이다 — 자리를 받은
  뒤의 시간 상한은 자식의 것이고, 안쪽 작업이 낸 `TimeoutError` 는 그대로 올라간다.
- **취소**: 기다리는 중에 작업이 취소되면 자리를 차지하지 않고 빠지고 뒤에서 기다리던 읽기가 차례를 받는다. 자리가 막 넘어온 순간에
  취소돼도 자리가 새지 않는다(파이썬 3.12 `Semaphore.acquire` 가 받은 자리를 되돌린다 — 시험으로 고정). 읽는 중에 취소되면 자리를 반납한다.
- **이벤트 루프**: 세마포어를 루프마다 하나씩 둔다(닫힌 루프의 것은 새 루프가 올 때 치운다). `asyncio.Semaphore` 는 처음 기다릴 때 그
  루프에 묶여, 같은 객체를 다른 루프에서 기다리면 `RuntimeError`(bound to a different event loop)가 난다. 읽기 객체는 조립 때 한 번
  만들어 오래 쓰므로 도우미에서 막았다. API 프로세스는 루프가 하나라 상한은 프로세스 전체에 걸린다.
- 범위 밖 값(`max_parallel < 1`·정수 아님, `queue_wait_sec ≤ 0`)은 만들 때 `ValueError`.

### 어댑터
- `SandboxProposalReader(spec, limits, *, max_parallel=2, queue_wait_sec=20.0)` — 자식을 띄우는 구간(임시 파일 → `run_parser`)만 자리를
  쥔다. 글줄을 항목으로 옮기는 일(부모 프로세스의 순수 규칙)은 자리 밖이다. 차례가 오지 않으면 `ProposalUnreadable("busy")`.
- `SandboxReportReader` — 자기 세마포어 대신 같은 도우미를 쓴다. 인자·기본값·오류 코드(`ReportUnreadable("busy")`)는 그대로다.
- 유스케이스(`ReadProposalHwpx`)가 자식보다 먼저 보는 것(빈 파일·크기·zip 머리)은 차례를 기다리지 않는다 — 자리가 꽉 차 있어도 파일
  탓은 바로 422 다.

### 포트·REST
- `ProposalUnreadable` 의 코드에 `busy` 한 갈래를 더했다(`READ_CODES`). 파일 탓이 아니므로 진입점은 422 가 아니라 **503** 으로 답한다.
- `POST /v1/feasibility/files`·`POST /v1/refine/files`: `busy` → 503 "지금 올리는 파일이 많습니다. 잠시 뒤 다시 올려 주십시오."
  (보고서 올리기와 같은 문구). 문서는 만들지 않는다. 권한·과제 확인은 종전대로 읽기보다 앞이다.
- 웹: 두 화면 모두 올리기 오류를 `ProblemBanner` 로 보이고 있어 화면 코드는 고치지 않았다 — 머리말 "잠시 사용할 수 없습니다" + 위 문구.
  저절로 다시 보내지 않는다(시험으로 확인).

### 설정 — 기능마다 따로
`config/feasibility.yaml`·`config/refine.yaml` 에 `max_parallel: 2`·`queue_wait_sec: 20`(reports.yaml 과 같은 값·같은 말). 설정 모델
(`FeasibilitySettings`·`RefineSettings`)의 범위도 보고서와 같다 — `max_parallel` 1~16, `queue_wait_sec` 0 초과~120. 범위 밖 값은 앱을
조립할 때 멈춘다.

### 상한의 범위
- 상한은 **읽기 객체 하나**에 걸린다. 한 기능 안에서 읽기 객체는 하나다 — `compose_ext/feasibility.py`·`refine.py`·`reports.py` 의
  `build(parts)` 가 앱을 조립할 때 한 번 만들어 서비스에 넣고, 요청은 그 객체를 나눠 쓴다(타당성 검토서의 화면용 입구와 작업 문서의 입구는
  같은 객체다). 제안서 HWPX 를 읽는 자리는 두 기능의 올리기뿐이다(자가 점검·검토는 올린 파일을 다시 읽지 않는다).
- 세 기능을 묶는 공용 상한은 두지 않는다. **최악의 경우 동시에 뜨는 격리 자식 수 = 세 값의 합(기본 2 + 2 + 2 = 6)**, 자식 하나는 시간
  30초(보고서는 `parse_timeout_sec`)·메모리 512 MB 상한이다. 한 사람이 기다리는 최악은 차례 20초 + 읽기 30초.
- 보고서의 바탕(빈 양식) 읽기도 종전대로 같은 문을 지난다(바탕 → 본문 순서로 한 번에 하나씩 쥔다 — 겹쳐 쥐지 않으므로 `max_parallel: 1`
  에서도 막히지 않는다).

## 보고서 읽기에서 바뀐 것
동작은 그대로다(보고서 쪽 기존 시험을 고치지 않고 통과). 달라진 것은 하나 — 자리가 찬 적이 있는 읽기 객체를 **다른 이벤트 루프**에서
다시 기다리게 하면 종전에는 `RuntimeError` 였고 이제는 그 루프의 자리로 기다린다. 운영(루프 하나)에서는 나타나지 않던 경우다.

## 되돌리기
- 저장 꼴은 바뀌지 않는다(새 문서 종류·새 내용 칸·새 저장 규칙·새 파일 없음) — 되돌리기 표식(`meta.needs`)이 필요 없다.
- 상한을 사실상 없애려면 두 설정의 `max_parallel` 을 16 으로(상한 값) — API 재시작.
- **설정 칸**: 기능 설정 읽기(`config_loader.feature_config`)는 모르는 키를 거절한다. 직전 버전 코드가 새 칸(`max_parallel`·
  `queue_wait_sec`)이 든 `feasibility.yaml`·`refine.yaml` 을 읽으면 **API 가 뜨지 않는다**(직전 운영 버전의 설정 모델에 새 설정
  파일을 읽혀 확인 — "모르는 키" `ValueError`). 설정 파일은 저장소의 `config/` 에 있고(launchd 등록 정보 본보기의 `RRA_CONFIG_DIR` 도
  저장소의 `config`), 되돌리기 절차는 main 을 되돌리는 PR 을 합쳐 같은 절차로 배포하는 것이라(`docs/pilot-guide.md` §6.3) 코드와 설정이
  같은 커밋으로 함께 되돌아간다 — 보통은 문제가 없다. 저장소 밖에 설정 사본을 두고 쓰는 경우, 또는 코드만 옛 것으로 바꾸는 경우에만
  되돌릴 때 두 파일에서 그 두 줄을 지운다.

## 확인한 것·못 한 것
- 도우미: 동시에 도는 수(가짜 작업으로 셈)·온 차례대로·기다림 상한 → `GateBusy`·취소(기다리는 중, 자리가 넘어온 순간, 읽는 중)·예외·
  여러 이벤트 루프·범위 밖 값.
- 어댑터: 느린 가짜 자식 3개 동시에 → 2개만 뜨고 셋째는 `busy`(자식을 띄우지 않음), 거절된 파일·취소 뒤 자리 반납, 제안서·보고서 읽기가
  같은 결과, 실제 자식 프로세스로 한 줄 서기.
- REST: 두 기능 각각 — 자리가 찬 상태에서 503 + 문구(내부 낱말 없음, 문서 0건), 자리가 나면 201, 두 기능의 상한이 서로 따로, 설정 값이
  읽기 객체에 닿음, 범위 밖 설정은 조립에서 멈춤.
- **못 한 것**: 실제 서버에서 브라우저가 올리기를 끊었을 때 그 요청의 작업이 취소되는지는 이 변경의 범위 밖이다 — 두 올리기 경로는
  (보고서 올리기와 같이) 끊김을 보고 작업을 멈추는 장치(`cancel_on_disconnect`)를 쓰지 않는다. 취소되지 않으면 끊긴 요청은 차례 상한까지
  줄에 남았다가 503 으로 끝나거나, 자리를 받아 끝까지 읽고 문서를 만든다(종전에도 끊긴 올리기는 끝까지 읽혔다). 도우미는 작업이
  취소되면 자리를 남기지 않는다는 것까지만 보증한다.
- 운영 기계에서 자식 6개가 함께 떴을 때의 실제 부하는 재지 않았다.
