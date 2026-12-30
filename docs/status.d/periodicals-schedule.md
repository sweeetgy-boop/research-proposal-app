# feat/periodicals-schedule (2026-12-31, ADR 0147) 전달 사항

## 전달한 것
- 정기 보고서의 예약 실행: 차례 규칙, `rra periodicals run-due`, `deploy/launchd/com.rra.periodical.plist`, `GET /v1/periodicals/schedule`·`PUT /v1/periodicals/notify`, 정해진 글의 알림. 스위치는 모두 꺼짐, launchd 에 등록하지 않음.
- import-linter 계약 1건 추가, 규칙 계약에 새 모듈 추가.

## 남은 것
- 월간 글쓰기(P6)가 합쳐지기 전에는 월간 예약이 글 쓰는 걸음에서 실패로 끝난다.
- 진짜 자료원은 자료원 PR 이 합쳐져야 있다. 실제 메일·launchd·AI 로 확인한 적은 없다.

## 병합 뒤 메인이 할 일
- `docs/openapi.json`·`web/src/api/schema.d.ts` 다시 만들기, `CLAUDE.md`·`docs/status.md`·`pending.md`.
- 등록과 스위치는 소유자 승인 뒤 `deploy/README.md` §2 "정기 보고서 예약" 순서로.
