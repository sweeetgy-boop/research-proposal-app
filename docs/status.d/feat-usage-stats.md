# feat/usage-stats (2026-12-20, ADR 0101) 전달 사항

## 전달한 것
- **사용 실적** `GET /v1/admin/usage?since&until&group=day|week|month&include_test`(관리자 토큰만, AI 없음) — 사용자 수(전체·직원·공용 계정·관리자),
  새 제안서·마무리, 문서 종류별 작성 건수, 기능별 사용 건수, 오류·건의 `{bug, idea}`, 기간별 `[{start, end, users, proposals, documents}]`. 건수뿐.
- 새 기록 없음 — run 저장소(제안서·작업 문서·과제)·`data/feedback/similar_choices.jsonl`(읽기만)·오류·건의 기능의 `count`.
- 시험 계정 제외 — `FileAuthStore.is_test_owner(소유자 키)` → `adapters/usage.AuthTrialAccounts`. 시험 표시된 사번을 지우면 가명을
  `auth/retired_test_owners.json` 에 남겨 계속 뺀다(일반 계정으로 다시 등록하면 뺀다). 그 전에 지운 시험 계정은
  `rra auth staff mark-test-owner --run <제안서 번호>`(출력은 결과 낱말만) — **배포 때 운영에서 알고 있는 확인용 제안서에 쓴다.**
- **웹** `features/usage` — 관리자 탭 "사용 실적"(order 20). 스위치 `config/usage.yaml enabled`, 과제 폴더가 꺼져도 산다(`NEEDS_PROJECTS = False`).

## 남은 것
- 사용자 수는 제안서 만든·마무리 시각과 작업 문서 버전 저장 시각만 쓴다(마지막 저장 시각은 앱이 고쳐 쓸 수 있어 안 쓴다 — 덜 셈).
- 꺼졌거나 아직 없는 기능의 칸은 빈칸. 오류·건의 건수는 시험 계정을 가리지 못한다.
- 가짜 모드는 선택 기록을 읽지 않아 "유사과제 확인"이 빈칸.
