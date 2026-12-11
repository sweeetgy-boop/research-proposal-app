# feat/guest-daily-ai-cap (2026-12-11) 전달 사항

## 전달한 것
- **세는 규칙** `domain/rules/guest_cap.py` — `AI_POST`(세는 POST 경로)·`PLAIN_POST`(세지 않는 POST 경로), `counts(주체 종류, 메서드, 경로)`.
- **막는 곳** `adapters/security/middleware.py GuestAiCapMiddleware` — 인증 안쪽. 공용 계정 + 세는 요청일 때만 카운터, 상한이면 429.
- **설정·카운터** `config/auth.yaml limits.guest_ai_calls_per_day: 100`, `data/cache/guest_ai_calls.json`(`config_loader.data_location "guest_ai_calls"`),
  조립 `composition.build_guest_ai_budget`(가짜 모드·상한 0 이면 없음).
- **보이게** `/healthz guest_ai: ok|capped`, 로그 `api.guest.ai_cap reached limit=n`(하루 한 번). 계약 `docs/contracts/healthz-status.md`.
- **시험** `tests/domain/test_guest_cap.py`, `tests/entrypoints/test_api_guest_cap.py`(모든 POST 경로가 두 표 중 하나에 있는지 포함).

## 남은 것
- 새 POST 경로를 만들면 `guest_cap` 의 표에 넣는다(안 넣으면 시험이 실패한다).
- 상한 100 은 어림값이다 — 제안서 한 건에 세는 요청이 10~15번쯤이라 하루 7~10건 분량. 실제 사용을 보고 고친다.
- 웹은 429 를 일반 오류 문구(응답의 detail)로 보여 준다. 전용 안내 화면·관리자 띠는 만들지 않았다.
- 외부 주소(Tailscale Funnel)는 이 PR 과 ADR 0068 이 운영에 배포된 뒤에 연다.
