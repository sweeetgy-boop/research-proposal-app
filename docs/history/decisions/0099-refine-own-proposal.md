# ADR 0099 — 문서 다듬기: 내가 쓴 제안서 HWPX 를 서식 항목으로 점검하고 받아들인 초안만 반영 (2026-12-20, feat/refine)

## 맥락
앱 밖에서 직접 쓴 제안서도 많다. 소유자 요구(완료 기준):
- 사용자가 자기 HWPX 를 올리면 **세칙 별지 제2호(제안서) 항목에 옮기고**, **빠진 항목·근거 부족·형식 문제를 표시** + **보완 초안**.
- **원문 보관**, **항목별 비교**, **받아들인 것만 반영**.
- **없는 수치·실적을 지어내지 않음.**

## 결정
### 흐름
1. 올리기 `POST /v1/refine/files[?project_id]`(본문 20 MB — 경로가 `…/files`): B1 공용 입구 `ReadProposalHwpx(SandboxProposalReader(…))`
   (격리 자식 파서, ADR 0094)를 이 기능의 조립 확장에서 **직접** 만든다. 서식은 `rules/refine.lenient_spec(spec)` — 하나만 고르는
   선택 칸(과제유형)도 여러 개를 받아 둔다(둘 이상 표시를 원문·비교 화면에 그대로 보이고 형식 문제로 알리려고 — 아래
   "남긴 것"). 공용 입구가 알아보지 못해 비운 칸(`ParsedProposal.unclear` — `no_mark`·`bad_value`)은 `content.unclear` 에 두고
   그 칸의 형식 문제로 보인다. 빈 양식(`has_body` 거짓)·HWPX 아님·깨진 zip·위험한 zip 은 422(B1 과 같은 문구),
   문서를 만들지 않는다. 원문 파일은 작업 문서의 `files/original.hwpx`, 읽은 값은 `content.original`(이후 바뀌지 않는다).
2. 점검(규칙, AI 없음 — `domain/rules/refine.check`): 항목마다 `Problem{kind: missing|grounds|format, kind_label, text, sentence,
   excerpt}` + 안내 `guide`.
   - 빠진 항목: 세칙 제13조② 필수 기재사항(B1 `feasibility.required_checks` 그대로 — 기대효과는 세 칸 모두, 나머지는 하나라도),
     서식 필수 항목(`forms.missing_required`), 파일에서 제목을 찾지 못한 항목("비워 둘 수 있는 항목"으로 따로 적는다).
   - 근거 부족(판정이 아니라 "확인 필요" 표시): 비율·금액·개수 수치(`numbers.numbers` 의 pct·won·unit:*)나 정책·계획·법령 이름
     (`grounding.named_references` — 숫자뿐인 것, "점검 계획" 처럼 일반어 + 맨 접미사는 뺀다)이 있는데 출처·근거 표현("출처",
     "~에 따르면", "~에 따라", "통계", "보고서", "(2024)" …)이 없는 문장. 연도·차수·기간·단계 숫자는 계획 일정이라 표시하지 않는다.
     정책적 중요도 칸이 비었거나 정책·계획·법령 이름이 없으면 표시.
   - 형식 문제: 개조식이 아닌 서술형 끝맺음(`style.is_prose`), 긴 문장(`max_sentence_chars` 180), 같은 문장 되풀이, 마크다운 기호·
     이모지·한자·가나, 항목 글자 수(`rules.yaml max_chars`·`slots.yaml line_limits` → 항목 key, `rules/refine.char_limits`), 선택 칸이
     비었거나(필수 누락으로 이미 표시했으면 생략) 하나만 고르는 칸에 둘 이상.
   - 개인정보(성명·직급·연락처)·날인·제안일자 칸은 점검·비교·내려받기 모두에서 빈칸.
3. 보완 초안 `POST /v1/refine/{id}/ai/draft`(사용자가 눌렀을 때만, `cancel_on_disconnect`): 대상은 근거 부족·형식 문제가 있고
   원문 글이 있는 **여러 문장 칸만**(서식 순서, `max_draft_items` 8). AI(`parts.ask("refine")`, 프롬프트
   `adapters/llm/prompts/refine.md`)에는 원문을 기존 비신뢰 구획 `trust.untrusted_block`(`<doc id="항목 key">`, 줄마다 앱이 붙인
   `[n]` 번호, 구획 태그 위조 무력화)으로만 보내고, 앱이 찾은 문제(규칙 문장 — 원문 글을 싣지 않는다)는 구획 밖에 둔다.
   JSON `{"items": [{"key", "sentences"}]}` 만 파싱. 문장 검증 `rules/refine.drop_reason` — **허용 글 = 그 항목의 원문**
   (현황의 "고장 12건 발생" 이 기대효과의 "고장 12건 감소" 를 허락하지 않게):
   - 모양: 길이 400자·내부 번호·마크다운 기호·한자·가나.
   - 지어낸 주장: 새 공용 규칙 `domain/rules/invented_claims.invented(text, allowed)`(아래) — 출처 구절·한글 수사·배수·같은
     값·같은 단위 수치·기관/회사 이름(영문 약어·"○○와 협력" 포함)·정책·법령 이름·실적형 표현(최초·유일·최고 …).
   - 실적 낱말(특허·논문·수상·인증·실적·표창·선정).
   - 문장 수는 원문 문장 수의 2배(적어도 2)까지, 넘는 문장은 버린다.
   - 대상이 아닌 항목·**원문 글이 없는 항목**(빠진 항목)의 글은 받지 않는다 — AI 가 대상 목록에 없는 key 를 내도,
     대상에 든 key 라도 원문이 비었으면 버린다. 빠진 항목은 규칙 안내("이 항목에 들어갈 내용: … 앱은 이 칸을 채우지
     않습니다")만, 칸은 빈칸.
   버린 수를 항목·문서별로 보인다. AI 실패·형식 오류·AI 없음은 `draft.status = failed` + 사유, 초안 없이 규칙 점검 결과만.
   다시 받으면 이전의 '받아들임' 결정은 지운다(원문 유지·직접 고침은 남김).
4. 항목별 비교 `GET /v1/refine/{id}`(`rules/refine.view_items`): 항목마다 원문 | 보완 초안 | 문제 목록 + 결정 + 최종 글.
   결정 `PUT /v1/refine/{id}/decisions {base_version, decisions: {key: {choice: accept|keep|edit, value} | null}}` —
   `rules/refine.apply_decisions`(받아들이기는 초안이 있는 항목만, 직접 고침은 **원래 서식 규칙**으로 맞춘다 — 과제유형은 하나만,
   한 항목 2만 자) → `build_final`(받아들인 항목만 초안, 직접 고친 항목은 그 글, 나머지는 원문). 버전 불일치 409.
5. 내려받기 `GET /v1/refine/{id}/hwpx`: `content.final` → 별지 제2호서식 한글 파일.

### 지어낸 주장 검사 — 공용 규칙 `domain/rules/invented_claims.py` (#230 검토 보완)
첫 판의 검사(`numbers.unsupported_numbers`·`grounding.ungrounded` + 원문 어딘가에 출처 낱말이 있으면 출처 표현 통과)는
원문에 흔한 "내부 기준에 따라" 한 줄만 있어도 지어낸 출처("○○ 보고서에 따르면")·단위만 바꾼 수치("15,000" → "15,000건")·
회사 이름("○○와 협력")을 통과시켰다(검토자 재현). 공용 `numbers.py`·`grounding.py` 는 다른 기능이 경고용으로 쓰므로 고치지
않고, **버리는 용도의 더 엄격한 검사**를 새 파일로 두었다 — `invented(text, allowed) -> 갈래 | None`(`REASONS`: `source`·
`korean_number`·`number`·`org`·`policy_name`·`superlative`), 갈래별 함수 `source_phrases`·`korean_numbers`·
`unmatched_numbers`·`org_names`·`policy_names`·`superlatives` 도 내보낸다. 규칙은 그 파일 머리말에. 과하게 버리는 쪽을 택했지만
허용 글에 그대로 있는 표현은 늘 통과한다(원문 그대로의 문장은 버려지지 않는다 — 시험 표 `tests/domain/test_invented_claims.py`).

재검토 보완(공용 규칙이라 지나친 거절을 줄임): 출처 갈래는 **인용 꼴만**("…에 따르면"·"…에 의하면"·"…이 밝힌"·"출처:"·
"자료:"·"(○○ 통계, 연도)"·"○○가 발표한/조사한 결과") 보고 "보고서 작성·발표회·통계 분석·연구 결과 활용" 같은 일반 명사 쓰임은
뺐으며, 원문 대조는 조사를 뗀 어간(`stems`)으로 한다. 영문 대문자 약어는 흔한 기술 약어(`TECH_ACRONYMS` — AI·IoT·CCTV·GPS·
BIM·SCADA·LiDAR …)를 빼고 본다. 한자어 수사("사십 건"·"만오천 건"·"삼 퍼센트")·"반으로"·실적형("국내 처음"·"유례없는")·
띄어 쓴 법·뉴딜 이름("○○ 법"·"한국판 뉴딜"·"디지털 뉴딜")·"○○이 개발한·납품한" 의 회사 이름을 더했다. 한 자리 한자어 수사는
퍼센트·배만 본다("이 건"·"일 년" 과 헷갈리지 않게). **잡지 않는 것**(과잉 거절을 늘리지 않으려고 남김): 협력·개발 꼴이 아닌
회사 이름("지멘스 기술을 도입함" — 접미사·문맥 없이는 일반어와 가를 수 없다). 시그니처 `invented(text, allowed, *, facts=(),
terms=())` — `facts` 는 근거 표 수치(`TableFact`)·값 글, `terms` 는 허용할 이름·약어(B2 가 쓴다).

### 내려받기 방식 — 기존 제안서 렌더러
선택지: (1) 기존 제안서 렌더러(`HwpxRenderer`, 템플릿 모드 = 양식 원본에서 만든 `config/templates/proposal_korail.hwpx` 의 칸만
채움, ADR 0077) / (2) `FormRendererPort` 정리본. **(1)을 골랐다.** 별지 제2호는 `renderer: proposal` 이라 `FormRendererPort` 가
거부하고(원본 칸 위치 `anchor` 도 없다), (2)로는 운영의 양식 원본을 채울 수 없다. 렌더러는 초안(`Draft`) 모양을 받으므로 새 어댑터
`adapters/rendering/refined_proposal.RefinedProposalRenderer`(포트 `application/ports/refined_renderer.RefinedProposalRendererPort`)
가 항목 값을 바꿔 넣기만 한다 — 여러 문장 칸 → 섹션(섹션 key = 항목 key), 과제유형·활용계획 → 확정 선택(`required_choices=()`
사본이라 확정이 없어도 빈 괄호로), 전략방향·전략과제 → 렌더러 `extra`(올린 글 그대로 — 전략체계 id 가 아니다), 예산·제안부서 →
입력 칸(금액이 숫자가 아니면 글 그대로), 개인정보 → 넣지 않음, 제안일자 → 템플릿 모드는 양식 빈칸, 생성 모드도 빈 글(렌더러의
생성 모드는 렌더 날짜를 넣으므로 덮는다). 보안 F(sanitize → escape → defusedxml 재파싱)·서식 점검은 렌더러 그대로. 양식 원본이
없는 곳(CI·가짜 모드)은 렌더러의 생성 모드(같은 항목 구성의 표)로 나온다 — 화면이 그렇게 알린다.

### 저장·권한
- 작업 문서: 종류 `refined_proposal`, **서식 없음**(`form_id=None` — 제안서 서식은 작업 문서로 만들 수 없다, ADR 0092), 과제에
  달 수도(선택 `project_id`, 남의 과제 404) 아닐 수도. 내용 `domain/models/refine.RefineContent{original, not_found, truncated,
  check, draft, decisions, final, source}` — 이 모델로만 저장한다.
- 로그인한 누구나(공용 계정 포함), 자기 문서만 — 남의 문서·다른 종류 문서는 404, 관리자(토큰)는 소유자를 찾아 연다.
- 공용 경로 저장 규칙(`DOC_KINDS = ("refined_proposal",)` + `ctx.add_doc_guard` → `rules/refine.guard`): `POST …/docs` 로 만들기
  422, `PUT /v1/docs/{id}` 는 화면과 같은 규칙 — 바뀌는 것은 `decisions`(보낸 표 전체가 새 결정 표)와 `final`(지금 최종 글과
  달라진 칸은 '직접 고침' 결정이 된다)뿐, 원문·점검·초안·출처는 지금 값 그대로, 최종 글은 늘 다시 만든다. 기능이 꺼지면 공용
  경로로도 만들거나 고칠 수 없다(틀의 규칙).
- AI 경로는 `/ai/` 구간 — 공용 계정 하루 상한에 세어진다. 올리기·결정·내려받기는 일반 요청.

### 웹 (`web/src/features/refine/`)
메뉴 자리 `refine` "문서 다듬기"(로그인한 누구나), `/refine`(올리기·내 다듬는 문서 목록 — 문제 수·초안·받아들임 수),
`/refine/:docId`(필수 기재사항 표, [보완 초안 받기]·[한글 파일 내려받기], 문제가 있는 항목 카드(원문 | 보완 초안 + 안내 | 문제 목록,
[받아들이기]·[원문 유지]·[직접 고치기]), 문제 없는 항목은 접어서). [직접 고치기] 칸은 치는 동안 저장하지 않고 [이 글로 저장]
때 한 번. 과제 폴더 단추 "내 제안서 파일 다듬기"(`/refine?project=…`), 문서 종류 이름 "다듬은 제안서". 글은 `UntrustedText`.

### 스위치·되돌리기
`config/refine.yaml`: `enabled`, `max_upload_bytes`(20 MB), `max_item_chars`(3000), `max_draft_items`(8), `max_sentence_chars`(180),
`max_edit_chars`(20000), `max_tokens`(4000). 끄면 `/v1/refine` 아래 404·메뉴 숨김, 이미 만든 문서는 과제 폴더에 남는다(고칠 수 없음).
저장 위치는 작업 문서(`runs/<소유자>/_docs/<id>/…`) — 따로 지울 것이 없다. 되돌리기 = 스위치 끄기 또는 모듈 6개
(`compose_ext/refine.py`·`entrypoints/api/ext/refine.py`·`config/refine.yaml`·`web/src/features/refine/` …) 제거.

## 결과 (지어낸 시험 자료 — `tests/fakes_refine.py`)
과제유형 둘 표시·정책 이름 없음·출처 없는 수치 둘·서술형 끝맺음·연구 방법과 대외위상 항목 없음인 HWPX → 항목 18개 중 12개에
문제(빠진 항목 7 — 필수 4·찾지 못한 선택 항목 3, 근거 부족 3, 형식 문제 3) → 보완 초안 4개 항목, 가짜 AI 가 끼운 지어낸 수치
문장 1개 버림 → 받아들이기 1·직접 고치기 1·원문 유지 1 → 한글 파일에는 받아들인 초안과 고친 글만, 개인정보·제안일자 빈칸.

## 남긴 것
- 둘 이상 표시한 선택 칸(#233 뒤 결정, 메인 의견과 같음): 다듬기는 **원문을 보여 주는 화면**이라 `lenient_spec` 으로 읽기를
  유지한다 — 둘 이상 표시도 원문·비교 화면에 그대로 보이고 "하나만 골라야" 형식 문제로 알린다(공용 입구의 `multiple_marks`
  빈칸으로 바꾸면 사용자가 무엇을 표시했는지 비교 화면에서 사라진다). 공용 입구의 그 밖의 `unclear`(`no_mark`·`bad_value`)는
  형식 문제 목록에 "파일의 이 칸을 알아보지 못했습니다(…) — 확인해 주십시오" 로 함께 보인다(같은 칸의 '선택 없음' 문구는
  내지 않는다). 내려받는 파일에는 원문 그대로(둘 다 표시) 들어가고, 고치려면 [직접 고치기]로 하나를 고른다.
- **[새 제안서로 이어 쓰기]는 만들지 않았다**(범위 밖).
- 근거 부족·기관 이름 검사는 어절 규칙이다 — 다른 뜻으로 쓰인 같은 낱말은 잡지 못하고, 과하게 버리는 쪽을 택했다.
- 한/글로 내려받은 파일을 직접 열어 본 적은 없다(시험은 defusedxml 재파싱과 글자 대조, 시험용 양식으로 템플릿 모드 확인).
