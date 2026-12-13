# ADR 0070 — 공용 계정 하루 상한을 없애고 세기만 한다 (2026-12-14, feat/guest-no-daily-cap)

## 맥락
- 공용 계정에는 하루 AI 호출 상한 100회(ADR 0069)와 하루 생성 10건이 있었다. 한 건을 ① 부터 ⑥ 까지 돌리면 세는 요청이 10회라
  공용 계정 전체가 하루 약 10건이다. 여럿이 함께 쓰는 시연에서는 곧 닿는다.
- 소유자 결정(2026-12-14): 공용 계정의 두 상한을 없앤다. 로그인 실패 잠금(ADR 0068)은 그대로 둔다. 사용량은 막지 않고 기록해
  `/healthz` 나 로그에서 볼 수 있게 한다. 여럿이 쓰면 막히는 다른 곳도 함께 조정한다.

## 결정
- `config/auth.yaml limits.guest_ai_calls_per_day: 0`, `guest_runs_per_day: 0`. 0 은 "상한 없음".
  - 생성 건수: `domain/rules/auth_policy.daily_run_limit` 이 0 이하를 상한 없음(None)으로 본다. 사번 20건은 그대로.
  - AI 호출: 카운터(`FileDailyBudget(count_only=True)`)는 계속 세되 거절하지 않는다. `/healthz guest_ai` 는 늘 `ok`.
- 기록: `/healthz usage` = 오늘 `guest_ai_calls`·`gemini_calls`·`figure_images`·`kipris_calls`(하루 카운터 파일의 값, 숫자만),
  로그 `api.guest.ai_usage count=n`(공용 계정 AI 호출 50회마다 INFO).
- 함께 조정한 값(2026-12-14 운영 실측: 한 건에 Gemini 25~30회·그림 3장·KIPRIS 약 5회, 생성 105초 = 검색 8 + 섹션 작성 23 + 로컬 2차 검토 55 + 기타):

  | 설정 | 전 → 후 | 이유 |
  |---|---|---|
  | `llm.yaml budget.gemini_daily_calls` | 600 → 3000 | 600 은 약 20건. 0(무제한)으로 두지 않는다 — 공용 계정 상한이 없어진 뒤 남는 비용 안전선 |
  | `figures.yaml daily_image_cap` | 150 → 600 | 150 은 약 50건. 넘으면 기본 그림으로 바뀔 뿐 흐름은 계속된다 |
  | `live_search.yaml kipris_kr.daily_cap` | 500 → 2000 | 500 은 약 100건. 넘으면 KIPRIS 만 건너뛴다 |
  | `security.yaml max_queued_runs` | 6 → 30 | 사용자별 상한인데 공용 계정은 모두가 한 사용자라, 일곱 번째 사람의 생성이 거절됐다 |
  | `runs.yaml max_concurrent` | 3 → 6 | 동시에 도는 건수. 넘는 건은 거절이 아니라 순서를 기다린다 |
  | `llm.yaml providers.gemini.rate` | 동시 4·분당 60 → 동시 8·분당 120 | 한 건의 섹션 작성이 동시 4 라, 두 건만 겹쳐도 서로 기다렸다 |

## 이유
- 상한을 지우지 않고 "0 = 세기만" 으로 둔 것은 되돌리기 쉽게 하려는 것이다 — 값만 다시 주면 ADR 0069 의 동작으로 돌아간다.
- 사용량을 `/healthz` 에 숫자로 내는 것은 종전 "열거값만" 원칙의 예외다. 하루 합계 네 개뿐이고 누가·어디서·무엇을 은 없다.

## 결과·한계
- 공용 계정은 비밀번호가 짧다(ADR 0068). 계정이 새면 이제 공용 계정만의 사용량 울타리가 없다 — 남는 것은 로그인 실패 잠금과
  Gemini·그림·KIPRIS 의 **전체** 하루 상한이고, 그 상한을 공용 계정이 다 쓰면 사번 사용자도 그날 로컬 작성·기본 그림으로 떨어진다.
- 로컬 2차 검토(`compose.local_check`, 한 건에 약 55초)는 로컬 모델이라 한 번에 하나다. 여럿이 동시에 생성하면 그 단계에서 줄을 선다
  (5건이 겹치면 마지막 건은 4분쯤 더 기다린다). 끄려면 `llm.yaml compose.local_check: off` — 이번에는 바꾸지 않았다.
- Gemini 쪽 분당 한도는 재 보지 않았다. 넘으면 호출 제한기가 물러났다 다시 시도하고, 끝내 안 되면 그 섹션만 로컬 작성으로 바뀐다.
- KIPRIS Plus 쪽 실제 한도는 확인하지 못했다 — 우리 상한보다 먼저 닿으면 KIPRIS 만 빠진다.
