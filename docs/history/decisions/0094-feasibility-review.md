# ADR 0094 — 제안서 검토 = 연구과제 타당성 검토서와 제출 전 자가 점검 (2026-12-20, feat/feasibility-review)

## 맥락
접수된 연구과제 제안은 수행부서장이 수행기준 별지 제2호서식 「연구과제 타당성 검토 서식」(`standard_annex02`, 근거 수행기준
제11조)으로 검토해 A·B·C 등급과 사유를 회신한다. 앱은 제안서를 만들 줄은 알지만 그것을 검토서 양식으로 옮기지 못했다.
소유자 요구(완료 기준):

- 별지 제2호서식 그대로 채울 것 — 과제개요(검토배경·연구목적), 제안내용(제안부서·제안사유), 연구타당성 검토(선행연구·중복성,
  연구필요성), 연구개발비 소요 검토, 검토결과 A·B·C 와 사유.
- **중복성은 유사과제 엔진 결과를 그대로**(새 판정을 만들지 않는다).
- **등급은 "참고 제안"으로만** 보이고 확정 칸은 비울 것(서식의 blank — 한글 파일의 등급 확정 칸은 늘 빈칸).
- 세칙 제14조① 4개 기준(제안범위의 적정성·추진하였거나 추진 중인 과제와의 중복 여부·연구수행 방법의 적정성·연구결과물을
  반영한 실용화 추진 여부)을 별도 표로.
- 사번 계정만. 입력은 앱에서 만든 제안서 또는 HWPX 파일, 출력은 화면 + HWPX(양식 원본을 채우는 방식).
- 같은 기능을 과제 폴더의 [제출 전 자가 점검]으로 — 등급 칸은 빼고, 세칙 제13조② 필수 기재사항(연구방법·연구내용·연구의
  필요성·활용계획·기대효과·필요한 예산) 누락을 표시.

뒤에 오는 B2(연구계획서)·B6(문서 다듬기)도 "제안서를 서식 항목으로 읽는" 일을 한다 — 이 기능이 그 입구를 만든다.

## 선택지
**중복성의 출처**
1. 제안서 run 의 스냅샷(`RetrievalSnapshot.overlap`, 생성 때의 규칙 판정) — 생성 때 제안자 선택으로 [관련 없음] 행이 이미
   빠져 있고(`rows_for_writing`), ② 의 재순위·AI 같음 판정이 없다. 엔진 결과를 "그대로" 쓰는 것이 아니다.
2. **유사과제 엔진(`PrecheckOverlap`)을 REST ② 와 같은 조립으로 다시 돌린다** — `build_precheck(judge=True)` +
   `apply_overlap_switches`, 앱 제안서는 그 제안서의 ② 입력(`request.json`) 그대로, [유사함] 은 `usecases/similar_rows`
   (제안자 선택, 없으면 AI 판정 기본 선택). 행을 더하거나 빼거나 순서를 바꾸지 않는다. 검색은 보는 사람의 저장소
   (`parts.repository(principal)`). AI 호출(핵심어·같음 판정)이 더 들지만 검토서는 사번 계정만 쓰는 한 번의 문서다.

**사유 칸**
1. AI 의 등급 사유를 서식 "사유" 칸에 넣는다 — 등급 칸이 빈 채 사유만 적힌 한글 파일은 등급을 정한 것처럼 읽힌다.
2. **사유·기타의견 칸도 비워 두고**, 화면의 참고 제안 옆 [참고 사유를 사유 칸에 옮기기]로 검토자가 옮긴다(옮긴 뒤 [저장]).

**올린 HWPX 를 어디에 두는가**
1. 새 문서 종류(올린 원문) — 문서 종류 목록(`DocKind`)은 공용 파일이다.
2. **올리면 곧바로 검토서 문서(검토 전)를 하나 만든다** — 읽은 항목(`content.upload`)·원문(`files/proposal.hwpx`)을 두고,
   `POST /v1/feasibility/ai/review {upload_doc_id}` 가 같은 문서에 검토 내용을 채운다(새 버전). 올리기는 AI 를 부르지 않는다
   (`/files` 는 일반 요청, 공용 계정 상한에 세지 않는다 — 공용 계정은 어차피 403).

**HWPX 글 읽기**
1. 새 격리 파서(표 구조까지) — 샌드박스 파서 등록부(`_worker.PARSERS`)를 고쳐야 한다.
2. **등록된 `hwpx` 파서(글줄)를 그대로 쓰고, 글줄 → 항목 옮기기는 도메인 순수 함수**(`proposal_values.from_lines`). 등록부를
   고치지 않았다. 표 칸의 글도 글줄로 나오므로 제목·번호로 찾기에 충분하다.

## 결정
### 공용 입구 (B2·B6 이 그대로 쓴다)
- 모델 `domain/models/proposal_values.ParsedProposal{origin: run|upload, values, not_found, title, run_id, version, line_count,
  truncated}` — `values` 는 `config/forms/bylaw_annex02.yaml` 의 항목 key, `domain/rules/forms.normalize` 모양.
- 앱 제안서: `application/usecases/proposal_values.ProposalValues(runs, spec)` → `await pv(owner, run_id)` (지금 버전의 섹션
  문장·**확정한** 선택·예산·제안부서. 개인정보·제안일자는 run 에 없어 빈칸, **전략방향·전략과제도 빈칸**) /
  `await pv.request(owner, run_id)`(② 입력). 규칙 `domain/rules/proposal_values.from_draft`. **초안이 없으면
  `ProposalNotReady`**(`application/usecases/proposal_values`) — 상태가 `DRAFT_READY`(drafted·draft_reviewing·editing·
  final_reviewing·final_reviewed·finalized) 밖이거나 본문 항목(여러 문장 칸 — 제목·제안부서·개인정보 제외, `has_body`)이
  하나도 없을 때. REST 는 409 "제안서 초안이 아직 없습니다".
- 올린 HWPX: 포트 `application/ports/proposal_reader.ProposalReaderPort.read(data: bytes) -> ParsedProposal`(async),
  실패는 `ProposalUnreadable(code)`(`empty|not_hwpx|too_large|unsafe|unreadable`). 입구
  `application/usecases/read_proposal_hwpx.ReadProposalHwpx(reader, max_bytes)` — 크기·zip 머리를 자식 프로세스 전에 본다.
  어댑터 `adapters/parsing/proposal_hwpx.SandboxProposalReader(spec)` — 이름 없는 임시 파일의 fd 를 `_sandbox.run_parser(fd,
  "hwpx")` 에 넘긴다(보안 B: 최소 환경·시간 30초·메모리 512 MB·zip 항목 500·압축비 100·defusedxml). 규칙
  `proposal_values.from_lines` — 항목 **제목**(번호가 붙어도 됨, 순서 무관)으로 칸을 찾고 다음 제목까지를 그 항목의 글로,
  제목을 못 찾은 항목은 빈칸 + `not_found`(같은 제목이 두 번이면 처음 것만). 성명·직급·연락처·날인·제안일자는 읽지 않는다.
  양식 예시 글자("00", "- 00")와 양식에 인쇄된 안내 글(`GUIDE_PHRASES` — "구체적으로 작성(필요시 별지 추가)" 따위)은 빈칸.
  빈 양식은 본문이 없어(`has_body` false) 올리기가 422 로 끝난다 — 문서를 만들지 않고 AI 도 부르지 않는다.
- **B2·B6 은 각자 조립 확장(`compose_ext/<기능>.py`)에서 직접 만든다**(feasibility 스위치와 무관하게 —
  `ctx.services["feasibility"]` 에 기대지 않는다):
  `ProposalValues(parts.runs, parts.forms["bylaw_annex02"])`,
  `ReadProposalHwpx(SandboxProposalReader(spec, default_limits(n)), max_bytes=n)`.

### 검토서·자가 점검
- 규칙 `domain/rules/feasibility.py`: `required_checks`(제13조② 여섯 사항 — 늘 6줄, `기대효과` 는 세 칸 모두, 나머지는 하나라도),
  `overlap_rows`(엔진 결과 → 표, 그대로), `overlap_lines`(선행연구 칸 글 — 건수는 앱이 셈), `parse_ai`(아래), `criteria_table`
  (제14조① — 늘 4줄, AI 판단이 없으면 "판단 보류"), `form_values`(서식 칸), `self_check_view`(**등급·사유를 뺀 것** — 자가 점검
  모델 `SelfCheck` 에는 그 칸이 아예 없고, 글 칸의 등급 문장도 버린다), `overlap_criterion`('중복 여부' 2호 — 아래),
  `mentions_grade`(등급을 가리키는 글 — "B등급", "등급은 A", "A·B·C 중", "참고 등급"), `keep_human_edits`(다시 검토할 때
  사람이 고친 칸 남기기).
- **'중복 여부'(제14조① 2호)는 늘 엔진 결과로만**: 확인 필요(차단) 행이 있으면 "확인 필요", [유사함] 행만 있으면 "일부 겹침",
  없으면 "확인된 유사 과제 없음" + 건수, 근거는 표의 행. 검색을 못 했으면 판단 보류. AI 가 이 행을 써도 받지 않는다
  (프롬프트에서도 묻지 않는다). 나머지 세 기준(1·3·4호)만 AI 참고 판단(met·partly·not_met·unknown).
- AI(`parts.ask("feasibility")`, 프롬프트 `adapters/llm/prompts/feasibility.md`): 연구필요성 검토·연구개발비 소요 검토 의견·
  4개 기준 참고 판단·참고 등급·보완 권고를 **제안서 본문과 중복성 표만** 근거로. JSON 만 파싱. 의견마다 근거 항목 key·중복성
  행 번호(S1 … — 내부 문서 번호는 보내지 않는다)를 받아, 서식에 없는 key·빈 항목만 가리키는 의견·표에 없는 행·지어낸 수치
  (`numbers.unsupported_numbers`, 허용 글 = 제안서 전체 + 행 제목)·내부 번호가 섞인 문장은 버린다(버린 수는 안내). 예산이 없으면
  연구개발비 의견은 모두 버리고 칸은 빈칸 + "제안서에 금액이 없습니다". 제목·제안부서만 가리키는 의견(등급 사유 포함)은 근거가
  없는 것으로 버린다. **등급 문장은 등급 사유 밖의 모든 글 칸(연구필요성·연구개발비·보완 권고·기준 근거)에서 버린다** — 등급은
  참고 등급 카드에만. AI 가 실패하면 규칙으로 채울 수 있는 것(과제개요·제안내용 옮기기, 중복성 표·'중복 여부' 기준, 필수 누락)만
  채우고 사유를 보인다. 본문 항목이 없으면 AI 를 부르지 않는다.
- **자가 점검은 등급을 묻지 않는 별도 지시문**(`prompts/feasibility_self_check.md`)으로 부르고 응답의 등급 칸은 읽지 않는다
  (`parse_ai(want_grade=False)`). 그 위에 `self_check_view` 가 등급 문장을 한 번 더 거른다.
- 서식 칸(`form_values`): 과제명·연구목적·제안부서·제안사유는 서식 등록의 `inherits` 로 옮기고, 검토배경은 규칙 문장(제안부서·
  과제명 — 수행기준 제11조), 선행연구(중복성검토)는 엔진 결과, 연구필요성·연구개발비는 AI 의견. **등급(blank)·사유·기타의견·
  검토자·검토일·연락처는 빈칸.**
- 작업 문서(`application/usecases/feasibility_docs.FeasibilityDesk`): 검토서 = 종류 `feasibility_review`·서식
  `standard_annex02`·내용 `{values, review, source[, upload]}`, 자가 점검 = 종류 `self_check`·서식 없음·내용 `{check, source}`.
  앱 제안서의 검토서·자가 점검은 그 제안서의 과제(`ensure_project_for_run`)에 단다(검토서는 `project_id` 로 바꿀 수 있다 —
  관리자가 다른 사람의 과제를 주면 422). 내용의 `generated` 는 앱이 채운 칸 값 — 올린 제안서를 다시 검토할 때 그와 달라진 칸
  (사람이 고친 칸)과 검토자 칸(검토자·검토일·연락처·사유·기타의견)은 남기고 앱 칸만 새로 채운다. 올린 문서를 다시 검토할 때
  `project_id` 가 그 문서의 과제와 다르면 422(과제는 올릴 때 정한다).

### REST (`entrypoints/api/ext/feasibility.py`, 접두어 `/v1/feasibility`)
| 경로 | 권한 | 하는 일 |
|---|---|---|
| `POST /v1/feasibility/files[?project_id]` | 사번·관리자 | HWPX 본문(20 MB) → 검토서 문서(검토 전) + 읽은 항목 미리보기 `{doc, found[], not_found[], truncated}` |
| `POST /v1/feasibility/ai/review` | 사번·관리자 | `{run_id}` 또는 `{upload_doc_id}` (+ `project_id`) → `{doc, review}` |
| `POST /v1/feasibility/ai/self-check` | 사번·관리자(`self_check_staff_only`) | `{run_id}` → `{doc, check}` — 등급 키가 응답 어디에도 없다 |
| `GET /v1/feasibility` | 사번·관리자 | 내 검토서·자가 점검 목록 |

본문·저장·한글 파일은 공용 `/v1/docs/{id}`·`PUT`(base_version)·`/hwpx`. 남의 제안서·문서·과제는 404, 공용 계정 403,
스위치 off 는 접두어 아래 전부 404. 올리기 실패 문구는 코드별 한국어(내부 이름 없음). `/ai/review`·`/ai/self-check` 는
`cancel_on_disconnect` — 화면의 [취소](fetch abort)로 연결이 끊기면 작업을 멈추고 499(ADR 0038). 웹은 `useAiCall`·`AiWaiting`
("응답 기다리는 중 · 경과 n초 [취소]").

### 공용 문서 경로의 저장 규칙 (`ctx.add_doc_guard`, 메인 #227)
`entrypoints/api/ext/feasibility.py` 의 `DOC_KINDS = ("feasibility_review", "self_check")` + 종류마다 규칙
(`domain/rules/feasibility.guard_review`·`guard_self_check`, 부작용 없는 동기 함수, 거절은 `GuardRejected`):
- 공용 `POST /v1/projects/{id}/docs` 로 두 종류를 **만들 수 없다**(이 기능의 `/ai/…` 경로로만).
- 검토서 `PUT /v1/docs/{id}`: 사람이 바꿀 수 있는 것은 서식 칸 값(`values`)뿐 — `normalize` 를 거쳐 확정 등급(blank)은 늘
  빈칸. 참고 등급·4개 기준 표·중복성 표·`generated`·`upload`·`source` 는 지금 문서의 값을 그대로 둔다(웹 화면의 저장도 같은 길).
- 자가 점검 `PUT`: 등급 키가 어디든 있으면 거절, 그 밖의 변경도 받지 않는다(화면이 고치는 칸이 없다).
- 기능이 꺼져 있으면 공용 경로로 두 종류를 만들거나 고칠 수 없다(422).

### 웹 (`web/src/features/feasibility/`)
메뉴 자리 `review` "제안서 검토"(`staffOnly`), `/feasibility`(앱 제안서 고르기·한글 파일 올리기·목록), `/feasibility/:docId`
(검토서: 참고 제안 등급 카드·범례·[참고 사유를 사유 칸에 옮기기], 필수 기재사항, 4개 기준 표, 중복성 표(제목·자료원 — `DocRef`),
AI 의견, 서식 칸 고치기 — **[저장] 때만 저장**·한글 파일 내려받기 / 자가 점검: 같은 조각에서 등급 카드·서식 칸 없음),
`/feasibility/self-check?project&run`(과제 폴더 단추 [제출 전 자가 점검]이 연다). 과제 폴더 단추 둘(제안서가 있는 과제·
사번 계정만): [제출 전 자가 점검]·[타당성 검토서 만들기]. 문서 종류 두 개의 여는 주소.

### 스위치·되돌리기
`config/feasibility.yaml`: `enabled`, `self_check_staff_only`(true), `max_upload_bytes`(20 MB), `max_item_chars`(3000),
`max_overlap_rows`(10, AI 에 보내는 행 — 표는 다 보인다), `max_opinions`(6), `max_tokens`(4000). 끄면 경로 404·메뉴와 과제
폴더 단추가 숨고, 이미 만든 문서는 과제 폴더에 그대로 남는다(종류 이름은 서버가 준다). 저장 위치는 과제 폴더의 작업 문서
(`runs/<소유자>/_docs/<id>/…`, ADR 0092) — 따로 지울 것이 없다.

## 결과
- 한글 파일: 원본 양식(`data/templates/standard_annex02_original.hwpx`)이 있으면 그 칸만 채운다 — `□ 검토결과 : ( A / B / C )`
  줄은 손대지 않는다. 없으면 정리본(확정 등급 행은 빈칸). 시험은 같은 짜임의 가짜 원본으로 본다.
- 자가 점검 응답·저장에는 등급 키가 없다(시험이 응답 전체를 훑는다).
- **검토서의 중복성 표는 검토할 때 ② 판정을 다시 돌린 결과다** — 그 사이 수집 자료·AI 같음 판정이 바뀌었으면 제안자가 ② 에서
  본 표와 다를 수 있다([유사함] 표시는 제안자가 ② 에서 고른 선택을 그대로 쓴다).
- 기존 시험 3건(웹 `app/registry.test.ts` 2건·`components/frame/frame.test.tsx` 1건)이 메뉴 목록을 정확히 견주어 이 기능의
  메뉴 때문에 실패한다 — 틀의 시험이라 고치지 않고 메인에 넘긴다.

## 남긴 것
- 전략방향·전략과제의 이름(전략체계 목록)은 앱 제안서에서 옮기지 않는다 — 공용 입구의 그 두 칸은 늘 빈칸이다(확정 id → 이름
  변환은 렌더러에만 있다). 올린 파일은 그 칸 글을 읽는다.
- 올린 파일의 표 구조(칸 위치)는 읽지 않는다 — 글줄과 제목으로만. 제목이 양식과 크게 다르면 `not_found` 로 남는다.
- 검토서의 다른 사람 공유·검토자 서명은 없다(C1 공유가 들어오면 `add_doc_access` 로).
- 원본 양식으로 채운 한글 파일을 한/글로 직접 열어 본 적은 없다(시험은 defusedxml 재파싱과 칸 글자 대조).

## 덧붙임 (2026-12-21, fix/proposal-values-choice) — 값 꼴이 맞지 않는 칸은 그 칸만 빈칸 + 확인 필요
올린 HWPX 에서 하나만 고르는 칸(과제유형)에 표시가 둘 이상이면 `forms.normalize` 가 `FormValueError` 를 내고 그것이
`ProposalUnreadable` 로 바뀌지 않아 `POST /v1/feasibility/files` 가 500 이 날 수 있었다. 이제 파일 전체를 거절하지 않고
`domain/rules/proposal_values.normalize_lenient` 가 **그 칸만 빈칸**으로 두고 `ParsedProposal.unclear`({항목 key: 사유 코드} —
`multiple_marks` 하나만 고르는 칸에 표시가 둘 이상 / `no_mark` 선택 칸 글은 있는데 알아볼 표시가 없음(괄호가 없거나 모르는
선택지에 표시 — 선택지 괄호가 모두 빈 빈 양식은 그냥 빈칸) / `bad_value` 그 밖의 값 꼴 오류, 화면 문구 `UNCLEAR_LABELS`)에 적는다.
코드는 저장용이고 화면 글에는 나가지 않는다(시험이 응답 전체를 본다).
`not_found`(제목을 못 찾음)와 겹치지 않는다. 올린 파일은 `read_lines(spec, lines) -> LinesRead(values, not_found, unclear)`
(종전 `from_lines` 는 (values, not_found) 그대로 — 예외 없이 빈칸), 앱 제안서는 `read_draft(...) -> (values, unclear)`
(`from_draft` 는 values 그대로)로 같은 규칙을 쓰고 `ProposalValues` 도 `unclear` 를 채운다. 올리기 응답에
`unclear: [{key, title, reason}]`, 검토서 안내에 "확인 필요 — 과제유형: 표시가 둘 이상이라 비웠습니다",
화면 읽은 항목 미리보기에 "확인 필요: …" 줄.
