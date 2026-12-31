# 개발 현황 (2026-10-26 작성 · 2026-10-29 최신화 · 2026-12-21 기능 확장 A·B·C 반영)

기획서(`AI_Agent_프로젝트_기획서_연구과제제안서작성지원_20251015_rev_2.hwpx`, 최종 수정 2026-10-15) 기준으로
개발된 것과 남은 것을 적는다. 항목마다 근거(파일·테스트·커밋)를 붙인다. 설계는 `architecture.md`,
단계 계획은 맨 아래 "진행 계획" 표. 각 단계가 끝날 때 이 문서의 해당 행을 갱신한다.

규모(main e10466e, 2026-10-26 PR #1~#9·#15~#18 병합 뒤): 커밋 105, `src/rra` 파일 146, 테스트 76파일(`pytest -q` 1,178 통과·12 skip — skip 은 실응답 fixture·실물 양식), import-linter 계약 8 kept, ruff 통과. CI(`.github/workflows/ci.yml`): backend 통과, web 은 `web/` 이 없어 skip.

## 0. 지금 상태 요약 (2026-10-29 16:10 기준)

| 항목 | 값 | 근거 |
|---|---|---|
| 운영 버전 (2026-12-21) | 53e8078(2026-12-21 07:05, C단계 #238~#243 — 공유·홍보문·발표자료·특허, 배포 전 운영 `.venv` 에 python-pptx 1.0.2·XlsxWriter 3.3.7 설치), 이전 08d9017(12-21 04:19, B단계 2차 #229~#237)·a6dfbcf(12-21 00:57, B단계 1차 #219~#233)·67e9535(12-20 00:05, A단계 #213~#218)·0624fd9(12-15 14:43) | `docs/history/deploys/` |
| 운영 버전 (10-29 당시) | 36e0709(2026-10-29 16:06, ① 정책 근거 팝업 #110), 이전 c277253(10-29 10:48, Research Studio #101·#102·#104~#108)·546f244(10-29 09:30, #95~#99)·6008a43(10-29 02:07)·d9b2869(10-28 20:14) | `docs/history/deploys/` |
| 시범 | 2026-10-28~ 동료 3명, 외부 주소 Tailscale Funnel `https://rra.taile5afcf.ts.net`(ADR 0047), 로그인 사번·공용 계정·관리 토큰 | `docs/pilot-guide.md` |
| 작성 흐름 | ③ Argon 섹션 작성(4 동시) → 규칙 검사 → L2 로컬 2차 검토(불일치만 Argon 제안) → ④ 직접 수정 → ⑤ Argon 최종 검토 1회. 로컬 대체는 Argon **오류 응답**일 때만(ADR 0032·0038·0040). ③ 1차 검토는 끔 | `config/llm.yaml` |
| 그림 | Nano Banana Pro, 기본 As-Is/To-Be + 분석 기법 추천 0~2, 가로·본문 폭 153.8mm·9pt 이상, 완결 구절, 초안 글 먼저·그림 백그라운드(ADR 0041·0044·0045) | `config/figures.yaml` |
| 검사 | pytest 2,571 · vitest 247 · e2e 46(+3 skip) · import 계약 8 (#129, 운영 801109e) | ADR 0053~0056 |
| 자료(운영 DB, 09:37) | 16,100건·청크 35,580 — korail_web 5,098 · openalex 3,397 · ntis 3,316 · scienceon 2,906 · own 1,119 · alio 120 · rnd_notice 91 · bai 21 · datago 16 · mofe 10 · molit 6 (실시간 검색 저장분 openalex 859·scienceon 777 포함) | `docs/final-report-materials.md` ⑤ |
| 최근 전체 측정 | 2026-10-29 01:55 `docs/eval-2026-10-28-pilot2.md`: 적중 9/10 + 2/2, 거짓 차단 0, 정책 빈칸 0(9/9), HWPX 10/10, 그림 37/37, 생성 중앙 217초. 3차 전체 측정은 소유자 지시로 중단 → 하지 않기로 결정(10-29) | `docs/final-check-2026-10-29.md` |
| 화면 | Research Studio — 배포됨 (c277253, 2026-10-29 10:48): 왼쪽 사이드바·위쪽 경로 표시, 화면 안 로그인(주소 유지), 연구 작업실 홈(한눈에 보기·최근 제안서·진행률), ⌘K 통합 검색(`/v1/search/docs`), 작성 가이드, 자료 현황, 디자인 토큰(axe 0) | ADR 0048~0051, `docs/history/deploys/2026-10-29-1048.md` |
| 정책 근거 | ① 네 칸이 채워지면 정책 근거 추천 팝업(1순위 미리 체크, [적용] 해야 들어감·[나중에 넣기]), ③ 작성안 펼침·④ [정책 근거 넣기·바꾸기]·⑥ 바로가기로 다시 넣기 (#110) | ADR 0052 |
| 참고 논문 (2026-11-03) | ② 관련 연구 행마다 [차별화에 참고](최대 5) → `reference_ids` → 비교표 '선행연구' 열·활용 제안·과제안 `[참고 논문]` 구획. 판정·차단에는 쓰지 않음(ADR 0028 유지). 유사함 0건 + 추천 0건이면 '새 영역' 1회 다시(`retry_used`), 0건 + 참고 없음이면 안내(`hint: reference`) | ADR 0053 |
| 유사함 기준 (2026-11-04) | 행의 [유사함] = 제안자 선택, 없으면 AI 판정 기본 선택(같다·일부 겹침 → 유사함, 다르다 → 관련 없음, AI 판정 없음 → 아님). `usecases/similar_rows` 하나로 웹·CLI·MCP·Streamlit 공통. 참고 논문 열은 "관련 순위 n/총수"(② 관련 연구 목록 안 자리, 경계값 재측정은 시범 사례가 쌓인 뒤). 선택 기록에 출처 `source: ai_prefill | user`(제안자가 바꾼 값만 user)·`event: apply | generate`([선택 적용] 때도 기록, 같은 세션에서 바로 앞 줄과 같은 선택이면 한 줄만, ADR 0056). 과제안 측정 `cache/recommend_metrics.jsonl`(건수·retry_used·카드 수·소요 시간) | ADR 0054·0056 |
| Argon 연결 상태 (2026-11-04) | Gemini 400 키 무효 → 인증 실패, 429 한도 구분, `llm.failed` 경고 한 줄(열거값만), `/healthz llm.gemini`(ok·key_invalid·quota·unavailable·unknown), 오류면 화면 위 띠 "AI(Argon) 연결 오류 — 로컬 모델로 대체 중". 사고: 10-30 09:32 마지막 성공 → 11-03 16:14 첫 실패 기록(사이 호출 없음) → 17:28 키 교체. 그림 생성·과제안·활용 제안 단계도 같은 분류·경고(`recommend.argon_failed`·`recommend.done` 등), 그림만의 한도·무응답은 `gemini_image` 에만 기록(#122) | ADR 0055 |
| 2026-11-09 일괄(1~6) | 레인 A~E 병합(#133·#136~#141, 운영 반영 대기): OpenAlex 익명 429 원인·건너뜀(근본 해결 = `RRA_OPENALEX_API_KEY`, 사람), novel 과제안 동시 실행(유스케이스 p50 62.5→60.2s·p90 183→66s, 호출 전체 p50 69.7)·SSE `/recommendations/stream`, ② novel↔차별화 전환(planKey)·정책 인용문 문장 경계, mlx 멈춤 원인(16분 요청 1건 + 600초×3 대기) → `llm-check --timeout`·`/healthz tunnel·llm.local`·`rra ops check`, 평가 체계 L0(CI)·L1(야간)·L2 + 짝 비교 McNemar, 유사과제 4축·IDF·동의어는 스위치 off(골든셋 idf on 12/12·차단 행 60→35, 비교 평가 뒤 결정). 검사 pytest 2,78x · vitest 276 · e2e 53 · 계약 8 | ADR 0058~0064, `docs/contracts/wave-1109.md` |
| 기능 확장 A·B·C (2026-12-19~21) | A: 서식 등록 10종(ADR 0090)·메뉴 묶음과 웹 기능 등록 틀(0091)·과제 폴더와 기능 확장 지점(0092)·알림 포트와 관리자 화면 틀(0093). B: 제안서 검토 = 타당성 검토서(0094)·연구계획서(0095)·기한 관리(0096)·예상 성과 추천(0097)·오류·건의(0098)·문서 다듬기(0099)·연구동향보고서(0100)·사용 실적(0101)·백업 기능 데이터 묶음(0102). C: 공유와 의견(0103)·특허 문서 3종(0104)·보고회 발표자료 PPTX(0105)·성과 홍보문(0106) — A·B·C 모두 운영 배포됨(마지막 12-21 07:05). 메뉴: ▾연구작업실(새 제안서·내 과제·제안서 검토[사번 계정]·문서 다듬기·특허 문서) / ▾연구정보실(연구동향보고서·성과 홍보문) / 공통(작성 가이드·자료 현황·오류·건의). 결과 §7, 남은 일 §3.4 | ADR 0090~0106, architecture §4.32~§4.47 |
| 검사 (main 53e8078, 2026-12-21) | pytest 5,440 통과·25 skip · vitest 709(87파일) · e2e 123건(49파일, 목록 기준) · import-linter 계약 15 kept | 이 PR 에서 직접 셈(§7 끝) |
| 조각 모음 범위 | 2026-12-21 에 연표(`timeline.md` §11·§12)는 2026-11-10 이후 조각을 모두 모았다. 이 문서는 §7(2026-12-19~21)만 모았고 2026-11-10~12-15 현황 조각(`docs/status.d/`, 문제 정의 카드·굵은 글씨·양식 원본 채움·검색어 고치기·현황 사진·모델 이름표 등)은 아직 옮기지 않았다 — 그 기간 요약은 CLAUDE.md "현재 단계" 와 각 ADR | `docs/status.d/` |
| 이전 방식(표시만, 지우지 않음) | 로컬 7B 주 작성(~10-28 오후), ③ Argon 1차 검토(v1→v2), Cloudflare Tunnel 공개 계획, 화면 "run" 표기, Streamlit 주 화면 | ADR 0007·0024·0032·0042 |

아래 §1~§5 는 2026-10-26 작성 당시 기준이고(현재와 다른 곳은 괄호로 표시), §6 이 이후 작업 결과다.

## 1. 기획서 기준표

### 1.1 Ⅱ 핵심 기능 7개

| No. | 핵심 기능 | 우선순위 | 상태 | 근거 |
|---|---|---|---|---|
| 1 | 유사과제 사전 알림 (기관별 기준 + 공유 키워드 2개 이상일 때만 차단, 겹친 키워드·공개 요약 기반 표시) | 필수 | 완료 | `domain/rules/overlap.py`·`keywords.py`, `usecases/precheck_overlap.py`, `config/overlap.yaml`; `tests/domain/test_overlap.py`·`test_keywords.py`, `tests/application/test_precheck.py`; 70dad36 |
| 2 | 유사과제 활용·차별화 제안 | 필수 | 완료 (P3) | `domain/rules/differentiation.py`, `usecases/differentiate.py`, `prompts/differentiate.md`, `agent_policy.on_differentiate`; `tests/domain/test_differentiation.py`, `tests/application/test_differentiate.py`; CLI·REST·MCP·Streamlit; architecture §4.9 |
| 3 | 근거 자료 RAG 검색 (FTS5 + 벡터, RRF) | 필수 | 완료 | `adapters/persistence/sqlite_repo.py`, `domain/rules/fusion.py`; `tests/adapters/test_sqlite_repo.py`·`test_fts_query.py`, `tests/contracts/test_document_repository.py`; 4c23b52, 42d071a |
| 4 | 제안서 초안 생성 (12섹션, 문장마다 근거 id, 검색 밖 id 폐기) | 필수 | 완료 | `usecases/generate_proposal.py`, `domain/rules/grounding.py`·`llm_output.py`·`numbers.py`; `tests/application/test_generate_proposal.py`, `tests/domain/test_grounding.py`·`test_llm_output.py`; ac55782, ba3e600, df70852. 검색 관련도 하한은 이슈 #2 → P1 |
| 5 | 선택형 항목 제안·확정 (과제유형·활용계획·경영전략) | 필수 | 완료 (전략체계 목록은 빈 파일) | `domain/models/draft.py` choices, `rra runs confirm`, UI 확정 폼; `tests/entrypoints/test_cli.py`·`ui/test_app.py`; ac55782. `config/templates/korail_strategy.yaml` 이 비어 있어 2-가-(3) 은 빈칸 + 경고 |
| 6 | 생성 이력·재개 (실행별 저장, 섹션 단위 재개, 성명·연락처 미저장) | 필수 | 완료 | `application/services/run_manager.py`, `adapters/runs/`, `adapters/logging/file_run_log.py`(허용목록); `tests/application/test_run_manager.py`, `tests/adapters/test_file_run_store.py`; 90f46bc, 3dcb081 |
| 7 | Streamlit 화면 (토큰 → 입력 → 유사과제 표 → 진행 → 초안·알림 → 확정 → HWPX, 사이드바 Agent 기록·자료 질의) — 2026-10-27 부터 주 화면은 웹 SPA(`web/`, ADR 0015), Streamlit 은 시연·내부용 | 선택 | 완료 | `entrypoints/ui/`, `domain/rules/agent_policy.py`, `application/services/assistant.py`; `tests/entrypoints/ui/test_app.py`·`test_server.py`·`test_worker.py`, `tests/domain/test_agent_policy.py`; 9170790, 71d860c |

### 1.2 Ⅰ 프로젝트 범위 12개

| No. | 범위 | 상태 | 근거 |
|---|---|---|---|
| ① | 과제 아이디어 입력 | 완료 | `domain/models/request.py`(필수 4 + 선택, validator 한 곳); `tests/domain/test_request.py`; b20deb6 |
| ② | 유사과제 중복성 검토·사전 알림 | 완료 | 기능 1 과 같음 |
| ③ | 유사과제 활용·차별화 제안 | 완료 (P3) | 기능 2 와 같음 |
| ④ | 국내외 논문·특허·R&D 사전 적재·갱신 | 부분 | OpenAlex 철도 코퍼스 2,482건(13개 분야 질의, #18, architecture §4.13)·알리오 catalog/filedrop/공개 요약(d305174, c3ac454)·ScienceON·NTIS 과제검색(428ed2c)·KIPRIS 특허(P4, `adapters/sources/kipris/`) 코드 완료. ScienceON·NTIS·KIPRIS 는 키·실응답 fixture 대기(skip 3). 야간 적재는 `com.rra.ingest.plist`(P6, `--limit 5000`, 증분 7일) |
| ⑤ | RAG 근거 검색·자료 질의 | 완료 | 기능 3, `rra search`, MCP `rra_search`, UI 사이드바 질의 |
| ⑥ | 섹션별 초안 생성·출처 표시·수치 검사 | 완료 | 기능 4, `numbers.py`(지어낸 수치 알림), `foreign_script.py`; `tests/domain/test_numbers.py`; 463139e |
| ⑦ | 과제유형·활용계획·경영전략 제안·확정 | 완료 (전략 목록 대기) | 기능 5 |
| ⑧ | 생성 이력 저장·중단 시 재개 | 완료 | 기능 6. 보존기간 삭제 `rra runs purge`; `tests/application/test_purge_runs.py` |
| ⑨ | Streamlit 화면·접속 통제 | 완료 | 기능 7, `entrypoints/ui/auth.py`(RRA_API_TOKEN 게이트) |
| ⑩ | HWPX 서식 자동 출력 | 완료 | `adapters/rendering/hwpx.py`(템플릿·생성 모드), `tools/build_form_template.py`, `usecases/render_check.py`; `tests/adapters/test_hwpx_renderer.py`·`test_form_template.py`, `tests/application/test_render_check.py`; aa4be7c, aa7b977~6fea01f |
| ⑪ | 운영 서버(Mac mini) 배포·시연 | 부분 | `deploy/launchd/com.rra.{api,mlx,backup,ingest}.plist`, `deploy/README.md` 설치 순서(P6), `tests/deploy/`. 공개 방식은 `deploy-exposure.md` 비교 뒤 결정 대기. Mac mini 실제 등록·타 제안자 시연은 미실시 |
| ⑫ | 소요예산 입력 반영 | 완료 | `ProposalRequest.budget` 은 LLM 에 보내지 않고 1-나 칸에만 기록(`slots.yaml`, 예산 표기 헬퍼); `tests/adapters/test_form_template.py`; aa7b977 |

## 2. 기획서 밖에서 개발된 것

| 영역 | 내용 | 근거 |
|---|---|---|
| 판단 반영 (A, 2026-10-26) | 하한 0.79 유지. 엑셀 4개 과제 = own 티어(철도연구원/공사 구분 표시), 경고 제외, generic_terms 14개 추가. visibility: 엑셀·공시용 요약문 public, 일반 요약문만 있는 5건 internal (dev DB 재적재: own 1,119 public / alio 115 public·5 internal / openalex 20 public). 차별화 자동 실행은 차단 알림만, REST 전송 기록 → manifest | `domain/rules/overlap.py`, `adapters/sources/own/`, `config/overlap.yaml`, `entrypoints/api/schemas.py RunIn`; `tests/adapters/own`, `tests/entrypoints/test_api.py`·`test_cli.py`; architecture §4.8·§4.9 |
| 사내 자료 적재 (P2) | `own_projects`(엑셀 4개 → 과제 1,119건, status·과제명 병합·이름 열 제외, 전부 public·own 티어)·`own_docs`(공시완료 107개 폴더 → 요약문 129파일, 공시용 > 일반, hwpx > hwp > pdf, 묶음 분리, 공시용 public). 샌드박스 hwp·xlsx·xls 파서. `OverlapAlert.status`·`own_detail` | `adapters/sources/own/`, `alio/extract/hwp.py`·`spreadsheet.py`, `config/sources.yaml own`; `tests/adapters/own/`, `tests/adapters/alio/test_extract.py`; architecture §4.8 |
| 외부 자료원 점검 (P4) | `external-apis.md` 전수 표(신청처·필요 정보·한도·검증 명령), KIPRIS Plus 어댑터(발명자 제외·출원인 기관만), `rra sources check` kipris·record_tag 진단, ScienceON MAC 안내, NTIS 연구보고서 가능 여부 | `adapters/sources/kipris/`, `config/sources.yaml kipris`; `tests/adapters/test_kipris.py`, `tests/test_composition.py`; architecture §4.10 |
| 생성 근거 관련도 하한 (P1) | 검색 청크가 근거로 남으려면 코사인 ≥ 0.79, 한글 청크는 질의 키워드 ≥ 1. 통과 0 이면 근거 필수 섹션 빈칸 + `no_relevant_evidence`. 골든셋 측정 fixture 로 임계치 고정 | `domain/rules/relevance.py`, `config/overlap.yaml evidence_floor`, `tests/fixtures/relevance_golden.json`; `tests/domain/test_relevance.py`, `tests/application/test_generate_proposal.py`, `tests/adapters/test_sqlite_repo.py`; architecture §4.7, 이슈 #2 |
| 계층·검증 | 헥사고날 4계층, import-linter 계약 8건, 포트 전부 runtime_checkable·비동기 저장소/임베딩, TaskRunner 포트 | `pyproject.toml`, `composition.py`·`config_loader.py`; `tests/test_composition.py`·`test_config_loader.py`, `tests/adapters/test_port_conformance.py`; 0ecbe46, 6b31f35~0bcac95 |
| 보안 A~J | 근거 id 대조·JSON 전용 파싱, subprocess 파싱 격리·zip 상한·defusedxml, 허용 도메인·리다이렉트 재검사·사설 IP 거부, SecretStr, SQL 바인딩·FTS5 토큰 인용, HWPX escape·재파싱, 127.0.0.1·토큰·동시성 1, 로그 허용목록 | `adapters/sources/_base.py`·`_sandbox.py`, `adapters/security/`, `adapters/llm/_endpoint.py`; `tests/adapters/test_base_security.py`·`test_guarded_client.py`·`test_sandbox.py`·`test_llm_endpoint.py`, `tests/entrypoints/test_api.py` |
| DB 정비 | migration 001~004(schema_version·valid_until·visibility·ingested_at), 만료 문서 검색 제외, `rra reindex`, `rra db backup`(VACUUM INTO·보관 회전), 정기 백업 plist(지금은 등록하지 않음, ADR 0154) | `adapters/persistence/migrations/`, `usecases/maintain_db.py`; `tests/application/test_maintain_db.py`; 42c2eaf |
| 협업 준비 (2026-10-26, #17) | GitHub Actions CI(backend: uv·pytest·lint-imports·ruff / web: `web/` 있을 때만 npm lint·typecheck·test / detect), CODEOWNERS(`web/` 동료 TODO), PR 템플릿, CONTRIBUTING. 비밀 키 없이 돌고 실물 양식·사내 데이터 테스트는 skip. 샌드박스 RLIMIT_AS 제거(리눅스 pymupdf import 실패) | `.github/workflows/ci.yml`, `.github/CODEOWNERS`, `.github/pull_request_template.md`, `CONTRIBUTING.md`, `adapters/sources/_worker.py` |
| OpenAlex 코퍼스·근거 출처 다양성 (2026-10-26, #18) | 철도 분야 영문 질의 13개(초록 있음·10년·질의당 200), page 페이징(cursor 는 API 키 필요), `RRA_OPENALEX_MAILTO`·`RRA_OPENALEX_API_KEY` 선택. 적재 뒤 한국어 질의가 사내 기록만 앞세워 논문이 근거 0건 → 넓은 검색(k×4)·부족 자료원 재검색(`hybrid_search sources` 필터)·출처별 최소 6건 보장. `rra generate` 가 자동 검토 뒤 종료 코드 1 이던 것 수정 | `adapters/sources/openalex.py`, `config/sources.yaml`, `domain/rules/relevance.py`, `usecases/generate_proposal.py`, `adapters/persistence/sqlite_repo.py`, `config/overlap.yaml evidence_floor`; `tests/adapters/test_openalex.py`·`test_sqlite_repo.py`, `tests/application/test_generate_proposal.py`; architecture §4.13 |
| 운영 준비 (P6) | 야간 적재 plist(키 없는 자료원 건너뜀·소스별 격리), plist 4종·백업 7벌 테스트, 설치 순서 문서, 공개 방식 비교 | `deploy/launchd/com.rra.ingest.plist`, `composition.build_available_sources`, `deploy/README.md`, `docs/deploy-exposure.md`; `tests/deploy/test_launchd_plists.py`; architecture §4.12 |
| 검토 채점 (P5) | Argon 검토에 필요성·차별성·실현가능성·기대효과 1~5점 + 근거 문장. 2점 이하 → 문장·섹션 의견. 수치는 알림 유지 + 검토 지적 의무 + 마무리 점검 맨 위 건수 | `domain/models/review.py`(CriterionScore·score_comments), `usecases/review_draft.parse_scores`, `prompts/review.md`, `usecases/render_check.py`; `tests/domain/test_review_scores.py`, `tests/application/test_review_draft.py`·`test_render_check.py`; architecture §4.11 |
| 검토·수정·마무리 흐름 | 작성 → Argon(Gemini) 검토 → 제안자 수정 → 재검토 → finalize → reopen. 버전(versions·revert)·검토 라운드 파일·manifest 검토 요약. 양식 파일은 finalize 로만 | `domain/rules/review_flow.py`, `usecases/review_draft.py`, `run_manager.py`; `tests/domain/test_review_flow.py`, `tests/application/test_review_draft.py`·`test_review_manager.py`; 4b22913~71d860c |
| 외부 LLM provider | `llm.yaml providers`(mlx·gemini·openai)·단계별 provider(review=gemini)·`RRA_GEMINI_API_KEY`·allowed_domains·reasoning_effort·401/403 비재시도. **`.env` 에 키가 있고 `rra llm-check --provider gemini` 왕복 성공(Argon 연결됨)** | `config_loader.py`, `adapters/llm/openai_compat.py`; `tests/adapters/test_openai_compat.py`, `tests/adapters/test_gemini_live.py`(키 있을 때만); 9cb311f. 모델 목록의 `models/` 접두어 비교는 P0 에서 수정 |
| 로컬 모델 프로필·벤치 | `model_profiles`(qwen·midm·ax_light), `rra llm-bench`, 골든셋 3건, 스키마 오류 1회 교정 재요청. Qwen2.5-7B-Instruct-4bit 유지 결정 | `usecases/bench.py`, `tests/golden/`, `llm-bench-2026-10-26.md`; `tests/application/test_bench.py`; 3a98056~3f208c8 (PR #1) |
| REST API | 세션 쿠키 + CSRF, problem+json, SSE, 전 흐름(precheck·search·runs·draft·versions·revert·review·edits·confirm·render-check·finalize·reopen), 정적 SPA fallback, `RRA_FAKE_LLM` 가짜 모드, `openapi.json` | `entrypoints/api/`, `adapters/fake/`; `tests/entrypoints/test_api.py`; 2b169f8, dec519e |
| MCP | stdio, 읽기 2 + 쓰기 8(`--enable-generate`), 결과는 비신뢰 블록 | `entrypoints/mcp/`, `domain/rules/trust.py`; `tests/entrypoints/test_mcp_server.py`·`test_mcp_tools.py`; `mcp.md` |
| CLI | precheck·search·ingest·generate·runs(list·show·confirm·review·edit·versions·revert·finalize·reopen·purge)·alio·sources check·llm-check·llm-bench·reindex·db backup·mcp·api·ui | `entrypoints/cli.py`; `tests/entrypoints/test_cli.py` |

## 3. 남은 일

### 3.1 코드로 할 일 (진행 계획 P1~P6)

| 항목 | 내용 | 단계 |
|---|---|---|

### 3.2 사람 입력 대기

| 항목 | 상태 |
|---|---|
| ScienceON 키 | 2026-10-27 15:48 사람이 .env 를 맞바꿔 실호출 auth ok(ARTI 1,858·REPORT 370·PATENT 911). Mac mini 의 .env 도 같은 값인지 확인 |
| NTIS | **해결(10-27 19:01)** — 등록 IP 반영으로 4개 서비스 실호출 ok, 파서 확정(#50), 적재 3,316건. **다시 막힘(10-28~29)**: 회선 IP 가 바뀌어 실시간 검색 NTIS 는 "IP 차단"(10-29 09:4x 배포 확인 `partial`) → 활용신청 등록 IP 반영 확인·고정 IP 필요. 남은 일: 운영 전 공인 IP 고정(IP 가 바뀌면 활용신청 서버 IP·`sources.yaml registered_ips` 갱신), 나머지 11개 질의 총건수·골든셋 임계치(0.80) 확인 | 적재 뒤 `rra precheck` 로 national_rnd 알림 확인 |
| KIPRIS API 키 → 실응답 녹화 → FIELDS·record_tag 확정 | 대기. 특허는 ScienceON PATENT 가 기본(ADR 0016)이라 선택 |
| `RRA_DATA_GO_KR_KEY` (나라장터 입찰공고정보서비스, 공공데이터포털 자동승인) | 대기 — 반영 뒤 `rra sources check --source g2b` → 녹화 → `rra ingest --source g2b` (`docs/status.d/feat-policy-sources.md`) |
| `.env RRA_DATA_DIR` | `RRA_DATA_DIR=/Users/chan/projects/research-proposal-app/data` 명시 권장(Mac mini 는 그 경로). 기본값도 원 저장소 data/ 를 찾는다(#42) |
| 감사원 수집용 Playwright | `uv pip install playwright && .venv/bin/playwright install chromium` (선택 의존성, pyproject 미추가) |
| 용어 후보 검토 (`config/*.candidates.yaml`, 미커밋) | `rra terms candidates` 결과를 보고 generic_terms 만 overlap.yaml 에 옮길지 결정 — 자동 반영 없음(이슈 #11 댓글) |
| 전략체계 초안 → 확정 (`rra strategy promote`, `config/strategy.yaml source: draft`) | 초안 `korail_strategy.draft.yaml`(5 방향·15 과제, 출처 주석) 확인 뒤 사람이 실행 |
| 알리오 원문 공시 파일·카탈로그 CSV 샘플 | 대기 (skip 2건). 공시용 요약문은 P2 에서 own_docs 로 적재됨 |
| `config/templates/korail_strategy.yaml` 전략체계 목록(확정본) | 비어 있음 — 확정 전까지 앱은 초안을 쓰고 "전략체계 초안(확인 전)" 라벨 표시 |
| 연구과제 공고문 (`data/inbox/notice/`) | 파일 대기 ([11]) |
| 시범 계정 등록(`rra auth`) | 일괄: `rra auth staff import --file <xlsx|csv> [--pad N] [--replace] [--dry-run]`(사번 열만, 출력은 개수만, 2026-10-28 A2) / 한 명씩 `rra auth staff add`·`rra auth guest set --id korail`(비밀번호 2회)·`rra auth status`. `data/auth/secret` 은 백업에 포함(잃으면 run 소유권 단절). 절차 `docs/pilot-guide.md` §6 |
| 웹 프론트엔드 `web/` | 2026-10-27 구현 완료(#23·#30), 2026-10-29 Research Studio 화면 배포됨 (c277253, 2026-10-29 10:48), ① 정책 근거 팝업 배포(36e0709, 16:06). 동료 GitHub 아이디를 CODEOWNERS `web/` 에 추가할 것. 로그인 뒤 화면 Lighthouse 는 세션 게이트 때문에 미측정 |
| `.env RRA_OPENALEX_MAILTO` (OpenAlex polite pool 이메일) | 값 대기 — 없어도 적재는 되지만 공용 풀(느림) |
| 정책 근거 팝업 의견 | 16:06 배포. 동료가 ① 팝업([적용]/[나중에 넣기])·④ [정책 근거 넣기·바꾸기] 를 찾는지 의견 받기. 운영 1순위 인용문 하나가 PDF 추출에서 문장 중간이 잘린 모양("…하자보수73)하였으나 …") — 인용 문장 고르기(`policy_passage`) 품질은 후속 |
| 배포 기록 "반영 PR" | `tools/deploy.sh` 는 병합 커밋(`git log --merges`) 제목에서만 PR 번호를 모은다. squash 로 합친 PR(#109·#110 등)은 빠져 16:06 기록은 손으로 고쳤다. CONTRIBUTING 은 "squash 금지, merge commit" 이지만 최근 PR 은 squash 로 합쳐 왔다 — 병합 방식 또는 도구 중 하나를 맞출 것 |
| 운영 공개 방식 | **해결(2026-10-28)**: Tailscale Funnel `https://rra.taile5afcf.ts.net` + 앱 로그인(ADR 0047). Cloudflare Tunnel + Access(ADR 0024)는 DNS(Gabia) 때문에 이전 계획으로 남김. Funnel 켜고 끄기·재등록은 사람 작업(`docs/pilot-guide.md` §1.5) |

### 3.3 나중 (P7, 이슈만)

골든셋 피드백 루프(#10), 용어사전 반자동 확장(#11), reranker·유사과제 임계치 재조정(#12, 표본 축적 후),
공고문 반영(#13, 파일 준비 후), 운영 공개 방식 결정(#14, `deploy-exposure.md`).

### 3.4 기능 확장 A·B·C 뒤 남은 일 (2026-12-21, 메인 정리)

| 항목 | 상태 |
|---|---|
| 메일 실제 발송 | 확인하지 못함 — 운영 `.env` 에 메일 설정 6개(`SMTP_HOST`·`SMTP_PORT`·`SMTP_USER`·`SMTP_PASSWORD`·`SMTP_FROM`·`FEEDBACK_EMAIL_TO`)가 아직 없다. 지금은 앱 안 알림만 간다(`rra notify status` "메일 설정 필요") |
| 한/글·파워포인트로 직접 연 확인 | 없음 — 만든 한글 파일(HWPX)은 재파싱·zip 검사, 발표자료(PPTX)는 python-pptx 로 다시 열어 확인했을 뿐이다 |
| 직무발명 신고서 사내 양식 원본 | 없음 — 지금은 일반 항목 정리본(화면에 "…사내 양식과 항목이 다를 수 있습니다.") |
| 제안서 공유·본문 반영 | 없음 — 공유는 작업 문서만(제안서는 공유하지 않는다), 예상 성과는 연구계획서에만 넣고 제안서 본문에는 넣지 않는다 |
| 동시 편집 잠금 | 없음 — 만들지 않기로 한 것(여러 명 동시 편집 금지, 저장은 `base_version` 불일치 거절만) |
| `auth/` 폴더 백업 | 백업 묶음 밖 — 비밀 키와 함께 따로 결정(ADR 0102 "하지 않은 것") |
| 원문공개 칸이 없는 공시 요약문 | 비공개 여부를 알 수 없어 고를 수 있다(성과 홍보문 후보에 나온다 — 남은 위험). 규칙(`domain/rules/promo.ineligible`)은 원문공개 칸에 "비공개"가 있을 때만 막는다(ADR 0106) |

## 4. 진행 계획 (2026-10-26 지시)

단계마다 main 에서 브랜치 → `pytest -q && lint-imports && ruff check src tests` → 커밋 → PR. 2026-10-26 [1] 이후 PR 은
CI(`gh pr checks --watch`) 통과 뒤 자동 병합(`--merge --delete-branch`), 병합 뒤 main 에서 같은 검사를 한 번 더. 동료 PR 은
자동 병합하지 않는다.

| 단계 | 브랜치 | 내용 | 상태 | PR |
|---|---|---|---|---|
| P0 | `chore/status-sync` | 이 문서, Gemini 모델 목록 `models/` 접두어, `own_unit.departments`(연구계획처·차량기술센터) | 완료 2026-10-26 | #3 |
| P1 | `fix/retrieval-relevance-floor` | 검색 관련도 하한 (이슈 #2): 03 궤도 인용 0건, 01 관련 논문 16건 유지 (`llm-bench-2026-10-26.md` P1 절) | 완료 2026-10-26 | #4 |
| P2 | `feat/own-ingest` | 사내 자료 적재: 엑셀 1,119건·공시 요약문 121건, precheck 예시 3건 (PR 본문) | 완료 2026-10-26 | #5 |
| P3 | `feat/differentiation` | 기능 2 차별화 제안: 실례 2건(미채택 재제안 2건·완료 근접 4건, 폐기 0) | 완료 2026-10-26 | #6 |
| P4 | `feat/external-apis` | 전수 점검 표(`external-apis.md`), KIPRIS 어댑터, record_tag 진단, ScienceON MAC 안내 | 완료 2026-10-26 | #7 |
| P5 | `feat/review-scoring` | 심사 기준 4개 채점·2점 이하 의견 연결·수치 정책(알림 유지 + 검토 지적 + render_check 맨 위)·양식 밖 산출물 결정 | 완료 2026-10-26 | #8 |
| P6 | `chore/ops` | `com.rra.ingest.plist`·`--skip-unavailable`, plist·백업 7벌 테스트, `deploy/README` 설치 순서, `deploy-exposure.md` 비교 | 완료 2026-10-26 | #9 |
| P7 | — | 이슈 등록: 골든셋 피드백 루프 #10, 용어사전 반자동 확장 #11, reranker·임계치 재조정 #12, 공고문 반영 #13, 공개 방식 결정 #14 | 완료 2026-10-26 | 이슈 |
| A | `fix/post-p7-decisions` | 판단 반영: own 티어 전부·세부 구분, visibility 정정, generic_terms, 차별화 자동 실행 규칙, REST 전송 기록 | 완료 2026-10-26 | #15 |
| D | `docs/status-after-p7` | 이 문서 §5 병합 결과·실제 확인 | 완료 2026-10-26 | #16 |
| [1] | `chore/collab` | CI 워크플로·CODEOWNERS·PR 템플릿·CONTRIBUTING | 완료 2026-10-26 | #17 |
| [2] | `feat/openalex-rail-corpus` | OpenAlex 철도 코퍼스 2,482건·근거 출처 다양성·generate 종료 코드 | 완료 2026-10-26 | #18 |
| [3] | `docs/status-corpus-ci` | 이 문서 갱신([1]·[2] 결과, CI, 보호 규칙) | 완료 2026-10-26 | #19 |
| [H] | `docs/history` | 개발 경과 기록(연표·수치·ADR·교훈·구조도·그래프·캡처), CONTRIBUTING 규칙 | 완료 2026-10-27 | #20 |
| [R] | `feat/project-recommendations` | 차별화 과제 추천(0~5건, 검증·자기 중복 경고·미리보기), ADR 0012 | 완료 2026-10-27 | #21 |
| [E] | `feat/draft-pipeline` | 2중 작성·직접 수정·최종 검토·버전 관리(ADR 0011), pipeline.yaml | 완료 2026-10-27 | #22 |
| [W] | `feat/web` | 웹 프론트엔드 11화면·DraftEditor·e2e·Lighthouse 100·axe 0 (ADR 0015) | 완료 2026-10-27 | #23 |
| 병렬 | `chore/parallel-ci` | pytest-xdist, CI 분할(backend-unit/api·web-check/e2e + 모음 job), 무거운 작업 락, 조각 파일 규칙 | 완료 2026-10-27 | #24 |
| [S] | `feat/scienceon-live` | ScienceON 실호출·fixture·매핑, 특허 기본 자료원(ADR 0016); 3단계 적재 2,045건 | 완료 2026-10-27 | #25 |
| 수정 | `fix/ci-e2e-path` | CI web-e2e 백엔드 경로 | 완료 2026-10-27 | #26 |
| [U] | `feat/usability` | 사용 편의성 U1~U8 백엔드(REST 14경로, usability.yaml, ADR 0017) | 완료 2026-10-27 | #27 |
| [P3] | `feat/policy-vision` | 웹 이미지 판독(거르기·OCR·Argon·캐시·신뢰도 규칙·공용 Gemini 제한기, ADR 0018) — 코드; 판독·적재는 대기열 | 완료 2026-10-27 | #28 |
| [C]·[P]·[P2-1] | `feat/policy-crawl` | 공사 홈페이지·국토부 크롤러·스냅샷·적재 어댑터·전략체계 초안·정책 근거 추천(ADR 0019) | 완료 2026-10-27 | #29 |
| U9 | `feat/web-u9` | 사용 편의성 웹 반영(간편 입력·정책 근거·비교표·브리핑·근거 패널·다시 쓰기·제출 전 점검·만족도) | 완료 2026-10-27 | #30 |
| [Q] | `feat/draft-quality` | 초안 품질 강화 8가지 + `rra eval` 측정 + 기본값 결정(ADR 0013), retrieval_mix.yaml, 골든셋 10건, acknowledged 게이트 | 완료 2026-10-27 | #31 |
| [5] | `fix/eval-findings` | 측정 결함 수정(JSON 찌꺼기 관용 파싱) | 완료 2026-10-27 | #32 |
| [6] | `docs/presentation-kit` | 발표 자료 원천 묶음 | 완료 2026-10-27 | #33 |
| [Z] | `docs/final-2026-10-27` | 이 문서·history·presentation-kit 갱신, 최종 점검 | 진행 2026-10-27 | — |
| 확장 A1 | `feat/form-registry` | 서식 등록 — 서식 하나 = `config/forms/<id>.yaml`, 10종, 양식 원본이 있으면 그 칸만 (ADR 0090) | 완료 2026-12-19 | #214 |
| 확장 A2 | `feat/menu-registry` | 메뉴 묶음(연구작업실·연구정보실·공통)과 웹 기능 등록 틀 (ADR 0091) | 완료 2026-12-19 | #215 |
| 확장 A3 | `feat/project-folder` | 과제 폴더·작업 문서·기존 제안서 옮기기, 백엔드 기능 확장 지점 (ADR 0092) | 완료 2026-12-19 | #216 |
| 확장 A4 | `feat/notify` | 알림 포트(앱 안·사내 메일·관리자)와 관리자 화면 틀, 하루 한 번 할 일 (ADR 0093) | 완료 2026-12-19 | #217 |
| 확장 A 통합 | `docs/a-stage-integration`·`chore/b-stage-prep` | openapi·웹 타입·CLAUDE.md·반영 대기 목록, 기능이 늘어도 고치지 않는 시험 | 완료 2026-12-19~20 | #218·#219 |
| 확장 틀 보강 | `chore/framework-tests-generalize`·`feat/doc-validator-hook` | 틀 시험 `core_only`·메뉴 모양, 문서 저장 규칙 훅 `ctx.add_doc_guard` (ADR 0092 덧붙임) | 완료 2026-12-20 | #226·#227 |
| 확장 B1 | `feat/feasibility-review` | 제안서 검토 = 연구과제 타당성 검토서·제출 전 자가 점검 (ADR 0094) | 완료 2026-12-20 | #225·#233 |
| 확장 B2 | `feat/research-plan` | 연구계획서 이어 쓰기·평가 기준 자가 점검 (ADR 0095) | 완료 2026-12-21 | #229 |
| 확장 B3 | `feat/deadlines` | 기한 관리 — 규정 기한 계산·과제 폴더 기한 표·기한 알림 (ADR 0096) | 완료 2026-12-20 | #222 |
| 확장 B4 | `feat/outcomes` | 예상 성과 추천 — 특허명·논문명 후보(안), 고른 것만 연구계획서에 (ADR 0097) | 완료 2026-12-21 | #236 |
| 확장 B5 | `feat/feedback` | 오류·건의 버튼 — 접수·관리자 목록·관리자 알림 메일 (ADR 0098) | 완료 2026-12-20 | #223 |
| 확장 B6 | `feat/refine` | 문서 다듬기 — 올린 제안서 점검·보완 초안·받아들인 것만 (ADR 0099), 지어낸 주장 검사 보완 | 완료 2026-12-21 | #230·#235 |
| 확장 B7 | `feat/trend-report` | 연구동향보고서 — 요청 때만 검색·출처 있는 문장만 (ADR 0100) | 완료 2026-12-20 | #224 |
| 확장 B8 | `feat/usage-stats` | 사용 실적 집계 — 관리자 화면 탭 (ADR 0101) | 완료 2026-12-20 | #228 |
| 확장 B 백업 | `chore/backup-feature-data` | 백업 묶음에 오류·건의 접수·기한 알림 기록 (ADR 0102) | 완료 2026-12-20 | #232 |
| 확장 B 통합 | `chore/b-stage1-integration`·`chore/b-stage2-integration` | openapi·웹 타입·CLAUDE.md·계약·반영 대기 목록 | 완료 2026-12-20~21 | #231·#237 |
| 확장 C1 | `feat/shares` | 공유와 의견 — 보기만·의견 쓰기, 항목별 의견·해결 (ADR 0103) | 완료 2026-12-21 (배포됨 07:05) | #239 |
| 확장 C2 | `feat/patents` | 특허 문서 3종 — 선행기술 조사서·직무발명 신고서·명세서·청구항 초안 (ADR 0104) | 완료 2026-12-21 (배포됨 07:05) | #242 |
| 확장 C3 | `feat/slides` | 보고회 발표자료 초안 PPTX (ADR 0105, 새 의존성 python-pptx) | 완료 2026-12-21 (배포됨 07:05) | #241 |
| 확장 C4 | `feat/promo` | 성과 홍보문 초안 (ADR 0106) | 완료 2026-12-21 (배포됨 07:05) | #240 |
| 확장 C 통합 | `chore/c-stage-integration` | openapi·웹 타입·CLAUDE.md·백업 묶음 `shares`·계약 15건·반영 대기 목록 | 완료 2026-12-21 | #243 |
| 확장 D | `docs/d-stage-refresh` | 문서 최신화 — 조각 모으기·architecture §4.35~§4.47·운영 문서·작성 가이드(화면)·라이선스·문서 목록 | 진행 2026-12-21 | #244 |

## 5. 병합 결과·실제 확인 (2026-10-26)

**병합** (순서대로, 매번 main 에서 `pytest -q && lint-imports && ruff check` 통과): #1 → #3 → #4 → #5 → #6 → #7 → #8 → #9 → #15
→ #16 → #17 → #18 → #19. GitHub 가 #4 이후를 충돌로 표시해 각 브랜치에 main 을 먼저 합쳐(충돌 없음) 푸시한 뒤 병합했다.
#17 부터는 CI(backend·detect 통과, web skip) 확인 뒤 자동 병합.

**검사** (main e10466e): pytest 1,178 passed·12 skipped / import-linter 8 kept, 0 broken / ruff All checks passed /
CI backend pass(1분), detect pass, web skipping. 깨끗한 클론(.env·data 없음, HF 오프라인)에서도 1,157 passed·18 skipped.

**자료원별 적재 (dev DB)**

| source | public | internal | 비고 |
|---|---|---|---|
| own (엑셀 4개 과제 기록) | 1,119 | 0 | 전부 own 티어, 공개 자료 |
| alio (공시용 요약문 + 알리오 페이지 요약) | 115 | 5 | internal 5 = 공시용 없이 일반 요약문만 있는 과제 |
| openalex | 2,482 | 0 | 13개 분야 질의(궤도 200·궤도검측 196·차량 197·신호 155·전력 199·유지보수 183·안전 191·수송수요 200·역사 197·자산관리 167·탄소중립 196·화물 200·운영 187) + 기존 14, 2009-04~2026-10, 청크 3,465 |
| scienceon·ntis·kipris | 0 | 0 | 키 대기 |

**실제 확인**
- Argon 검토(`rra runs review 20261026072125-17d5e269 --wait`, 2차, 36초): 채점 필요성 3·차별성 2·실현가능성 2·기대효과 3.
  의견 22건 = 근거 불일치 7·일관성 4·서식요건 3·수치 3·중복·차별화 3·논리 2. 수정안 사용 가능 13, 폐기 0.
  2점 기준은 tech_importance 문장 3건·method 문장 2건에 의견으로 연결됐다. 이 run 은 P1 이전 생성분이라 무관한
  자산개발 요약을 인용했고 검토가 그것을 정확히 지적했다(근거 불일치 7건).
- 차단 입력(자산개발 아이디어) precheck: 알림 10건·차단 2건, own:institute(사내 철도연구원)·own:company(사내 공사) 구분
  표시, 차단 알림으로 차별화 제안 자동 실행 → 3건(폐기 0, Gemini). 전송 public 5·internal 0.
- 공개 방식(#14): 보류 댓글 남김.
- OpenAlex 적재 뒤 골든셋(k=20, 하한 0.79 통과·출처): 01 궤도 — 적재 전 16(openalex 16) → 적재 직후 20(alio 15/own 5/openalex 0)
  → 다양성 규칙 뒤 20(+overlap 1)(alio 9/own 6/openalex 6). 02 자산개발 — 6 → 17(alio 8/own 9) → 20(alio 7/own 7/openalex 6).
  골든셋 01 새 초안 Argon 점수(필요성·차별성·실현가능성·기대효과): 이전 run 17d5e269 3/2/2/3 → min_per_source 4 run 9381fdcd
  4/2/2/3(논문 인용 0) → min_per_source 6 run eb7290ee 3/2/3/3(논문 인용 6, 채택). 차이는 7B run 간 편차 안이고 차별성 2 의 이유는
  세 번 모두 "무관한 사내 과제 인용·해외 연구와의 차별성 서술 부족"(e5 가 사내 한국어 청크를 0.85 이상으로 올림 → reranker #12).

**main 보호 규칙** — 2026-12-25 켬(소유자 결정). PR 로만 병합(승인 0), 필수 검사 `backend`·`detect`·`web`, main 최신 포함(strict),
강제 푸시·브랜치 삭제 금지, 관리자에게도 적용. 병합이 막히면 규칙을 풀지 않고 원인(검사 이름 등)을 고친다. 그 전까지는 꺼져 있었고
병합하는 쪽이 CI 를 눈으로 확인했다.

**예상 성과 확장 (2026-12-25, #278~#280)** — 추천을 특허·논문에서 성과물 10종으로 넓히고(ADR 0122), 실용화 계획은 사용자가 체크한 것만
문서에 넣으며(ADR 0123), 보고서 패널에 "계획했던 성과"와 확인한 분야 칸을 보인다(ADR 0124). 운영 ea40382(2026-12-25 17:14). 실제 AI
확인(지어낸 주제 2건): 추천 10건씩, 12.6초, 다른 종류와 겹친 추천 0건(#282 전에는 22건 중 5건). 토큰은 호출 기록에 없어 재지 못했다.

**점검 — 공유 노출·되돌리기 (2026-12-26, #284·#285)** — 공유받은 사람에게 나가는 것을 종류마다 허용한 칸으로만 통일했다(ADR 0125, 문서 종류
15개 중 14개를 고침, 새 종류·새 경로를 빠뜨리면 시험이 실패). 되돌리기 스크립트가 코드와 설정을 함께 되돌린다(ADR 0126). 남은 것: 홍보문·신고서
등 몇 종류는 공유 화면에 본문이 거의 보이지 않는다(전부터), 실제 launchd 로 되돌려 본 적은 없다. 연구비 값이 있는 사내 자료는 910건(0원 37건 제외).
운영 c0ee2ca(2026-12-26 14:17) — 문서 14종을 실제로 공유해 확인, 화면에 없는 칸 0.

**공지 전 마무리 — L단계 (2026-12-30, #288·#289·#291~#293)** — 공유 화면에 14종의 본문이 항목으로 보인다(ADR 0127). 제안서 공유와 항목별 의견은 꺼 둔 채
배포한 뒤 독립 노출 시험을 거쳐 켠다(ADR 0128). 정기 백업이 빠지면 앱이 채우고 관리자에게 알리며, 손상된 사본이 온전한 옛 사본을 밀어내지 않는다(ADR 0129 — 자동 백업은 2026-12-31 부터 꺼 둠, ADR 0154).
홈 [예시 보기]의 지어낸 과제(ADR 0130), 내려받은 뒤 한 번 묻는 한 줄 평가(ADR 0131 — 합계만, 답 한 건도 되짚을 수 없게). 남은 것: 맥미니는 암호화가 켜져 있어
정전 뒤 사람이 잠금을 풀어야 앱이 뜬다(전원 설정은 소유자 결정), 실제 launchd 로 되돌려 본 적은 없다.

**편집 화면·연구보고서 (2026-12-30, #295~#311)** — 문서 모양으로 고치는 편집 화면을 제안서와 작업 문서에 켰다(ADR 0132·0133·0136). [AI로 고치기]는 만들었으나
실제 AI 측정이 기준에 못 미쳐 꺼 둔다(ADR 0134: 바뀐 뜻을 짚지 못한 후보 5.8%, 목표 3%). 자문·용역보고서로 연구보고서를 쓰는 서버·한글 파일·화면은 main 에 있고
꺼져 있다(ADR 0135·0137·0138·0140) — 소유자가 정한 조건을 실제 AI 측정으로 채운 뒤 켠다. 안쪽 층의 파일·시각 접근을 없앴고(ADR 0139), 화면 시험을 셋으로 나눴다(ADR 0141).
로그아웃하거나 다른 계정이 로그인하면 창에 앞사람의 내용이 남지 않는다(ADR 0142, #315). 제안서를 두 창에서 고치거나 저장을 기다리는 동안 써도 글을 잃지 않는다(ADR 0143, #319), ⑤ 의 저장이 글을 비우던 결함을 고쳤다(#320). 남은 것: 실제 한글 입력기(엣지·사파리·아이폰·안드로이드) 손 확인, 한/글로 연구보고서 열어 보기. 크기는 같고 내용만 상한 사진은 주간 점검이 찾는다(ADR 0144, #323).

**남은 사람 입력**: API 키(KIPRIS Plus·NTIS 소속기관 등록 뒤 과제검색/연구보고서·ScienceON client_id/키/기기별 MAC),
`.env RRA_OPENALEX_MAILTO` 값(polite pool), `config/templates/korail_strategy.yaml` 전략체계 목록, 연구과제 공고문
(`data/inbox/notice/`), Mac mini 에 launchd 4종 실제 등록(`deploy/README.md` 설치 순서) + 첫 `rra ingest --source openalex --full`,
공개 방식 결정(#14), `web/` 생기면 CODEOWNERS 의 동료 TODO 채우기.

## 6. 2026-10-27 추가 작업 결과 (레인 병렬, 조각은 `docs/status.d/`·`docs/history/*.d/`)

| 영역 | 결과 | 상세 |
|---|---|---|
| 초안 품질 강화 [Q] | 8가지를 `config/pipeline.yaml` 로 켜고 끄며 측정(`rra eval`, 구성 16개) 뒤 기본값: section_search·additions·reranker·rule_check 켬 / clarify·outline·exemplars·two_candidates 끔. 결정 조합은 같은 코퍼스 기준 대비 점수 +1.5/run·충족률 +0.06·시간 +13%. precheck reranker 적중 9/10·순위 1.7→1.4 | `docs/eval-2026-10-27.md`, ADR 0013, `docs/status.d/feat-draft-quality.md` |
| 근거 구성 규칙 | `config/retrieval_mix.yaml` — 섹션별 허용 doc_type·논문·보고서·특허 최소 보장·유사과제 판정 제외(정책·보도·통계) | architecture §4.16 |
| ScienceON [S] | 실호출 검증·fixture·매핑, 적재 2,045건(논문 888·보고서 588·특허 569). 특허 기본 자료원은 ScienceON(ADR 0016). **.env 의 client_id·인증키가 서로 바뀌어 있음(사람 확인)** | `docs/status.d/feat-scienceon-live.md` |
| 공사 홈페이지·국토부 [C]·[P]·[P2-1] | info.korail.com 50개 메뉴 스냅샷(www.korail.com 은 SPA·봇 보호라 제외, 보도자료 5년, 50MB 초과 13건 보류), 크롤러·적재 어댑터·전략체계 초안(5 방향·15 과제)·정책 근거 추천·국토부 판 추적. 적재·측정은 대기열 | `docs/korail-web-crawl.md`, ADR 0019, `docs/status.d/feat-policy-crawl.md` |
| 이미지 판독 [P3] | 거르기·macOS OCR(샌드박스)·Argon 이미지 입력·해시 캐시·신뢰도 규칙(OCR 교집합 수치만)·공용 Gemini 제한기·표본 도구 — 코드·fixture 83건. 실판독은 대기열 | ADR 0018, `docs/status.d/feat-policy-vision.md` |
| 사용 편의성 [U] | U1~U8 백엔드(REST 14경로·CLI 5·usability.yaml)와 U9 웹 반영(8화면 추가, vitest 51·e2e 9) | ADR 0017, `docs/status.d/feat-usability.md`·`feat-web-u9.md` |
| 웹 [W] | Vite+React+TS SPA 11화면 + U9, Lighthouse 100/100/100(/login), axe 0, 초기 JS 111.6KB gzip | ADR 0015, `web/README.md` |
| 병렬 검사 | pytest-xdist(1,495 테스트 ≈10s), CI backend-unit/api·web-check/e2e + 모음 job, heavy lock, 조각 파일 규칙 | CONTRIBUTING |
| NTIS 실연결 [N] | 4개 서비스(과제·성과·연구보고서·연관콘텐츠) 실호출 전부 `접근 허용 IP가 아닙니다` → 합성 fixture 로 어댑터·매핑·`national_rnd` 티어("국가R&D 과제", 0.80)·보고서 합침(과제번호+제목+연도)·`POST /v1/precheck/ntis-outcomes` 완성(#35). 적재는 IP 반영 뒤 | ADR 0020, `docs/status.d/feat-ntis-live.md` |
| 웹 ② NTIS 카드 [W] | national_rnd 알림이 있으면 '주요 성과(참고용)'·'NTIS 추천'(외부 링크·미검증) 표시, 503 은 한 줄 안내(#39). 발견한 reranker 동시 호출 크래시는 서버 잠금으로(#41) | `docs/status.d/feat-web-ntis.md` |
| [P2] 보류 자료원 [E] | g2b 나라장터 API(키 대기, procurement 티어 '발주 용역'·'용역으로 진행 중/예정'), bai 감사원(Playwright 공개 화면 조작, 철도 55건), datago 공공데이터포털 파일 16개(키 없음), mofe 기재부 경영평가 10건, 판 추적 모호 처리(#37) | ADR 0021, `docs/status.d/feat-policy-sources.md` |
| 표 구조화·용어 후보 [F] | table_facts(migration 005, `rra facts extract|search`, `GET /v1/facts`) 로 수치 lint 가 인용 문서의 표 칸을 근거로 인정; `rra terms candidates` 는 후보 파일만(자동 반영 없음, 이슈 #11)(#36). xlsx·xls 첨부는 시트 본문으로 적재(#40) | ADR 0022, `docs/status.d/feat-table-facts-terms.md` |
| R&D 공고 [G] | `rnd_notice`(KAIA 주·IRIS 보조, 공고 99건), 마감일=valid_until, 담당자 PII 제거, `rra notices match`·`POST /v1/ideas/notices`, 정책 근거 후보에 포함·유사과제 판정 제외(#38). NTIS 공고는 robots 금지 | ADR 0023, `docs/status.d/feat-rnd-notice.md` |
| 첨부 내장 이미지 [P3] | HWPX·HWP·PDF·PPTX·XLSX 내장 이미지를 격리 워커로 추출(같은 해시 하나, 원본 위치 메타, brochure 순서 그룹)(#34) — 판독 대상 196장 → 4,003장(Argon 2,000 + OCR 2,003) | `docs/overnight-2026-10-27.md` 15:27 |
| 데이터 위치 고정 | 모든 실행 데이터(DB·스냅샷·캐시·inbox·eval·bench·backups)는 원 저장소 `data/` 절대 경로(`RRA_DATA_DIR`, 기본값은 git common dir 의 부모/data) — 레인 worktree 는 데이터를 갖지 않는다(#42). 계기: worktree 삭제로 미커밋 스냅샷 손실 → 재수집 | CONTRIBUTING "데이터 위치", `docs/status.d/feat-data-dir.md` |
| 사진 거르기·병렬 판독 [P3] | Argon 전 OCR 결과로 사진 제외(글자 < 20·숫자/도형 신호 없음·줄 ≤ 2, 전략·ESG·통계 그룹 면제)(#43) → 4,003장 중 사진 1,570·Argon 2,000·OCR 만 364(캐시 69). 판독 병렬 4(#44) 로 분당 8 → 29장. 실판독 17:40 종료: 성공 1,903·실패 166(OCR 텍스트만)·미확인 수치 2,414. 사진 표본 30장 `docs/ocr-sample/excluded/photo_sample.json` | `docs/overnight-2026-10-27.md` 17:43, `docs/status.d/feat-photo-filter.md` |
| 브라우저 접속 준비 [W] | `config/api.yaml`(public_origin·trust_cf_connecting_ip), 쿠키 Secure·Origin 검사·`client_ip`·이메일 해시 로그, cloudflared 설정 초안·`com.rra.tunnel.plist`·절차(#45). **터널 미기동·Access 미확인** — DNS 가 Gabia(Cloudflare 아님)·cloudflared 미설치 → 사람 6단계 또는 Tailscale 대체 | ADR 0024, `docs/deploy-exposure.md` §5, `docs/status.d/feat-tunnel.md` |

| 자료원 IP 확인 [I] | `sources.yaml` 자료원별 `ip_restricted`·`registered_ips`(NTIS 2개), `rra sources check` 가 공인 IP(api.ipify.org) 를 대조해 "현재 IP … 등록 IP 에 없습니다" 안내, IP 거부 응답은 그 자료원만 건너뜀(ingest·사전 점검 NTIS 성과) + 웹 `/sources`·`rra sources status` 안내(#46). 실호출: ScienceON ok, NTIS 는 현재 IP 59.0.251.250 이 목록에 있어도 거부 → NTIS 쪽 반영 확인 | ADR 0025, `docs/status.d/feat-source-ip.md` |
| 로그인 [A] | 직원 사번(HMAC-SHA256, `data/auth/` 700/600·원문 없음)·공용 아이디·비밀번호(scrypt)·관리 토큰 3종, run 소유자 가명 격리(남의 run 404, 관리자는 전부, 옛 run 은 관리자만), 공용 계정 internal 제외, 사용자별 일일 상한(공용 10·직원 20)·잠금(계정 5회·IP 20회/10분·전체 50회 지연), Gemini 일일 300회 상한(소진 시 검토 없이 진행+알림), `rra auth` CLI(getpass), 웹 로그인 두 탭(#48). **사람: 사번 등록·공용 계정 설정** | ADR 0026, `docs/status.d/feat-login.md` |
| DB migration 006 | 이미지 판독 적재가 `documents.text_basis` CHECK(002, image_vision 없음) 로 실패 → 표 재생성 migration(rowid 보존, FK OFF, 인덱스 5개 복원), 저장소 open 때 자동 적용(#47). 운영 DB 사본 검증 8,406건·integrity ok. 판독 결과 적재는 006 적용 뒤 재실행 | `docs/status.d/fix-image-vision-basis.md` |
| NTIS 실연결 확정 [R] | 19:01 부터 NTIS 가 응답(공인 IP 59.0.166.199 등록 반영). ParseError 원인은 Accept json → XML 을 JSON 문자열로 감쌈(unwrap) + 보고서 DocUrl 맨 &. 실응답 fixture 6종(이름 제거)·FIELDS·record_tag HIT 확정, per_query_limit 결함 수정(#50). `sources check` ntis·ntis_reports·ntis_insights ok. 적재(ntis 2,000·ntis_reports 1,500)는 19:3x 실행 | `docs/status.d/feat-ntis-live2.md`, `docs/external-apis.md` |
| 시범 운영 준비 [D] | launchd com.rra.{mlx,api,backup,ingest} 등록(19:01), healthz·401·보안 헤더 확인, 시범 흐름 1회 실측 227초(생성 155), `max_queued_runs` 6, `docs/pilot-guide.md`(#52). 외부 주소·사번·공용 계정은 사람 작업(`docs/final-check-2026-10-27.md` 맨 위). NTIS 보고서 파싱 수정 2건(#51·#53) | `docs/final-check-2026-10-27.md` |
| 2026-10-28 빈 초안 방지 [F1] | 저녁 측정 invalid 원인: 빈 문장 목록이 ok 로 통과 10·JSON 깨짐 11·펜스 2, 섹션 [자료] 글자 2.1×. 수정: 일부 섹션 실패해도 drafted + `failed_sections`(웹 "이 섹션 다시 생성" 버튼, 전부 실패일 때만 invalid, #55); 빈 목록 교정 재요청·섹션 [자료] 상한(청크 500자·10청크)·finish_reason 집계·로컬 2회 실패 섹션만 Gemini 대체 작성(`compose.fallback: gemini`, manifest `fallback_sections`, 웹 "대체 작성" 배지, #57). 재측정 골든셋 유효 10/10·invalid 0·대체 작성 1·Gemini 11회 | ADR 0027, `docs/eval-2026-10-28.md`, `docs/status.d/feat-draft-fallback.md` |
| 2026-10-28 유사과제 판정 복구 [F2] | 판정·알림 후보는 과제형 자료원(own·alio·NTIS 과제·g2b)만, 논문·보고서·특허는 `related_research`(웹 ② 관련 연구, 참고). `find_similar(sources=)` 사전 필터·자료원별 풀 7/28·reranker 순서 유지(#56). 골든셋 적중 5/10 → 9/10, 지연 중앙값 2.06s | ADR 0028, `docs/eval-2026-10-28-precheck.md`, `docs/status.d/feat-overlap-sources.md` |
| 2026-10-28 시범 설정 | 공용 계정 비밀번호 최소 길이 4(시범 한정, #54) | `docs/status.d/feat-pilot-password.md` |
| 2026-10-28 오후 [2] 그림 말로 고치기 | 요청 → Argon(실패면 로컬) 명세 변경 → 생성과 같은 검사 → 새 밑그림 → Nano Banana. 현재 그림·편집 호출 안 씀, 모양 요청은 밑그림 + 모양 지시, 카드 "바뀐 내용". 글자 변형 편집 1회당 2~3 → 6회 합계 1. 그림 명세도 Argon 먼저, 로컬 대체는 로컬 슬롯 안(#73) | #70·#73, ADR 0030, `docs/eval-2026-10-28-figure-edit.md` |
| 2026-10-28 오후 [3] Argon 먼저 작성 | 섹션 Argon 작성(4 동시)·실패 섹션만 로컬(사유 4종)·섹션별 작성 모델·전송 범위 manifest·`review.first_pass: off`·`compose.local_check`(측정 뒤 결정)·Gemini 일일 600·`config/runs.yaml max_concurrent: 3`(로컬 단계만 전역 슬롯). 화면 "로컬 작성" 배지(#69), 문장 origin llm = "AI 작성" | #71·#69, ADR 0032 |
| 2026-10-28 오후 [4] 실시간 검색 | ② 입력 확인 때 Argon 키워드(→로컬→규칙) → ScienceON·NTIS·OpenAlex 동시(자료원 10초·전체 15초·상위 30) → 이름 제거·public·raw.live 로 DB 저장, 평소 판정·검색이 함께 봄. 24시간 캐시, NTIS IP 거부 건너뜀, 화면 "실시간 검색" 배지·자료원별 상태(#69). `config/live_search.yaml` | #72·#69, ADR 0031 |
| 2026-10-28 제안서 그림 [G] | 명세(JSON) → 밑그림(SVG 6종) → Nano Banana Pro 1회 채택(실패면 기본 그림), 제안자 확인(확인 전→[확인함])·말로/글자 고치기·기본 그림으로·빼기·다른 그림 추가(동작마다 새 버전), 1차 검토 불일치 지적, 제출 전 점검 3항목·마무리 확인 창, HWPX 본문 뒤 inline(+별첨), 일일 상한 150. 실측 6/6·장당 29~39초·말로 고치기 27~28초. 골든셋 측정은 18:00 이후 | ADR 0029, architecture §4.20, `docs/eval-2026-10-28-figures.md` |
| 2026-10-28 시범 배포 규칙 [D2] | `tools/deploy.sh [--wait] [--force] [--dry-run]`(main 최신 확인 → web 변경 시 빌드 → `rra runs active` 로 생성 중 run 확인 → `data/deploy/version.json` → `launchctl kickstart -k com.rra.api` → healthz·/login·외부 주소 확인 → `docs/history/deploys/<시각>.md`), 반영 대기 목록 `docs/history/deploys/pending.md`(합쳐도 자동 재시작 없음, 보안·접속 오류는 즉시), `GET /healthz version`(`adapters/deploy/version.py`, 없으면 git HEAD) + 웹 하단 "버전 <7자> · 배포 <시각>" | `docs/pilot-guide.md` §6.3, `deploy/README.md` §4.5 |
| 2026-10-28 사번 일괄 등록 [A2] | `rra auth staff import --file <xlsx|csv> [--sheet] [--column] [--pad N] [--replace] [--dry-run]` — 샌드박스 자식이 "사번" 열만 돌려줌(`adapters/auth/_roster_worker`·`roster.RosterReader`, 포트 `RosterReaderPort`), 정규화·검증·중복 합침은 `domain/rules/staff_roster`(공백·하이픈 제거, 숫자 셀, `--pad` 0 채움), 저장은 `AuthStorePort.import_staff`(HMAC 만). 출력은 개수·형식 오류 행 번호·길이별 분포뿐, 원본 미복사. 로그인 입력도 같은 정규화(`Login.staff`). API 재시작 불필요(로그인마다 파일 읽음) | `docs/pilot-guide.md` §6 |
| 2026-10-28 저녁 시범 오류·개선 17건 — ② 유사과제 흐름 (5·6·7·8, #83) | 판정 = reranker ≥ 0.5 + 아이디어 핵심 키워드 ≥ 1(일반어 약 40개 추가), 같은 제목 합치기, 상위 10건 Argon 같음 판정(→로컬→규칙, 이유 한 줄·[다시 시도]), 행별 [유사함]/[관련 없음]·차단 해제·선택 기록 JSONL. 비교표·활용 제안·과제안·본문 차별성은 [유사함] 행만. 과제안 카드 2~5(목표·방법·적용범위·차이·근거, [이 안으로 진행]/[원래 아이디어 유지]/[직접 작성]·칸별 [AI로 다듬기], `idea_versions.json`), 추천 제외 사유·1회 재생성, 다음 버튼 막힘 사유. 상위 5 적중 10/10·거짓 차단 0/3 (`docs/eval-2026-10-28-precheck-v2.md`, ADR 0036) | `docs/status.d/feat-precheck-flow.md` |
| 2026-10-28 저녁 — 작성·편집 AI (1·9·13·14·15, #84) | 정책적 중요도 작성안 4개(방향별·근거 겹침 없음·인용 구간 안에서만·출처 표시, 고른 안은 원문 재대조 뒤 2-가-(1) 그대로, "없음" → `policy_basis_needed`·제출 전 점검), 보강 질문 켬(Argon 먼저, 꺼짐/실패/충분 사유), AI 다시 쓰기 Argon 먼저·0후보 원인(정책 근거 없는 2-가-(1) 을 사유 없이 건너뜀) 수정·빈 섹션 새로 쓰기, 보완 질문 Argon + 12섹션 체크리스트·[답 반영해 다시 쓰기], "변경 n건" 종류 전부·저장 버튼 항상 켬·최종 검토 팝업, `decide_evidence` 500 수정 (ADR 0037) | `docs/status.d/feat-edit-ai.md` |
| 2026-10-28 저녁 — 그림 v2 (3·4·10·11, #81) | 기본 = As-Is/To-Be 1(+ 수치·일정) + 분석 기법 추천 0~2, 최대 4. 개념도·체계도·로드맵은 [다른 그림 추가]만. 인포그래픽 프롬프트(배치 고정 해제, 내용 양으로 비율), 상자 30자. 기법 20종(`config/figures/techniques.yaml`) Argon 분석 → Nano Banana, 추천 배지·[필요 없음]/[넣기 확정]/[다른 기법으로 바꾸기], 제출 전 점검 `figures_undecided` (ADR 0033, `docs/eval-2026-10-28-figures-v2.md`) | `docs/status.d/feat-figures-v2.md` |
| 2026-10-28 저녁 — HWPX 서식·화면 편의 (12·2·16·17, #82) | HWPX 단계별 서식 점검·고침(장 13pt, 본문 12pt·160%, 가./(1)/○/- 여백·내어쓰기, 앞 공백 제거, 표 칸 양식 서식, 캡션 12pt 가운데; 골든 10/10·시범 19/19), 과제 제목 머리·목록·`<제목>_v<n>.hwpx`, 알림 한국어 설명 표(백엔드·웹 대조 시험), 근거 "확인 필요"는 불일치·부분·이미지만 + [근거 일괄 승인], [제안값 그대로 확정], 사용 기록 섹션 작성 = 실제 경과, 단계 표시 이동·run 안 ①②·입력 변경 다시 쓰기(관련 섹션만/전체, 새 버전) (ADR 0034·0035, `docs/eval-2026-10-28-hwpx-format.md`) | `docs/status.d/feat-format-ui.md` |
| 2026-10-28 밤 — 시범 의견 2차: AI 응답 대기 (#88) | 응답 시간 제한 없음(앱 제한 제거, 통신 10분 무응답만 연결 오류), "응답 기다리는 중 · 경과 n초" + [취소](`useAiCall`·`AiWaiting`, 서버 `cancel_on_disconnect` 499), 로컬 대체는 오류 응답일 때만, Argon 호출 응답 시간 기록(`*.latency.jsonl`, 본문 없음) (ADR 0038) | `docs/status.d/chore-ai-wait-cancel.md` |
| 2026-10-28 밤 — ② 유사과제 v3 (19·20·[0], #92) | 표 먼저(`stage=rule`) → AI 판정·과제안 이어서(시간 제한 없음·[취소]), 판정 칸 같다 → 차단·일부 겹침 → 근접·다르다 → 관련 낮음, 관련도 한 칸(유사도 숫자 숨김), "다르다" 만 [관련 없음] 미리 고름, 선택 요약 막대·[선택 적용], 일반어 37개, 과제안 근거 제목·자료원(상위 3 + 더 보기)·카드 겹침 재판정·1회 다시 받기·차별성 순·[과제안 더 만들기] (ADR 0039, `docs/eval-2026-10-28-precheck-v3.md`) | `docs/status.d/feat-precheck-v3.md` |
| 2026-10-28 밤 — 정책 근거 재분류·내부 번호·L2 (18·L2, #90) | 사전정보공표 연구용역 → 연구용역(사내 발주)(`procurement` + `raw.doc_class`, 운영 DB korail_web 702행 이주·정책 후보 702→52), 정책 근거 추천 = 작성안과 같은 범위, 인용 정리(URL·글머리·문장 단위), 내부 번호 공용 부품(`DocRef`·`docRefs.ts`·`views_refs`, 검토 의견 번호 치환, e2e `expectNoInternalIds`), L2 로컬 2차 검토 켬(지지·부분·불일치 + 규칙, 불일치만 Argon 제안 [반영] 새 버전·[무시] 기록, 제출 전 점검 `local_mismatch`) (ADR 0040, `docs/eval-2026-10-28-policy-reclass.md`) | `docs/status.d/feat-policy-l2.md` |
| 2026-10-28 밤 — 그림 가로·본문 폭 (23, #91 + 통합) | 모두 가로(16:9·21:9, 일정표 21:9·4:1), 가로 배치, HWPX 그림 폭 = 본문 안쪽 폭 153.8mm·높이 상한 쪽 1/3, 글자 9pt 하한(밑그림 SVG·그림 OCR 상대 어림, As-Is/To-Be 는 이름표 두 글자로 줄여 다시 그림), manifest `figure_fit`, 한/글 Quick Look 쪽 미리보기, 설정 사본 글꼴 경로 수정 (ADR 0041, `docs/eval-2026-10-28-figures-wide.md`) | `docs/status.d/feat-figures-wide.md` |
| 2026-10-28 밤 — 버전·이동·표기 (21·22·25, #89) | 상태 표시(그림 확인·추천 그림 결정·근거 승인/제외·선택형 확정·로컬 검토 [무시])는 버전 없음(`versions/marks_vN.json`), 변경 n건/확인 n건, 예전 상태 버전 "확인 기록" 접기, 실제 바뀐 섹션만·그림 이름·v1 실제 작성자 배지, 모든 단계 아래 이동 막대(이전·다음·남은 일, `--stepnav-h`)·[수정 없이 최종 검토로]·최종 검토 [취소], 화면 "run" → 제안서·작성 번호·내 제안서 (ADR 0042) | `docs/status.d/feat-versions-nav.md` |
| 2026-10-29 — 근거 범위 (3차 4, #95) | 공사 홈페이지 행정 공시 → `admin_notice`·사업 현황 → `status_report`(통계 `statistics`), `retrieval_mix` `only_in`(세 종류는 2-가-(2)·2-나, 통계는 3-가도)·`strict`(2-가-(3) 은 정책만, 되돌리기·보탬 청크 없음), 운영 DB 340행 이주는 배포 뒤 (ADR 0046) | DB 사본 측정 2-가-(3) 정책 밖 근거 5청크 → 0 |
| 2026-10-29 — ② 같은 연작 한 줄 (3차 1, #96) | 제목이 연도·차수만 다른 과제를 "○○ 수송수요 예측(연작 n건)" 한 줄 + [펼치기] 연도별 목록, 묶은 뒤 상위 10, 대표 = reranker 최고 판·나머지 `merged_ids`, 요약문 머리 정리, `overlap.yaml series` (ADR 0043) | 08 상위 10 서로 다른 과제 7 → 10 |
| 2026-10-29 — 초안 글 먼저·그림 백그라운드 (3차 3, #97) | v1 즉시 drafted, 그림 백그라운드 작업·"그림 준비 중" 카드·⑤⑥ 대기, 진행 화면 섹션 먼저, `rra runs active` 그림 포함, 시간 두 가지 (ADR 0045) | 레인 측정 `docs/eval-2026-10-29-draft-first.md`(통합 측정 `eval-2026-10-29-pilot3.md` 는 측정 중단으로 아직 없음) |
| 2026-10-29 — 그림 칸 글자 완결 구절 (3차 2, #98) | 칸별 글자 수 상한 + 완결 구절 규칙(`figure_phrases`), 끊긴 구절 거절 → 교정 → 온전한 낱말 묶음, 9pt 미달은 Argon 이 상한 −25% 로 다시 써서 1회 다시 그림(`max_image_redraws` 1), 자르는 코드 삭제 (ADR 0044) | 레인 실측 13/13 9pt 이상·미완 구절 0 |
| 2026-10-29 — 3차 통합·배포 (#99, 09:30) | 08 정답에 수송수요 예측 연작 추가(8 → 175), 측정 도구 실시간 상태·초안/그림 시간 분리, openapi 70 경로. 09:30 `tools/deploy.sh` → 546f244, 배포 뒤 운영 DB 재분류 340행(policy→admin_notice 270·status_report 70, 공사 홈페이지 정책 392 → 52, 배포 전 백업). 배포 확인: 초안 글 보임 75초·그림까지 187초·② 표 16.0초(첫 요청)·외부 3곳 200. 전체 골든셋 측정은 소유자 지시로 중단(밤에) | `docs/history/deploys/2026-10-29-0930.md`, `docs/final-check-2026-10-29.md` |
| 2026-10-29 — Research Studio 화면 [UI] (#101·#102·#104~#108, 10:48 배포 c277253) | 디자인 토큰·공용 조각(#101), 화면 안 로그인(#102), 연구 작업실 홈·작성 가이드·내 제안서(#104), ⌘K 통합 검색·`GET /v1/search/docs`·자료 검색 거르기·자료 현황(#105), 사이드바·위쪽 막대·접는 메뉴(#106), ①~⑥ 안쪽 화면 스타일·axe 0(#107), 통합·결함 2건 수정(#108). 배포 확인: 탭 제목·로그인 전 홈·카드 로그인·통합 검색·390px, 초안 글 92초·그림 202초 | ADR 0048~0051, `docs/status.d/feat-ui-studio-*.md`, `docs/history/deploys/2026-10-29-1048.md` |
| 2026-10-29 — 문서 최신화 [D] (docs/final-docs) | md 전체 목록·분류, 이전 방식 표시(로컬 7B 주 작성·1차 검토·Cloudflare·run 표기), ADR 0047(Tailscale Funnel 사후 기록)·ADR 목록 0029~0047, 최종보고서 재료 모음 | `docs/final-docs-inventory.md`, `docs/final-report-materials.md` |
| 2026-10-29 — 3차 골든셋 전체 측정 안 함 (#109) | 소유자 결정 — 3차 수치는 레인 측정·스모크 1건·배포 확인 2건으로만 쓴다(초안 글 보임 중앙 120초 이하는 전체 측정으로 확인하지 않음) | `docs/final-check-2026-10-29.md` |
| 2026-10-29 오후 — ① 정책 근거 팝업·다시 넣는 길 (#110, 16:06 배포 36e0709) | 네 칸이 채워지면(또는 빈 채 [다음]) 팝업 자동, 1순위 미리 체크("기본 추천", 자동 저장 아님)·추가 체크·직접 입력·[다시 받기](이미 본 문서 제외)·[적용]/[나중에 넣기], 정책 근거 칸 접지 않음. ③ 작성안 펼침, ④ [정책 근거 넣기·바꾸기] 늘 보임·빈칸 안내 줄·직접 입력·`?policy=1`, ③ 초안 보기·⑥ "정책 근거" 항목 바로가기. 서버는 `rank`·`exclude_doc_ids` 만. ④ 단추를 못 찾은 원인: 초안 보기에 길 없음·빈 섹션 본문 안내 없음·이름 "고르기"·편집 불가 때 숨김(시범 11건 중 정책 근거 없이 만든 7건의 6건이 빈칸) | ADR 0052, `docs/history/deploys/2026-10-29-1606.md` |
| 2026-10-29 오후 — 문서 2차 최신화 (docs/final-docs-2) | 운영 버전·시험 수·정책 근거 흐름·측정 결정을 살아 있는 문서 전부에 반영, 기록 문서는 "이후 변경" 표시만 | `docs/final-docs-inventory.md` §0 |

보류·미착수: g2b 실호출(키)·NTIS 공고(robots)·국정감사 지적(국회)·pdf 표 격자 복원·#13 공고 요건 대조 본체, 로그인 뒤 Lighthouse, Streamlit 의 새 패널·MCP 도구(facts·notices).

## 7. 2026-12-19~21 기능 확장 A·B·C 결과 (조각 `docs/status.d/`, 연표 `docs/history/timeline.md` §12)

소유자 지시: 제안서 한 건에서 과제 단위로 넓히고, 연구원이 쓰는 규정 서식·보고 기한·특허·발표·홍보 문서를 같은 앱에서 이어 쓴다.
AI 가 쓴 글에는 입력·자료에 없는 수치·실적·출처를 넣지 않고(공용 규칙 `domain/rules/invented_claims`), 모르는 값·확정·서명 칸은 빈칸,
차단 판정 기준과 검색 방식은 그대로. 만들지 않은 것: 보안과제 기능, 주제 구독·자료 자동 수집, 문자·카카오톡 알림, 여러 명 동시 편집.
시험 수는 각 조각에 적힌 값(조각마다 기준 시점이 다르다). 연구동향보고서는 연표 조각이 pytest +80·vitest +11(검토 반영 뒤), 현황 조각이 +60·+10(첫 PR 때) — 아래 B7 행은 연표 조각 값.

| 영역 | 결과 | 상세 |
|---|---|---|
| A1 서식 등록 (#214) | 서식 하나 = `config/forms/<id>.yaml` 하나, 10종(세칙 별지 제2·3·6·7·8·9호, 수행기준 별지 제2·4·8·38호). `FormRendererPort` — 양식 원본(`data/templates/<id>_original.hwpx`, 미커밋)이 있으면 그 칸만, 없으면 항목 정리본. `rra forms list`. 원본 10종 로컬 대조 못 찾은 칸 0건. 시험 +109 | ADR 0090, architecture §4.32, `docs/status.d/feat-form-registry.md` |
| A2 메뉴·웹 기능 등록 틀 (#215) | 기능 하나 = `web/src/features/<기능>/feature.tsx` manifest → `app/registry.ts` 가 메뉴·주소·과제 폴더·관리자 탭·떠 있는 버튼에 꽂는다. 메뉴 묶음 연구작업실·연구정보실 + 공통, 서버 `/healthz features` 가 끄면 숨김. vitest 471 → 508, e2e +6 | ADR 0091, `web/README.md`, `docs/status.d/feat-menu-registry.md` |
| A3 과제 폴더·확장 지점 (#216) | "내 제안서" → "내 과제": 과제 아래 제안서와 작업 문서(14종), 단계(제안→검토→계획→수행→완료)·착수일·완료예정일·다음 기한. 기존 제안서는 목록을 볼 때 과제 하나씩(`rra projects migrate [--dry-run] [--revert]`). 백엔드 확장 지점 `compose_ext`·`entrypoints/api/ext`·`ApiContext`, 계약 11건. pytest 3,675 → 3,887, vitest 508 → 554, e2e 80 → 88 | ADR 0092, architecture §4.33, `docs/status.d/feat-project-folder.md` |
| A4 알림·관리자 화면 (#217) | `NotifierPort` — 앱 안 알림함·사내 업무메일(고정 문구 + 앱 주소, `@korail.com` 만)·관리자 알림, 메일은 뒤에서·실패 기록·1회 재시도, 관리자 화면 `/admin` "알림·설정", 하루 한 번 할 일(`rra notify status|run-daily`). 메일 설정 `.env` SMTP 6항목(없으면 메일만 건너뜀). pytest 3,887 → 4,129, 계약 12건 | ADR 0093, architecture §4.34, `docs/status.d/feat-notify.md` |
| A 배포 (12-20 00:05, 67e9535) | 기존 제안서 → 과제 14건 이주(해시 그대로), 서식 10종 원본 모드, 메일 설정 필요 | `docs/history/deploys/2026-12-20-0005.md` |
| B1 제안서 검토 (#225·#233) | 메뉴 "제안서 검토"(사번 계정만): 앱 제안서나 올린 HWPX → 수행기준 별지 제2호서식 타당성 검토서. 중복성은 유사과제 엔진 결과 그대로, 등급은 화면의 "참고 제안"만(확정 등급·사유·검토자 칸 빈칸). 과제 폴더 [제출 전 자가 점검]. 공용 입구 `ProposalValues`·`ReadProposalHwpx`(B2·B6 가 씀). 값 꼴이 틀린 칸은 그 칸만 빈칸 + 확인 필요(#233). pytest 4,129 → 4,226, vitest +9, e2e +3 | ADR 0094, `docs/status.d/feat-feasibility-review.md` |
| B2 연구계획서 (#229) | 과제 폴더 [연구계획서로 이어 쓰기] → 세칙 별지 제3호서식, 선행연구 표는 유사과제 엔진, 빈 칸만 AI 초안, 연구개발비 규칙 계산(`plan_budget`), 연도별 목표는 근거 수치만. [평가 기준으로 자가 점검] — 수행기준 별지 제4호 10개 항목 참고 점수. 서명·중복성 여부 표시·종합 판정 칸 빈칸. pytest +71, vitest +6, e2e +2 | ADR 0095, `docs/status.d/feat-research-plan.md` |
| B3 기한 관리 (#222) | 착수일·완료예정일 → 착수보고회·분기 진도보고·중간보고회·최종보고회·연구완료보고서 기한(순수 함수, 근거 조항, 원문에 없는 것은 "앱의 해석"), 과제 폴더 패널·`/deadlines`, 하루 일 "기한 알림" 14·7·1·0일 전. pytest +96, vitest +6, e2e +2 | ADR 0096, `docs/status.d/feat-deadlines.md` |
| B4 예상 성과 (#236) | 과제 글에서 특허명·논문명 후보(안) 갈래마다 0~5개 + 비슷한 기존 건 1~3건·차이점, 같은 내용 제외, "확인된 유사 건 없음", 고른 것만 연구계획서 기대효과·성과확산 칸에. 과제 폴더·② 결과 아래·연구계획서 화면. pytest +55, vitest +11, e2e 2 | ADR 0097, `docs/status.d/feat-outcomes.md` |
| B5 오류·건의 (#223) | 모든 화면 [오류·건의]·메뉴 → 내용·화면 이름·번호를 가린 경로·계정 종류·시각·앱 버전만 저장(`data/feedback/reports/`), 관리자 탭·관리자 알림 메일. pytest +69, vitest +19, e2e +6 | ADR 0098, `docs/status.d/feat-feedback.md` |
| B6 문서 다듬기 (#230·#235) | 직접 쓴 제안서 HWPX → 별지 제2호 항목으로 옮겨 빠진 항목·근거 부족·형식 문제 표시 → 문제 항목만 AI 보완 초안 → 항목별 받아들이기·원문 유지·직접 고치기 → 한글 파일. 공용 규칙 `invented_claims`(조사 붙은 한글 수사 보완 #235). pytest +53, vitest +4, e2e +2 | ADR 0099, `docs/status.d/feat-refine.md` |
| B7 연구동향보고서 (#224) | 주제 한 줄 → 요청할 때만 실시간 검색 + 저장 자료(관련도 하한 그대로) → 요약·국내외 동향·특허·사내 과제·시사점·출처 목록, 출처 없는 문장·검색 집합 밖 출처·지어낸 수치 버림, 화면 + 한글 파일. pytest +80, vitest +11, e2e +2 | ADR 0100, `docs/status.d/feat-trend-report.md` |
| B8 사용 실적 (#228) | 관리자 탭 "사용 실적" — 기간별 사용자 수·문서 종류별·기능별 건수·오류·건의 건수, 새 기록 없이 저장된 것에서 건수만, 시험 계정 제외(`rra auth staff mark-test-owner --run`). pytest +75, vitest +10, e2e +3 | ADR 0101, `docs/status.d/feat-usage-stats.md` |
| B 백업 (#232) | `rra db backup` 사본 옆 `<stem>.feedback.tar.gz`·`<stem>.deadlines.tar.gz`, `rra db restore` 가 되살린다. pytest +29 | ADR 0102, `docs/status.d/chore-backup-feature-data.md` |
| B 배포 (12-21 00:57 a6dfbcf, 04:19 08d9017) | B1·B3·B5·B7·B8·틀 보강·백업 묶음 → B2·B4·B6·지어낸 주장 보완. 배포 뒤 각 기능 한 건씩 만들고 한글 파일 200, 오류 로그 0건 | `docs/history/deploys/2026-12-21-0057.md`·`2026-12-21-0419.md` |
| C1 공유와 의견 (#239) | 작업 문서를 사번 계정 사용자에게 '보기만'·'의견 쓰기'로 공유(사번은 HMAC 소유자 키로만, 화면엔 "직원 n"), 항목별 의견·해결, 알림 3종, 받은 사람은 지금 버전 본문·한글 파일만, 공용 계정 제외. `data/shares/`. pytest +120, vitest +17, e2e 2 | ADR 0103, `docs/status.d/feat-shares.md` |
| C2 특허 문서 (#242) | 과제를 골라 요청할 때만 특허 검색 → 선행기술 조사서 → 직무발명 신고서 초안(항목 정리본, 발명자·기여도 빈칸) → 명세서·청구항 초안 + 도면 부호·용어 일치 점검. 모든 화면·한글 파일 첫 줄 "변리사 검토용 초안 — 출원 서류로 바로 쓰지 마십시오". pytest +124, vitest +7, e2e +1 | ADR 0104, `docs/status.d/feat-patents.md` |
| C3 보고회 발표자료 (#241) | 과제 폴더의 문서에서만 슬라이드 목록 → PPTX(python-pptx). 착수보고회는 세칙 제27조 제1항 항목 순서, 중간·최종은 "규정에 정한 순서 없음 — 앱의 구성". 발표자 칸 빈칸, 사람 고치기의 새 수치 거절. pytest +34, vitest 7, e2e 2 | ADR 0105, `docs/status.d/feat-slides.md` |
| C4 성과 홍보문 (#240) | 완료 과제의 공시용 요약문 하나 → 보도자료(문의처 빈칸)·사내 소식·영상 대본 초안, 요약문에 없는 성과·수치 금지, 맨 위 "초안 — 홍보 담당 확인 전 배포하지 마십시오". pytest +125, vitest +9, e2e 2 | ADR 0106, `docs/status.d/feat-promo.md` |
| C 통합 (#243) | openapi·웹 타입, CLAUDE.md 단락, 백업 묶음 `shares`, import-linter 계약 2건 더해 15건 | #243 |
| C 배포 (12-21 07:05, 53e8078) | 배포 전 운영 `.venv` 에 python-pptx 1.0.2·XlsxWriter 3.3.7 설치·백업(새 묶음 `shares`). 배포 뒤 발표자료 PPTX·특허 문서 3종 한글 파일·홍보문 후보·공유(시험 사번 둘) 확인, 오류 로그 0건 | `docs/history/deploys/2026-12-21-0705.md` |
| D 문서 최신화 (이 PR) | 조각 모으기(연표 §11·§12, 이 §7), architecture §4.35~§4.47·§1 계약 15건, 운영 문서(`deploy/README.md`·`docs/pilot-guide.md` §6), 작성 가이드(`docs/pilot-guide.md` §2·화면 `features/guide/content.tsx`) 새 메뉴·기능 사용법, 라이선스(python-pptx·XlsxWriter), 문서 목록 | `docs/final-docs-inventory.md` |

**검사 (main 53e8078, 2026-12-21, 이 PR 에서 직접 셈)**: `.venv/bin/python -m pytest -q -n auto` → 5,440 passed·25 skipped, `lint-imports` → Contracts: 15 kept, 0 broken, `npx vitest run` → 709 passed(87 files), `npx playwright test --list` → Total: 123 tests in 49 files(e2e 는 목록만 셈 — 이 PR 에서 돌린 것은 가이드 화면 spec 뿐).
