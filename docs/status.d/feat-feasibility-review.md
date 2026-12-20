# feat/feasibility-review (2026-12-20, ADR 0094) 전달 사항

## 전달한 것
- **제안서 검토 = 타당성 검토서** 메뉴 "제안서 검토"(사번 계정만). 앱에서 만든 제안서를 고르거나 한글 파일(HWPX)을 올리면
  수행기준 별지 제2호서식 칸을 채운 검토서 문서(`feasibility_review`)가 과제 폴더에 생긴다. 화면: 참고 제안 등급(범례·사유 옮기기),
  세칙 제13조② 필수 기재사항, 세칙 제14조① 4개 기준 표, 중복성 표(유사과제 엔진 결과 그대로), AI 의견, 서식 칸 고치기([저장] 때만)·
  한글 파일. 한글 파일의 확정 등급·사유·기타의견·검토자 칸은 비운다.
- **제출 전 자가 점검** 과제 폴더 단추(제안서가 있는 과제·사번 계정만) → 같은 검토에서 등급·사유를 뺀 문서(`self_check`). 서버
  응답에도 등급 키가 없다. 공용 계정에 열려면 `config/feasibility.yaml self_check_staff_only: false`.
- **공용 입구** `usecases/proposal_values.ProposalValues`(앱 제안서 → 별지 제2호 항목 값), `usecases/read_proposal_hwpx.ReadProposalHwpx`
  + `ports/proposal_reader` + `adapters/parsing/proposal_hwpx`(등록된 `hwpx` 격리 파서 + 도메인 `from_lines`). B2·B6 은 각자
  조립 확장에서 `ProposalValues(parts.runs, parts.forms["bylaw_annex02"])`·`ReadProposalHwpx(SandboxProposalReader(spec,
  default_limits(n)), max_bytes=n)` 로 만든다. 초안이 없으면 `ProposalNotReady`(409).
- 검토 보완(#225 검토): 초안 전 제안서 409, 자가 점검은 등급을 묻지 않는 지시문 + 등급 문장 거르기, '중복 여부' 기준은 엔진
  결과로만, 양식 안내 글 거르기(빈 양식 → 422·AI 없음), 다시 검토할 때 사람이 고친 칸 유지, `/ai/*` 취소(499)·화면 경과 초.
- REST `/v1/feasibility`(GET 목록)·`/files`·`/ai/review`·`/ai/self-check`. 본문·저장·한글 파일은 공용 `/v1/docs/{id}`.

## 시험
- pytest +97, vitest +9, e2e +3(`e2e/feasibility.spec.ts`, 390·360px·HWPX 올리기).

## 메인에 넘긴 것
- 웹 기존 시험 3건이 메뉴 목록을 정확히 견준다 — `app/registry.test.ts` 2건, `components/frame/frame.test.tsx` 1건(PR 본문에 고칠 조각).
- `docs/openapi.json`·`web/src/api/schema.d.ts` 재생성(새 경로 4개).

## 남은 것
- 전략방향·전략과제 이름은 앱 제안서에서 옮기지 않는다(공용 입구의 두 칸은 빈칸).
- 검토서의 중복성 표는 검토할 때 ② 판정을 다시 돌린 결과 — 제안자가 ② 에서 본 표와 다를 수 있다. 올린 파일은 글줄·제목으로만 읽는다(표 칸 위치는 보지 않음).
- 원본 양식을 채운 한글 파일을 한/글로 직접 열어 본 적은 없다.
