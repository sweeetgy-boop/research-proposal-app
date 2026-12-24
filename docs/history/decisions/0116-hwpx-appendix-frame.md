# ADR 0116 — 별첨 틀: 제안서 한글 파일 끝에 표를 붙이는 공용 자리 (2026-12-24, feat/hwpx-appendix)

## 맥락
소유자 요구(H단계): 제안서에 "예상 연구비(안)"을 넣고 별첨 "연구개발비 산출내역(안)"을 **제안서 HWPX 뒤에 붙이고, 넣을지 뺄지
고를 수 있게**. 연구비의 계산·저장·화면은 기능 `budget`(ADR 0115)이 만든다. 이 ADR 은 그 기능이 올라설 **틀**만 정한다 — 연구비를
모르는 공용 자리 다섯:

1. 중립 별첨 모델(제목·머리글·주석·표)
2. 제안서 HWPX 끝에 새 쪽으로 테두리 표를 붙이는 어댑터
3. RunManager 의 별첨 훅(마무리 두 갈래 + 다시 만들기)
4. 제안서 요청의 양식 칸 `budget` 만 바꾸는 좁은 메서드 `RunManager.set_budget`
5. 웹 ⑥ 최종 마무리 화면의 패널 자리 `finalize`

지금까지 제안서 HWPX 에 테두리 표를 새로 그리는 공용 코드는 없었다(그림·사진 별첨은 그림과 테두리 없는 표뿐).

## 선택지
1. 렌더러(`adapters/rendering/hwpx.py`)에 "연구비 표" 를 직접 넣는다 — 렌더러가 기능을 알게 되고, 양식 채움·생성 두 모드의 본문
   처리(자리표시자·서식 점검·쪽 채우기·굵은 글씨)와 얽힌다.
2. python-hwpx 로 문서를 열어 표를 더하고 다시 저장한다(그림 넣기와 같은 길) — 라이브러리가 섹션 전체를 다시 직렬화한다. 설치된 버전
   (잠금 6.8 · 개발 6.12 · CI 최신 7.x)에 따라 결과·저장 검사가 달라질 수 있다.
3. **렌더가 끝난 바이트 뒤에, 섹션 끝 태그 앞에 XML 조각을 끼워 넣는 별도 어댑터** + 중립 모델 + RunManager 훅. ← 채택

3 을 고른 까닭: 본문이 바뀌지 않음을 구조로 보장할 수 있다(앞부분은 문자열 그대로), 라이브러리 버전과 무관하다, 렌더러·서식 점검·
쪽 채우기·굵은 글씨 코드를 한 줄도 고치지 않는다.

## 결정

### 1. 모델 — `domain/models/appendix.py`
```python
Appendix(
    title="…",                       # 문서에는 "별첨  <제목>", 여럿이면 "별첨 n  <제목>"
    blocks=[
        Heading(text="가. …", level=1),            # level 1|2
        Table(
            caption="(단위 : 천원)",                 # 표 바로 위 오른쪽 작은 글 (없어도 된다)
            columns=[Column(title="…", width_mm=30), Column(title="…", weight=2, align="right")],
            header_rows=1,                           # 1|2
            rows=[["…", "…"], …],
            merges=[(r0, c0, r1, c1)],               # 격자 좌표, 끝 포함
        ),
        Note(text="※ …"),
    ],
)
```
- **격자**: 0 번 행 = 열 제목(`columns[].title`), 그 아래가 `rows`. `header_rows` 는 위에서 몇 행이 머리 행인지 — 2 면 `rows[0]` 이
  둘째 머리 줄이다. `merges` 는 이 격자 좌표다.
- **열 폭**: `width_mm`(고정) 또는 `weight`(남은 폭을 나누는 비율, 기본 1). 정렬 `align` left|center|right — 숫자 열은 `right`.
- **글 정리**: 모든 글(제목·머리글·주석·표 설명·열 제목·칸)이 `rules/appendix.clean_text` 를 지난다 — XML 금지 제어 문자, 영폭·방향
  문자, 사용자 영역 문자(굵은 글씨·그림 표식), 강조 기호 `**` 를 지운다. **자르지 않는다** — 상한을 넘으면 `ValueError`
  (잘린 금액이 문서에 들어가지 않게). 숫자를 알아서 글로 바꾸지도 않는다(칸 글은 문자열만).
- **상한**(모델이 검사): 별첨 하나에 구획 80·표 20·칸 합계 6,000, 표 하나에 행 200(열 제목 제외)·열 12, 칸 500자·10줄, 제목 80자,
  머리글 120자, 주석 400자, 표 설명 120자, 열 제목 60자. 제안서 하나에 별첨 5개(RunManager·어댑터).
- **병합 검증**(`rules/appendix.check_merges`): 표 안, 두 칸 이상, 서로 겹치지 않음, 머리 행과 본문 행을 가로지르지 않음, 덮이는 칸은
  빈 글, 칸이 하나도 시작하지 않는 행·열을 만들지 않음.
- **본문 항목 제목 금지**: 머리글·표 설명·열 제목(두 줄 머리의 둘째 줄 포함)은 다시 올린 제안서 읽기가 본문 항목 제목으로 읽는
  글일 수 없다(아래 "다시 올린 제안서 읽기").
- 모델은 얼려 있고(frozen) 모르는 칸을 받지 않는다. 무엇에 관한 표인지 모른다.

### 2. 어댑터 — `adapters/rendering/hwpx_appendix.HwpxAppendix.attach(data, appendices) -> bytes`
렌더가 **끝난** 제안서 바이트(양식 채움 모드·생성 모드, 그림·사진 별첨이 이미 붙어 있어도)를 받아 마지막 섹션의 끝 태그
(`</hs:sec>`) 앞에 조각을 끼워 넣는다. 별첨이 없으면 받은 바이트 그대로(같은 객체).

더해지는 XML(별첨마다):
```
<hp:p pageBreak="1" paraPrIDRef=제목모양 styleIDRef="0">  "별첨  <제목>"           ← 새 쪽에서 시작
<hp:p> (빈 줄)
<hp:p paraPrIDRef=머리글모양>  머리글                       ← 다음 단락과 함께(keepWithNext)
<hp:p paraPrIDRef=표설명모양>  "(단위 : 천원)"              ← 오른쪽 정렬, 다음 단락과 함께
<hp:p paraPrIDRef=표단락모양><hp:run>
  <hp:tbl id=1886116000+n pageBreak="CELL" repeatHeader="1" rowCnt colCnt borderFillIDRef=실선>
    <hp:sz width=본문폭 height=행높이합/> <hp:pos treatAsChar="0" vertRelTo="PARA" …/> <hp:outMargin 0/> <hp:inMargin 510·141/>
    <hp:tr><hp:tc header="1|0" borderFillIDRef=머리음영|실선>
      <hp:subList vertAlign="CENTER"> <hp:p paraPrIDRef=칸정렬모양>…</hp:p>(줄마다) </hp:subList>
      <hp:cellAddr colAddr rowAddr/> <hp:cellSpan colSpan rowSpan/> <hp:cellSz width height/> <hp:cellMargin 510·141/>
    </hp:tc>…</hp:tr>…
  </hp:tbl></hp:run></hp:p>
<hp:p> (빈 줄)
<hp:p paraPrIDRef=주석모양>  "※ …"
```
- 표 폭 = 본문 폭(쪽 폭 − 좌우 여백, 마지막 섹션의 쪽 정의 → 없으면 앞 섹션 → 없으면 A4 어림). 열 폭은 `rules/appendix.column_widths`
  — 합이 정확히 표 폭, 어느 열도 한/글이 그리는 가장 좁은 폭(칸 여백 + 283) 아래로 내려가지 않는다. 열이 너무 많으면 거절.
- 병합된 칸: 덮이는 칸은 쓰지 않고 왼쪽 위 칸이 `cellSpan` 과 합친 `cellSz` 를 갖는다(한/글·python-hwpx 가 쓰는 꼴).
- 머리 행: 칸 `header="1"` + 표 `repeatHeader="1"`(쪽을 넘으면 되풀이), 가운데 정렬, 옅은 음영(`#F2F2F2`). 표는 칸 단위로 쪽을
  나눈다(`pageBreak="CELL"`).
- **흐르는 표**(`treatAsChar="0"`): 글자처럼 취급한 표는 한/글이 쪽에서 나누지 않아 `pageBreak`·`repeatHeader` 가 듣지 않고, 쪽보다
  긴 표는 아래가 잘린다. 그래서 모든 별첨 표를 흐르는 표로 만든다 — 자리 차지(`textWrap="TOP_AND_BOTTOM"`), 문단 기준
  (`vertRelTo`·`horzRelTo="PARA"`, 위치 0), 본문 영역 안(`flowWithText="1"`), 겹침 금지(`allowOverlap="0"`). 표마다 글 없는 단락
  하나에 혼자 붙고 앞은 표 설명(다음 단락과 함께), 뒤는 빈 단락이라 이어지는 표·주석과 겹치거나 차례가 바뀌지 않는다. 표를 품은
  단락의 빈 줄은 표 아래에 놓인다(표 뒤 간격이 빈 줄 둘).
- 칸 높이는 줄 수 어림으로 처음 값만 준다(한/글이 열 때 다시 배치한다 — 줄 배치 기록 `linesegarray` 는 쓰지 않는다).
- **모양은 명시한다**(앞 단락에서 물려받지 않는다): header.xml 에 단락 모양(정렬, 여백·들여쓰기 0, 줄 간격 %, 제목 번호 없음,
  쪽 나눔 없음, 다음 단락과 함께 여부)과 글자 모양(크기, 보통/굵게, 검정, 밑줄·취소선·기울임 없음)을 **더해** 쓴다. 바탕은 문서의
  바탕 단락 모양(id 0)과 본문 글자 모양(첫 "가. …" 항목의 글자 — 글꼴만 따른다). 크기: 제목 12pt 굵게 가운데, 머리글 11pt/10pt 굵게,
  표 10pt, 주석·표 설명 9pt. 테두리 모양 둘(네 변 실선 0.12mm, 같은 것 + 음영)도 header 에 더한다(같은 모양이 있으면 그것을 쓴다).
- **본문 불변을 어댑터가 스스로 확인한다**(`check_only_appended`): zip 항목 목록·순서 같음, header 와 마지막 섹션 말고는 바이트 같음,
  섹션은 끝 태그 앞까지 글자 하나까지 같음, header 의 있던 모양은 그대로. 어긋나면 `AppendixRejected` — 별첨 없이 나간다.
- **보안 F**: 받은 별첨을 `model_validate` 로 다시 지나게 한다(검증을 건너뛰고 만든 값 차단). 글이 XML 에 들어가는 자리는 `_t` 하나
  — `sanitize` → 굵은 글씨 표식 제거 → `xml.sax.saxutils.escape`. 붙인 뒤 `verify_hwpx`(defusedxml 재파싱) + "붙인 조각을 다시 읽은
  글줄 == 넣은 글줄" 확인. 실패는 `AppendixRejected(RenderRejected)`, 메시지에 칸 글을 넣지 않는다.
- python-hwpx 를 쓰지 않는다. 표 XML 은 한/글이 저장한 표(세칙 별지 제3호 양식 원본의 표 속성을 읽어 견줌 — 원본은 저장소에 없다)와
  python-hwpx 7.4 가 만드는 표의 짜임을 그대로 따랐고, 시험에서 python-hwpx 로 다시 열어 같은 격자·병합·글이 읽히는지 본다.
  python-hwpx 6.8.0·6.12.0·7.4.0 세 버전에서 같은 시험을 통과했다.

### 3. RunManager 별첨 훅
- 포트 `application/ports/appendix.py`: `AppendixSource.appendices(user, run_id) -> list[Appendix]`(async),
  `AppendixRendererPort.attach(data, appendices) -> bytes`.
- `RunManager.add_appendix_source(name, source, *, label="")` — 조립 확장이 `parts.runs.add_appendix_source(...)` 로 건다(기능이
  꺼지면 `build` 가 불리지 않아 걸리지 않는다). `name` 은 기능 이름(로그용), `label` 은 그 원천이 별첨을 내놓지 못했을 때 알림에
  쓰는 화면 이름. 같은 이름을 두 번 걸면 `ValueError`.
- 붙이는 자리 셋: `finalize` 의 두 갈래(그림·사진 있음 `render_with_figures` / 없음 `render`)와 `render`(마무리된 것을 다시 만들기)
  — 모두 렌더가 끝난 바이트에 `_attach_appendices`(동기)를 한 번 부른다. 화면의 "다시 내려받기"는 마무리 경로를 다시 부르는 것이라 같은 길이다.
- **묻기는 맨 앞, 붙이기는 렌더 뒤**: 원천에게 묻는 일(`_collect_appendices` — 기다린다)은 상태 확인·초안 읽기보다 먼저 끝낸다. 그 뒤
  상태 확인 → 초안 읽기 → 확정 → 렌더 → 붙이기 → 저장은 이벤트 루프로 돌아가지 않아 다른 요청이 끼어들지 못한다(근거 제목 조회가
  자료 DB 를 기다리므로 그것을 뺀 `_draft_view` 를 쓴다 — 시험이 고정). 기다리는 사이 편집이 저장되면 새 버전으로 만들고(파일·버전·
  상태가 같은 버전), 검토가 시작됐으면 `FinalizeRejected`(409)다. 묻기 전에도 한 번 확인해 마무리할 수 없는 제안서·남의 제안서로는
  원천을 묻지 않는다. `render`(다시 만들기)도 같은 순서다.
- **시간 상한**: 원천 하나에 5초(`APPENDIX_SOURCE_TIMEOUT_SEC`, `asyncio.wait_for`). 넘으면 그 원천만 "붙이지 못함". 점검
  (`render-check`)도 같다. 원천이 이벤트 루프를 막는 동기 작업을 하면 끊을 수 없다 — 파일 읽기는 스레드로.
- **원천이 없거나 모두 빈 목록이면 바이트가 한 글자도 달라지지 않는다**(붙이는 쪽을 부르지도 않는다). 점검 응답의 꼴도 종전과 같다
  (별첨 칸은 별첨이 있을 때만 실린다).
- **실패해도 마무리는 된다**: 원천의 예외·시간 초과·`Appendix` 가 아닌 값 → 그 원천만 빠진다. 붙이기 실패 → 하나씩 다시 붙여 보고 되는 것만
  붙인다. 상한(5개)을 넘는 것 → 붙이지 않는다. 붙이는 쪽이 조립되지 않음 → 붙이지 않는다. 어느 경우든 제안서는 나가고 마무리 상태가
  된다.
- 알리는 곳: `FinalizeResult.appendices`(붙인 제목)·`appendix_failed`(붙이지 못한 것의 이름), 점검 결과 `RenderCheck.appendices`·
  `appendix_failed` + 알림 한 줄 "별첨 '<이름>'을(를) 붙이지 못했습니다 — 제안서는 이 별첨 없이 나갑니다."(`usecases/render_check.
  with_appendices`), REST 는 그 점검 결과를 종전 방식 그대로 `X-RRA-Check` 머리(JSON, ASCII)에 싣는다 — `app.py` 는 고치지 않았다.
  `GET …/render-check`(마무리 전)에는 **지금 붙을 별첨의 제목**과 내놓지 못한 원천의 알림이 실린다(붙여 보지는 않는다).
- run 기록(manifest)·상태 파일에 새 키를 더하지 않았다. 로그만 `run.appendix run=… attached=n failed=n`(건수),
  `run.appendix_source_failed`·`run.appendix_attach_failed`(예외 클래스 이름).
- 마무리 결과 파일을 run 폴더에 저장하는 자리는 없다(바이트는 응답으로만 나간다) — 저장본과 응답이 어긋날 일이 없다.
- **진입점**: 조립 확장(`build_extensions`)은 REST(`build_api`)에서만 돈다. CLI `rra runs finalize`·MCP `rra_finalize`·Streamlit 은
  `build_run_manager` 만 부르므로 원천이 걸리지 않는다 — **그 진입점들의 파일에는 별첨이 없다**(종전과 같은 바이트). 고치지 않았다.

### 4. `RunManager.set_budget`
```python
await runs.set_budget(user, run_id, account="…", amount_thousand_krw=12_000)   # -> ProposalRequest
await runs.set_budget(user, run_id, amount_thousand_krw=None)                   # 금액 칸 비움 (예산과목 그대로)
```
- `account=None` = 예산과목 그대로. 금액은 주지 않으면(`KEEP`) 그대로, `None` 이면 비움. 둘 다 비면 `budget=None`.
- 제안서 요청의 양식 칸 `budget` 만 바꿔 저장한다. 새 버전 없음, 상태·수정 시각 불변, run 기록 새로 쓰지 않음. 입력 변경 이력
  (`request_history`)에 `{at, fields: ["budget"], mode: "budget", version}` 한 줄 — `regenerate` 가 양식 칸만 바뀌었을 때 남기는
  것과 같은 꼴이다. 바뀐 것이 없으면 아무것도 쓰지 않는다.
- 초안 전(멈춘 것)·초안·수정 중(임시 편집 있음 — 임시 편집은 그대로)·최종 검토 뒤·마무리 뒤 모두 된다.
- **생성·검토·다시 쓰기가 제안서를 잡고 있으면 `RunBusy`**. 저장하는 동안 제안서 락(`store.claim`)을 잡는다. 생성은 요청을 처음에
  한 번 읽고 다시 저장하지 않지만, 다시 쓰기(`regenerate`)는 끝에 자기가 받은 요청을 통째로 저장하므로 그 사이의 변경이 사라질 수 있다
  — 안전한 쪽(거절)을 골랐다. 그림 그리기(다른 락)는 요청을 읽기만 해서 막지 않는다.
- 남의 것·없는 것 `RunNotFound`. 값은 `Budget` 모델 그대로(금액 0 이상, 예산과목 길이) — 어긋나면 pydantic `ValidationError`.
- REST 경로는 만들지 않았다(기능 경로가 부른다).

### 5. 웹 — 패널 자리 `finalize`
- `web/src/app/feature.ts` `PanelSlotProps.finalize = { runId: string; version: number | null; status: string }`.
- ⑥ 최종 마무리 화면(`routes/run/Finalize.tsx`)의 [HWPX 내려받기] 단추 위에 `<FeaturePanels slot="finalize" … inForm />` 한 줄.
  패널을 건 기능이 없거나 꺼져 있으면 아무것도 그리지 않는다.
- 이 자리는 마무리 양식(`<form>`) 안이다. 패널 안의 Enter(한 줄 칸·체크박스·라디오·고르기 칸)와 제출 단추가 마무리를 일으키지 않게 틀이 막는다
  (`FeaturePanels inForm` — 패널의 단추 동작은 그대로, 여러 줄 칸의 Enter 는 줄바꿈, 체크박스·라디오는 Space 로
  켜고 끈다). 패널의 단추는 `type="button"`(공용 `Button` 의 기본)만 쓰고, 패널이 띄운 창 안에도 `<form>` 을 쓰지 않는다.
- 별첨 알림: 마무리 뒤 "v3 파일 생성 · 렌더 점검 알림 n건 · 별첨 n건 포함", 붙이지 못했으면 경고 한 칸. "렌더 전 점검" 칸에는 붙을
  별첨의 제목 한 줄. 별첨이 없는 제안서에서는 종전 화면 그대로.

## 다시 올린 제안서 읽기와 위험한 글
타당성 검토서·문서 다듬기는 올린 HWPX 의 단락을 글줄로 읽어 본문 항목 제목으로 구획을 나눈다(`domain/rules/proposal_values.read_lines`).
별첨도 단락이므로 그 글줄에 섞인다.

- **모델이 막는 것**: 머리글·표 설명·열 제목이 아래 제목(같은 뜻의 다른 표기 포함)으로 시작하고, 번호가 붙었거나("가. 소요예산")
  쌍점이 따르거나("연구목적:") 그 제목뿐인 줄 → `ValueError`.
  연구과제명 · 소요예산 · 과제유형 · 정책적 중요도 · 기술적 중요도 · (공사) 경영전략과의 정합성 (등) · 전략방향 · 전략과제 · 연구목적 ·
  연구 방법 (및 주요내용) · (기대효과) 경영혁신 측면 · 기술혁신 측면 · 대외위상 측면 · 실용화 계획 · 특이사항 · 제안부서.
  (제목은 문서에 "별첨  <제목>" 한 줄로 들어가 줄의 처음이 될 수 없으므로 막지 않는다. "성명"·"직급"·"기대효과" 같은 머리글은 읽기를
  멈추게 할 뿐이라 괜찮다. "※" 로 시작하는 줄은 읽기가 건너뛴다.)
- **못 막는 것 ①** — 칸 글·주석은 사용자가 넣을 수 있어 막지 않는다. 본문에 그 항목 제목이 이미 있으면 읽히지 않지만(같은 제목은 처음
  것만), **본문에 없는 항목 제목**이면 그 칸이 그 항목으로 읽힌다. 생성 모드 문서에는 "전략방향"·"전략과제" 제목 줄이 없다 — 칸 글이
  "전략과제: …" 꼴이면 그 값이 전략과제로 읽힌다(시험으로 고정). 양식 채움 모드(운영)는 본문에 모든 제목이 있다.
- **못 막는 것 ②** — 생성 모드 + 제안부서 빈칸: 문서의 마지막 줄이 "제안부서:" 이고 그 뒤 첫 줄을 제안부서 값으로 읽는 규칙 때문에
  **별첨의 첫 줄("별첨  <제목>")이 제안부서로 읽힌다.** 지금도 그림 별첨("별첨 그림")에서 같은 일이 난다(이 PR 이 만든 것이 아니다).
  양식 채움 모드는 마지막이 "…귀하" 라 해당 없다. 고치려면 `proposal_values` 를 고쳐야 한다(이 PR 의 범위 밖 — 안: "별첨" 으로 시작하는
  줄부터는 읽지 않는다). 시험에 `xfail(strict)` 로 남겼다 — 고쳐지면 그 시험이 알려 준다.

## 되돌리기
- **새 저장 꼴이 없다.** 새 파일·새 문서 종류·새 내용 칸·run 기록의 새 키·상태 파일의 새 칸을 만들지 않았다. `set_budget` 이 쓰는
  것은 기존 `request.json` 의 기존 칸(`budget`)과 기존 `proposer_notes.json` 의 기존 목록(`request_history`)이다. 직전 운영 버전이
  그대로 읽는다(이력의 `mode: "budget"` 은 읽는 코드가 없다).
- 직전 운영 버전으로 코드를 되돌리면: 별첨이 붙지 않은 제안서가 나간다(종전 동작). 이미 내려받은 파일은 사용자 쪽에 있다. `set_budget`
  으로 넣은 예산 값은 그대로 남아 종전 화면(① 입력의 소요예산 칸)과 양식에 보인다. 확인 절차·저장 규칙이 풀리는 것이 없다 —
  표식(`meta.needs`)이 필요 없다.
- 틀만 끄는 스위치는 없다. 원천을 건 기능을 끄면(그 기능의 `enabled: false`) 별첨이 붙지 않고 ⑥ 패널도 사라진다.

## 확인한 것·못 한 것
- 구조: 표의 행·열·병합·열 폭 합(= 본문 폭)·칸 크기·테두리 모양·머리 행 되풀이·정렬·새 쪽·단락/글자 모양, 여러 별첨 번호, 빈 표,
  100행, 긴 칸 글, 특수문자·제어 문자·`**`, 그림·사진 별첨 뒤, 붙이기 전후 본문 바이트, zip 항목, 결정적 출력을 시험이 XML 을 열어 본다.
  python-hwpx 로 다시 열어 같은 표가 읽히고 문서 검사(7.x `validate`)에 걸리는 것이 없다.
- 세칙 별지 제2호 양식 원본으로 만든 틀 파일(저장소 밖, 임시 폴더에 복사해 읽기만 하고 지움)에 붙여 보았다: 본문 폭 45,356,
  모양이 더해지기만 함, 검사 통과.
- **한/글로 열어 보지 못했다**(이 환경에 없다). 그래서 확인하지 못한 것: 실제 쪽 나눔과 머리 행 되풀이가 보이는 모습(흐르는
  표가 쪽을 넘을 때), 칸 높이 어림과 한/글의 다시 배치 결과, 음영 색, 표 폭이 본문 폭에 꼭 맞을 때의 오른쪽 선, 새 쪽 시작이
  `pageBreak="1"` 로 되는지. 배포 뒤 확인 목록에 넣어야 한다.
- CLI·MCP·Streamlit 에서 별첨이 붙지 않는 것은 설계대로다(조립 확장이 돌지 않는다).

## 계약(안 — 메인이 `pyproject.toml` 에)
```toml
[[tool.importlinter.contracts]]
name = "appendix renderer takes bytes and the neutral model only"
type = "forbidden"
source_modules = ["rra.adapters.rendering.hwpx_appendix"]
forbidden_modules = ["rra.adapters.runs", "rra.adapters.persistence", "rra.adapters.llm",
                     "rra.adapters.sources", "rra.adapters.photos", "rra.adapters.auth",
                     "rra.adapters.figures", "rra.domain.models.plans",
                     "rra.domain.rules.plan_budget", "httpx", "hwpx"]
allow_indirect_imports = true

[[tool.importlinter.contracts]]
name = "appendix model, rules and port know no feature"
type = "forbidden"
source_modules = ["rra.domain.models.appendix", "rra.domain.rules.appendix",
                  "rra.application.ports.appendix"]
forbidden_modules = ["rra.domain.models.plans", "rra.domain.rules.plan_budget",
                     "rra.domain.models.project"]
```
(임시 설정으로 돌려 둘 다 지켜짐을 확인했다. 연구비 기능의 도메인 모듈 이름이 정해지면 두 목록에 더한다.)
