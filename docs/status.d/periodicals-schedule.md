# feat/periodicals-schedule (2026-12-31, ADR 0147) 전달 사항

## 전달한 것
- 정기 보고서의 예약 실행: 차례 규칙, `rra periodicals run-due`, `deploy/launchd/com.rra.periodical.plist`, `GET /v1/periodicals/schedule`·`PUT /v1/periodicals/notify`, 정해진 글의 알림. 스위치는 모두 꺼짐, launchd 에 등록하지 않음.
- import-linter 계약 1건 추가, 규칙 계약에 새 모듈 추가.

- 월간 예약은 확정된 주간호만 쓴다. 확정되지 않은 주는 담당자가 고르게 남기고, 하나도 없으면 호만 만들고 글을 쓰지 않는다. 주간호에서 견준 요약은 월간에서 다시 견주지 않는다. 상한에 닿으면 쓴 묶음은 남고 빈 묶음을 알린다.

## 남은 것
- 견주기를 켠 월간은 1달러 상한에 닿을 수 있다(어림, ADR 0147 의 표). 실제 AI 로 잰 뒤 상한을 정한다.
- 실제 메일·launchd·AI 로 확인한 적은 없다.

## 병합 뒤 메인이 할 일
- `CLAUDE.md`·`docs/status.md`·`pending.md`.
- 등록과 스위치는 소유자 승인 뒤 `deploy/README.md` §2 "정기 보고서 예약" 순서로.
