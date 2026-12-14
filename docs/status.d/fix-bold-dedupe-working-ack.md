# fix/bold-dedupe-working-ack (2026-12-14) 전달 사항

## 전달한 것
- **굵은 글씨 한 번만** `domain/rules/emphasis.shown_all`(문서 순서, 같은 구절·품는 구절 제외) — views·HWPX·생성 마무리 공통.
- **임시 저장** `versions.working_changes_nothing` + `RunManager.save_working`(같은 글이면 사본 없음), 상태 응답 `flow.has_working`
  실제 값, ⑤ `FinalReview` 의 [저장하고 검토 요청]·[버리고 검토 요청], ④ 는 되돌리면 사본 삭제.
- **겹치는 과제 상자** `IdeaState.gateSig` + `model.currentGate` — 같은 입력이면 계속 보이고 확인 뒤에는 확인 완료 상태.
- **404 → 200 null** `GET …/draft/working`·`…/outline`.
- **시험** 가짜 모드 run 기록이 `check_manifest` 를 지난다, 양식 채움 방식 전체 흐름(`test_form_fill_flow_api.py`).

## 남은 것
- ⑤·⑥ 화면은 본문을 보이지 않아 굵은 글씨가 없다(누락 아님).
- ⑥ 최종 마무리의 "임시 편집" 안내는 문구만 있다(단추 없음 — ⑤ 에서 처리).
