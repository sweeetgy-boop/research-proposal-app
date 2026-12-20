# feat/usage-stats (2026-12-20, ADR 0101) 전달 사항

## 전달한 것
- **사용 실적** `GET /v1/admin/usage?since&until&group=day|week|month&include_test`(관리자 토큰만, AI 없음) — 사용자 수(전체·직원·공용 계정·관리자),
  새 제안서·마무리, 문서 종류별 작성 건수, 기능별 사용 건수, 오류·건의 `{bug, idea}`, 기간별 `[{start, end, users, proposals, documents}]`. 건수뿐.
- 새 기록 없음 — run 저장소(제안서·작업 문서·과제)·`data/feedback/similar_choices.jsonl`(읽기만)·오류·건의 기능의 `count`.
- 시험 계정 제외 — `FileAuthStore.is_test_owner(소유자 키)`(공개 메서드 하나 추가) → `adapters/usage.AuthTrialAccounts`.
- **웹** `features/usage` — 관리자 탭 "사용 실적"(order 20). 스위치 `config/usage.yaml enabled`, 과제 폴더가 꺼져도 산다(`NEEDS_PROJECTS = False`).

## 남은 것
- 고친 날은 마지막 저장 날만 센다(버전 파일 시각은 읽지 않는다). 오류·건의 건수는 시험 계정을 가리지 못한다.
- 가짜 모드는 선택 기록을 읽지 않아 "유사과제 확인"이 빈칸.
