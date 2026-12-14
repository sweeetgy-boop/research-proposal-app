# fix/overlap-ack-flow (2026-12-14) 전달 사항

## 전달한 것
- **② [다음] 전 확인** `web/src/routes/Precheck.tsx goNext` → `checkGate`(`POST /v1/precheck/choices`, 생성 요청과 같은 판정) →
  겹치는 과제 상자(제목·구분 + 확인란). 규칙 `features/precheck/model`: `overlapRows`·`ackCovers`·`ackState`.
- **확인 유지** `IdeaState.ackIds`·`gateAlerts`·`clarifyDraft`(sessionStorage). 생성 요청 `acknowledged = ackState(idea).send`.
- **409 안내** 서버 `entrypoints/api/problem_text`(`OverlapUnconfirmed`, `code=overlap_unconfirmed`) → ③ 안내 상자 + [유사과제 확인 단계로].
- **오류 문구 정리** `problem_text.plain_detail`(REST 응답 한 곳), 웹 `ProblemBanner.problemTitle`(상태 번호·"상태 충돌" 없음).
- 서버 차단 규칙·판정 기준은 그대로 (ADR 0075).

## 남은 것
- 과제안을 고른 뒤의 입력은 AI 판정 없이 규칙 기준으로만 본다 — 생성 때도 AI 판정을 돌릴지는 소유자 결정.
- 추천 과제안을 보여 주기 전에 같은 판정을 돌려 표시·제외하는 일은 다음 PR.
