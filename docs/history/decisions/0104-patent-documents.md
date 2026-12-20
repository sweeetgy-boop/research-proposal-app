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
- 부호 괄호·도면 번호("도 1")·서수("제1")·청구항 번호는 **지운 뒤** 수치 대조(사실 수치가 아니다 — `patent_terms.strip_structure`).
- 구성요소 이름 "○○부"·"○○ 기구"는 기관 이름이 아니다(`terms=` 로 허용 — 다만 정부 부처 "…교통부" 등은 그대로 기관).
- **실험·시험·측정·검증 결과 주장**("시험 결과 …", "입증되었다")은 허용 글에 같은 말이 없으면 버린다(`result`).
- **발명의 효과**는 과제 글과 내용 낱말(두 글자 이상, 일반어 제외)이 하나 이상 겹쳐야 한다(`effect`).
버린 수는 이유별로 저장·표시("근거를 확인하지 못한 AI 문장 n개를 뺐습니다 — …"). AI 실패(호출 실패·형식 오류·대기 상한)는 표·앱 칸은 남기고
AI 칸은 빈칸 + 사유, 응답은 왔는데 남은 문장이 없으면 실패가 아니다.
외부 전송 범위(`llm.yaml external_llm.include_internal`)가 false 면 internal 특허는 외부 프롬프트에 넣지 않고(로컬 프롬프트에만), 신고서에
`internal_used` 를 남겨 명세서의 외부 프롬프트에서 배경기술·선행기술 칸을 뺀다.

### 도면 부호·용어 일치 점검 (`domain/rules/patent_terms.py`, 순수, AI 없음)
본문·청구항의 "구성요소명(부호)" 꼴을 모은다. 부호 꼴 `10`·`10a`·`100-1`·`10'`, 괄호에 여럿(`(10, 20)`)이면 "쓰였다"로만 센다(이름과 묶지 않음).
단위·연도·다섯 자리 이상은 부호가 아니다. 이름은 괄호 앞 어절부터 앞으로(꾸밈 낱말·조사·어미 앞에서 멈춤, "제1"은 이름, 세 어절까지), 부호의 설명에
적힌 이름이 괄호 앞 글의 끝과 맞으면 그 이름 그대로("회로 기판"). 띄어쓰기는 무시하고 견준다. 갈래(순서대로):
`sign_names` 같은 부호에 다른 이름 · `name_signs` 같은 이름에 다른 부호 · `undescribed_sign` 부호의 설명에 없는 부호 · `unused_sign` 부호의 설명에만
있는 부호 · `claim_term` 청구항의 구성요소(부호 단 이름, "상기 ○○")가 발명의 설명에 없음. 점검은 만든 뒤, 공용 경로로 저장할 때마다(저장 규칙이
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
- 시험: pytest +95(부호·용어 41 · 규칙 30 · 렌더러 6 · 유스케이스 11 · REST 7), vitest +7, e2e +1(메뉴 → 과제 고르기 → 세 문서 → 점검 → 한글 파일 3개
  첫 줄 확인 → 390px).

## 남은 문제
- **사내 직무발명 신고서 양식 원본 필요** — 들어오면 `config/forms/<id>.yaml`(같은 항목 key, `doc_kind: invention_disclosure`, 발명자·기여도
  `kind: blank`)로 등록하고 한글 파일을 `FormRendererPort` 원본 모드로 바꾸는 작업이 남는다(원본 모드에서 "변리사 검토용 초안" 줄을 어디에 둘지는
  그때 정한다 — 양식 단락을 건드리지 않는 원칙 ADR 0077 과 부딪힌다).
- 이름 잡기는 어절 규칙이라 "조사처럼 끝나는 낱말"이 든 이름은 부호의 설명에 적혀 있어야 온전히 잡힌다. 괄호에 부호가 여럿인 꼴은 이름 갈래에서 빠진다.
- `invented_claims` 의 한계(지어낸 회사 이름이 허용 글의 "주식회사"와 겹치면 통과 등)는 그대로다. 기술적 사실 주장(원리·구조)의 진위는 보지 않는다 —
  그래서 모든 문서가 "변리사 검토용 초안"이다.
- 한/글로 직접 열어 본 적은 없다(zip·XML 재파싱과 글 순서만 시험).
