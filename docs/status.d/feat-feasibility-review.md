# feat/feasibility-review (2026-12-20, ADR 0094) 전달 사항

## 전달한 것
- **제안서 검토 = 타당성 검토서** 메뉴 "제안서 검토"(사번 계정만). 앱에서 만든 제안서를 고르거나 한글 파일(HWPX)을 올리면
  수행기준 별지 제2호서식 칸을 채운 검토서 문서(`feasibility_review`)가 과제 폴더에 생긴다. 화면: 참고 제안 등급(범례·사유 옮기기),
  세칙 제13조② 필수 기재사항, 세칙 제14조① 4개 기준 표, 중복성 표(유사과제 엔진 결과 그대로), AI 의견, 서식 칸 고치기([저장] 때만)·
  한글 파일. 한글 파일의 확정 등급·사유·기타의견·검토자 칸은 비운다.
- **제출 전 자가 점검** 과제 폴더 단추(제안서가 있는 과제·사번 계정만) → 같은 검토에서 등급·사유를 뺀 문서(`self_check`). 서버
  응답에도 등급 키가 없다. 공용 계정에 열려면 `config/feasibility.yaml self_check_staff_only: false`.
- **공용 입구** `usecases/proposal_values.ProposalValues`(앱 제안서 → 별지 제2호 항목 값), `usecases/read_proposal_hwpx.ReadProposalHwpx`
  + `ports/proposal_reader` + `adapters/parsing/proposal_hwpx`(등록된 `hwpx` 격리 파서 + 도메인 `from_lines`). 조립된 것은
  `ctx.services["feasibility"].proposal_values`·`.read_hwpx`.
- REST `/v1/feasibility`(GET 목록)·`/files`·`/ai/review`·`/ai/self-check`. 본문·저장·한글 파일은 공용 `/v1/docs/{id}`.

## 시험
- pytest +66(도메인 36, 유스케이스 9, HWPX 읽기 8 — 실제 격리 자식, REST 13), vitest +7, e2e +2(`e2e/feasibility.spec.ts`).

## 메인에 넘긴 것
- 웹 기존 시험 3건이 메뉴 목록을 정확히 견준다 — `app/registry.test.ts` 2건, `components/frame/frame.test.tsx` 1건(PR 본문에 고칠 조각).
- `docs/openapi.json`·`web/src/api/schema.d.ts` 재생성(새 경로 4개).

## 남은 것
- 전략방향·전략과제 이름은 옮기지 않는다. 올린 파일은 글줄·제목으로만 읽는다(표 칸 위치는 보지 않음).
- 원본 양식을 채운 한글 파일을 한/글로 직접 열어 본 적은 없다.
