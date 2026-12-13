# feat/guest-no-daily-cap (2026-12-14) 전달 사항

## 전달한 것
- **공용 계정 상한 없음** `config/auth.yaml limits.guest_ai_calls_per_day: 0`·`guest_runs_per_day: 0` — 0 은 상한 없음.
  `domain/rules/auth_policy.daily_run_limit`(0 이하 → None), `adapters/llm/daily_budget.FileDailyBudget(count_only=True)`·`used()`,
  `composition.build_guest_ai_budget`(상한 0 이면 세기만 하는 카운터).
- **기록** `/healthz usage`(`composition.build_usage_reader` → `create_app(usage=…)`, 숫자만), 로그 `api.guest.ai_usage count=n`
  (`domain/rules/guest_cap.usage_log_due`·`usage_log_line`, 50회마다). 계약 `docs/contracts/healthz-status.md`.
- **함께 바꾼 값** Gemini 하루 3000, 그림 하루 600, KIPRIS 하루 2000, 사용자별 대기 30, 동시 생성 6, Gemini 호출 제한 동시 8·분당 120 (ADR 0070 표).
- 로그인 실패 잠금(ADR 0068)은 건드리지 않았다.

## 남은 것
- 다시 막으려면 `guest_ai_calls_per_day`·`guest_runs_per_day` 에 값을 준다(코드 변경 없음).
- 로컬 2차 검토는 한 번에 하나라 동시 생성이 많으면 그 단계에서 기다린다. Gemini 분당 한도·KIPRIS Plus 실제 한도는 재 보지 않았다.
- 공용 계정 생성 건수는 `/healthz usage` 에 따로 없다(`guest_ai_calls` 에 생성 요청이 함께 들어간다. 건수는 `runs/guest-*/`).
