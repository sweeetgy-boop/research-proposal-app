# ADR 0097 — 예상 성과 추천: 과제 글에서 특허명·논문명 후보(안) 각 0~5개, 같은 내용 제외, 고른 것만 연구계획서에 (2026-12-21, feat/outcomes)

## 맥락
소유자 요구(완료 기준):

- **예상 성과 추천**: 특허명·논문명 **각 0~5개**. 근거가 없으면 추천하지 않는다.
- 위치: **유사과제 확인 다음(②)**, **연구계획서 이어 쓰기 화면**, **과제 폴더**.
- 추천마다 **제목(안)**, **과제의 어느 내용에서 나왔는지**, **비슷한 기존 특허·논문 1~3건과의 차이점**.
- **기존 검색 포트**를 쓴다. **같은 내용이 이미 있으면 제외**, 비교할 것이 없으면 **"확인된 유사 건 없음"**.
- 화면 표기 **"예상 성과(안)"**. **고른 것만** 기대효과·활용방안에 넣는다.
- **0~5개 제한·중복 제외는 도메인 규칙 + 시험.**

## 결정
### 구조 (기능 이름 `outcomes`, 주소 `/v1/outcomes`, 스위치 `config/outcomes.yaml enabled`, 문서 종류 `expected_outcomes`)
- 도메인: `domain/models/outcomes.py`(설정 `OutcomesSettings`·`SameContentRule`·`SearchLimits`, 근거 항목 `BasisItem`, 기존 건 `Material`,
  표시 정보 `SimilarRef`, 후보 `Candidate`, 문서 내용 `OutcomesContent`), 규칙 `domain/rules/outcomes.py`(순수 함수).
- 흐름: `application/usecases/outcomes.OutcomeDesk` — `suggest`·`save_choices`·`apply`·`list_docs`.
- 조립: `compose_ext/outcomes.py` — 제안서 값은 공용 입구 `ProposalValues(parts.runs, parts.forms["bylaw_annex02"])`(ADR 0094),
  검색은 `parts.live_search`·`parts.repository`, 관련도 하한·키워드 규칙은 `config/overlap.yaml` 그대로, AI 는 `parts.ask("outcomes")`
  (llm.yaml 에 단계가 없으면 workspace), 가짜 모드 `adapters/fake/outcomes.FakeOutcomesLLM`, 지시문 `adapters/llm/prompts/outcomes.md`.
- REST: `entrypoints/api/ext/outcomes.py`.

### 입력(근거 항목)
- 앱 제안서(`run_id` — 초안 전이면 409) → 별지 제2호 글 항목(`PROPOSAL_BASIS_KEYS`: 과제명·중요도·목적·방법·기대효과 셋·실용화 계획).
  특이사항(앱이 쓴 유사과제 판정 문구)·제안자 칸·예산은 근거가 아니다.
- 연구계획서(`plan_doc_id`) → 별지 제3호 글 항목(`PLAN_BASIS_KEYS`). 선행연구 표·판정사유(앱이 엔진 결과로 쓴 칸)·참여연구원(이름)·
  연구개발비·서명 칸은 근거가 아니다. 이 기능이 넣은 줄("예상 성과(안): …")도 근거에서 뺀다(넣은 것이 다음 추천의 근거가 되지 않게).
- ② 입력(`idea` = `ProposalRequest` 꼴) → 입력 칸(가제·현재 상황·원인·한계·목표·연구방법·적용범위·차별화 방향).

### 검색 — 요청할 때만
- 실시간 검색: 앱 제안서면 그 제안서의 ② 입력, ② 패널이면 지금 입력을 그대로 `LiveSearch.prepare` 에(② 와 같은 세션·캐시).
  연구계획서는 ② 입력이 없어 연구동향보고서와 같은 꼴(주제 한 줄 = 과제 글)로.
- 저장 자료: 과제 글(제목·목적·방법·기대효과, 300자)로 `hybrid_search` → `relevance.filter_chunks` → 자료원별 보충 검색(생성 근거·
  연구동향보고서와 같은 방식). 특허(doc_type `patent`)·논문(doc_type `paper`)만 갈래별 상한(`search.patent`·`paper` 8)까지.
- **자료 범위는 문서 소유자 기준**(연구동향보고서의 `owner_principal` 을 그대로 쓴다) — 공용 계정 문서는 저장소 internal 제외 +
  고르는 단계에서도 internal 제외. 외부 모델 전송 범위는 `llm.yaml external_llm.include_internal`(연구동향보고서와 같은 방식).
- 예약·하루 한 번 할 일·자동 수집 없음. 검색 방식·임계치·차단 판정은 바꾸지 않았다.

### AI 와 검증 (`rules.check_candidates`)
AI 는 갈래마다 `{title, basis: [항목 key], similar: [표식 D1…], difference}` JSON 만. 후보마다:
1. 모양(제목이 비거나 120자 초과·내부 번호 섞임) → `bad_shape`. 제목·차이점의 HTML 꼴(`<b>…</b>`·`<br/>`·`&lt;…&gt;`, script·style 은
   안의 글까지)은 먼저 지운다(`rules.strip_html`).
2. 근거 key 가 글이 있는 근거 항목이어야 한다(모르는 key 는 떼고, 남는 것이 없으면 `basis`).
3. 유사 건 표식: 검색 집합 밖 `similar_outside`, 다른 갈래(특허 ↔ 논문) `similar_branch`, 4개 이상 `similar_many`. **0개면 버리지 않고**
   차이점 칸 = "확인된 유사 건 없음". 유사 건이 있는데 차이점이 비면 `no_difference`.
4. 지어낸 주장: 제목·차이점(각 120·400자 이하 — `invented` 에 600자 넘게 넘기지 않는다)을 공용 규칙 `invented_claims.invented` 로.
   허용 글 = 그 후보의 근거 항목 글 + 가리킨 기존 건의 제목·발췌·기관. 걸리면 `invented`.
   - 검토(#236)에서 지어낸 사람 이름·"○○기술원"·영문 고유명사·주소·실적 주장이 지나가는 것이 드러나 **공용 규칙에 갈래를 더했다**
     (메인 허락, 이 PR 에 한해): `person`(띄어 쓴 호칭 앞 두~네 글자 — "홍길동 교수의", "김철수 박사 팀"; 호칭 앞 일반어·붙여 쓴 직위 제외),
     `org` 접미사 "기술원·과학원·개발원·평가원·정보원·교육원 …"(낱말 "원" 하나는 지원·자원과 헷갈려 넣지 않음) + 직책 "책임연구원" 등은
     기관 아님, `latin_name`(첫 글자 대문자·셋 이상·소문자 섞인 라틴 낱말 — "Siemens"; 기술 약어·`COMMON_LATIN_TERMS`(Transformer·
     Kalman …) 제외, 한글 문장은 첫 낱말도 본다 — 검토자 예 "Siemens 연계 …" 가 첫 낱말이다), `url`(`http(s)://`·`www.`),
     `superlative` 확장(상용화에 성공·등록 완료·출원 완료·게재 확정·인증 획득). 기존 B2·B6 시험은 그대로 통과한다.
5. **같은 내용 제외** (`same_content`, 설정 `same_content`): 정규화(NFKC·소문자·글자와 숫자만)한 제목이 같으면 같은 내용. 아니면 두 제목 모두
   낱말이 `min_words`(2) 이상일 때 **낱말 겹침 비율 = 2|A∩B| / (|A|+|B|)**(낱말은 조사를 뗀 어간, 이어 주는 말 `TITLE_STOPWORDS`
   "및·그·의·이·를·을·에·대한·관련" 제외)이 `word_overlap`(**0.85**, 검토 뒤 0.8 에서 올림) **이상**이면 같은 내용.
   검색된 기존 건(두 갈래 모두)과 같으면 `same_existing`, 앞서 남은 후보(두 갈래 모두)와 같으면 `duplicate`.
   - 0.85 근거(검토자 표, `tests/domain/test_outcomes_rules.py SAME_TABLE`): "딥러닝 기반 궤도 균열 검출" ↔ "… 교량 …"(대상어가 다름, 0.8)은
     다른 내용, "… 장치" ↔ "… 장치 및 그 방법"(0.89~0.91)은 같은 내용, "…에 대한 연구" ↔ "… 연구" 는 같은 내용.
   - **한계**: 낱말 수만 보므로 일곱 낱말 이상 제목은 대상어 하나가 달라도 같은 내용으로 볼 수 있다(6/7 → 0.857). 반대로 짧은 제목은
     끝말(장치·방법) 하나만 달라도 다른 내용이다. 표본이 쌓이면 설정 값만 바꾼다.
6. **0~5**: 검증을 지난 것 가운데 갈래마다 앞에서부터 `max_per_branch`(설정, 5 를 넘게 둘 수 없다)개, 나머지는 `over_limit`.
   응답에서 갈래마다 살펴보는 수도 `inspect_per_branch`(12)까지.
   - 설계안 ①(먼저 5개로 자름)과 달리 **검증 뒤에 자른다** — 버린 후보가 다섯 자리를 차지해 좋은 후보가 밀려나지 않게. 결과는 늘 0~5.
- 버린 수는 이유별로 문서에 남기고 화면에 "근거를 확인하지 못했거나 이미 있는 내용이라 뺀 후보 n개 — …".
- 갈래에 남은 후보가 0 이면 "추천할 예상 성과가 없습니다(근거 부족)". **AI 실패**(오류·한도·무응답·형식 오류)는 후보 없음 + 사유
  ("AI가 예상 성과(안)를 만들지 못했습니다 — 사유: …") — 빈 추천을 성공처럼 보이지 않게 갈래 안내 대신 이 안내만.

### 문서 (`expected_outcomes`, 과제에 달림 — ② 에서 받은 것은 과제 없이)
- content: `source`(출처 종류·과제명), `basis`(근거 항목 글 — 800자), `candidates`(갈래·제목(안)·근거 key·이름·유사 건 표시 정보 = 지문(자료원·제목·
  연도 해시)·제목·기관·연도·자료원·링크 — 내부 문서 번호 없음·차이점), `chosen`, `search`(시각·검색어·갈래별 찾은 수·실시간 검색 상태),
  `dropped`, `ai`, `applied`(넣은 기록 — 계획서·버전·후보·시각, 최근 20).
- 공용 경로 저장 규칙(`DOC_KINDS = ("expected_outcomes",)` + `ctx.add_doc_guard`): 만들기 422("[예상 성과(안) 받기]로만"), 고치기는 `chosen` 만
  (모르는 후보 id 는 422) — 후보·유사 건·검색 요약·근거는 지금 값.

### 고른 것만 넣기 (`POST /v1/outcomes/{doc_id}/apply {plan_doc_id, base_version}`)
- 고른 후보만 규칙 문장(AI 글 아님)으로 연구계획서 **기대효과 — 기술적 측면**(`effect_technical`): "예상 성과(안): 특허 「…」",
  **활용방안 — 성과확산 방안**(`dissemination`): "예상 성과(안): 특허 「…」 출원 검토"/"…논문 「…」 게재 검토" 끝에 덧붙인다. 같은 줄이 있으면
  다시 넣지 않는다.
- 그 내용은 **연구계획서의 저장 규칙**(`ctx.guard_content("research_plan", plan, content, who)` — 서명 칸 빈칸·연구개발비 다시 계산 등 B2 규칙,
  연구계획서 기능이 꺼져 있으면 그 종류는 거절)을 지난 뒤 `projects.save_doc(base_version=…)`. 거절이면 그 안내 그대로 422, 버전이 다르면 409.
- 제안서(run) 본문에는 이번에 넣지 않는다 — ②·과제 폴더에서는 고르기만 저장하고, 연구계획서를 만든 뒤 연구계획서 화면 패널의 [넣기]로 반영.

### REST
- `POST /v1/outcomes/ai/suggest {run_id | plan_doc_id | idea, project_id?}`(201, `/ai/` — 공용 계정 상한에 센다, `cancel_on_disconnect` 499),
  `GET /v1/outcomes?project_id=`, `GET /v1/outcomes/{doc_id}`(공유받은 사람은 지금 버전), `PUT /v1/outcomes/{doc_id}/choices {base_version, chosen}`,
  `POST /v1/outcomes/{doc_id}/apply`(AI 없음 — 일반 요청). 로그인한 누구나(사번·공용 계정), 자기 것만 — 남의 것·다른 종류·없는 것은 같은 404.
- 요청 모델 `OutcomesSuggestIn`·`OutcomesChoicesIn`·`OutcomesApplyIn`. 응답 글은 `clean_data`, 내부 번호·프롬프트 표식 없음, 점수·확률 없음.

### 웹 — 공용 패널 자리 (이 기능에 한해 공용 틀 변경)
- `FeatureManifest.panels?: {slot: "precheck" | "plan", id, lazy|element, order?, staffOnly?}[]`(`app/feature.ts` — 자리마다 받는 값 `PanelSlotProps`),
  `registry.ts` 가 모은다(`panels`, `panelsFor`, 같은 자리·같은 이름은 등록 오류), 그리는 부품 `app/FeaturePanels.tsx`(패널마다 오류 경계 +
  Suspense, 서버 스위치·사번 전용 반영). 화면에는 한 줄씩:
  - ② `routes/Precheck.tsx` — 결과 아래·[다음] 막대 위: `<FeaturePanels slot="precheck" props={{ idea: base }} />`
  - 연구계획서 `features/plans/PlanDoc.tsx` — 연구개발비 표 아래: `<FeaturePanels slot="plan" props={{ planDocId, planVersion, projectId }} />`
    (계획서 `<form>` 안이라 패널은 form 을 쓰지 않고 단추는 모두 type="button").
- `FeaturePanels` 는 **새 호출을 하지 않는다** — 서버 스위치는 화면 틀이 이미 읽은 `/healthz` 캐시만 본다(`enabled: false` 관찰자). 캐시가 비었으면
  켜진 것으로 그린다. (처음에는 `useViewer` 를 썼는데 ② 화면에 `/healthz` 호출이 하나 늘어 기존 ② 시험이 요청 몸통을 읽다 깨졌다.)
- **[넣기]와 계획서의 저장 안 한 고침**(검토 #236): 계획서 칸에 저장하지 않은 고침이 있을 때 넣으면 서버 값에는 들어가지만 화면 칸에는
  안 보이고, 이어서 [저장]하면 넣은 줄이 조용히 지워졌다. → `PanelSlotProps.plan.dirty`(PlanDoc 의 저장 안 한 고침 수 > 0)를 더하고,
  dirty 면 [넣기]를 막고 "계획서를 먼저 저장해 주십시오". 넣은 뒤에는 계획서 문서 캐시를 무효화해 넣은 줄이 칸에 보인다.
- 연구계획서 패널의 기본 선택은 **이 과제에서 받은 것만**이다. 다른 과제·과제 없는 ② 문서는 목록(출처 과제명 표시)에서 사람이 고를 때만.
- `features/outcomes/`: 과제 폴더 패널(`projectPanels`, 앱 제안서나 연구계획서가 있는 과제 — 계획서가 있으면 그 글로 받고 [넣기]는 가장 최근 계획서에),
  ② 패널(지금 입력으로 받기), 연구계획서 패널(이 계획서로 받기 또는 같은 과제·② 단계에서 받은 것 골라 [넣기]), 한 건 화면 `/outcomes/:docId`(문서 카드).
  고르기는 확인란(클릭만으로 저장하지 않음) → [고른 것 저장] 또는 [기대효과·활용방안에 넣기](바뀐 고르기를 먼저 저장).
- **② 의 선택을 잇는 법(가장 단순한 쪽)**: ② 패널이 받은 문서는 과제 없이 저장되고 문서 id 를 sessionStorage(`rra.outcomes.idea.<입력 지문>`)에
  둔다 — 같은 입력이면 새로 고쳐도 같은 문서·고른 것이 보인다. 연구계획서 화면 패널은 같은 과제의 문서 + 과제 없는 ② 문서(최근 6개)를 골라
  넣을 수 있다. 제안서·과제에 자동으로 옮기지는 않는다.

### 스위치·되돌리기
- `config/outcomes.yaml enabled: false` → `/v1/outcomes` 404, `/healthz features.outcomes` false, 세 패널 숨음, 공용 경로로 이 종류 만들기·고치기 422.
  이미 만든 문서·계획서에 넣은 줄은 남는다(넣은 줄은 보통 글이라 사람이 지운다).
- 코드 되돌리기는 이 PR 의 커밋을 되돌리면 된다. 패널 자리(`panels`)를 쓰는 다른 기능이 없으면 틀 변경도 함께 되돌린다. 저장 형식·DB 이주 없음.

## 결과
- 가짜 모드 예: 과제 "궤도 검측 이력 기반 보수 우선순위 산정 방법 개발"(지어낸 것) → 특허 2·논문 2 후보, 3개 제외(검색 집합 밖 표식 1·기존 건과
  같은 제목 1·지어낸 수치 1). 특허 1·논문 1 을 골라 넣으면 계획서 기술적 측면·성과확산 방안 칸에 그 두 줄씩만.

## 남긴 것
- 제안서(run) 본문 반영(기대효과·실용화 계획)은 하지 않았다.
- 공용 규칙 `invented_claims` 가 조사가 붙은 한글 수사("특허 두 건을")를 놓치는 문제는 메인이 고친다 — 이 기능은 보조 검사를 두지 않았다.
- 같은 내용 기준(0.8)은 실제 응답 표본 없이 정했다. 운영 표본으로 다시 잰다.
