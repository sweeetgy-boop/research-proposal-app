# ADR 0100 — 연구동향보고서: 요청한 시점에 기존 검색 포트로 찾은 자료만, 출처 있는 문장만 (2026-12-19, feat/trend-report)

## 맥락
연구정보실 메뉴의 첫 기능. 소유자 요구(완료 기준):

- **요청한 시점에 기존 검색 포트로 찾아** 만든다. **미리 쌓거나 자동으로 수집하지 않는다.**
- 구성: **요약, 국내외 연구 동향, 주요 특허, 사내 관련 과제, 시사점, 출처 목록.**
- **출처 없는 문장은 쓰지 않는다.**
- 출력은 **화면 + 한글 파일(HWPX).**

공통 원칙(AI 글에 입력·자료에 없는 수치·출처 금지, 검색 방식·임계치 불변, 공용 계정 internal 제외, 화면에 내부 번호 금지)도
그대로 적용된다.

## 선택지
**자료 찾기**
1. 보고서 전용 검색(자료원 API 를 직접 부르기) — 검색 방식이 하나 더 생기고 판정·관련도 기준이 갈라진다.
2. **기존 두 포트를 그대로** — 실시간 검색(`LiveSearch.prepare`, ② 와 같은 인스턴스·같은 검색어 만들기·같은 24시간 캐시)으로
   요청 시점의 논문·특허·국가 과제를 DB 에 들이고, 그 사람이 볼 수 있는 저장소(`parts.repository(principal)`)에서 생성 근거와
   같은 방식(`hybrid_search` → `relevance.filter_chunks` → 자료원별 보충 검색)으로 고른다.

**AI 응답이 출처를 가리키는 방법**
1. 실제 문서 번호(`openalex:W…`)를 주고 그대로 받기 — 모델이 번호를 지어내거나 본문에 섞어 내보낼 수 있다.
2. **표식(`D1`…)만 주고** 서버가 표식 → 자료를 안다 — 검색 집합 밖 표식은 바로 드러나고 내부 번호는 프롬프트에도 없다.

**AI 호출 수**: 구획마다(6회) vs **한 번**(본문 4구획 + 요약·시사점을 한 JSON 으로). 요약·시사점의 근거는 "본문에서 살아남은 문장의
출처"로 제한되므로, 한 응답 안에서 본문을 먼저 검증한 뒤 요약·시사점을 검증하면 된다 — 한 번을 골랐다.

**한글 파일**
1. `config/forms/trend_report.yaml` 로 서식 등록 → 공용 `GET /v1/docs/{id}/hwpx`. **기존 시험이 서식 수를 10종으로 고정**
   (`tests/test_forms_config.py`·`tests/entrypoints/test_cli_forms.py`·`tests/application/test_list_forms.py`)하고 있어 서식을 하나 더하면
   깨진다 — 지시대로 그 시험을 고치지 않고 이 길을 버렸다.
2. **서식 등록 없이** 같은 렌더러(FormRendererPort, `renderer: outline` 정리본 모드)에 코드 안의 서식 정의(`rules.trend_report.REPORT_FORM`)를
   넘기고 기능 전용 경로 `GET /v1/trends/{id}/hwpx` 로 내려준다. 렌더러 공용 파일은 고치지 않았다(정리본 모드가 문단·표를 이미 그린다).

**사람 편집의 출처 검사**
1. 공용 `PUT /v1/docs/{id}` — 기능별 검증 훅이 없다.
2. **기능 전용 `PUT /v1/trends/{id}`** — 도메인 규칙(`apply_edit`)을 지나야 저장. 웹은 이것만 쓴다. 공용 경로로 출처 없는 문장이 들어오는
   길은 남지만(아래 "남은 문제"), 화면·한글 파일은 **출처 번호가 맞는 문장만 그린다**(`visible_sentences`) — 보고서에는 나오지 않는다.

## 결정
### 흐름 (`application/usecases/trend_report.py TrendReports`)
1. **검색 — 요청 때만.** `POST /v1/trends/ai/report`·`POST /v1/trends/{id}/ai/refresh` 를 받았을 때만 `LiveSearch.prepare(owner, req)`
   (주제를 다섯 칸에 넣은 ProposalRequest — `rules.search_request`; 키워드를 주면 ② 의 고친 검색어 길 `search_terms` 로 자동 검색어 대신)
   → `repository(principal).hybrid_search([주제 + 키워드], k = search_k × search_multiplier)` → 관련도 하한(`config/overlap.yaml
   evidence_floor`, 임계치 그대로) → 하한을 지난 자료원별 보충 검색. 실시간 검색이 꺼졌거나 실패하면 저장 자료만으로 계속한다.
   **예약·주기 실행·구독·하루 한 번 할 일을 걸지 않는다**(`ctx.add_daily_job` 없음 — 시험이 확인). 실시간 검색이 원래 하는 저장(public·
   `raw.live`)·24시간 캐시만 종전 그대로.
2. **분류**(`domain/rules/trend_report.classify`): 특허(doc_type patent) / 사내 과제(own 티어 — `overlap.tier_of`) / 국외 연구(OpenAlex·
   영문 자료) / 국내 연구(국내 논문·보고서·국가 과제). 정책·보도·공고·통계 자료는 어느 갈래에도 들지 않는다. 갈래별 상한
   (`config/trends.yaml limits`)까지 검색 순위대로. 공용 계정은 저장소가 internal 을 빼고, 저장소가 내주더라도 고르는 단계에서 한 번 더 뺀다.
3. **작성** — `parts.ask("trends")`(외부 → 로컬, `llm.yaml stages.workspace`), 프롬프트 `adapters/llm/prompts/trends.md`. 자료는
   `<doc id="D1" section="domestic" source=… year=… visibility=…>` 구획(비신뢰, `escape_untrusted`). 응답은 JSON 객체 하나:
   `{"sections": [{"section", "sentences": [{"text", "sources": ["D1"]}]}]}`. 자료가 하나도 없으면 AI 를 부르지 않는다.
4. **검증**(`build_body`) — 문장을 버리는 다섯 이유: 글이 비었다·출처가 비었다·**그 구획에 준 자료 밖의 표식**(검색 집합 밖)·**근거 자료
   글에 없는 수치**(`numbers.unsupported_numbers`)·**근거 자료에 없는 이름·두 자리 이상 숫자**(`grounding.ungrounded`). 대조하는 글은
   주제·키워드 + 그 문장이 인용한 자료의 제목·기관·발췌·연도. 요약·시사점은 본문에서 살아남은 문장이 인용한 자료만 인용할 수 있다.
   0건 갈래는 AI 가 무엇을 썼든 비운다("확인된 자료 없음"). 버린 수는 이유별로 저장(`DropCounts`).
5. **AI 실패**(호출 실패·형식 오류·대기 상한) — 서술은 비우고 갈래별로 찾은 자료의 제목·자료원만(`failed_sections`) + 사유
   ("AI 서술을 만들지 못했습니다 (…)"). 모든 문장이 규칙에 걸러진 경우(filtered)는 실패가 아니라 "근거가 확인된 내용이 없습니다".
6. **출처 번호**(`number_sources`) — 본문에서 실제로 인용된 자료만, 화면 순서(요약 → 국내 → 국외 → 특허 → 사내 → 시사점)로 처음 인용된
   차례에 `[1]…`. 출처 한 줄 = 번호·제목·기관(부서 → 출원 기관 → 수행 기관, 사람 이름 없음)·연도·자료원 이름·링크(공개 자료만).
   **내부 문서 번호는 저장 내용·응답·한글 파일 어디에도 없다.**

### 저장
작업 문서 `kind=trend_report`(과제 폴더 — `ProjectManager.create_doc`, `project_id` 는 선택). `content` = `ReportContent`
(`domain/models/trend_report.py`): `topic`·`keywords`·`search{searched_at, queries, live_status, live[], found[]}`·`sections[6]{key,
status, found, sentences[{text, sources[n]}], materials[]}`·`sources[]`·`dropped{no_source, unknown_source, number, grounding, empty}`·
`ai{ok, reason, called}`·`edited`. 다시 만들기 = 같은 문서의 새 버전(옛 버전은 `GET /v1/docs/{id}/versions` 로 남는다).
`form_id` 는 비운다(서식 등록 없음).

### 사람 편집 (`apply_edit`, 설정 `allow_unsourced_edits: false`)
보낸 구획의 문장 목록을 통째로 바꾼다. 문장마다 출처 번호가 하나 이상, 모두 지금 출처 목록 안 — 아니면 422(화면 문구 그대로). 빈 글은 지운
것으로 본다. 저장할 때 인용되지 않은 출처는 목록에서 빠지고 번호를 다시 매긴다. 메인의 판단("출처 없는 문장은 쓰지 말 것"은 사람 편집에도)을
그대로 따랐다.

### REST (`entrypoints/api/ext/trends.py`, 접두어 `/v1/trends`)
| 경로 | 뜻 |
|---|---|
| `GET /v1/trends` | 내 보고서 목록 |
| `POST /v1/trends/ai/report` `{topic, keywords?, project_id?}` | 새 보고서 — 검색·AI. 201. `cancel_on_disconnect`(브라우저가 끊으면 499, 저장 안 함) |
| `GET /v1/trends/{id}` | 보고서(공유받은 사람에게도 지금 버전 — `ctx.read_doc`) |
| `PUT /v1/trends/{id}` `{base_version, sections}` | 고친 문장 — 출처 없는 문장 422, 옛 버전 409 |
| `POST /v1/trends/{id}/ai/refresh` `{base_version}` | 다시 만들기(사용자가 눌렀을 때만) → 새 버전 |
| `GET /v1/trends/{id}/hwpx` | 한글 파일(정리본 — 개요 + 구획 6개 + 출처 표) |

로그인한 누구나(공용 계정 포함). 남의 문서·다른 종류의 문서·없는 것은 같은 404, 과제는 `ctx.own_project`(남의 과제 404). AI·실시간
검색을 부르는 POST 두 개는 `/ai/` 구간이 있어 공용 계정 하루 상한 규약에 세어진다. 응답 글은 모두 `ctx.clean_data`.

### 화면 (`web/src/features/trends/`)
메뉴 자리 `trends`("연구정보실 › 연구동향보고서"), `/trends`(내 보고서 + 새 보고서: 주제 한 줄·선택 키워드 — 치는 동안 보내지 않고
[보고서 만들기]로만, "응답 기다리는 중 · 경과 n초" + [취소]), `/trends/:id`(맨 위 "요청한 시점(…)에 찾은 자료로 만든 초안입니다" + 자료원별
건수 + 실시간 검색 상태 + 검색어 + "근거를 확인하지 못해 뺀 문장 n개", 구획 6개, 문장 끝 `[n]` → 출처 목록 앵커, 구획별 [고치기](출처 번호
칸이 비면 저장 단추가 잠긴다), [한글 파일 내려받기], [다시 만들기]). 과제 폴더 동작 [연구동향보고서 만들기](`/trends?project=<id>`),
문서 종류 `trend_report` → `/trends/<id>`.

### 스위치·되돌리기
`config/trends.yaml enabled: false` 한 줄 → `/v1/trends` 아래 전부 404, `/healthz features.trends=false` 로 메뉴·과제 폴더 동작이 숨는다.
만든 보고서(작업 문서)는 지우지 않으며 과제 폴더에는 문서로 남는다(공용 `GET /v1/docs/{id}` 로 내용은 읽힌다). 상한·길이는
`config/trends.yaml`(갈래별 자료 수·주제 길이·키워드 수·자료 글 길이·구획당 문장 수). 설정에 모르는 키가 있으면 앱이 뜨지 않는다.

## 결과
- 새 파일만: `domain/models/trend_report.py`, `domain/rules/trend_report.py`, `application/usecases/trend_report.py`,
  `compose_ext/trends.py`, `entrypoints/api/ext/trends.py`, `adapters/fake/trends.py`(가짜 모드 AI — 검증이 버리는 문장 셋을 일부러 섞는다),
  `adapters/llm/prompts/trends.md`, `config/trends.yaml`, `web/src/features/trends/*`, `web/e2e/trends.spec.ts`, 시험 3개.
  공용 파일·기존 검색 코드는 고치지 않았다(부르기만).
- 시험: 규칙(출처 없음·검색 집합 밖·다른 갈래·지어낸 수치·근거 없는 이름이 버려짐, 0건 갈래, 출처 목록 = 인용된 자료·번호 일치, 분류,
  편집 검증·번호 다시 매기기, 보이는 문장 거르기), 유스케이스(전 과정, AI 실패·호출 오류·전부 걸러짐, 자료 없음 → AI 안 부름, 공용 계정
  internal 제외(저장소가 내줘도), 검색 포트는 요청 때만, 실시간 검색 꺼짐·실패), REST(로그인·404·스위치 off·한글 파일 구획 6개·출처 표·
  내부 번호 없음·편집 422·409·다시 만들기·AI 실패·공용 계정·하루 일 없음), 웹 vitest 10 + e2e 2(한 자씩 입력·390px).

## 남은 문제
- 공용 `PUT /v1/docs/{id}` 로는 이 문서의 `content` 를 출처 검사 없이 바꿀 수 있다(기능별 검증 훅이 없다). 화면·한글 파일은 출처 번호가
  맞는 문장만 그리므로 보고서에는 나오지 않지만, 저장된 JSON 에는 남는다. 공용 경로에 "문서 종류별 저장 검증" 훅(`ctx.add_doc_validator`
  같은 것)이 생기면 `rules.apply_edit` 를 그 훅에 걸면 된다.
- `grounding.ungrounded` 는 두 자리 이상 숫자·"…계획/전략/정책" 이름을 보수적으로 버린다 — 자료에 있는 이름을 조금 다르게 쓴 문장도
  버려진다(제안서 생성과 같은 성향).
- 실시간 검색 결과는 저장소에 들어간 뒤 같은 하한으로 다시 걸러진다 — 실시간으로 받았어도 질의와의 관련도가 하한 아래면 보고서에 들지 않는다
  (생성 근거와 같은 기준을 지키려는 선택).
