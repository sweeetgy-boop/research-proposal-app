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
1. 공용 `PUT /v1/docs/{id}` 만 — 처음에는 기능별 검증 훅이 없었다.
2. **기능 전용 `PUT /v1/trends/{id}`** — 도메인 규칙(`apply_edit`)을 지나야 저장. 웹은 이것만 쓴다. 공용 경로에는 메인 #227 의 문서 저장
   규칙 훅(`ctx.add_doc_guard`)으로 같은 규칙을 건다(아래 "공용 문서 경로의 저장 규칙"). 보이는 쪽도 따로 막는다(원본 출처 목록).

**공용 문서 경로의 저장 규칙** (메인 #227 반영 — `ext/trends.py` 의 `DOC_KINDS = ("trend_report",)` + `ctx.add_doc_guard`)
공용 `PUT /v1/docs/{id}` 는 내용을 통째로 보낸다. 고를 수 있는 길은 셋이었다 — (가) 앱이 정한 칸이 바뀌면 거절, (나) 보낸 앱 칸은 무시하고
지금 문서 값을 둔다, (다) 통째로 받아 검증. **(나)를 골랐다** — 가장 단순하고, 화면이 받은 내용을 그대로 돌려보낼 때(받은 꼴이 저장 꼴과
조금 달라도) 거절되지 않으며, 앱 칸을 바꿀 길이 아예 없다. 규칙은 도메인 `rules.apply_full_content`: 지금 문서를 원본 출처 목록과 대조한 꼴
(`verified`)에서 시작해, 보낸 `sections[].sentences[]` 의 **문장 글과 출처 번호만** 전용 경로와 같은 `apply_edit` 로 받는다. 출처 목록·자료
목록·검색 요약·AI 상태·버린 수·주제·키워드·구획 상태는 보낸 값을 무시하고 지금 값을 둔다. 출처 없는 문장·지금 출처 목록에 없는 번호·구획
모양 오류는 거절(422, 화면 문구 — `GuardRejected`). 문장이 그대로면 지금 문서 그대로(새 버전 없음). 공용 경로로 **만들기**는 거절한다
("연구동향보고서 화면의 [보고서 만들기]로만"). 기능을 끄면 틀이 이 종류를 공용 경로로 만들거나 고칠 수 없게 한다(읽기·제목/상태·지우기는 그대로).

**출처를 지어내지 못하게 하는 방법** (검토 반영)
1. 저장 내용의 출처 목록(`content.sources`)을 그대로 믿기 — 공용 PUT 은 그 목록도 바꿀 수 있어, 지어낸 출처 한 줄과 그것을 단 문장이 보인다.
2. **원본 출처 목록을 공용 경로가 바꿀 수 없는 곳에 두고 대조** — 만들 때 찾은 자료의 표시 정보와 지문(자료원·제목·연도의 sha256 16자)을
   작업 문서 `meta.trends_catalog` 에 둔다(공용 `PUT /v1/docs/{id}` 몸통에는 `meta` 칸이 없다 — extra=forbid). 보이는 쪽은 저장 내용의 출처 줄을
   지문으로 원본과 대조해 맞는 것만, 표시 글(제목·기관·연도·자료원·링크)도 원본에서 다시 가져온다. 서버 비밀 키 서명은 쓰지 않았다
   (meta 가 클라이언트 쓰기 경로 밖이라 필요 없다).

## 결정
### 흐름 (`application/usecases/trend_report.py TrendReports`)
1. **검색 — 요청 때만.** `POST /v1/trends/ai/report`·`POST /v1/trends/{id}/ai/refresh` 를 받았을 때만 `LiveSearch.prepare(owner, req)`
   (주제를 다섯 칸에 넣은 ProposalRequest — `rules.search_request`; 키워드를 주면 ② 의 고친 검색어 길 `search_terms` 로 자동 검색어 대신)
   → `repository(principal).hybrid_search([주제 + 키워드], k = search_k × search_multiplier)` → 관련도 하한(`config/overlap.yaml
   evidence_floor`, 임계치 그대로) → 하한을 지난 자료원별 보충 검색. 실시간 검색이 꺼졌거나 실패하면 저장 자료만으로 계속한다.
   **예약·주기 실행·구독·하루 한 번 할 일을 걸지 않는다**(`ctx.add_daily_job` 없음 — 시험이 확인). 실시간 검색이 원래 하는 저장(public·
   `raw.live`)·24시간 캐시만 종전 그대로.
2. **분류**(`domain/rules/trend_report.classify`, 이 순서로 본다): 특허(doc_type patent — **사내 티어 특허도 특허 갈래**) / 사내 과제
   (own 티어 — `overlap.tier_of`) / 국외·국내 연구. **국내·국외는 언어가 아니라 자료원·기관으로** 정한다(`is_foreign`): 해외 자료원
   (OpenAlex·KIPRIS 해외 특허)은 국외, 다만 국내 기관 태그(`sources.yaml institutions` 의 korail·krri·kr)나 국가 정보(`raw.countries` 에 KR —
   지금 적재 코드는 채우지 않는다)가 있으면 국내. 그 밖의 자료원(ScienceON·NTIS·알리오·사내 등 — 영문 논문·영문 보고서 포함)은 국내.
   판단이 안 되는 것(해외 자료원에 국가·기관 정보가 없음)은 **국외**로 넣는다. 정책·보도·공고·통계 자료는 어느 갈래에도 들지 않는다.
   갈래별 상한(`config/trends.yaml limits`)까지 검색 순위대로.
   **자료 범위는 문서(과제에 달면 과제) 소유자 기준**(`rules.owner_principal(소유자 키)`) — 요청한 사람이 관리자여도 소유자가 공용 계정이면
   공용 계정 범위: 저장소는 `parts.repository(공용 계정 주체)`(internal 제외), 고르는 단계도 internal 을 한 번 더 뺀다(저장소가 내주더라도).
   꼴을 모르는 소유자 키는 가장 좁은 공용 계정 범위.
3. **작성** — `parts.ask("trends")`(외부 → 로컬, `llm.yaml stages.workspace`), 프롬프트 `adapters/llm/prompts/trends.md`.
   외부 전송 범위는 제안서 생성과 같은 `llm.yaml external_llm.include_internal` — false 면 internal 자료는 외부 프롬프트에 넣지 않고
   (로컬 프롬프트에만), 외부 모델이 답하면 internal 만 있던 갈래는 "확인된 자료 없음", 외부가 실패해 로컬이 답하면 전부로 쓴다
   (`writer_include_internal` 과 같은 방식). 자료는
   `<doc id="D1" section="domestic" source=… year=… visibility=…>` 구획(비신뢰, `escape_untrusted`). 응답은 JSON 객체 하나:
   `{"sections": [{"section", "sentences": [{"text", "sources": ["D1"]}]}]}`. 자료가 하나도 없으면 AI 를 부르지 않는다.
4. **검증**(`build_body`) — 문장을 버리는 다섯 이유: 글이 비었다·출처가 비었다·**그 구획에 준 자료 밖의 표식**(검색 집합 밖)·**근거 자료
   글에 없는 수치**(`numbers.unsupported_numbers`)·**근거 자료에 없는 정책·계획류 이름과 두 자리 이상 숫자**(`grounding.ungrounded` —
   「」·『』 인용과 "…계획·전략·정책·규정·지침·로드맵·비전·법률" 꼴만 걸린다. 지어낸 기관 이름·한글 수사("열 개")는 걸리지 않는다). 대조하는 글은
   주제·키워드 + 그 문장이 인용한 자료의 제목·기관·발췌·연도. 요약·시사점은 본문에서 살아남은 문장이 인용한 자료만 인용할 수 있다.
   0건 갈래는 AI 가 무엇을 썼든 비운다("확인된 자료 없음"). 버린 수는 이유별로 저장(`DropCounts`).
5. **AI 실패**(호출 실패·형식 오류·대기 상한) — 서술은 비우고 갈래별로 찾은 자료의 제목·자료원만(`failed_sections`) + 사유
   ("AI 서술을 만들지 못했습니다 (…)"). 모든 문장이 규칙에 걸러진 경우(filtered)는 실패가 아니라 "근거가 확인된 내용이 없습니다".
6. **출처 번호**(`number_sources`) — 본문에서 실제로 인용된 자료만, 화면 순서(요약 → 국내 → 국외 → 특허 → 사내 → 시사점)로 처음 인용된
   차례에 `[1]…`. 출처 한 줄 = 번호·지문(`ref`)·제목·기관(부서 → 출원 기관 → 수행 기관, 사람 이름 없음)·연도·자료원 이름·링크(공개 자료만, `http`·`https` 주소만 — 그 밖의 주소는 링크 없음, `rules.safe_url`).
   **내부 문서 번호는 저장 내용·meta·응답·한글 파일 어디에도 없다.**
7. **보이는 쪽**(`rules.verified(content, catalog)` — 화면 응답·목록·한글 파일·사람 편집이 모두 거친다): 출처 줄은 원본 출처 목록과 지문이
   맞는 것만(표시 글은 원본에서), 문장은 출처 번호가 하나 이상이고 모두 남은 출처에 있는 것만, 주제·키워드·검색어는 `replace_internal_ids`.
   **자료 목록(서술 없음)은 `materials_shown` — AI 를 불렀고 실패했으며 그 구획이 AI 실패일 때만**, 그것도 원본 출처 목록에 있는 것만
   (저장된 목록의 글은 쓰지 않는다). 웹도 같은 조건을 한 번 더 본다(`model.showMaterials`).

### 저장
작업 문서 `kind=trend_report`(과제 폴더 — `ProjectManager.create_doc`, `project_id` 는 선택). 문서 소유자 = 과제에 달면 과제 소유자,
아니면 요청한 사람. `meta.trends_catalog` = 원본 출처 목록(`CatalogEntry` — 지문·표시 정보, 다시 만들기 때 바뀐다). `content` = `ReportContent`
(`domain/models/trend_report.py`): `topic`·`keywords`·`search{searched_at, queries, live_status, live[], found[]}`·`sections[6]{key,
status, found, sentences[{text, sources[n]}], materials[]}`·`sources[]`·`dropped{no_source, unknown_source, number, grounding, empty}`·
`ai{ok, reason, called}`·`edited`. 다시 만들기 = 같은 문서의 새 버전(옛 버전은 `GET /v1/docs/{id}/versions` 로 남는다).
`form_id` 는 비운다(서식 등록 없음).

### 사람 편집 (`apply_edit`, 설정 `allow_unsourced_edits: false`)
바꿀 수 있는 것은 **문장 글과 기존 출처 번호 고르기**뿐 — 출처 목록(`sources`)은 고칠 수 없고 새 출처를 만들 수 없다(요청 몸통에 그 칸이
없고, 도메인 `apply_edit` 는 먼저 `verified` 로 원본과 대조한 내용에서 시작한다). 보낸 구획의 문장 목록을 통째로 바꾼다. 문장마다 출처 번호가
하나 이상, 모두 지금 출처 목록 안 — 아니면 422(화면 문구 그대로). 글 안에 적은 가짜 인용 표시(`[7]` 꼴)는 지운다. 빈 글은 지운 것으로 본다. 저장할 때 인용되지 않은 출처는 목록에서 빠지고 번호를 다시 매긴다. 메인의 판단("출처 없는 문장은 쓰지 말 것"은 사람 편집에도)을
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
- 시험: 규칙(출처 없음·검색 집합 밖·다른 갈래·지어낸 수치·근거 없는 정책류 이름이 버려짐, 0건 갈래, 출처 목록 = 인용된 자료·번호 일치,
  분류 — 영문 국내 논문·영문 국가 과제 보고서는 국내·국내 기관 태그·국가 정보·사내 티어 특허, 편집 검증·번호 다시 매기기·글 안의 `[7]` 지움·
  출처를 만들 수 없음, 원본 출처 목록 대조 — 지어낸 출처·바꿔 친 제목·출처 없는 문장이 보이지 않음, 자료 목록은 AI 실패 구획에서만, 소유자 키
  → 범위), 유스케이스(전 과정, AI 실패·호출 오류·전부 걸러짐, 자료 없음 → AI 안 부름, 관련도 하한 아래 자료 빠짐, 공용 계정 internal 제외
  (저장소가 내줘도), 저장소를 받는 주체 = 소유자, 외부 전송 범위 false — 외부 프롬프트에 internal 없음·로컬이 쓰면 포함, 원본 출처 목록 meta,
  검색 포트는 요청 때만, 실시간 검색 꺼짐·실패), REST(로그인·404·스위치 off·한글 파일 구획 6개·출처 표·내부 번호 없음·편집 422·409·
  다시 만들기·AI 실패·공용 계정·관리자가 공용 계정 보고서를 다시 만들거나 공용 계정 과제에 만들어도 internal 0건·공용 경로 저장 규칙 —
  만들기 422·출처 없는 문장/지어낸 번호 422·앱 칸은 지금 값 유지·문장 고치기 통과·규칙이 깨지면 일반 문구·꺼진 앱에서 공용 PUT 422·하루 일 없음), 웹 vitest 11 + e2e 2(한 자씩 입력·한글 파일·390px 고치기 편집기).

## 남은 문제
- 사람이 고친 문장 **글**(전용 경로·공용 경로 모두)은 출처 번호 규칙만 통하고 글 자체(수치·이름)는 검사하지 않는다 — 사람의 판단에 맡긴다.
  지어낸 출처·출처 없는 문장·앱이 정한 칸은 어느 경로로도 바꿀 수 없다.
- `grounding.ungrounded` 는 정책·계획류 이름과 두 자리 이상 숫자만 본다 — 자료에 있는 이름을 조금 다르게 쓴 문장은 버려지고, 지어낸 기관 이름·
  한글 수사는 걸리지 않는다(제안서 생성과 같은 성향).
- 실시간 검색 결과는 저장소에 들어간 뒤 같은 하한으로 다시 걸러진다 — 실시간으로 받았어도 질의와의 관련도가 하한 아래면 보고서에 들지 않는다
  (생성 근거와 같은 기준을 지키려는 선택). LiveSearch 세션은 같은 (소유자, 입력)이면 최대 3시간 이어 쓰므로 그 안의 [다시 만들기]는 실시간
  검색을 새로 돌리지 않을 수 있다(저장 자료 검색·AI 는 새로 돈다).
- OpenAlex 문서에는 국가 정보가 저장되지 않아(적재 코드 무변경) 국내 기관 태그가 없는 OpenAlex 자료는 모두 국외다.
