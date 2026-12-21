# ADR 0104 — 특허 문서 3종: 선행기술 조사서 → 직무발명 신고서 초안 → 명세서·청구항 초안, 모두 "변리사 검토용 초안" (2026-12-21, feat/patents)

## 맥락
소유자 요구(완료 기준):

- 순서대로 이어지는 문서 3종 — **선행기술 조사서 → 직무발명 신고서 초안 → 특허 명세서·청구항 초안.**
- 직무발명 신고서: 사내 양식 원본이 `data/templates/` 에 있으면 그 양식, 없으면 **항목 정리본**. **발명자·기여도 칸은 빈칸.**
- 명세서·청구항: **도면 부호·용어 일치 점검**(도메인 규칙 + 시험).
- 모든 문서에 **"변리사 검토용 초안"** 표시. **출원 서류로 바로 쓰는 기능 금지**(전자출원 서식·제출 기능 없음).
- 공개 특허 작성 스킬을 참고하면 라이선스를 먼저 확인·보고 — **참고하지 않았다**(메인 결정, 라이선스 문제를 피한다). 외부 자료·템플릿을
  내려받지 않았고, 항목 이름은 일반적인 특허 명세서·직무발명 신고 항목을 앱 쪽에서 직접 정했다.

공통 원칙(AI 글에 입력·자료에 없는 수치·실적·출처 금지, 검색 방식·임계치 불변, 공용 계정 internal 제외, 화면에 내부 번호 금지)도 그대로.

## 결정
### 문서 종류·흐름 (`application/usecases/patents.py PatentDesk`)
작업 문서 세 종류 `prior_art`·`invention_disclosure`·`patent_spec`(이미 `DocKind` 에 있다). 앞 문서에서 다음 문서를 만들고, 다음 문서의
`content.source` 가 앞 문서 id 를 가리킨다(`prior_art_doc_id`·`disclosure_doc_id`). 과제 폴더는 앞 문서의 것을 이어받는다.
화면의 단계 표시는 `chain`(앞 문서 = 출처, 다음 문서 = 이 문서를 출처로 삼은 가장 최근 것).

1. **선행기술 조사서** `POST /v1/patents/ai/prior-art {run_id | plan_doc_id, project_id?}`
   - 과제 글: 앱 제안서(공용 입구 `ProposalValues` — 별지 제2호 항목 제목·목적·방법·기술적 중요성·기대효과(기술)·활용) 또는 연구계획서
     (별지 제3호 과제명·최종목표·차별성·기술적 중요성·기대효과(기술)·활용계획). 앱 칸(선행연구 표·판정사유·서명·개인정보)은 근거가 아니다.
   - **검색은 이 요청 때만** — 기존 실시간 검색(`LiveSearch.prepare`, ② 와 같은 인스턴스·방식·24시간 캐시, KIPRIS 국내 특허 포함. 제안서면
     그 제안서의 ② 입력 그대로, 연구계획서면 주제 한 줄) → 문서 소유자 기준 저장소(`repository(owner_principal(owner))`, 공용 계정은 internal
     제외) `hybrid_search` → 기존 관련도 하한(`relevance.filter_chunks`, `overlap.yaml evidence_floor` 그대로) → 자료원별 보충 검색.
     생성 근거·연구동향보고서·예상 성과와 같은 방식이다. 예약·하루 일·구독 없음.
   - 표(`rules.pick_patents`): **특허(doc_type patent)만** 검색 순위대로 `max_patents`(10)까지. 번호(출원번호 — 공개 번호, 13자리는
     `10-2024-0000001` 꼴)·명칭·출원인 기관(`raw.applicants` → 없으면 기관 표기, 사람 이름 없음)·요지(초록 → 발췌 **그대로** 앞 300자)·연도·
     자료원·링크(공개 자료만). **발명자 이름은 싣지 않는다**(적재 코드도 저장하지 않지만 표가 `raw` 의 다른 칸을 읽지 않는다). 내부 문서 번호 대신
     지문 `ref`(자료원·제목·연도 sha256 16자).
   - AI(`parts.ask("patents")`, 지시문 `prompts/patents_prior_art.md`) 1회: 조사 대상 기술 요약(허용 글 = 과제 글) + 특허별 대비 분석
     (공통점·차이점, 허용 글 = 과제 글 + **그 특허의** 명칭·출원인·요지 — 출처 대조). 표식(`D1`…)은 프롬프트에만, 검색 집합 밖 표식·같은 특허
     두 번·차이점 없음은 버린다. 저장할 때 표식은 지운다.
   - 검색식 = 저장 자료 검색에 쓴 글(과제 제목·목적·방법) + 실시간 검색어, 조사 시각 = 요청 시각.
2. **직무발명 신고서 초안** `POST /v1/patents/{조사서 id}/ai/disclosure`
   - 항목 key(`rules.patents.DISCLOSURE_ITEMS` — 양식 원본이 들어오면 같은 key 로 `config/forms/` 에 서식 등록할 수 있게 정했다):
     `invention_title` 발명의 명칭 · `tech_field` 기술 분야 · `background` 배경기술 · `problem` 해결하려는 과제 · `solution` 과제의 해결
     수단 · `effects` 발명의 효과 · `embodiment` 실시 예 (AI) / `prior_art` 선행기술 조사 결과 · `related_project` 관련 과제 (앱 — 규칙
     문장) / `disclosure_status` 공개 여부 (사람) / `inventors` 발명자 · `contribution` 기여도 (**늘 빈칸** — 서식 kind `blank`).
   - 허용 글: 명칭·기술 분야·과제·해결 수단·실시 예 = 과제 글 + 대비 분석의 차이점, 배경기술 = 과제 글 + 선행 특허 글 + 대비 분석,
     효과 = 과제 글의 기대효과·활용·목적 항목만(없으면 빈칸 + "직접 적어 주십시오").
   - **사내 양식 원본 없음**(메인 확인 — 받은 규정 5종에 「지식재산권 관리 규정」이 없다). 그래서 항목 정리본이고 화면·한글 파일에
     "사내 양식과 항목이 다를 수 있습니다". `config/forms/` 에 서식을 더하지 않았다(서식 10종 고정 시험과 부딪힌다 — B7 과 같은 판단).
3. **특허 명세서·청구항 초안** `POST /v1/patents/{신고서 id}/ai/spec`
   - 명세서 항목: 기술 분야·배경기술·해결하려는 과제·과제의 해결 수단·발명의 효과·도면의 간단한 설명·발명을 실시하기 위한 구체적인 내용 +
     부호의 설명(부호·이름 표) + 청구범위(독립항 1~3, 종속항은 **남은 앞 청구항만** 인용, 번호 다시 매김, 독립항이 없으면 청구항 없음,
     글 앞의 "제n항에 있어서"는 떼고 `refers` 로만 — 한글 파일은 `【청구항 n】 제m항에 있어서, …`).
   - 허용 글 = 신고서의 해당 항목(사람이 고친 값 포함) + 과제 글. **도면은 만들지 않는다** — "도면은 직접 그려 주십시오".
   - 만든 뒤 **자동 점검**(`patent_terms.check`) → `content.check`.

### AI 글 검사 (`rules.patents.unsupported`)
모든 AI 문장은 공용 규칙 `invented_claims.invented` 를 지난다 — 글을 **600자 창**으로 나눠 넘긴다. 특허 문서에 맞춘 것:
- 도면 번호("도 1")·서수("제1")·청구항 번호는 지운 뒤 수치 대조(사실 수치가 아니다 — `patent_terms.strip_structure`).
  **괄호는(독립 검토 반영, 메인 결정)** 그 초안의 부호의 설명에 있는 부호이면서 **괄호 앞 이름이 그 부호의 이름과 맞는 것만** 지운다
  ("제어부(120)"). "임계값(60)"·"속도(300)"·이름이 다른 "판단부(120)"·부호표에 없는 괄호의 숫자는 수치로 남아 대조된다(괄호 없이 적은 것과
  같다). 신고서·조사서(부호 없는 글)는 괄호 숫자를 지우지 않는다. 범위·여러 부호 괄호는 모든 부호가 부호표에 있고 앞 이름이 그 가운데 하나일 때만.
- **부호의 설명 줄의 이름이 신고서 값·과제 글(허용 글)에 낱말로 없으면 그 줄을 버리고, 그 부호를 쓰는 문장·청구항도 버린다**
  (`sign_name_grounded` — AI 가 `{"sign": "60", "name": "임계값"}` 처럼 수치를 부호로 꾸미는 길을 막는다). 메인 지시의 "그 초안 본문·신고서·
  과제 글"에서 **초안 본문은 근거로 세지 않았다** — 꾸민 이름은 늘 초안 본문("임계값(60)")에 있으므로 본문을 근거로 치면 막지 못한다.
  그래서 신고서 실시 예 등에 구성요소 이름이 없으면 명세서의 그 부호 문장이 빠진다(신고서를 고친 뒤 다시 만들면 된다).
- 구성요소 이름 "○○부"·"○○ 기구"는 기관 이름이 아니다(`terms=` 로 허용 — 다만 정부 부처 "…교통부" 등은 그대로 기관).
- **실험·시험·측정·검증 결과 주장**("시험 결과 …", "입증되었다", "실증 시험에서 오경보가 없었다", "현장 시험 중 … 발생하지 않았다",
  "현장에 적용한 결과 … 줄었다" — 시험·실험·실증·적용·시범 운영 + 에서|중|결과 뒤의 지난 일 서술)은 허용 글에 같은 서술이 없으면 버린다(`result`).
  동작 설명("시험 중에 … 보낸다"·"적용하여 감지한다")은 걸리지 않는다.
- **발명의 효과**는 과제 글과 내용 낱말(두 글자 이상, 일반어 제외)이 하나 이상 겹쳐야 한다(`effect`).
버린 수는 이유별로 저장·표시("근거를 확인하지 못한 AI 문장 n개를 뺐습니다 — …"). AI 실패(호출 실패·형식 오류·대기 상한)는 표·앱 칸은 남기고
AI 칸은 빈칸 + 사유, 응답은 왔는데 남은 문장이 없으면 실패가 아니다.
외부 전송 범위(`llm.yaml external_llm.include_internal`)가 false 면 internal 특허는 외부 프롬프트에 넣지 않고(로컬 프롬프트에만), 신고서에
**칸마다** 그 칸을 쓴 프롬프트에 internal 자료가 들었는지(`internal_sections` — 한 번의 프롬프트가 AI 칸을 모두 쓰므로 외부 모델이 공개 자료만으로
답했으면 AI 칸은 깨끗, 로컬 대체·전부를 준 프롬프트면 AI 칸 전부, 표에 internal 특허가 있으면 선행기술 조사 결과 칸)를 남겨 명세서의 외부
프롬프트에서 `INTERNAL_CARRIERS`(배경기술·선행기술)와 그 칸들을 함께 뺀다(로컬 프롬프트에는 전부).

### 도면 부호·용어 일치 점검 (`domain/rules/patent_terms.py`, 순수, AI 없음)
본문·청구항의 "구성요소명(부호)" 꼴을 모은다. 부호 꼴 `10`·`10a`·`100-1`·`10'`, 괄호에 여럿(`(10, 20)`)이면 "쓰였다"로만 센다(이름과 묶지 않음).
단위·연도·다섯 자리 이상은 부호가 아니다. 이름은 괄호 앞 어절부터 앞으로(꾸밈 낱말·조사·어미 앞에서 멈춤, "제1"은 이름, 세 어절까지), 부호의 설명에
적힌 이름이 괄호 앞 글의 끝과 맞으면 그 이름 그대로("회로 기판"). 띄어쓰기는 무시하고 견준다. 갈래(순서대로):
`sign_names` 같은 부호에 다른 이름 · `name_signs` 같은 이름에 다른 부호 · `undescribed_sign` 부호의 설명에 없는 부호 · `unused_sign` 부호의 설명에만
있는 부호 · `claim_term` 청구항의 구성요소(부호 단 이름, "상기 ○○")가 발명의 설명에 없음(낱말 경계 — "센서" ≠ "센서부") ·
`claim_unsupported`(경고, 버리지 않음) 청구항의 구성요소가 신고서 값·과제 글 어디에도 없음("발명자 확인 필요" — 앱 칸 `SpecContent.basis`).
부호가 아닌 괄호: 1900~2099 네 자리(연도 — 부호표에 있으면 부호), 줄 머리 열거 "(1) …". 범위 "(10 내지 30)"·"(10~30)" 는 두 끝과 그 사이의
부호표 부호를 쓰인 것으로 센다. 이름 앞 구절 경계("도 1에 도시된 바와 같이 장치(100)" → "장치"). 사람이 고친 글은 점검만 한다(버리지 않음).
점검은 만든 뒤, 공용 경로로 저장할 때마다(저장 규칙이
다시 계산), `POST /v1/patents/{id}/check`(저장 전 글을 주면 그 글 — 저장하지 않음)에 돈다.

### 저장 규칙 (공용 `POST /v1/projects/{id}/docs`·`PUT /v1/docs/{id}`, `DOC_KINDS` + `ctx.add_doc_guard`)
세 종류 모두 공용 경로로 **만들기는 거절**. 고치기는 사람이 고칠 칸만 받고 앱 칸은 지금 값:
조사서 = 요약 문장·대비 분석(표에 있는 특허의 공통점·차이점) / 표·검색식·조사 시각·과제 글은 지금 값. 신고서 = AI 항목·공개 여부 /
**발명자·기여도는 무엇을 보내도 빈칸**, 선행기술 조사 결과·관련 과제는 지금 값. 명세서 = 본문·부호의 설명(부호 꼴 검사)·청구항(첫 항 독립항,
종속항은 앞 청구항만) / 점검 결과는 다시 계산. 사람이 고친 글 자체는 검사하지 않는다(사람의 판단 — B7 과 같다). 기능이 꺼지면 틀이 이 종류를
공용 경로로 만들거나 고칠 수 없게 한다.

### "변리사 검토용 초안" 표시
`REVIEW_BANNER = "변리사 검토용 초안 — 출원 서류로 바로 쓰지 마십시오"` — 세 문서 내용(`banner`), 모든 응답(`banner`), 모든 화면 맨 위
(`ReviewBanner`), **한글 파일 첫 줄**. 출원번호 칸·출원인 서명·제출 단추·전자출원 서식은 없다.

### 한글 파일 `GET /v1/patents/{id}/hwpx`
기능 전용 정리본 렌더러 — 포트 `application/ports/patent_renderer.PatentRendererPort.render(spec, values, *, banner, notices)`, 어댑터
`adapters/rendering/patent_draft.PatentDraftRenderer`(python-hwpx, 첫 줄 = banner, 이름, 안내 줄, 묶음·항목, 보안 F: sanitize → 글 노드 →
`verify_hwpx` 재파싱). 공용 `FormRendererPort` 정리본은 첫 줄이 "항목 정리본…"이라 "첫 줄 = 변리사 검토용 초안"을 지킬 수 없어 따로 뒀다
(공용 렌더러는 고치지 않음). 서식 정의는 코드 안(`rules.patents.PRIOR_ART_FORM`·`DISCLOSURE_FORM`·`SPEC_FORM`, renderer `outline`).

### REST·화면
| 경로 | 뜻 |
|---|---|
| `POST /v1/patents/ai/prior-art` | 조사서 — 검색·AI (201, `cancel_on_disconnect`) |
| `POST /v1/patents/{id}/ai/disclosure` | 조사서 → 신고서 (AI) |
| `POST /v1/patents/{id}/ai/spec` | 신고서 → 명세서·청구항 (AI, 자동 점검) |
| `POST /v1/patents/{id}/check` | 부호·용어 점검 — AI 없음, 저장 안 함, 몸통 `PatentsCheckIn` 선택 |
| `GET /v1/patents`(`?project_id=`) · `GET /v1/patents/{id}` · `GET /v1/patents/{id}/hwpx` | 목록·한 건(공유받은 사람은 지금 버전)·한글 파일 |

로그인한 누구나(사번·공용 계정), 자기 것만 — 남의 것·다른 종류·없는 것은 같은 404, 단계가 맞지 않으면 409. AI POST 는 `/ai/` 구간(공용 계정
상한 규약). 응답은 `ctx.clean_data`, 내부 번호·표식 없음. 요청 모델 이름은 `Patents…`.
웹 `web/src/features/patents/`: 메뉴 자리 `patents`("연구작업실 › 특허 문서"), `/patents`(내 특허 문서 + 과제 고르기 → 제안서·연구계획서 고르기 →
[선행기술 조사 시작]), `/patents/:id`(맨 위 표시, 세 단계 표시, 종류별 고치기 — 치는 동안 저장하지 않고 [저장], [다음 문서로], [한글 파일
내려받기], 명세서는 점검 목록 + [다시 점검]). 과제 폴더 동작 "특허 문서 만들기"(제안서·연구계획서가 있는 과제만), 문서 종류 셋 → `/patents/:id`.
가짜 모드: `adapters/fake/patents.py`(가짜 AI — 버려야 할 문장·부호 문제를 일부러 섞음, 저장소 대역 — 가짜 모드 저장소에는 특허가 없고 실시간
검색이 꺼져 있어 검색 질의 낱말로 지은 "(가짜 특허)" 2건을 검색 결과 앞에 붙임).

### 스위치·되돌리기
`config/patents.yaml enabled: false` → `/v1/patents` 아래 404, `/healthz features.patents=false` 로 메뉴·과제 폴더 동작이 숨고, 공용 경로로 세 종류를
만들거나 고칠 수 없다(읽기·지우기는 그대로). 만든 문서는 지우지 않는다. 상한(`max_patents`·`max_claims`·`max_independent`·`max_signs`·길이)은 같은 파일.

## 결과
- 새 파일만: `domain/models/patents.py`, `domain/rules/patents.py`·`patent_terms.py`, `application/ports/patent_renderer.py`,
  `application/usecases/patents.py`, `adapters/rendering/patent_draft.py`, `adapters/fake/patents.py`, `adapters/llm/prompts/patents_*.md`(3),
  `compose_ext/patents.py`, `entrypoints/api/ext/patents.py`, `config/patents.yaml`, `web/src/features/patents/*`, `web/e2e/patents.spec.ts`, 시험 5개.
  공용 파일·기존 검색 코드는 고치지 않았다(부르기만). import-linter 계약은 기존 패키지 계약으로 충분(새 경계 없음).
- 시험: pytest +124(부호·용어 55 · 규칙 43 · 렌더러 6 · 유스케이스 13 · REST 7, 독립 검토 반영 포함), vitest +7, e2e +1(메뉴 → 과제 고르기 → 세 문서 → 점검 → 한글 파일 3개
  첫 줄 확인 → 390px).

## 남은 문제
- **사내 직무발명 신고서 양식 원본 필요** — 들어오면 `config/forms/<id>.yaml`(같은 항목 key, `doc_kind: invention_disclosure`, 발명자·기여도
  `kind: blank`)로 등록하고 한글 파일을 `FormRendererPort` 원본 모드로 바꾸는 작업이 남는다(원본 모드에서 "변리사 검토용 초안" 줄을 어디에 둘지는
  그때 정한다 — 양식 단락을 건드리지 않는 원칙 ADR 0077 과 부딪힌다).
- 부호표 이름의 근거를 허용 글로만 보므로, 신고서에 없는 구성요소 이름을 쓴 명세서 문장은 빠진다(과하게 버리는 쪽). 허용 글에 있는 이름을 수치에
  붙이는 길("임계값"이 신고서에 있으면 `{"sign":"60","name":"임계값"}`)은 막지 못한다 — 그래서 "변리사 검토용 초안"이다.
- 이름 잡기는 어절 규칙이라 "조사처럼 끝나는 낱말"이 든 이름은 부호의 설명에 적혀 있어야 온전히 잡힌다. 괄호에 부호가 여럿인 꼴은 이름 갈래에서 빠진다.
- `invented_claims` 의 한계(지어낸 회사 이름이 허용 글의 "주식회사"와 겹치면 통과 등)는 그대로다. 기술적 사실 주장(원리·구조)의 진위는 보지 않는다 —
  그래서 모든 문서가 "변리사 검토용 초안"이다.
- 한/글로 직접 열어 본 적은 없다(zip·XML 재파싱과 글 순서만 시험).

## 덧붙임 (2026-12-21, E1) — [특허 출원 완료] 표시와 홍보문에 줄 상태

연구과제 홍보문 단계화(E 단계)에서 시작·중간 홍보문은 "출원 전 기술 세부 내용 공개 주의"를 띄운다. 그 조건에 쓰는 상태를 이 기능이 낸다.

### 표시
- 과제마다 켬/끔 한 가지. **켠 날짜만** 저장한다 — 출원번호·출원일·출원인 같은 값은 받지 않는다(사람이 적지 않은 값을 앱이 지어낼 자리를 두지
  않는다). 특허 문서가 없는 과제에도 켤 수 있다(앱 밖에서 출원한 경우). 이미 켜진 것을 다시 켜면 날짜를 바꾸지 않는다, 껐다가 다시 켜면 그날.
- 모델 `domain/models/patent_filing.py`(`FilingMark{project_id, project_created_at, filed_on}`·`FilingStatus`), 규칙
  `domain/rules/patent_filing.py`(`has_patent_docs`·`mark_applies`·`filing_state`·`status`·`new_mark` — 순수 함수).
- 표시에 과제를 만든 시각을 함께 적는다. 과제를 지운 뒤 같은 id 로 **새로 만든** 과제에는 시각이 달라 옛 표시가 붙지 않는다(`mark_applies`).
  단 기존 제안서에서 옮긴 과제(`auto`)는 id 가 제안서 번호에서, 만든 시각이 제안서의 만든 시각에서 정해지므로, 되돌리기(`rra projects migrate
  --revert`) 뒤 같은 제안서로 다시 옮겨지면 표시가 다시 붙는다 — 같은 제안서·같은 주인이 켠 표시라 해롭지 않다(시험이 이 동작을 고정한다).
  그래서 과제를 지울 때 표시 파일을 따로 지우지 않는다.

### 저장
- 포트 `application/ports/patent_filing_store.py`(`PatentFilingStorePort` get·put·delete, `FilingStoreUnreadable`), 파일
  `adapters/patents/filing_store.py` — `data/patents/filing/<소유자 키>/<과제 id>.json`. 소유자 키는 제안서·사진·알림 저장소와 같은 가명 키이고
  꼴(`[a-z0-9][a-z0-9_-]{0,31}`)이 맞을 때만, 과제 id 는 `p-<12자>` 일 때만 경로 조각이 된다(사번 원문은 어디에도 없다). 폴더 700·파일 600,
  임시 파일에 쓰고 바꿔치기, 쓰기·지우기는 폴더 잠금 안.
- 깨진 파일(JSON 아님·모양 다름·다른 과제의 것)은 `<이름>.corrupt-<시각>` 으로 옮기고 `FilingStoreUnreadable` — 옮긴 파일이 남아 있는 동안 그
  과제의 읽기·쓰기·지우기는 닫힌다(공유 저장소 ADR 0103 과 같은 방식, 관리자가 치운다). REST 는 409 "특허 출원 완료 표시를 읽지 못했습니다".
- 가짜 모드는 메모리(`adapters/fake/patents.MemoryPatentFilingStore`). 백업 묶음 줄(`composition._FEATURE_BACKUP_DIRS`)은 메인이 더한다.

### 서비스·다른 기능이 읽는 법 (E 공통 인터페이스)
- `application/services/patent_filing.PatentFiling`(status·set·field·patent_filing), `PatentDesk.filing` 으로 조립(`compose_ext/patents.py`).
- `ctx.services["patents"].patent_filing(owner: str, project_id: str) -> tuple[bool, bool]` = (과제에 prior_art·invention_disclosure·patent_spec
  문서가 있음, 출원 완료 표시가 있음). 동기, 예외 없음. 원칙은 **읽지 못하면 출원 전으로 보고 주의를 띄운다**:
  - 문서 유무는 정리된 과제(`get_project` — 읽지 못한 문서의 연결은 버린다)의 종류와 **저장된(정리 전) 과제 파일의 연결 종류**를 합쳐 본다
    (`PatentFiling(project_store=parts.store)`). 특허 문서 파일(`doc.json`)이 깨져도 연결이 남아 있어 "문서 있음"이 사라지지 않는다. 지운 문서는
    `delete_doc` 이 연결을 끊으므로 남지 않는다.
  - 과제 파일이 깨졌거나(`ProjectUnreadable`) 표시 파일이 깨졌으면(`FilingStoreUnreadable`)·그 밖의 읽기 오류면 (True, False)
    (`rules.UNREADABLE_STATE`) — 표시만 켜 두고 문서가 없던 과제도 주의가 뜬다(조용히 안내도 주의도 없어지지 않게).
  - 없는 과제·남의 과제·꼴이 아닌 키는 (False, False).
- `ctx.services["outcomes"].chose_patent(owner: str, project_id: str) -> bool` = 그 과제의 예상 성과(안) 문서 가운데 **고른** 후보에 특허 갈래가
  하나라도 있음(`domain/rules/outcomes.chose_patent` — 고르지 않은 후보·논문은 세지 않는다). 동기, 예외 없음. **과제 연결(저장된 과제 파일)에
  예상 성과(안) 문서가 있는데 그 문서를 읽지 못하면 True**(주의 쪽, `OutcomeDesk(project_store=parts.store)`), 없는 과제·남의 과제는 False.
- 주의 판정 자체는 홍보문 기능의 도메인 규칙이다 — 여기서는 상태만 낸다. 2026-12-21 소유자 추가 결정으로 시작·중간 단계의 판정은 세 값:
  출원 완료 표시 → 안내 한 줄 "출원 이후 추가된 개선 내용은 공개 전 확인"(특허 문서 유무와 관계없이), 표시 없음 AND (특허 문서 있음 OR 예상 성과
  특허 고름) → 출원 전 주의, 그 밖 → 없음. 그래서 `patent_filing` 의 두 값은 서로 독립이다(문서 없이 표시만 켠 과제도 (False, True)).

### REST·화면
| 경로 | 뜻 |
|---|---|
| `GET /v1/patents/projects/{project_id}/filing` | `{has_patent_docs, filed, filed_on}` |
| `PUT /v1/patents/projects/{project_id}/filing` | `{"filed": bool}`(엄격한 참·거짓, 다른 칸 422) → 같은 모양 |

과제 주인·관리자(소유자를 찾는다)만, 공용 계정은 자기 과제 — 남의 것·없는 것 404, 과제 폴더가 꺼지면 404(AI 없음, PUT 은 공용 계정 상한과 무관).
과제 응답 칸 `patents = {filed, filed_on}`(`ctx.add_project_field`, 표시를 못 읽으면 그 칸만 빠진다). 웹 `features/patents/FilingPanel.tsx`
(과제 폴더 `projectPanels` "patent-filing", 모든 과제): 지금 상태 한 줄 + 켜기 전 안내(출원 전 주의가 뜨는 조건) + [특허 출원 완료로 표시] →
확인 창 "출원 완료로 표시하면 홍보문에서 출원 전 주의가 사라집니다." → [표시하기], 켜져 있으면 홍보문에 보일 안내 한 줄을 미리 알리고
[출원 완료 표시 끄기](바로).

### 되돌리기
`config/patents.yaml enabled: false` 면 경로·패널이 함께 숨고 `patent_filing` 서비스도 없다(홍보문은 그 조건을 거짓으로 본다). 표시 파일은
지우지 않는다(`data/patents/filing/` 를 지우면 표시가 모두 꺼진다).
