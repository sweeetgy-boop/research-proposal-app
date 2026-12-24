# research-proposal-app

연구과제 제안서 자동 작성 앱 (한국철도공사 철도연구원 양식). 헥사고날 아키텍처, 보안코딩 적용.
설계 문서: docs/architecture.md. 개발 현황·남은 일·단계 계획(P0~P7): docs/status.md (단계 끝마다 해당 행 갱신).

## 계층 규칙 (import-linter 강제)
- `src/rra/domain/`: 순수 파이썬. pydantic·표준라이브러리만. 다른 rra 패키지·I/O 라이브러리 import 금지.
- `src/rra/application/`: domain만 의존. ports는 `typing.Protocol`. usecases는 포트만 받음.
- `src/rra/adapters/`: 포트 구현체. 외부 라이브러리는 여기서만. usecases·entrypoints import 금지.
- `src/rra/entrypoints/`: cli·api·mcp·ui(Streamlit). usecases 호출만, 로직 없음. ui 는 cli·mcp 를 import 하지 않는다(계약 "ui never imports other entrypoints").
  api 는 adapters 직접 import·다른 진입점 import 금지(계약 "api reaches adapters only through composition…"). 공용 직렬화는 `entrypoints/views.py`.
- `src/rra/composition.py`: 유일하게 전 계층을 아는 조립 지점 — `build_*` 만 둔다. 설정 읽기·병합은
  `src/rra/config_loader.py`(settings·domain 만 안다, 계약 "config_loader knows only settings and domain"), 진단 로직은 `application/usecases/diagnostics.py`.
- 포트는 전부 `runtime_checkable`. `DocumentRepository`·`EmbeddingPort` 는 async(어댑터가 to_thread), RunManager 는
  `TaskRunner` 포트로만 백그라운드 실행(asyncio 는 `adapters/runs/asyncio_runner.py`).
- 필수 슬롯 규칙은 `domain/models/request.py` 한 곳(validator + `validation_message`). 진입점은 문구 변환만.

## 보안 규칙 (반드시 지킬 것)
- A: 수집 문서 텍스트는 비신뢰. LLM 출력은 JSON만 파싱, evidence doc_id는 검색 집합과 대조.
- B: 외부 파일 파싱은 subprocess 격리, zip 상한, defusedxml만 사용.
- C: 아웃바운드 HTTP는 config/security.yaml 허용 도메인만. 캐시 키는 비밀 파라미터 제거 후 해시.
- D: 비밀은 settings.py의 SecretStr만. 로그·매니페스트에 원문·키 금지.
- E: SQL은 파라미터 바인딩. FTS5 MATCH 입력은 토큰별 인용.
- F: HWPX 슬롯 치환은 XML escape + 재파싱 검증.
- G: 웹·MCP는 127.0.0.1 바인딩, 인증 필수, 생성 동시성 1.
- H: LLM 서버 127.0.0.1, safetensors만.

## 작업 방식
- 새 기능은 domain → ports → usecase(fake로 테스트 통과) → adapter 순서.
- 어댑터 normalize()는 순수 함수, tests/fixtures 원본 응답으로 테스트.
- 커밋 전: `pytest -q -n auto && lint-imports && ruff check src tests`
- 임베딩·LLM 호출 없이 테스트가 돌아야 함 (tests/fakes.py 사용).

## 개발 환경
- macOS와 WSL 양쪽에서 작업. 둘 다 uv로 만든 `.venv` 사용.
- `.venv`는 OS별로 따로 만든다. macOS와 WSL이 같은 `.venv`를 공유하면 안 됨.

## 환경
- Python 3.12 (uv, .venv). 개발은 macOS·WSL, 배포는 M6 Mac mini 32GB + mlx-lm.
- LLM: OpenAI 호환 base_url (mlx-lm). 임베딩: sentence-transformers.
- DB: SQLite FTS5 + sqlite-vec. sqlite-vec 미설치 시 파이썬 코사인 브루트포스로 자동 폴백.

## 현재 단계
- Step 1~8 완료. Step 9 는 run_log(adapters/logging, manifest 허용목록)·`rra runs purge` 까지. Step 10 은
  REST(`entrypoints/api`, `adapters/security`, `rra api`, `deploy/launchd/com.rra.api.plist`)까지. 2026-10-23 구조 검토
  6항목 반영 — docs/architecture.md §4.3·§4.4·§10. `.gitignore` 는 `/runs/`·`/data/`(루트만).
- Step 5 (알리오) 완료 — catalog·filedrop·샌드박스 파싱 + 원문 비공개 보고서의 공개 요약 경로
  (`alio/summary.py`, `Document.text_basis`, `<doc basis=…>`, migration 002, 설계 docs/architecture.md §0.1).
  own 티어는 `sources.yaml own_unit` 부서 목록 기준. 공시완료 폴더의 공시 요약문(`raw.origin own_docs`)은 부서와 관계없이 own(ADR 0072). 공시 요약문의 연구책임자 표기는 지우지 않고 공용 계정에도 사내 자료를 보인다(2026-12-14 소유자 결정, ADR 0071 — 전화번호·이메일 미저장·엑셀 이름 열 미사용은 그대로). 요약 파서는 실물 fixture(korail_2026_asset.txt)로 확정.
- Step 7 (ScienceON·NTIS 과제검색) 코드 완료 — 토큰 인증·레이트리밋·요청 예산, 기관 태그(_orgs),
  `rra sources check`, fixture 녹화 도구(tests/tools/record_fixture.py).
- 대기 (skip 4건):
  - ScienceON·NTIS 키 투입 → 실응답 녹화 → FIELDS 매핑·ntis.project_path·record_tag 확정 (skip 2)
  - 알리오 원문 공시 파일·카탈로그 CSV 샘플 투입 (skip 2)
  - `own_unit.departments` 나머지 철도연구원 부서 추가 (현재 철도연구원·경영연구처·기술연구처)
- 양식 개정 반영 — 별지 제2호서식(2024.02.19.) 섹션 12개·선택형 확정(`rra runs confirm`/`rra_confirm`)·
  정책적 중요도 입력 근거 규칙·유사과제 앱 판정·legacy run 조회 전용 (docs/architecture.md §4.1).
- 유사과제 차단 = 유사도 AND 공유 키워드(`domain/rules/keywords.py`, `config/overlap.yaml`; architecture §4.1).
- 생성 근거 관련도 하한(P1, 이슈 #2, architecture §4.7): `domain/rules/relevance.py` — 코사인 ≥ 0.79, 한글 청크는
  질의 키워드 ≥ 1(영어 청크는 키워드 조건 없음). `Chunk.similarity` 는 저장소가 검색 결과에만 채운다. 통과 청크 0 이면
  근거 필수 섹션은 빈칸 + `no_relevant_evidence` 경고. 임계치는 `tests/fixtures/relevance_golden.json` 측정값으로 고정.
  e5 유사도만으로는 무관한 한국어 문서도 own 0.80 을 넘는다. 임계치는 표본이 쌓인 뒤 조정. reranker 는 후속.
- 7B(Qwen2.5-7B-Instruct-4bit) 전환 반영(이전 방식의 주 작성 모델 — 2026-10-28 부터 Argon 먼저, ADR 0032) — 본문 속 자료 태그 조각 제거(`llm_output.strip_doc_fragments`),
  지어낸 수치 lint 경고(`numbers.py`, `rules.yaml number_checked`), grounding 관형형 예외. 실응답 fixture tests/fixtures/llm.
- Streamlit 화면 (`entrypoints/ui/`, `rra ui`, 127.0.0.1:8501, RRA_API_TOKEN 게이트) — 기획서 Ⅱ 흐름.
  Agent = 규칙 기반 오케스트레이터: 판단 `domain/rules/agent_policy.py`(기획서 Tool 호출 조건 표), 실행
  `application/services/assistant.py`(ProposalAssistant, trace → 화면 "Agent 활동 기록"). LLM 은 판단에 쓰지 않는다.
  생성은 워커 스레드(자체 이벤트 루프, `ui/worker.py`)에서 돌고 화면은 2초 fragment 로 state.json 을 폴링한다.
  모든 repo(sqlite)·LLM 호출은 워커 스레드에서만. 화면 테스트는 `streamlit.testing.v1.AppTest` + FakeLLM
  (tests/entrypoints/ui). docs/architecture.md §4.2.
- 대기: `config/templates/korail_strategy.yaml` 전략체계 목록 채우기 (비어 있으면 2-가-(3) 빈칸).
- HWPX 렌더(Step 8, `adapters/rendering/hwpx.py`): `config/templates/proposal_korail.hwpx` 가 있으면 템플릿 모드(자리표시자는
  한 run 안에), 없으면 생성 모드. 체크 칸은 confirmed 로만, ProposerInfo 는 render 인자로만(저장 금지). 보안 F 는
  sanitize→escape→defusedxml 재파싱. 진입점(양식 파일은 finalize 로만): `rra runs finalize`, UI [최종 마무리 및
  다운로드], MCP `rra_finalize`, REST `POST /v1/runs/{id}/finalize`.
- 실물 양식 연결(2026-10-26): 원본 `data/templates/proposal_form_original.hwpx` → `tools/build_form_template.py` →
  `config/templates/proposal_korail.hwpx`(둘 다 미커밋, .gitignore). 자리표시자는 slots.yaml 영문 키(`{{title}}`,
  `{{task_type:basic}}`, `{{utilization:software}}` …). 체크 칸은 양식 괄호 안 `( ○ )`/`(   )`(slots.yaml marks),
  여러 문장 섹션은 문장마다 `○ ` 단락 복제(`expand_paragraphs`), 한 줄 칸은 인라인. 제안일자 비면 렌더 날짜.
  렌더 전 점검 `usecases/render_check.py`(미해결 lint·max_chars·line_limits 초과·전략 빈칸) — CLI 출력, UI 버튼 위,
  REST `GET /v1/runs/{id}/render-check`. 알림은 렌더를 막지 않는다. 양식이 바뀌면 스크립트가 앵커 불일치로 멈춘다.
- 2026-10-26 백엔드 일괄: [1] clean_sentence(저장·조회·렌더)·foreign_script lint·연구과제명 무제한, [2] DB migration
  003·004(schema_version·valid_until·visibility·ingested_at)·만료 제외·`rra reindex`·`rra db backup`, [3] tests/contracts,
  [4] llm.yaml providers(mlx·gemini)·`RRA_GEMINI_API_KEY`·allowed_domains·reasoning_effort·401 비재시도,
  [5] 검토 흐름(domain/rules/review_flow, usecases/review_draft, RunManager review/apply_edits/versions/revert/finalize/
  reopen, runs/…/versions·reviews 파일, 양식 파일은 finalize 로만), [6] REST 세션·CSRF·SSE·problem+json·정적 SPA·
  RRA_FAKE_LLM 가짜 모드(adapters/fake)·`rra api schema`, [7] Streamlit [최종 마무리 및 다운로드]. 설계 architecture §4.5·§4.6·§9.2.
- Gemini 키는 .env 에 있고 Argon 왕복 확인됨. 대기(사람 입력): 연구과제 공고문(data/inbox/notice/).
- 운영(P6, architecture §4.12): launchd(mlx·api·backup 03:30(DB·사진·run 폴더 묶음, 복원 `rra db restore`, ADR 0087)·opscheck 5분·awake — 야간 적재 ingest 02:30 은 2026-12-14 에 없앰, ADR 0073), `deploy/README.md` 설치
  순서, 공개 방식은 `docs/deploy-exposure.md` 비교만(결정 전). plist 는 `tests/deploy` 가 검사한다.
- 검토 채점(P5, architecture §4.11): Argon 검토가 필요성·차별성·실현가능성·기대효과 1~5점(`ReviewRound.scores`)을 함께 내고,
  2점 이하는 `score_comments` 로 문장·섹션 의견에 붙는다(자동 재생성 없음). 수치는 막지 않고 알림 유지 + 검토 프롬프트
  지적 의무 + render_check 맨 위 건수. 차별성 매트릭스·예산표는 양식 밖(화면·API 표), HWPX 붙임은 설계만.
- 외부 자료원(P4, architecture §4.10, docs/external-apis.md): KIPRIS 어댑터 `adapters/sources/kipris/`(KIPRIS Plus
  freeSearchInfo, accessKey, 레코드 PatentUtilityInfo, 발명자 제외·출원인 기관만), `RRA_KIPRIS_KEY`, `rra sources check` 에
  kipris + record_tag 진단. NTIS 연구보고서는 가능 여부만 확인(키 뒤 구현).
- OpenAlex 코퍼스(architecture §4.13): `sources.yaml openalex.queries` 13개 분야 질의, 초록 필터, 증분(lookback_days)/전체(`--full`,
  backfill_years), 질의당 상한 200, page 페이징(cursor 는 API 키 필요), `RRA_OPENALEX_MAILTO`·`RRA_OPENALEX_API_KEY` 선택.
  CI: `.github/workflows/ci.yml` backend·web job, 샌드박스는 RLIMIT_DATA 만(RLIMIT_AS 는 리눅스 import 실패).
  근거 출처 다양성: `evidence_floor.min_per_source`(4)·`search_multiplier`(4) — 넓은 검색 → 부족 자료원만
  `hybrid_search(sources=[…])` 재검색(`_top_up_sources`) → `balance_sources`. 포트 `hybrid_search` 에 `sources` 필터.
- 전체 흐름 ③~⑥(2026-10-27, architecture §4.6, ADR 0011): 상태 running → draft_reviewing → drafted(v1→v2 Argon 보완) →
  editing → final_reviewing → final_reviewed → finalized (`domain/rules/review_flow`, 옛 done·reviewed 는 normalize). ③ 파이프라인은
  `config/pipeline.yaml`(`PipelineConfig`, 품질 단계는 [Q]). ④ 편집 규칙 `domain/rules/versions`(문장/섹션 편집·근거 이어받기·diff),
  임시 저장 `draft_working.json`, 같은 내용 저장은 버전 없음, base_version 불일치 `VersionConflict`. ⑤ `RunManager.final_review`
  (kind=final, review_final_rN.json, score_delta, stale_edits). ⑥ finalize 는 final_reviewed 또는 review_skipped, 임시 편집 없음.
- 차별화 과제 추천(2026-10-27, architecture §4.14, ADR 0012): precheck 뒤 자동 1회(`llm.yaml recommend.auto`) 기존 과제와
  다른 과제 0~5건(`usecases/recommend_projects`, 검증 `domain/rules/recommendation`: doc_id 범위·수치·정책명·중복·자기 중복
  precheck). 선택 → `apply_recommendation` 미리보기 → 확정 입력으로 생성. run 에 recommendations.json 복사, manifest 는 전송
  기록+chosen. 진입점 `rra recommend`·REST `/v1/precheck/recommendations(/{id}/apply)`·MCP `rra_recommend`·Streamlit 카드.
  경과 기록은 `docs/history/`(PR 마다 timeline·metrics·ADR·screens, CONTRIBUTING 규칙).
- 초안 품질 강화 [Q](2026-10-27, architecture §4.15, ADR 0013): `config/pipeline.yaml` 8 단계 — Q1 clarify(`usecases/clarify_input`,
  `request.supplement`), Q2 outline(`usecases/outline`, `domain/rules/outline`, step `outline`, outline.json), Q3 section_search
  (`domain/rules/section_search`, `retrieve_sections`, `snapshot.section_chunks/chunks_for`), Q4 exemplars(`domain/rules/exemplars`,
  인용·베끼기 폐기 `exemplar_cited`), Q5 additions(`section_checklists.yaml`, `ReviewComment.kind=addition`, `origin=argon_addition`),
  Q6 rule_check(`domain/rules/style`, finalize 자동 정리 + `STYLE_CODES` 경고 → 1차 검토 `[앱이 찾은 문제]`), Q7 two_candidates
  (`CORE_SECTIONS`, candidates.json, `candidate_choices`, B 선택 시 `candidate_replaced`), Q8 reranker(`ports/reranker`,
  `adapters/reranking`, `~/models/bge-reranker-v2-m3` Apache-2.0, 없으면 경고 후 생략). 측정 `rra eval`(`usecases/evaluate`,
  `build_eval`, `data/eval/`, `docs/eval-<날짜>.md`). 기본값은 측정 뒤 효과 있는 것만 켠다.
- 2026-10-27 추가(병렬 레인, PR #23~#33): 웹 SPA `web/`(Vite+React+TS, U9 포함; `web/README.md`), pytest-xdist(`pytest -q -n auto`)·CI 분할·
  `tools/with_heavy_lock.py`·조각 파일 규칙(CONTRIBUTING), ScienceON 실연결·적재(2,045건, 특허 기본 자료원 ADR 0016; `.env` client_id·key 가
  서로 바뀌어 있음 — 사람 확인), 사용 편의성 U1~U8(`config/usability.yaml`, ADR 0017), 이미지 판독(`rra vision`, ADR 0018, `config/vision.yaml`),
  공사 홈페이지·국토부 수집(`rra crawl korail`, `adapters/sources/korail_web/`·`molit/`, 전략체계 초안 `korail_strategy.draft.yaml` +
  `config/strategy.yaml source: draft`, `rra strategy promote`, `rra policy-suggest`, ADR 0019), 측정 결함 수정(JSON 관용 파싱). 현황 docs/status.md §6.
- 2026-10-26 판단 반영(A): 엑셀 4개 과제는 부서 무관 own 티어(`OWN_RECORD_SOURCES`, 알림 세부 institute/company,
  `tier_label`), 그 출처는 `unlisted_department` 경고 없음, visibility 는 엑셀·공시용 요약문 public(일반 요약만 internal),
  generic_terms 14개 추가. 차별화 제안 자동 실행은 차단 알림일 때만(근접은 요청 시), REST `RunIn.differentiation_transfer`.
- 사내 자료 적재(P2, architecture §4.8): `adapters/sources/own/` — `own_projects`(data/inbox/own 엑셀 4개, 시트 머리글로
  종류 판별, 이름 열 제외, status rejected/stopped/…, 과제명 병합)·`own_docs`(data/inbox/own_docs 공시완료 폴더, 공시용 >
  일반 요약, hwpx > hwp > pdf, 묶음 꼬리말 분리, alio.summary 정규화 공용, 이름 제거). 샌드박스 파서 hwp(olefile)·xlsx·xls.
  `OverlapAlert.status` 는 `Document.raw.status`. 실물 파일 테스트는 skipif.
- 기획서 기능 2 유사과제 활용·차별화 제안(P3, architecture §4.9): `domain/rules/differentiation.py`(후보 = 차단 또는
  임계치×0.9, LLM 항목 검증·폐기), `usecases/differentiate.py`(Gemini `stages.differentiate`, 키 없으면 compose 로컬 대체,
  전송 범위는 검토와 동일, `transfer()` → manifest `differentiation`), `ProposalRequest.differentiation` 은 목적·방법·
  특이사항 프롬프트에 `[제안자가 정한 차별화 방향]` 으로 들어간다. 진입점: `rra differentiate`, `POST /v1/precheck/differentiate`,
  MCP `rra_differentiate`(쓰기 서버), Streamlit [차별화 제안 받기]. `rra llm-check` 기본 프롬프트의 `[]` 응답은 의도된 출력.
- 2026-10-27 오후 일괄(레인 병렬, 조각 파일 규칙은 CONTRIBUTING): **데이터 위치** 모든 실행 데이터는 원 저장소 `data/` 절대 경로
  (`RRA_DATA_DIR`, `config_loader.resolve_data_dir`·`data_path`·`data_locations`, #42) — worktree 는 데이터를 갖지 않는다.
  공사 홈페이지 `korail_web`(크롤·첨부·xlsx 시트 본문·내장 이미지 #34·#40), 이미지 판독 `adapters/vision`(거르기·OCR·사진 거르기
  `domain/rules/photo_filter` #43·병렬 `concurrency` #44·신뢰도 규칙, `rra vision extract|read|sample|ingest`; `sample` 은
  `--cached-only` 로 — 아니면 캐시 없는 항목을 다시 호출한다), NTIS 4 서비스(`adapters/sources/ntis`, 티어 `national_rnd`, 서버 IP 등록 필요, #35; 실응답 확정 #50 — 응답은 Accept json 이면
  JSON 문자열로 감싼 XML(`unwrap_json_string`), record_tag HIT, fixture 는 실응답·이름 제거), [P2] g2b(키)·bai(Playwright)·datago·mofe(#37), `rnd_notice` KAIA·IRIS 공고(#38), `table_facts`·용어 후보(#36, migration 005),
  `config/retrieval_mix.yaml`(섹션별 doc_type·최소 보장), reranker 잠금(#41). **브라우저 접속**(#45, ADR 0024): `config/api.yaml`
  (`public_origin`·`trust_cf_connecting_ip`), `adapters/security/client_ip.py`(CF-Connecting-IP 는 peer 127.0.0.1 일 때만), Origin 검사,
  cloudflared 설정 초안·`com.rra.tunnel.plist` — 터널·Access 는 사람 작업(`docs/deploy-exposure.md` §5).
  **로그인**(#48, ADR 0026): `domain/models/principal.py`·`domain/rules/auth_policy.py`(가명 `staff:<HMAC 12자>`·`guest:<아이디>`, 잠금·일일 상한),
  `adapters/auth/file_store.py`(`data/auth/` 700/600, 사번 HMAC·비밀번호 scrypt, 원문 없음), `config/auth.yaml`, `POST /v1/session {kind: token|staff|guest}`,
  run 소유자 격리(남의 run 404, 관리자 토큰은 전부), 공용 계정은 `PublicOnlyRepository` 로 internal 제외, Gemini 일일 상한 `llm.yaml budget`
  (`adapters/llm/daily_budget.py`), `rra auth staff|guest|status`(getpass). 사번 일괄 등록(2026-10-28 A2): `rra auth staff import --file
  <xlsx|csv> [--sheet] [--column] [--pad N] [--replace] [--dry-run]` — 샌드박스 자식(`adapters/auth/_roster_worker`)이 "사번" 열만 반환,
  규칙 `domain/rules/staff_roster`(공백·하이픈 제거·숫자 셀·0 채움, 로그인도 같은 정규화), 포트 `RosterReaderPort`·`AuthStorePort.import_staff`,
  출력은 개수만·원본 미복사·API 재시작 불필요. **자료원 IP**(#46, ADR 0025): 등록 IP 목록은 `.env RRA_NTIS_REGISTERED_IPS`(공개 저장소에 IP 를 적지 않는다 — `sources.yaml registered_ips` 는 빈 자리표시, ADR 0067),
  `domain/rules/source_ip.py`, IP 거부 응답은 그 자료원만 건너뜀 + `cache/source_availability.json` 안내.
- **제안서 그림 [G]**(2026-10-28, ADR 0029, architecture §4.20): 명세(JSON, `domain/models/figure.py` 6종, `rules/figures.validate_spec` — 본문·입력·근거·
  table_facts 글자만) → 밑그림(`adapters/figures` SVG→PNG, 번들 Pretendard, `config/figures.yaml` 팔레트) → Nano Banana Pro(`adapters/llm/image_gen.py`,
  `gemini-3-pro-image`) 1회 채택, 실패면 기본 그림. 자동 검증 없음 — 제안자가 카드에서 확인(`Figure.confirmed`). 그림은 `DraftVersion.figures`(파일은 run
  `figures/<sha>`), 동작 `RunManager.figure_action`(새 버전), REST `/v1/runs/{id}/figures…`, 1차 검토 `figures` 의견, 제출 전 점검 `figures_*`,
  HWPX `render_with_figures`(표식 단락 → 그림, 못 찾으면 별첨), 일일 상한 `figures.daily_image_cap` 150. 끄기 `figures.yaml enabled: false`.
  명세는 Argon 먼저·실패면 로컬(`Figure.spec_model`). [말로 고치기] = 명세 변경(`edit_by_words`→`change_spec`, 생성과 같은 검사) → 밑그림 → 새로 그림,
  현재 그림은 보내지 않는다(편집 호출 없음), 결과 `Figure.last_change`(카드 "바뀐 내용") — ADR 0030.
- **Argon 먼저 작성 [3]**(2026-10-28 오후, ADR 0032, #71): `llm.yaml compose.writer: gemini`(섹션 Argon 작성·`concurrency` 4), 실패 섹션만 로컬
  (`writers`·`local_sections`, 사유 error·rate_limit·budget·invalid), `review.first_pass: off`(self_review), `compose.local_check`, Gemini 일일 600,
  `config/runs.yaml max_concurrent` 3(run 은 FlockPool, 로컬 모델 단계만 `runs/.generate.lock`). 보안 G "생성 동시성 1" 은 Argon 작성 한정 완화.
  공용 계정 run 은 원격 프롬프트에서 internal 제외. 그림 명세·말로 고치기도 Argon→로컬(#70, 로컬 호출은 슬롯 안 #73).
- **실시간 검색 [4]**(2026-10-28 오후, ADR 0031, #72): `config/live_search.yaml`, ② precheck 때 키워드 → ScienceON·NTIS·OpenAlex 동시 검색 →
  public·`raw.live` 로 DB 저장(이름 제거, 24h 캐시), 응답 `live_search`·`live` 배지. 가짜 모드는 기본 꺼짐.
- **시범 배포 규칙**(2026-10-28, [D2]): PR 을 합쳐도 운영 API 를 자동 재시작하지 않는다 — `docs/history/deploys/pending.md` 에 PR 한 줄을
  쌓고, 사용자가 "배포해" 하면 `tools/deploy.sh --wait`(main 최신 확인·web 빌드·`rra runs active`·version.json·kickstart·healthz/login/
  외부 주소 확인·`docs/history/deploys/<시각>.md`). 보안 수정·로그인/접속 차단 오류 수정은 즉시 배포하고 알린다. 배포 버전은
  `GET /healthz version`(`adapters/deploy/version.py`)·웹 하단. 절차 `docs/pilot-guide.md` §6.3.
- 시범 운영(2026-10-28, 3명, [D]): launchd com.rra.{mlx,api,backup,ingest} 등록(`deploy/README.md` §2), `max_queued_runs` 6(사용자별),
  동료 안내 `docs/pilot-guide.md`, 준비 상태·사람 할 일은 `docs/final-check-2026-10-27.md` 맨 위. 외부 주소는 DNS 가 Gabia 라 Cloudflare 터널
  미기동 → 2026-10-28 부터 **Tailscale Funnel** `https://rra.taile5afcf.ts.net`(ADR 0047, `config/api.yaml public_origin`). 당시 실측(로컬 7B 작성 시절):
  한 건 227초(생성 155 + 최종 검토 15), precheck 38~56초, 7B JSON 실패 4/10 — 최신 수치는 `docs/final-report-materials.md` ⑧.
- 2026-10-28 새벽 수정: **빈 초안 금지**(ADR 0027, #55·#57) — 일부 섹션 실패는 `failed_sections`(웹 "이 섹션 다시 생성"), 빈 목록은 실패로 보고
  교정 재요청, 섹션 [자료] 상한(청크 500자·10청크), 로컬 2회 실패 섹션만 Gemini 대체 작성(`llm.yaml compose.fallback: gemini`, manifest
  `fallback_sections`, 웹 "대체 작성" 배지). **유사과제 판정**(ADR 0028, #56) — 후보는 `config/overlap.yaml candidates` 의 과제형 자료원만
  (`domain/rules/overlap_candidates.py`, `find_similar(sources=)`), 논문·보고서·특허는 `related_research`(웹 ② 관련 연구). 공용 계정 비밀번호
  최소 길이는 `auth.yaml guest.min_password_length`(#54 — 2026-12-11 소유자 결정으로 낮추고 대신 공용 계정 잠금 강화: 5회 → 30분·반복 시 배로, IP 별 공용 계정 차단, `/healthz login.guest`, ADR 0068). 공용 계정 하루 AI 호출 상한 `auth.yaml limits.guest_ai_calls_per_day`(`domain/rules/guest_cap` 가 세는 경로 표 — 새 POST 경로는 `AI_POST`·`PLAIN_POST` 중 한 곳에, `adapters/security GuestAiCapMiddleware`, `/healthz guest_ai`, ADR 0069). 2026-12-14 소유자 결정(ADR 0070): 공용 계정 두 상한(`guest_ai_calls_per_day`·`guest_runs_per_day`)은 0 = 막지 않고 세기만(`FileDailyBudget(count_only)`, `/healthz usage`, 로그 `api.guest.ai_usage`), Gemini 하루 3000·그림 600·KIPRIS 2000·대기 30·동시 생성 6.
- **시범 오류·개선 17건**(2026-10-28 저녁, #81~#84): ② 판정 = reranker ≥ 0.5 + 핵심 키워드 ≥ 1, 상위 10건 Argon 같음 판정(→로컬→규칙),
  행별 [유사함]/[관련 없음](`ProposalRequest.similar_choices`, 선택 기록 JSONL) — 비교표·활용 제안·과제안·본문 차별성은 [유사함] 행만(ADR 0036).
  정책적 중요도 작성안 4개(`RunIn.policy_choice`, 원문 재대조, 없음 → `policy_basis_needed`), 보강 질문 켬, AI 다시 쓰기·보완 질문 Argon 먼저,
  공통 순서 `usecases/argon_first.py`(빈 결과 금지·사유 표시, ADR 0037), "변경 n건" `domain/rules/change_count.py`. 그림 v2: 기본 As-Is/To-Be +
  분석 기법 추천 0~2(`config/figures/techniques.yaml`, ADR 0033). HWPX 단계별 서식 점검 `adapters/rendering/hwpx_format.py`(ADR 0034), 알림 한국어
  설명 표 `domain/rules/problem_labels.py` = `web/src/lib/labels.ts`(새 알림 코드는 두 표에 함께), 입력 변경 다시 쓰기 `POST /v1/runs/{id}/regenerate`(ADR 0035).
  화면 문구에 내부 코드(input_missing·json·no_change 등)를 내보내지 않는다.
- **시범 의견 2차**(2026-10-28 밤, #88~#92): AI 응답은 시간 제한 없음 + "응답 기다리는 중 · 경과 n초" [취소](`web/src/lib/useAiCall.ts`·
  `components/AiWaiting.tsx`, 서버 `entrypoints/api/cancellable.cancel_on_disconnect` — 끊기면 작업 취소 499), 로컬 대체는 오류 응답일 때만
  (ADR 0038, `llm.yaml timeout.read` 600 = 10분 무응답 안전선). ② 표 먼저(`POST /v1/precheck?stage=rule` → `/judgment`·`/recommendations`,
  [선택 적용], `/recommendations/more`, ADR 0039). 연구용역 재분류(`domain/rules/doc_category.py`, `rra db reclassify`, 정책 근거 추천 =
  `policy_cards.policy_passage` 범위), 화면 내부 번호 금지(`DocRef`·`lib/docRefs.ts`·`entrypoints/views_refs.py`, e2e `helpers-text.expectNoInternalIds`),
  L2 로컬 2차 검토 켬(`compose.local_check: on`, 모델 판정 + 규칙, 불일치만 Argon 제안, `/v1/runs/{id}/local-review…`, ADR 0040). 그림 가로·본문 폭
  153.8mm·높이 쪽 1/3·글자 9pt(`domain/rules/figure_fit.py`, manifest `figure_fit`, ADR 0041). 상태 표시는 버전 없음(`versions/marks_vN.json`,
  `RunManager.record_mark`), 아래 이동 막대(`StepNavBar`, `--stepnav-h`), 화면에 "run" 단어 금지(e2e `expectNoRunWord`, ADR 0042).
  Argon 호출 응답 시간은 예산 카운터 옆 `*.latency.jsonl`(본문 없음). 설정 사본(RRA_CONFIG_DIR)도 번들 글꼴을 찾는다(`_figure_asset_dir`).
- **시범 의견 3차**(2026-10-29, #95~#98): ② 같은 연작(제목이 연도·차수만 다른 과제) 한 줄 "○○(연작 n건)" + 연도별 목록(`domain/rules/series.py`,
  묶은 뒤 상위 10·나머지 판은 `merged_ids`, `overlap.yaml series`, ADR 0043). 그림 칸 글자는 자르지 않는다 — 칸별 상한 + 완결 구절
  (`domain/rules/figure_phrases.py`), 9pt 미달은 Argon 이 상한 −25% 로 다시 써서 1회 다시 그림(`max_image_redraws` 1, ADR 0044). 초안 글 먼저
  (v1 즉시 drafted) + 그림 백그라운드(`application/services/figure_job.py`, run 의 `figures_job.json`·`.figures.lock`, 그리는 동안 ⑤⑥ 409
  "그림 준비 중", `rra runs active` 가 그리는 run 도 셈, `draft_visible_seconds`·`figures_done_seconds`, ADR 0045). 공사 홈페이지 행정 공시 →
  `admin_notice`·사업 현황 → `status_report`, `retrieval_mix` `only_in`·`strict`(2-가-(3) 은 정책만, ADR 0046) — 옛 코드는 새 doc_type 을 못 읽으므로
  운영 DB 이주(`rra db reclassify --apply`)는 새 코드 배포 뒤 — 2026-10-29 09:3x 배포(546f244) 뒤 적용 완료(340행, 배포 전 백업).
- **Research Studio 화면 [UI]**(2026-10-29, #101·#102·#104~#108, 배포 c277253 10:48): 디자인 토큰 `web/src/index.css` 한 곳·`components/ui/{eyebrow,status-chip,progress-bar}`(ADR 0051),
  화면 안 로그인(로그인 페이지 없음, 보호 화면은 주소 그대로 `LoginDialogProvider`·`useRequireLogin`)·왼쪽 사이드바·위쪽 막대(`components/frame/`, ADR 0048),
  연구 작업실 홈 `/`(로그인 전 API 0건, 6단계 진행률 `features/home/runView.ts`)·작성 가이드 `/guide`(`features/guide/content.tsx` = pilot-guide §2~§5.5, 함께 고친다, ADR 0049),
  ⌘K 통합 검색 `features/globalsearch/`·`GET /v1/search/docs`(문서 단위, 공용 계정 internal 제외, ADR 0050). 저장 안내 "제안서는 연구원 서버에 저장됩니다.".
- **정책 근거 팝업**(2026-10-29, #110, ADR 0052, 배포 36e0709 16:06): ① 네 칸이 상세 입력에 채워지면(또는 정책 근거가 빈 채 [다음]) `features/idea/PolicyPickDialog`
  — 열리면 바로 추천, `rank` 1 미리 체크("기본 추천", 자동 저장 아님), 추가 체크·직접 입력 → [적용] 때만 `mergePolicyBasis`(같은 문장 한 번), [다시 받기]
  `exclude_doc_ids`, [나중에 넣기] `IdeaState.policyDeferred`. 정책 근거 칸은 접지 않는다(`IdeaForm policyTools`). 다시 넣는 길: ③ 빈 정책 근거면 작성안 펼침,
  ④ 2-가-(1) [정책 근거 넣기·바꾸기] 늘 보임·빈칸 안내 줄·`RunPolicyDialog` 직접 입력(`withManual`)·`/edit?policy=1`, ③ 초안 보기·⑥ "정책 근거" 항목 바로가기.
- **참고 논문**(2026-11-03, ADR 0053, 계약 `docs/contracts/reference-papers.md`): ② 관련 연구 [차별화에 참고](최대 5) → `ProposalRequest.reference_ids`(FORM_ONLY,
  판정·차단 미사용) → `usecases/references.load_references`(repo.get_document, 권한 밖·없는 id 는 뺌) → 과제안·활용 제안 `[참고 논문]` 구획(`domain/rules/reference_papers`),
  비교표 `kind=reference`('선행연구'). `recommend.md` "겹치는 과제 없음"은 빈 배열 사유 아님('새 영역' 1~3건), 유사함 0 + 0건이면 1회 다시(`retry_used`), 0건 + 참고 없음 `hint: reference`.
- **유사함 기준·Argon 상태**(2026-11-04, #116~#118): ② 행의 [유사함] = 제안자 선택, 없으면 AI 판정 기본 선택(`domain/rules/similar_choice.effective_choice`,
  입구 `application/usecases/similar_rows` 하나 — REST·CLI·MCP·Streamlit 공통, ADR 0054). 참고 논문 열 "관련 순위 n/총수"(`relevance_rank`·`relevance_total`, `domain/rules/reference_rank` — 경계값 표시는 2026-11-04 소유자 결정으로 없앰).
  Gemini 400 `API_KEY_INVALID` → `LLMAuthError`, 429 quota → `LLMQuotaExceeded`, 실패 경고 `llm.failed`(열거값만), 상태 `LLMStatusPort`·`cache/llm_status.json`,
  `/healthz llm.gemini`, 웹 `components/frame/ArgonStatusBanner`(사유 줄은 관리자만, ADR 0055).
  #120~#123(운영 79a39e7): 선택 기록 `SimilarChoice.source`(ai_prefill|user, 없으면 user, 기록은 생성 요청 때만, ADR 0056), 그림 생성(`image_gen.py`)·과제안·활용 제안도 같은 분류·경고
  (`recommend.argon_failed`·`recommend.done`, 그림만의 한도·무응답은 상태 파일 `gemini_image` 에만 — 띠·healthz 아님, ADR 0055 덧붙임), e2e 는 `route.fetch` 쓰면 `afterEach unrouteAll`.
  #125~#127(운영 467e674): 선택 기록 `event: apply|generate`([선택 적용] = `POST /v1/precheck/choices?apply=true`, 같은 세션·바로 앞 줄과 같은 선택은 한 줄 — `entrypoints/api/choice_dedupe` LRU),
  과제안 측정 `cache/recommend_metrics.jsonl`(`RecommendMetricsPort`, 건수·시간만, 5 MB 회전), e2e 는 그림 상태를 보면 ④ 전에 `waitFiguresDone`.
  #129(운영 801109e): 배포 확인용 임시 사번은 `rra auth staff add --test`(`staff.json test_hmacs`, 이미 일반 사번이면 표시를 바꾸지 않고 안내만) → 그 세션의 선택 기록·과제안
  측정 줄에 `test: true`(응답·화면엔 없음), 집계 `rra feedback stats [--include-test]`(시험 줄 기본 제외, 개수만). 표시 이전 시험 줄은 손으로 지움(백업 `*.bak-20261104`).
- **새 과제 추천 갈래**(2026-11-05, ADR 0057, 계약 `docs/contracts/novel-recommend.md`): ② 과제안 갈래는 `usecases/similar_rows.recommend_mode` 한 곳 —
  [유사함] 0건 AND 차단 없음 → `novel`, 아니면 `differentiate`(종전 그대로, 응답에 `mode` 만 더함). novel = 새로움 확인 `usecases/novelty.WideNoveltyCheck`
  (넓힌 실시간 검색 `config/novelty.yaml`, 새 차단 행이 걸리면 differentiate 로 되돌림 `novelty_reverted`·행은 ② alerts 에 합침, coverage 는 실제 확인한 자료원만) →
  유추 검색 `ProblemAnalogySearch`(대상·장소 말 뺀 문제 축, 철도 분야 제외 `rail_field`, 분야 이름은 메타데이터만, 하한 0.79) → `recommend_novel.md`(안 2~3, 장벽 5갈래
  근거 있음/추정+확인 방법, 장벽 해소형 과제명) → 검증 `domain/rules/novel_recommendation`. 조립 `composition.build_novelty`. novel 세션은 `/more`·`/apply` 409,
  웹 `features/precheck/NovelPlans.tsx`([이 과제명으로 진행] = 가제 칸만). 측정 줄 `branch`·`barriers`·`titles`. CLI·MCP·Streamlit 은 novelty 없이 저장 자료만.
- **문제 정의 카드**(2026-11-10, ADR 0065, 계약 `docs/contracts/problem-card.md`, **스위치 `config/problem_card.yaml enabled: true`(2026-11-10 켬) — 이상하면 false 한 줄로 끈다, 그러면 모든 단계가 종전 방식**): ① 네 칸이 차면 뒤에서
  진단 1회(`usecases/diagnose_problem`, Argon→로컬, `prompts/diagnose.md`) → 규칙 검증(`domain/rules/problem_card`: 근거 있음/추정은 규칙 판정, 장소어 제거, TRIZ 40 `rules/triz`,
  분류 코드 = 저장 자료 + KIPRIS 건수 `adapters/classification`) → 카드(`domain/models/problem_card`, `ProposalRequest.problem_card` — FORM_ONLY, 캐시 키·②판정 무관).
  REST `POST /v1/ideas/diagnose(·/edit)`(`entrypoints/api/problem_card_routes`), 웹 `features/idea/ProblemCard*`(문제 성격·신호는 화면에 없음). 쓰는 곳(novel 갈래):
  유추 질의 `rules/card_queries`(세션·메모 키는 **실제 보낸 질의 지문**, 자료원 응답 캐시는 공유)·정렬 `rules/analogy_rank`(대상어 겹침 → 재순위 max(기능 문장, 제안문 질의) →
  자료원당 2건 우선은 상위 15·점수 25% 이상만)·영문 → OpenAlex·IPC → KIPRIS 분류 검색(`getAdvancedSearch ipcNumber`)·모순+발명 원리 → novel 과제명(모순이 비면 구획 없음)·
  보완 질문 규칙 문장. 수정: 고친 항목은 AI 가 덮어쓰지 않고 의존 항목만 재계산, 과제안 다시 만들기는 버튼. 기록 `data/feedback/card_edits.jsonl`(본인 수정만 예시, 공용 계정 제외)·
  선택 기록 `event: card_edit`. 기능 문장·사다리는 화면에 "AI가 다시 쓴 문장"(근거 있음/추정은 원인·모순·분류에만). 유추 보강(계약 4.3절): 겹치는 제목 지우기는 **끔**
  (`rank.dup_title_ratio` 0 — 제목이 비슷해도 다른 발명이었다, 묶어서 비교 분석하는 방식으로 다시 설계), 약한 자료 제외(1위 대비 `weak_ratio` 0.15 — 5건을 억지로 채우지 않는다), **대상 자체가 철도 시설이면**(`novelty.rail_asset_basis` — 대상어·대상 칸,
  장소 칸 제외) 철도 거르기 없이 '관련 선행 자료', 검색 범위 보고 `analogy_report`('없는 것'과 '못 찾은 것' 구분). 철도 분야 판정은 영문 구·합성어까지(`rail_field.phrases_en`·
  `contains_ko`, 스위치 무관). 2차: 조건부 분석 실행·사전 후보·관리자 통계·새로움 확인에 카드 쓰기.
  재사용·고정(계약 4.4절, `reuse: {enabled, cache_days}`): `diagnose` = 고정한 카드 → 공용 캐시 → AI(`usecases/card_reuse`, `rules/card_reuse` — 키는 입력 글 + 지시문 지문 + 모델,
  응답 `reused`, 요청 `refresh` = 웹 [다시 정리]). 확인한 카드(카드를 실은 과제안·생성 요청, `diagnose/edit`)는 사용자별 고정 — 공용 계정 제외. 저장 `data/cache/problem_cards`
  (고정은 `pinned/`, 700/600, 카드만). 카드 방식만 0건이면 `analogy_report.card_hint`("카드를 확인해 주세요", `AnalogyReport.legacy_count` — 추가 호출 없음).
- **본문 강조(굵은 글씨)**(2026-12-14, ADR 0074, architecture §4.26, 스위치 `config/pipeline.yaml emphasis`): 작성 모델이 `**구절**` 로 표시 → 파싱(`llm_output.marked_sentence`)이 기호를 떼어 `Sentence.text` 는 늘 기호 없는 글, 굵게 할 구절은 `Sentence.bold`. 규칙은 `domain/rules/emphasis.shown` 한 곳(문단 = 문장당 2곳·한 구절 2~40자·항목 전체는 문단 수 이하·`title`·`task_type`·origin app 제외) — 생성 마무리와 응답(`views`)·HWPX(`adapters/rendering/hwpx_bold`, 서식 점검 뒤 굵은 글자 모양 run)가 같은 함수를 쓴다. `clean_sentence` 가 `**` 를 지운다(문장을 새로 만드는 코드는 `model_copy` 나 `emphasis.carry` 로 `bold` 를 이어받을 것). HWPX 생성 모드의 그림 표식은 본문과 다른 단락.
- **겹치는 과제 확인 흐름**(2026-12-14, ADR 0075): 생성 요청(`POST /v1/runs`)은 입력 글의 판정 기록(30분 메모)이 없으면 AI 판정 없이 규칙 판정으로 차단을 본다 — ② 에서 과제안을 고르면 입력이 바뀌어 여기에 걸린다. 그래서 웹 ② [다음] 이 같은 판정을 먼저 묻고(`POST /v1/precheck/choices`, `Precheck.goNext`) 겹치는 과제를 제목으로 보여 확인을 받는다(`features/precheck/model` `overlapRows`·`ackState`, `IdeaState.ackIds`·`gateAlerts`·`clarifyDraft` — sessionStorage). 확인 없이 가면 409 `code=overlap_unconfirmed`(`entrypoints/api/problem_text`) → ③ 이 안내 + [유사과제 확인 단계로]. REST problem `detail` 은 `plain_detail` 로 상태 이름·설정 파일 이름을 걸러 내고, 웹 `ProblemBanner` 는 상태 번호를 보이지 않는다. 서버 차단 규칙·판정 기준은 바꾸지 않는다.
- **추천 과제안 사전 판정**(2026-12-14, ADR 0076): 카드 겹침 재판정에서 한 번 다시 받아도 AI 가 '같다' 로 본 안은 추천에서 뺀다(`RecommendProjects._check_cards`, 제외 사유 `self_overlap`; AI 확인 실패 카드는 경고만). 남은 안은 REST 가 고른 뒤의 입력(`domain/rules/recommendation.card_request` = 웹 `cardFields`)으로 생성 게이트와 같은 판정(`app._gate_rows`)을 돌려 걸리는 과제 제목을 `gate_titles` 에 싣고 화면은 "기존 과제와 일부 겹침" 으로 보인다. 모두 빠지면 "추천할 과제 없음". 판정 기준은 소유자 확인 없이 바꾸지 않는다.
- **양식 원본 그대로**(2026-12-14, ADR 0077): 내려받는 파일은 원본 양식(`data/templates/proposal_form_original.hwpx` → `tools/build_form_template.py` → `config/templates/proposal_korail.hwpx`, 둘 다 미커밋)의 칸만 채운다. 템플릿 모드에서 서식 점검은 양식 자체의 단락을 건드리지 않는다(`hwpx_format keep_form` — 앱이 넣은 "○ " 본문·그림·캡션만 내어쓰기, 글자·줄 간격은 양식의 것). 모르는 값은 `slots.yaml blanks` 의 원본 빈칸 그대로(제안일자도 적지 않으면 공란 — 렌더 날짜를 넣는 것은 생성 모드뿐), 체크는 괄호 안 전체(`marks` " ○ "/"    "). 변환 도구는 표를 순서로 찾는다. `rra db backup` 이 원본을 DB 사본 옆에 함께 둔다. 원본이 없을 때의 생성 모드는 종전 서식(ADR 0034) 그대로.
- **운영 확인 후속**(2026-12-14, ADR 0078): 굵은 글씨는 문서 전체에서 같은 구절을 처음 한 번만(`emphasis.shown_all` — views·HWPX·생성 마무리가 이 함수를 쓴다, 섹션 하나만 볼 때만 `shown`). 임시 저장(작업 사본)은 지금 버전과 같은 글이면 두지 않는다(`versions.working_changes_nothing`, `PUT …/draft/working` 응답 `saved`), 한 건 상태 응답의 `flow.has_working` 은 실제 값이고 ⑤ 가 [저장하고 검토 요청]·[버리고 검토 요청] 을 보인다. 임시 저장·설계도가 없으면 404 가 아니라 200 + null. 가짜 모드 run 기록(`NoopRunLog`)과 시험 대역(`FakeRunLog`)도 `check_manifest` 를 지난다 — run 기록에 새 키를 더하면 허용목록(`file_run_log`)도 함께. 양식 채움 방식 전체 흐름 시험은 `tests/entrypoints/test_form_fill_flow_api.py`(시험용 양식).
- **HWPX 쪽 채우기**(2026-12-14, ADR 0079, architecture §4.27, 스위치 `config/figures.yaml page_fill.enabled`): 양식 원본을 채울 때 그림 크기는 그 쪽에 남는 높이로 정한다 — 쪽 배치 어림 `adapters/rendering/hwpx_layout`(용지·여백·줄 수·줄 높이를 쌓는다) → `plan_figures`(남은 높이 − 허용 오차에 본문 폭 한도 크기가 들어가면 그대로, 최소 폭 이상으로 줄여 들어가면 줄임, 아니면 줄이지 않고 다음 쪽 — 쪽 나눔은 적지 않는다) → `_insert_figures`. 최소 폭은 그림 안 글자가 `min_text_pt`(6pt) 가 되는 폭. 그림 단락·설명 줄은 `keepWithNext`. 화면 미리보기·`Figure.fit`·run 기록 키는 그대로. 양식이 바뀌면 `tools/hwpx_layout_check.py`(한/글 줄 배치 기록과 견줌, 숫자만)로 오차를 다시 잰다. 한/글로 직접 열어 확인한 적은 없다.
- **넓힌 검색어**(2026-12-14, ADR 0080, architecture §4.28, 스위치 `config/live_search.yaml widen.enabled`): ScienceON·NTIS 는 검색어의 낱말을 모두 포함한 자료만 돌려준다(3~4 낱말 구는 0건이 되기 쉽다 — OpenAlex·KIPRIS 는 해당 없음). 실시간 검색에서 한 자료원의 결과가 `min_results`(10) 미만이면 그 자료원만 핵심어 1~2개(`domain/rules/live_search.widened_queries` — 키워드마다 앞의 두 낱말·첫 낱말, 일반어·`skip_terms` 제외)로 다시 찾고, 재순위 모델에 가제+목표(`relevance_query`)를 질의로 줘 1위의 10% 미만·0.02 미만인 후보는 뺀다(`keep_widened`). 재순위 모델이 없으면(가짜 모드 포함) 넓히지 않는다. 결과에 `widened`·`widened_dropped`·`widened_queries`, 문서 `raw.live_widened`, 화면 ② 실시간 검색 표에 "넓힌 검색어로 찾음". 전체 제한·기다리는 상한 15 → 25초(ScienceON 초당 1회). 새로움 확인·유추 검색 인스턴스는 넓히지 않는다(재순위 모델을 주지 않는다).
- **② 관련 낮은 행 접기**(2026-12-14, ADR 0081): 유사과제 표는 늘 10행을 채워 무관한 과제가 섞였다. 표시만 바꾼다 — 재순위 점수 < `overlap.yaml rerank.show_min_score`(0.1) 이고 겹친 핵심어 < `show_min_keywords`(2, 제목뿐인 기록은 1)개인 행은 `OverlapAlert.weak` → 응답 `fold`(`precheck_levels.folded` — 차단·AI 같음/일부 겹침·[유사함] 행은 접지 않는다) → 웹 "관련 낮은 자료 n건 더 보기"(`features/precheck/model.isFolded`), 남는 행이 없으면 "유사과제 없음". 행마다 `why`(겹친 핵심어 또는 "겹친 핵심어 없음 — …")·`match`(겹친 문장)·`widened`. 차단 판정·후보 검색·게이트는 그대로(스위치 off 스냅샷은 새 표시 칸만 빼고 비교).
- **② 검색어 고치기**(2026-12-14, ADR 0082): `ProposalRequest.search_terms {ko, en}`(FORM_ONLY, 국문·영문 각 5개·40자 — `search_text()`·판정 메모·생성 게이트 키에 들어가지 않는다). 고친 검색어는 `domain/rules/live_search.user_keywords`(자동 검색어와 같은 `clean_keyword` 정리)로 실시간 검색(`LiveSearch(user_terms=True)` — 세션 키에 지문)과 ② 표시용 목록(`PrecheckOverlap.rule_stage(display=True)`, `retrieval_text()`)·브리핑/초안 자료 검색(`GenerateProposal._retrieve`)에 쓴다. **차단은 검색어와 무관** — 차단·AI 판정은 검색어를 뗀 요청의 메모를 쓰고 `domain/rules/search_terms.merge_display` 가 확인이 필요한 행을 맨 위에 남긴다(`pinned`), 고친 검색어로만 나온 행은 차단이 아니다. REST: `POST /v1/precheck` 응답 `search_terms`(칩·출처·자동 목록·넓힌 검색어), 모두 지우면 422. 웹 `features/precheck/SearchTermsBar`(칩 ×·추가·[다시 검색]·[처음 검색어로 되돌리기]), 값은 `idea.request.search_terms`(sessionStorage). 요청 모델이 바뀌면 `rra api schema` → `npm run gen:api`.
- **② 후속 셋**(2026-12-14, ADR 0083): ① 검색어 만들기 제한 시간 Argon 15초·로컬 10초(`live_search.yaml keywords`, 종전 6·6 — 운영 실측 Argon 4.5~8.0초). `LiveSearch.wait` 는 검색어가 정해질 때까지와 자료원 검색을 따로 기다린다. 규칙 검색어(낱말 하나씩)로 내려가면 응답 `search_terms.simple` → 화면 "자동 검색어가 단순하게 만들어졌습니다. 고쳐서 다시 검색해 보세요." ② 관련 연구 5건에도 표와 같은 접기·행별 이유 — `domain/rules/overlap.mark_research`·`is_weak`(표와 같은 함수), `precheck_levels.research_view`, 응답 `related_research[].fold·why·match·widened·relevance`, 순서·건수는 그대로이고 [차별화에 참고] 로 고른 행은 접지 않는다. 재순위는 판정 후보 묶음과 따로 부른다. ③ 고친 검색어로만 나온 행을 제안자가 [유사함] 으로 고르면 과제안·활용 제안·비교표 근거에 든다(REST `_with_chosen_user_rows`, `search_terms.chosen_user_rows` — `blocking` 을 끄고 더한다, **차단·생성 게이트는 제안 내용만으로 본 행 그대로**). 표시용 목록 메모 키에는 계정 범위가 들어간다.
- **문서 최신화 [D]**(2026-10-29, docs/final-docs): 문서 목록·분류 `docs/final-docs-inventory.md`, 최종보고서 재료 `docs/final-report-materials.md`.
  이제 쓰지 않는 방식(로컬 7B 주 작성·③ 1차 검토·Cloudflare 계획·화면 "run" 표기)은 지우지 않고 "이전 방식"으로 표시한다.
- 후속: 검토 채점은 별도 critique_draft 없이 Argon 검토에 합침(P5), 예산표·차별성 매트릭스는 양식 밖(화면·API 표만),
  MCP streamable-http 는 미구현, 외부 공개는 Tailscale Funnel 로 운영 중(ADR 0047, Cloudflare 는 이전 계획), reranker·골든셋 피드백 루프는 이슈(P7).
- **자료 적재 방침**(2026-12-04, ADR 0066 · 2026-12-14, ADR 0073): 예약 적재는 없다 — 알리오·사내 inbox 네 가지는 자료를 넣을 때 손으로 `rra ingest --source alio,alio_summary,own_projects,own_docs --skip-unavailable`(기본 소스당 5000, 외부 호출 없음). 논문·특허·국가 과제(OpenAlex·ScienceON·NTIS·KIPRIS)는 미리 받지 않고 실시간 검색으로만 들어온다. 정책 근거 자료(국토부·정부 R&D 공고·공사 홈페이지)는 손으로 한 번 넣는다(예약 없음). 사내 과제 엑셀·NTIS IP 승인 전에는 ② 차단 후보가 없다.
- **외부 모델 이름표**(2026-12-15, ADR 0084·0085, 측정 `docs/model-refresh-2026-12-15.md`): gemini-4-argon 종료 — 외부 모델 이름은 `config/llm.yaml providers.gemini.models {main, fast}`(model·label·reasoning_effort) 한 곳에만, 단계는 `tier`(없으면 main)로 고른다. 지금 둘 다 gemini-4-carbon(low). 짧은 작업 단계 `keywords`(검색어)·`judge`(② 같음 판정)·`diagnose`(카드)는 fast. 코드에 `gemini-<숫자>` 이름 금지(시험이 막는다), 그림 모델은 `image_model` 만. 화면 문구는 "AI", 실제 이름은 `/healthz llm.models` → 화면 하단(`web/src/lib/aiModels.ts`). 내부 식별자 `argon`(origin·열거값)은 그대로. 되돌리기 = 이름만 바꾸고 API 재시작. Neon·Hydrogen 은 추론 토큰이 max_tokens 에 세어지므로 바꿀 때 그 단계 max_tokens 를 4배 이상. 검색어는 외부·로컬 **동시 요청**(외부 8초 안이면 외부, 아니면 로컬, 로컬 실패면 외부를 15초까지, 둘 다 실패면 규칙) — 응답 `search_terms.source`(ai|local|rule)·칩 표시·로그 `live.keywords_source`. 대기 상한(ADR 0089): `stages.<단계>.wait {seconds, retries}`(judge 40·compose 45·review 60초, 1번 다시 — 원격만) + `wait_total_seconds` 150, 넘으면 `Stalled` → 판정 로컬→규칙·섹션 로컬(사유 timeout)·최종 검토는 검토 없이 마무리 가능 + 화면 안내.
- **현황 사진**(2026-12-15, ADR 0086, 계약 `docs/contracts/site-photos.md`, 스위치 `config/photos.yaml enabled`): 묶음(`domain/models/photo.py` `PhotoGroup` — 나란히 1~4장·순서 1~6장, 제안서 8장) = "사진 n". `ProposalRequest.photos`(FORM_ONLY)·`DraftVersion.photos`(그림과 따로, 바꾸면 새 버전). 올리기 `POST /v1/photos`(몸통 = 파일, 이 경로만 몸통 상한 완화) → 내용 판별(`rules/photo_intake.sniff`, JPG·PNG·HEIC) → 격리 자식(`adapters/photos/_intake_worker`, 샌드박스)이 회전 반영·EXIF 제거·긴 변 2000px 재인코딩(HEIC→JPG, `pillow-heif` 선택 의존성 `photos` — 휠 GPLv2, 서버 내부 사용만). 저장 `data/photos/<소유자>/staging|runs/<run>`(700/600, 보관함 72시간 정리 `rra photos sweep`·백업 명령이 정리, 백업 창고는 run 사진만, purge 가 함께 지움), 남의 것·없는 것 404. 사진 파일은 외부 모델로 보내지 않는다 — 설명 글만 `[현황 사진 설명]` 구획(진단·과제안·초안), import-linter 계약 2건이 막는다. 본문 표시 `(사진 n)` 검증·정리·재번호는 `rules/photos`, 알림 코드 4개는 `problem_labels.py` = `labels.ts`. HWPX 는 `adapters/rendering/hwpx_photos`(테두리 없는 표, 화살표 칸, `pageBreak=NONE`·`keepWithNext`, 쪽 채우기를 묶음 높이로, "사진 n." 은 "그림 n." 과 따로). 격자 계산은 화면·HWPX 공용(`rules/photos.layout` ↔ `web/src/features/photos/model.ts`, 시험 표 `tests/fixtures/photos/layout_cases.json`). 웹 `features/photos/`(① 접힌 칸, ③·④ 편집). 한/글로 직접 열어 본 적은 없다.
- **서식 등록**(2026-12-19, ADR 0090, architecture §4.32): 서식 하나 = `config/forms/<서식 id>.yaml` 하나(서식 번호·이름·근거 조항·개정일·항목 구조·필수 항목·이어받는 문서) — 서식 추가는 코드가 아니라 등록 정보만 는다. 지금 10종: 세칙 별지 `bylaw_annex02`(제안서, `renderer: proposal` — 기존 finalize 경로)·`03`(연구계획서)·`06`·`07`·`08`·`09`, 수행기준 별지 `standard_annex02`(타당성 검토)·`04`(평가)·`08`(`renderer: outline`)·`38`. 모델 `domain/models/form.py`, 규칙 `domain/rules/forms.py`(`normalize`·`missing_required`·`carry_over`, `blank` 항목은 어떤 값이 와도 빈칸 — 서명·확정 등급·확정 점수), 포트 `FormRendererPort`(`render`·`has_original`·`unfilled`), 어댑터 `adapters/rendering/form_fill.py`(원본 `data/templates/<id>_original.hwpx` 가 있으면 칸만 채움, 없으면 항목 정리본; 보안 F), 조립 `build_forms`·`build_form_renderer`·`build_list_forms`, `rra forms list`. 양식 원본·규정 원문(`data/regulations/`)은 커밋하지 않는다. 개정일·`doc_kind` 를 모르는 서식은 빈칸으로 둔다(추측 금지). 한/글로 직접 열어 확인한 적은 없다.
- **메뉴·웹 기능 등록 틀**(2026-12-19, ADR 0091, `web/README.md` "새 기능 화면을 더하는 법"): 기능 하나 = `web/src/features/<기능>/feature.tsx` 의 `FeatureManifest`(`id`·`menu{slot}`·`routes`·`docKinds`·`projectActions`·`projectPanels`·`adminTabs`·`globalButtons`·`topBarItems`) — `web/src/app/registry.ts` 가 `import.meta.glob` 으로 모으고 `App.tsx`·`Sidebar` 는 registry 만 읽는다. 메뉴 자리: 연구작업실(`new`·`projects`·`review`(사번·관리자만)·`refine`·`patents`) / 연구정보실(`trends`·`promo`) / 공통(`guide`·`sources`·`feedback`) — **자리를 차지한 기능이 배포돼 있을 때만 보이고**, 서버 스위치(`/healthz features`)가 꺼지면 숨는다. 기능 화면은 `lazy` 로만, `App.tsx` 에 `/healthz` 훅을 두지 않는다(로그인 전 API 는 `/healthz` 1회뿐, 3초 안에 답이 없으면 켜진 것으로 그림). 주소 충돌·예약 주소는 `npm test` 가 막는다.
- **과제 폴더·기능 확장 지점**(2026-12-19, ADR 0092, architecture §4.33, 스위치 `config/projects.yaml enabled`): 과제(`domain/models/project.py` Project·DocLink·WorkDoc·DocKind 14종·ProjectStage·Deadline)는 제안서(run)와 작업 문서를 묶는다. 규칙 `domain/rules/project_{stage,ids,deadlines,docs}.py`(권한 `access`·날짜 `check_dates`·서식 짝 `check_form_kind` 포함), 저장은 `RunStorePort`(넓힘 — `runs/<소유자>/_projects/<id>.json`, `_docs/<id>/{doc.json, versions/vN.json, files/}`), 서비스 `application/services/project_manager.py`(동기 메서드). `_` 폴더는 run 목록·purge 밖, 백업 묶음 안. 기존 제안서는 목록을 볼 때 과제 하나씩(`adopt_orphan_runs` — id 는 제안서 번호에서 정해지고 **이미 있는 파일은 읽히든 말든 덮어쓰지 않는다**), `rra projects migrate [--dry-run] [--revert]` 는 건수만. REST `entrypoints/api/project_routes.py`(`/v1/projects…`·`/v1/docs…`·`/v1/forms`·`/v1/runs/{id}/project`, `PUT /v1/docs/{id}` 는 `base_version` 필수). **새 기능은 공용 파일을 고치지 않는다** — `src/rra/compose_ext/<기능>.py build(parts)`(None = 꺼짐) + `src/rra/entrypoints/api/ext/<기능>.py register(app, ctx: ApiContext)` + `config/<기능>.yaml`(`feature_config`, `enabled` 필수) + 웹 `features/<기능>/feature.tsx`; 모듈 이름 = `/healthz features` 이름 = 웹 manifest `id`. 훅은 `ctx.add_project_field`·`add_deadline_source`·`add_doc_access`(읽기만, 지금 버전만)·`add_daily_job` — 요청 중 훅 예외는 그 훅만 빠진다. 과제 폴더가 꺼지면 과제에 기대는 기능도 꺼지고 `NEEDS_PROJECTS = False` 모듈만 남는다. 새 기능의 POST 는 `guest_cap.FEATURE_PREFIXES` 아래에서 경로에 `ai` 구간이 있으면 AI 호출(표를 고치지 않는다 — **AI·실시간 검색을 부르면 반드시 `/ai/` 구간**), `…/files` 로 끝나는 올리기만 본문 상한 20 MB. 프롬프트 `prompts.named("<이름>")`, AI 호출 `parts.ask("<단계>")`(없으면 `llm.yaml stages.workspace`). 웹 `/projects`·`/projects/:id`, `/runs` → `/projects`, 스위치가 꺼지면 메뉴는 "내 제안서". 되돌리기 = 스위치 off → API 재시작 → `rra projects migrate --revert`(앱이 만들고 손대지 않은 과제 파일만 지움, 제안서는 그대로).
- **알림 포트·관리자 화면 틀**(2026-12-19, ADR 0093, architecture §4.34, 스위치 `config/notify.yaml enabled`·`config/admin.yaml enabled`): 기능은 `Notification`(`domain/models/notification.py`)을 만들어 `await ctx.notifier.notify(n)`/`parts.notifier` 만 부른다(예외 없음, `list[Delivery]`). 갈래는 `application/services/notify_router.NotifyRouter` — 사용자 알림 = 앱 안 알림함 + (메일 설정·사번 계정·주소 등록·받지 않기 아님·1분 1통) 메일, 관리자 알림 = 관리자 알림함 + `FEEDBACK_EMAIL_TO` 메일. **메일은 뒤에서 보낸다**(메일 갈래 status `queued|skipped|failed`, 실패는 기록 후 1회 다시, 결과를 알 수 없는 시도는 다시 보내지 않는다). 직원 메일 문구는 `domain/rules/notify.user_mail(app_url)` 고정("확인할 것이 있습니다." + 앱 주소뿐, 알림을 인자로 받지 않는다), 주소는 사용자가 알림 설정에 넣은 `@korail.com` 하나만(사번에서 추측하지 않는다). 메일 설정은 `.env` 의 `SMTP_HOST·SMTP_PORT·SMTP_USER·SMTP_PASSWORD·SMTP_FROM·FEEDBACK_EMAIL_TO`(`RRA_` 접두어 없이, 전부 SecretStr, 없으면 메일만 건너뜀 — 값은 응답·로그·화면에 내지 않고 이름만, 관리자 화면 "메일 설정 필요"). 어댑터 `adapters/notify/`(파일 `data/notifications/` 700/600 — 백업 묶음에 든다, `smtplib` 암호화 필수) — 문서·제안서·사번 저장소를 import 할 수 없다(계약). REST `/v1/notifications…`·`/v1/admin/overview…`(관리자 토큰만), `/healthz notify.mail`. 하루 한 번 할 일 `ctx.add_daily_job(이름, async fn(today), label=)`(알림용, 08:00 뒤 그날 한 번, 02:30~03:30 제외, 일마다 10분, `rra notify status|run-daily [--force]`). 웹 `features/notifications`(종·`/notifications/settings`)·`features/admin`(`/admin` 탭 틀, 탭은 `adminTabs`). 실제 메일 서버로 보내 확인한 적은 없다.
- **틀 보강**(2026-12-20, #226·#227, ADR 0092 덧붙임): 문서 저장 규칙 훅 `ctx.add_doc_guard(name, kind, fn)` — 공용 `POST /v1/projects/{id}/docs`·`PUT /v1/docs/{id}`(내용을 바꿀 때)가 그 종류에 걸린 기능 규칙을 거친다. `fn(doc|None, content, who) -> 저장할 content`(부작용 없는 동기 함수), 거절은 `domain.rules.project_docs.GuardRejected(화면 문구)` 로만 — 그 밖의 예외·dict 아닌 값은 일반 문구 422(내부 문구가 새지 않게, 검사 없이 저장되지 않게). 경로 모듈의 `DOC_KINDS = (…)`: 켜진 기능은 종류마다 규칙 필수, 꺼진 기능의 종류는 공용 경로로 내용 만들기·고치기 422(읽기·지우기는 그대로). 틀 시험은 `tests/entrypoints/test_projects_api.make_settings/make_app(core_only=True)`(과제 폴더·알림·관리자 화면만 켜고 기능 저장 규칙을 비움)를, 메뉴 시험은 `web/src/test/menuOrder.ts`(정해진 순서의 부분열)를 쓴다 — 기능이 늘어도 틀 시험을 고치지 않는다.
- **제안서 검토 = 타당성 검토서**(2026-12-20, ADR 0094, 스위치 `config/feasibility.yaml`): 메뉴 연구작업실 › 제안서 검토(`/feasibility`, 사번 계정·관리자만 — 서버도 403). 수행기준 별지 제2호서식(`standard_annex02`)을 앱 제안서(초안 이후만 — `ProposalNotReady` 409)나 올린 HWPX(격리 자식 파서, 빈 양식 422)로 채운다. 중복성은 유사과제 엔진(REST ② 와 같은 조립, `similar_rows`) 결과 그대로이고 세칙 제14조① '중복 여부' 기준도 엔진 결과로만(`overlap_criterion`). 등급은 화면의 "참고 제안"뿐 — 한글 파일의 확정 등급·사유·기타의견·검토자 칸은 빈칸. 세칙 제13조② 필수 기재사항 누락 표시. 과제 폴더 [제출 전 자가 점검](`self_check` — 등급을 묻지 않는 별도 지시문, 등급 판정 말투 문장은 버림 `mentions_grade`). AI 의견은 근거 항목 key·행 번호를 대조하고 지어낸 수치 문장은 버린다. 공용 입구 `usecases/proposal_values.ProposalValues`(앱 제안서 → 별지 제2호 값)·`usecases/read_proposal_hwpx.ReadProposalHwpx`(올린 HWPX → 같은 값) — 다른 기능은 자기 조립 확장에서 직접 만든다. 저장 규칙: 공용 경로로 만들기 422, 확정 칸은 늘 빈칸, 앱이 정한 칸 유지.
- **기한 관리**(2026-12-20, ADR 0096, 스위치 `config/deadlines.yaml`): 착수일·완료예정일 → 착수보고회(+30일, 세칙 제27조①)·분기 진도보고(다음 달 5일, 수행기준 제20조①)·중간보고회(50% 시점+30일, 6개월 이내 생략 가능, 세칙 제29조①)·최종보고회(−15일, 세칙 제30조①)·연구완료보고서(−5일, 세칙 제31조①). 계산은 순수 함수 `domain/rules/research_deadlines` 한 곳, 셈할 수 없는 기한은 내지 않는다, 원문에 없는 것은 화면에 "앱의 해석"(ADR 의 8가지). 과제 응답 기한·다음 기한에 합쳐지고(`add_deadline_source`), REST `GET /v1/deadlines`·`/rules`·`/projects/{id}`, 웹 과제 폴더 패널·`/deadlines`. 하루 일 "기한 알림" 14·7·1·0일 전, 보낸 기록 `data/deadlines/sent/<날짜>.jsonl`(같은 날 한 번 — `--force` 포함, 깨진 줄은 스스로 고침), 보관·완료 과제 제외.
- **오류·건의**(2026-12-20, ADR 0098, 스위치 `config/feedback.yaml`): 모든 화면 오른쪽 아래 [오류·건의](`globalButtons`, 아래 고정 막대·쪽지 위로 비킴)와 메뉴 자리 `feedback`. `POST /v1/feedback`(로그인한 누구나, AI 없음) → 내용·화면 이름·번호를 가린 경로(`mask_path`)·계정 종류·시각·앱 버전을 `data/feedback/reports/`(700/600)에 — 사번·소유자 키·제안서 제목·본문·첨부는 저장·목록·메일 어디에도 없다(`mail_note` 는 소유자 키 없는 값만 받는다, 사번 계정은 "직원"). 접수마다 관리자 알림(메일 제목 "[Research Studio] 오류 또는 건의 — <화면 이름>", 같은 사람 1분 1통·실패 기록·1회 재시도는 알림 포트). 알림이 실패해도 접수는 201. 접수 도배 방지 10초 1건·지난 24시간 50건(공용 계정은 세션마다, 공용 계정 전체 200건) 429. 관리자 `GET /v1/admin/feedback`·`…/{id}/status`·`…/summary`, 건수 `await ctx.services["feedback"].count(since, until)`.
- **연구동향보고서**(2026-12-20, ADR 0100, 스위치 `config/trends.yaml`): 메뉴 연구정보실 › 연구동향보고서(`/trends`). `POST /v1/trends/ai/report`·`/{id}/ai/refresh` 를 받았을 때만 기존 실시간 검색 + 저장 자료 검색(관련도 하한 그대로) — 예약·하루 일·자동 수집 없음. 구성: 요약·국내 연구·국외 연구·주요 특허·사내 관련 과제·시사점·출처 목록. AI 는 표식(`D1…`)으로 출처를 단 JSON 만, 출처 없음·검색 집합 밖·지어낸 수치(`numbers`)·근거 없는 정책·계획 이름(`grounding`) 문장은 버린다(지어낸 기관 이름·한글 수사는 걸리지 않는다). 만들 때의 원본 출처 목록(지문)을 `meta.trends_catalog` 에 두고 화면·한글 파일·편집은 모두 그것과 대조(`verified`), 사람 편집은 글과 기존 번호 고르기만(공용 PUT 도 같은 규칙 — 저장 규칙 훅). 자료 범위는 문서 소유자 기준(공용 계정 문서에 internal 없음), 링크는 http·https 만. 한글 파일은 서식 등록 없이 정리본 `GET /v1/trends/{id}/hwpx`.
- **사용 실적**(2026-12-20, ADR 0101, 스위치 `config/usage.yaml`): 관리자 화면 "사용 실적" 탭·`GET /v1/admin/usage?since&until&group=day|week|month&include_test`(관리자 토큰만). 새로 쌓는 기록 없이 run 저장소(제안서 만든·마무리 시각 — `updated_at` 은 쓰지 않는다, 작업 문서 버전 저장 시각)·기존 선택 기록(읽기만)·오류·건의 건수에서 건수만. 소유자 키는 사람 수를 셀 때만, 응답·로그에 없다. 시험 계정은 기본 제외 — 지운 시험 계정도 `auth/retired_test_owners.json`(가명만, 로그인에 안 씀)으로 계속 제외, 목록이 생기기 전에 지운 것은 `rra auth staff mark-test-owner --run <제안서 번호>`. 꺼진 기능 칸은 "—".
- **연구계획서**(2026-12-21, ADR 0095, 스위치 `config/plans.yaml`): 과제 폴더 [연구계획서로 이어 쓰기] — `POST /v1/plans/ai/from-proposal` 이 `ProposalValues` 로 제안서 값을 읽어 세칙 별지 제3호서식(`research_plan`)을 만든다(과제명 "연구 연구" 방지, 선행연구 표·판정사유는 유사과제 엔진 `compose_ext/_overlap.overlap_engine` — B1 과 공용, 중복성 여부 표시·서명·제출자 칸은 늘 빈칸). AI 초안(`parts.ask("plans")`)은 빈 칸만, 문장마다 근거 항목 글과만 대조(앱이 쓴 칸은 수치 근거 아님)하고 `invented_claims` 를 지난다. '타 기관 협조방안' 칸은 AI 초안 대상이 아니다(빈칸 + 안내). 연도별 목표는 근거 글에 있는 정량 수치만, 없으면 빈칸 + 안내. 연구개발비는 `domain/rules/plan_budget`(내부인건비 = 대표호봉(월)×연구기간×참여율, 줄마다 천원 미만 버림, 인건비 소계 = 내부+외부, 과학문화활동비 > 인건비 소계 5% 면 경고만, 빈 값은 빈칸·'해당 없음'만 0, 여러 해 과제는 1차년도 달 수 기준·'계' 열 빈칸). [평가 기준으로 자가 점검] `POST /v1/plans/{id}/ai/self-eval` — 수행기준 별지 제4호 10개 항목 참고 점수(근거 없으면 빈칸), 종합 판정·판정·서명·보안등급 칸은 빈칸. 로그인한 누구나 자기 것만.
- **문서 다듬기**(2026-12-21, ADR 0099, 스위치 `config/refine.yaml`): 메뉴 연구작업실 › 문서 다듬기(로그인한 누구나, 자기 문서만). 올린 제안서 HWPX → `ReadProposalHwpx`(서식 `rules/refine.lenient_spec` — 둘 이상 표시도 원문 그대로 보이고 형식 문제로 알림, 알아보지 못한 칸은 `content.unclear`) → 작업 문서 `refined_proposal`(원문 `files/original.hwpx`, `content.original` 은 바뀌지 않음) → 규칙 점검(빠진 항목·근거 부족·형식 문제) → 보완 초안(`POST …/ai/draft` — 문제 있는 칸만, 같은 항목 원문을 허용 글로 `invented_claims`, 빠진 항목은 안내만) → 항목별 결정(받아들인 것만 최종 글) → 한글 파일(`RefinedProposalRenderer` — 기존 제안서 렌더러, 개인정보·제안일자 빈칸). [새 제안서로 이어 쓰기]는 없다.
- **예상 성과 추천**(2026-12-21, ADR 0097, 스위치 `config/outcomes.yaml`): 과제 글(앱 제안서·연구계획서·② 입력)에서 특허명·논문명 후보(안)를 갈래마다 0~5개(`domain/rules/outcomes`, 검증 뒤 자름). 검색은 요청 때만(실시간 검색 + 저장 자료, 소유자 기준 범위). 유사 건 표식은 검색 집합·같은 갈래·1~3개, 같은 내용(정규화 같음 또는 낱말 겹침 ≥ 0.85, 불용어 제외 — 기존 건·후보끼리)은 제외, 유사 건이 없으면 "확인된 유사 건 없음". 화면 표기 "예상 성과(안)". `POST /v1/outcomes/{id}/apply` 는 고른 것만 규칙 문장으로 연구계획서 기대효과·성과확산 칸에 덧붙이고 B2 저장 규칙(`ctx.guard_content`)을 지난다(계획서에 저장 안 한 고침이 있으면 막음). 웹 공용 패널 자리 `FeatureManifest.panels`(slot `precheck`·`plan`, `app/FeaturePanels.tsx` — `/healthz` 캐시만 본다) + 과제 폴더 `projectPanels`. 제안서 본문 반영은 없다.
- **지어낸 주장 검사**(공용 규칙, ADR 0099·0097, `domain/rules/invented_claims.invented(text, allowed, *, facts=(), terms=())`): AI 문장마다 허용 글(그 문장의 근거 글)에 없는 출처 인용(…에 따르면 등)·한글 수사(두 건을·절반·만오천)·단위 다른 수치·기관/회사 이름·사람 이름(호칭 앞)·라틴 고유명사·URL·정책/법령 이름·실적형 표현(최초·상용화에 성공 …)이 있으면 그 문장을 버린다. 600자 이하로 잘라 넘긴다. 새 AI 글 기능은 모두 이것을 쓴다.
- **공유와 의견**(2026-12-21, ADR 0103, 스위치 `config/shares.yaml`): 작업 문서를 사번 계정 사용자에게 보기만·의견 쓰기로 공유한다. 받는 사람은 사번을 넣으면 로그인과 같은 정규화·HMAC 소유자 키만 저장(사번 원문은 저장·응답·로그에 없음), 화면은 "직원 n"(+ 공유한 사람만 보는 메모 — 관리자 응답에도 없음). 등록 안 된 사번·자기 자신 422, 한 시간 10번 틀리면 429. 권한 표 `domain/rules/shares.allows` 한 곳(owner·commenter·viewer·admin·none × read·comment·edit_own_comment·delete_others_comment(주인만)·resolve·edit_body·manage — 남의 의견 고치기는 누구도 못 함). 받은 사람은 틀의 `ctx.read_doc` 로 지금 버전 본문·한글 파일만, 공용 계정은 `/v1/shares*` 403, 관리자는 읽기만. 의견은 항목 key 에, 해결·다시 열기는 주인만. 알림 포트(kind `share`). 저장 `data/shares/`(700/600, 백업 묶음 `shares`, 깨진 파일은 `*.corrupt-<시각>` 으로 옮기고 쓰기 거절 409), 지운 문서의 공유·의견은 `ShareDesk.sweep`(받은 목록·주인 목록 때, 과제 응답 때는 `sweep_interval_seconds`). 제안서(run) 공유는 없다.
- **특허 문서 3종**(2026-12-21, ADR 0104, 스위치 `config/patents.yaml`): 메뉴 연구작업실 › 특허 문서. 선행기술 조사서(`POST /v1/patents/ai/prior-art` 때만 기존 실시간 검색·저장 자료에서 특허만, 표는 검색 결과 그대로·발명자 이름 없음) → 직무발명 신고서 초안(항목 정리본 — 사내 양식 원본 없음, `rules.patents.DISCLOSURE_ITEMS`, 발명자·기여도 늘 빈칸, 공개 여부는 사람 칸) → 명세서·청구항 초안(독립항 1~3). 도면 부호·용어 점검 `domain/rules/patent_terms.py`(같은 부호 다른 이름·설명 없는 부호·안 쓰인 부호·청구항 용어·구성요소 근거 경고 `claim_unsupported`, 연도·열거·범위 괄호 구분, 낱말 경계)는 만든 뒤·공용 PUT 저장 때·`/check` 에서. AI 글은 `invented_claims` + 실험 결과(`result`)·근거 없는 효과(`effect`) 거름, 수치 대조에서 지우는 괄호는 부호표의 부호 + 같은 이름만, 부호표 이름이 신고서·과제 글에 없으면 그 줄·그 부호 문장을 버린다. 신고서 칸별 `internal_sections` → `include_internal=false` 면 명세서 외부 프롬프트에서 뺀다. 화면·응답·한글 파일 첫 줄 "변리사 검토용 초안 — 출원 서류로 바로 쓰지 마십시오"(`REVIEW_BANNER`), 한글 파일은 기능 전용 `adapters/rendering/patent_draft.py`. 출원·제출 기능 없음.
- **보고회 발표자료 초안**(2026-12-21, ADR 0105, 스위치 `config/slides.yaml`): 과제 폴더 [보고회 발표자료 만들기] → 과제 문서(앱 제안서·연구계획서·보고서)에서만 슬라이드 목록(작업 문서 `slides`) → PPTX(`adapters/rendering/slides_pptx`, python-pptx(MIT), 글꼴 이름만·그림 없음, 파일 정보 비움). 착수보고회 = 세칙 제27조 제1항 항목 순서(`domain/models/slides.KICKOFF_ITEMS`), 중간·최종 = "규정에 정한 순서 없음 — 앱의 구성". AI 글머리는 `invented_claims` + 완료·결과형 표현 검사(`rules/slides.result_claims` — 같은 어간·완료 꼴이 근거 글에 있을 때만), 근거 표식은 그 슬라이드 안만. 결과가 없으면 "직접 채워 주십시오", 결과 슬라이드에 붙는 계획서 표는 "계획 일정", 표는 다음 장(넘치면 여러 장)·`normAutofit`, 발표자·부서 칸 빈칸, AI 실패 시 문서 글 첫 문장(자르지 않음). 사람 고치기는 수치·한글 수사만 근거 확인, 노트에 "직접 적은 글머리 n개". REST `POST /v1/slides/ai/draft`·`GET/PUT /v1/slides/{id}`·`GET …/pptx`.
- **연구과제 홍보문 — 종료 단계(옛 이름 "성과 홍보문")**(2026-12-21, ADR 0106, 스위치 `config/promo.yaml`): 연구정보실 › 연구과제 홍보문. 종료 단계에서 고를 수 있는 공시 요약문은 완료 과제의 공시용 요약문뿐(`raw.origin == own_docs`·공시용·public·**원문 비공개 아님**(`raw.disclosure.status`)·유효·완료, `domain/rules/promo.ineligible` — 그 밖은 목록에 없고 id 로 보내도 422). 보도자료(문의처 늘 빈칸)·사내 소식·영상 대본(장면·자막·내레이션)의 모든 문장·칸이 `invented_claims` 를 지난다(허용 글 = 이름·연락처 줄을 뺀 요약문 — 사람 머리말 줄은 AI 로 가지 않는다 `split_people`). 인용(따옴표 없는 "…겠다고 했다" 포함)·연락처·사람 이름·요약문에 없는 성과 어간도 버린다. 허용 글·이름은 저장하지 않는다(meta 는 요약문 번호·제목·연도·부서만). 다시 만들기가 실패하면 저장하지 않는다(503). 사람 편집은 연락처·인용·이름·요약문에 없는 수치를 422. 문서 종류 `promo`, 정리본 한글 파일. 가짜 모드는 지어낸 요약문을 이 기능에만(`adapters/fake/promo`).
- **연구과제 홍보문 — 시작·중간·종료**(2026-12-21, ADR 0106 덧붙임 1~3, E2 #250): id·경로·kind `promo` 그대로(이름만 "연구과제 홍보문"), `content.stage`(start·interim·final) 없는 기존 문서는 종료로 읽기만(파일은 고쳐 쓰지 않음). 규칙 `domain/rules/promo_stages`: 기본 단계 = 과제 단계(제안·검토·계획 → 시작, 수행 → 중간, 완료 → 종료, 바꿀 수 있음). 시작 = 연구계획서(없으면 제안서) — 계획 꼴만, 결과 표현("~했다·마친·이미·구축함"…)은 원문에 있어도 버림, 원문 그대로인 배경("~하고 있다")·목표·연구내용 칸의 "~을 개발한다/구축한다/수행한다"·필요성 칸의 "~이 필요하다"는 칸까지 맞으면 남김(`StartSource`). 중간 = 과제 폴더 "보고서 (중간·완료)" 패널(`web/src/features/reports`, `content.report_phase` — `domain/rules/report_phase`, 고른 값 > 제목 규칙 > 홍보문 화면이 묻고 저장, 칸 하나 5,000자, 글은 칸별 붙여넣기)에서 중간으로 고른 내용 있는 보고서 + 중간보고회 발표자료 — "최종 성과" 꼴은 자료에 있어도 버림. 종료 = 공시 요약문(원문공개 칸 없는 요약문은 제외 — 관리자 탭 "원문공개 확인"에서 건별로 켜면 나옴, `/v1/promo/admin/disclosure`·`data/promo/disclosure_ok.json`, 확인은 '알 수 없음'만 풀어 줌) 또는 과제의 완료 보고서. 특허 안내 `patent_notice`: 출원 완료 표시면 모든 단계 화면에 "출원 이후 추가된 개선 내용은 공개 전 확인" 한 줄(한글 파일 제외), 표시 없고 특허 문서·예상 성과 특허면 시작·중간 "출원 전 기술 세부 내용 공개 주의" + 방법 칸 제외·방법 낱말 문장 버림 — 다른 기능 상태는 `ctx.services` + `ports/promo_inputs` Protocol 로만, 예외면 주의 쪽. 시작·중간·과제 문서 종료는 `POST /v1/promo/{id}/confirm`("홍보해도 되는 과제임") 뒤에만 한글 파일(409), 다시 만들기는 확인을 지움. 화면·한글 파일 첫 줄 "홍보 단계: 시작|중간|종료"(`adapters/rendering/promo_hwpx`). 사람 편집의 단계 규칙·방법 낱말은 경고만.
- **특허 출원 완료 표시**(2026-12-21, ADR 0104 덧붙임, E1 #249): 과제마다 켬/끔(켠 날짜만, `PUT /v1/patents/projects/{id}/filing {"filed": bool}` — 다른 칸 422), 특허 문서 없는 과제도 켤 수 있다. 저장 `data/patents/filing/<소유자 키>/<과제 id>.json`(백업 묶음 `patents`). 홍보문이 읽는 상태 `ctx.services["patents"].patent_filing(owner, project_id) -> (특허 문서 있음, 출원 완료)`·`ctx.services["outcomes"].chose_patent(owner, project_id)` — 동기·예외 없음, **읽지 못하면 주의 쪽**(깨진 특허 문서는 저장된 연결 종류로 셈, 표시 파일·과제 파일을 못 읽으면 (True, False), 예상 성과 문서를 못 읽으면 True).
- **지어낸 주장 검사 보완**(C4, 2026-12-21): `invented_claims` 의 `korean_number` 가 어림 수사("수억 원"·"수백만 원"·"수 배"·"몇 배"·"십여 곳"·"수십여 건")를, `person` 이 "선임/책임/수석/주임연구원" 호칭을 잡는다.
- **되돌리기 안전 — 모르는 문서는 잠근다**(2026-12-22, ADR 0108, #253): **작업 문서에 새 확인 절차·저장 규칙을 걸거나 새 문서 종류를 만들 때는** ① 만들 때 `meta = doc_lock.with_needs(meta, "<기능>.<규칙>")` ② 경로 모듈에 `CAPS = ("<기능>.<규칙>", …)` ③ `tests/entrypoints/test_rollback_safety.py CASES` 에 한 줄(`rollback_app(tmp_path, forget=…|off=…)`) — 이 셋을 지킨다. 판정 `domain/rules/doc_lock`(모르는 종류·깨진 표식·모르는 규칙 → 잠금, 표식 없는 문서는 그대로), 잠금은 `ProjectManager` 한 곳(`get_doc` → `DocLocked`, `list_docs` 는 뺀다 — 문서는 `ctx.own_doc`·`read_doc`·`ProjectManager` 로만 얻고 저장소를 직접 읽지 않는다), REST 는 409 `code=doc_locked`(과제 폴더에 "잠김", 지우기만 됨), 틀은 **켜진** 기능의 `CAPS` 만 안다(기능을 끄면 그 표식의 문서도 잠기고 문구가 다르다 — `LockReason.FEATURE_OFF`, 다시 켜면 열린다). `WorkDoc`·`Project` 에 최상위 칸을 더하지 않는다(옛 코드가 버린다 — 새 정보는 `meta`·`content`·새 파일), **저장 파일의 꼴을 바꾸지 않는다**(옛 코드가 읽는 파일은 그대로, 새 정보는 새 파일 — 직전 운영 버전의 파서를 시험에 옮겨 고정), 표식은 줄일 수 없다(저장 때 `meta` 를 이어 쓴다), 기존 문서에 표식을 뒤늦게 달지 않는다. 과제의 문서를 고르는 웹 패널은 `openDocs(project.documents)`(`@/lib/lockedDoc`). 지금 표식: `promo.confirm`(과제 문서로 만든 홍보문). 지나간 버전(15cac56 과 그 앞)으로 되돌리면 잠기지 않는다.
- **원문공개 확인 채우기**(2026-12-22, ADR 0107, #255): 원문공개 칸 없는 공시 요약문을 앱에 들어온 알리오 자료(알리오 요약 문서 + 공시 목록 CSV 의 선택 열 `disclosure_status` — 머리글이 있는 첫 후보 열 하나만, "원문"이 든 머리글만 기본)와 맞춰 채운다 — `domain/rules/promo_disclosure`(과제명은 공백·문장부호·전각/반각·대소문자만 정규화한 완전 일치(숫자 사이 기호·`+`·`#` 보존) AND 연도 AND 양쪽 유일, 글 전체가 "공개"/"비공개"(+괄호 사유)일 때만 읽음, 같은 공시 번호의 자료가 엇갈리거나 못 읽은 글이 섞이면 맞추지 않음). 연구기간 끝 연도로 맞춘 것만 한 번에 채우고, **공시 연도만 있는 항목으로 맞춘 것(끝 연도 또는 그 다음 해 + 제목이 양쪽에서 통틀어 하나)은 관리자가 고른 것만**(`POST /v1/promo/admin/disclosure/fill {apply, doc_ids?}`, 맞춘 줄에 연도의 기준). 공개 → 켬(출처 alio), 비공개 → 잠금(관리자도 못 켬 422, `ineligible(doc, today, disclosure_ok, alio_closed)`), 손으로 켜거나 끈 것은 그대로, 멱등. 근거는 새 파일 `data/promo/disclosure_evidence.json`(번호·연도만), 켬 목록 `disclosure_ok.json` 의 꼴은 그대로. 여러 건 `POST … {doc_ids, on}`(500건). 요약 `count`·`on_count`·`hidden_count`·`auto_on_count`·`alio_closed_count`·`alio_items`. **알리오 자료를 넣는 길은 공시 목록 CSV(`data/catalog/`) 하나를 권한다 — 공시 목록 없이 알리오 요약 글만 적재하면 같은 제목의 사내 요약문이 있을 때 그 글은 들어가지 않는다(적재 거절, ADR 0111).** 새 수집 경로는 만들지 않는다. 실제 알리오 CSV 로 확인한 적은 없다.
- **보고서 한글 파일 올리기**(2026-12-22, ADR 0110, #256, 스위치 `config/reports.yaml`): 과제 폴더 "보고서 (중간·완료)" 패널 [한글 파일 올리기] — 세칙 별지 제6호서식 HWPX → 보고서 문서 값. 포트 `ReportReaderPort` → `ReadReportHwpx` → `adapters/parsing/report_hwpx.SandboxReportReader`(격리 자식 파서 `report_hwpx` = `_report_worker`, 단락·표 짜임을 읽고 **칸 찾기까지 자식 안에서** — 부모는 `rules.checked` 로 다시 맞추기만, 시간 상한 `parse_timeout_sec`, 동시 실행 `max_parallel` 2·넘으면 503). 칸 찾기 `domain/rules/report_upload`(서식 등록 anchor 를 거꾸로 읽는다, 주소 칸은 바탕의 머리글 칸 기준 상대 위치, 양식 원본을 채운 파일과 항목 정리본 둘 다). 인쇄된 안내 글은 서버의 양식 원본을 같은 규칙으로 읽은 것과 견줘 거른다(원본이 없으면 `guide_notice`). 못 읽은 칸 `not_found`·`unclear`(비움), 값은 두고 알리는 `caution`(확인할 칸), 5,000자 넘는 칸은 비움(`too_long`), `( X )` 는 표시 아님, 괄호 안 글은 그 선택지만 표시 안 됨, 서식 아님·빈 양식 422, 중간·완료는 사용자가 고른다. REST `POST /v1/reports/files?project_id&phase`·`POST /v1/reports/{doc_id}/files?base_version`(값을 파일의 것으로 통째로)·`GET …/upload`. 새 문서 종류·저장 규칙·AI 없음(`meta.report_upload` 에 key 만, 원본 `files/original.hwpx` 보관만). 한/글로 저장한 실물 파일로 확인한 적은 없다.
- **커밋 신원 검사**(2026-12-22, ADR 0109, #254): 새 커밋의 작성자·커미터 메일은 GitHub noreply — 규칙은 `tools/git_identity.py` 한 곳(커미터만 GitHub 웹 커밋 주소 허용). 작업 폴더는 `tools/new_worktree.sh <이름> <브랜치> [--venv] [--web]`(gh 계정으로 로컬 설정 `user.email`·`core.hooksPath tools/git-hooks`, 신원·훅만은 `--identity-only`). push 전 훅은 그 원격에 없는 새 커밋만 보고 메일 값은 찍지 않는다(`tools/git-hooks/` 가 없는 옛 브랜치에서는 훅이 돌지 않는다 — main 을 merge). CI job `commit-identity` 는 PR 이 더한 커밋만 보고 모음 job `backend` 가 기다린다(모음 job 판정은 한 줄에 하나 — 시험이 run 글을 실제로 돌린다). 걸리면 브랜치를 버리고 새 브랜치에서 다시 커밋. GitHub 화면의 Update branch·웹 편집·Revert 단추를 쓰지 않는다. GitHub 병합 단추가 만드는 병합 커밋의 작성자 칸은 계정 설정("Keep my email addresses private")으로만 막는다.
- **적재가 사내 공시 요약문을 덮지 않는다**(2026-12-24, ADR 0111, #259): 사내 공시 요약문(`source alio` + `raw.origin own_docs`, `domain/rules/dedup.is_own_summary`)은 사내 공시 요약문으로만 덮인다 — 기준은 문서 번호. 저장된 것 덮기(`overwrites_own_summary`, `should_replace` 도 같은 판정)와 같은 묶음 안(`dedup_guarded`) 두 자리에서, 번호가 같은 다른 문서는 근거 수준·소스와 무관하게 **거절**한다. 번호가 다른 문서는 제목이 같아도 사내 요약문과 합치지 않고 둘 다 저장한다(원문이어도 — 함께 적재 = 따로 적재). 거절된 문서는 저장·처리 완료 통보 없이 inbox 에 남아 다음 적재에서도 다시 보고된다(`IngestReport.refused`·`refusals` — 번호·단계·가리킴·파일 이름, 제목 없음; 로그에는 가리킴만; `rra ingest` 종료 코드는 그대로). 공시 목록과 짝이 없는 알리오 요약 글은 같은 제목의 사내 요약문이 있으면 들어가지 않는다 — 파일 이름을 공시 번호로 바꾸면 따로 들어간다. 같은 묶음의 같은 번호·다른 제목 문서는 하나만 남긴다(전에는 저장소에서 번호가 부딪혀 적재 전체가 예외로 끝났다). `summary_doc_id`·`identity_key` 는 고치지 않는다(운영 DB 번호·실시간 검색과 어긋난다). 작은 `--limit` 에서는 거절된 파일이 줄을 막는다(기본 5000 은 문제없음).
- **원문공개 확인 — 처음 상태로 되돌리기**(2026-12-24, ADR 0112, #261): 관리자 탭 "원문공개 확인"의 [처음 상태로] — 요약문을 켬 목록·근거 기록에서 지워 처음 상태(기본 제외·출처 없음·잠금 없음)로 돌린다. 어느 상태에서든 되고(잠김·관리자가 끔·켜짐) **켜지는 것은 없다**(켜져 있던 것은 꺼진다). 두 파일의 꼴은 그대로(c074728 의 두 파서를 `tests/promo_disclosure_c074728.py` 에 고정). 되돌린 기록은 새 파일 `data/promo/disclosure_reset.json`(번호·날짜만, `DisclosureResetPort`·`adapters/promo/reset_store.py`). '되돌린 적 있음' = 기록이 있고 **지금도 처음 상태**(`reset_since`) — 채우기는 그 요약문을 연구기간 끝 연도로 맞아도 **관리자가 고른 것만** 채운다(`plan_fill(reset=)`, 응답 `awaiting_reset_pick`·줄 `was_reset`·`pick_note`). 되돌린 기록은 **손으로 켤 때와 골라 채울 때만** 지운다 — **되돌린 요약문을 손으로 끄는 것은 아무것도 바꾸지 않는다**('관리자가 끔'으로 남기면 알리오 비공개로 맞을 때 채우기가 고르지 않아도 다시 잠근다 — ADR 0107 의 동작은 그대로). 되돌린 기록 파일이 깨져 옮긴 뒤 새로 써지기 전까지(재시작 뒤에도 — 저장소 `broken`) 목록 안내가 유지되고 채우기는 **처음 상태인 요약문을 모두 골라야** 채운다(`plan_fill(reset_lost=)`, 응답 `reset_lost`). **처음 상태가 아닌** 요약문 하나를 되돌리면 새 기록이 생겨 풀린다(전에 되돌렸던 것은 이미 처음 상태라 다시 되돌려도 표시가 달리지 않는다 — 한 번 켰다가 되돌려야 하고, 풀린 뒤에는 고르지 않은 채우기가 그것을 다시 켜거나 잠글 수 있다). 쓰는 순서는 되돌린 기록 → 켬 목록 → 근거 기록. REST `POST /v1/promo/admin/disclosure/reset {doc_ids}`(관리자 토큰만, 1~500건), 줄 `reset`·`reset_at`, 요약 `reset_count`. 확인 창 문구 규칙은 `web/src/features/promo/disclosure.ts resetEffects`. e2e 의 되돌리기 시험은 `promo_disclosure.spec.ts` 안에서 채우기 시험 뒤에 둔다(되돌린 기록은 API 로 지울 수 없어 '손대지 않은 서버'를 다시 만들 수 없다). 가짜 모드에는 비공개 알리오 항목이 없다(잠긴 줄은 REST·화면 단위 시험).
- **올린 한글 파일 읽기의 동시 실행 상한**(2026-12-24, ADR 0113, #262): 격리 자식으로 HWPX 를 읽는 어댑터는 `adapters/parsing/_gate.ParseGate(max_parallel, queue_wait_sec)` 로 차례를 받는다(`async with gate.slot()` — 시간을 넘기면 `GateBusy` → 포트 오류 `busy` → REST 503 "지금 올리는 파일이 많습니다. 잠시 뒤 다시 올려 주십시오."). 쓰는 곳 셋: 보고서 올리기(`config/reports.yaml`)·타당성 검토서 올리기(`config/feasibility.yaml`)·문서 다듬기 올리기(`config/refine.yaml`) — 각자 `max_parallel` 2·`queue_wait_sec` 20, 상한은 기능마다 따로(최악의 경우 동시에 뜨는 자식 = 세 값의 합 6, 자식 하나 30초·512 MB). **읽기 객체는 기능마다 하나**(조립 확장 `build` 에서 한 번 — 요청마다 만들면 상한이 없다), 세마포어는 이벤트 루프마다 하나. 새 올리기 읽기 어댑터도 세마포어를 따로 두지 말고 이 도우미를 쓴다(계약 "report file reader never calls AI, HTTP or the stores" 에 `proposal_hwpx`·`_gate` 포함). **올리기 경로는 `cancel_on_disconnect` 로 감싼다**(네 경로: `/v1/feasibility/files`·`/v1/refine/files`·`/v1/reports/files`·`/v1/reports/{doc_id}/files`) — 읽기가 끝나기 전에 끊기면 줄에서 빠지고, 읽는 중이면 자식을 죽인 뒤 자리를 반납하며 문서를 만들지 않는다(499). 이것이 안전한 까닭은 **올리기 흐름에서 기다리는 지점(`await`)이 파일 읽기 하나뿐**이기 때문이다 — 읽은 뒤의 문서 만들기·값 바꾸기·원본 보관 사이에 `await` 를 더하면 그 구간을 취소에서 지켜야 한다(시험 `test_upload_flows_wait_only_for_the_read` 가 막는다). 기다리는 요청의 수에는 상한이 없다. 직전 버전 코드는 새 설정 칸을 거절한다 — 설정 파일이 코드와 함께 되돌아가야 한다(운영은 저장소의 `config/` 를 쓴다).
- **보고서 선택 칸·표 고치기**(2026-12-24, ADR 0114, #260): 과제 폴더 "보고서 (중간·완료)" 패널 [내용 넣기·고치기]가 서식(별지 제6호) 순서대로 글 칸·선택 칸·표를 보인다(`web/src/features/reports/ContentEditor.tsx`, 값의 꼴은 `model.ts` — 선택 = 선택지 순서의 key 목록, 표 = 행 목록·빈 칸은 뺌·정해진 행은 자리 유지, 보내기 전에 빈 줄을 접는다 `tidy`). **내가 고친 칸만 보낸다** — 편집을 연 때의 값과 견줘 고친 칸을 가리고 그 문서의 가장 새 값 위에 얹는다(`valuesFrom(…, onto)`). 손대지 않은 칸은 서식과 맞든 안 맞든 저장된 값 그대로이고, 안 맞는 칸은 빈칸 + 안내로 보이며 고치거나 [이 칸 비우기]를 골랐을 때만 바뀐다. 거절(422)되면 "확인할 칸" 목록(안 맞는 값 갈래는 서식이 붙은 문서만), 버전 충돌(409)이면 [최신 내용에 내 고침을 얹어 다시 저장](표는 표 전체가 한 칸). 줄을 지우면 포커스는 올라온 줄의 첫 칸. **화면의 읽기는 서버 `forms.normalize_value` 가 받는 값을 모두 받아야 한다** — 값의 꼴·경계 값·상한(200줄·칸 5,000자·문단 400)은 시험 표 `tests/fixtures/reports/edit_cases.json`(`cases`·`accepted`·`rejected`·`limits`)을 파이썬·웹 시험이 함께 읽어 맞춘다. 서버: 서식이 붙은 보고서는 공용 경로의 `form_values` 가 보고, `report_phase.report_content(kind, submitted, current, spec=)` 가 표 칸 5,000자(`check_table_cells` — 문구 "'<표 이름>' 표 n번째 줄 …")와 서식 없이 붙인 보고서의 값 모양(`check_shapes`)을 **새로 넣거나 바꾼 값만** 본다(JSON 지문으로 견줌). **있는 문서의 내용을 `report_content` 에 넘길 때는 `current`(지금 내용)를 꼭 함께** — 빼면 저장된 값 전체를 새 값으로 본다. 한글 파일 올리기는 이 규칙을 지나지 않는다(긴 표 칸은 읽은 대로 들어가고 그 표를 고칠 때 줄여야 한다). 홍보문의 '내용 있음' 판정은 글 칸뿐이고, 발표자료는 보고서의 표도 근거로 쓴다. 새 경로·문서 종류·표식 없음.

## MCP
- `.mcp.json`(프로젝트 루트, stdio, `.venv/bin/python -m rra.entrypoints.mcp.server`). 등록·보안은 docs/mcp.md.
- 도구 로직은 `entrypoints/mcp/tools.py`(읽기)·`run_tools.py`(쓰기, mcp SDK import 없음), 등록만 `server.py`.
  쓰기 도구(differentiate·generate·get_draft·confirm·review·get_review·edit·finalize·reopen)는 `--enable-generate` 일 때만 등록. tools.py 는 RunManager 를 import 할 수 없다(계약 "read-only MCP tools never reach the run manager"). (import-linter 계약은 모두 18건 — `pyproject.toml`.)
- 도구 결과는 항상 비신뢰: `domain/rules/trust.untrusted_block()` / `UNTRUSTED_NOTICE` 를 거쳐 나간다.
