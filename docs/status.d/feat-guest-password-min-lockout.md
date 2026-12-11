# feat/guest-password-min-lockout (2026-12-11) 전달 사항

## 전달한 것
- **최소 길이** `config/auth.yaml guest.min_password_length` 를 낮췄다(소유자 결정, ADR 0068). 사번·관리 토큰 규칙은 그대로.
- **공용 계정 잠금** `LockoutPolicy.guest_lock_sec`(30분)·`guest_lock_factor`(2)·`guest_lock_max_sec`(4시간)·`guest_repeat_forget_sec`(하루).
  `LoginGuard` 가 계정별로 "잠겼다 풀린 횟수"를 기억한다. 맞는 로그인이면 지운다.
- **IP 별 공용 계정 차단** `guest_ip_failures`(10)·`guest_ip_window_sec`(10분)·`guest_ip_lock_sec`(1시간)·`guest_ip_lock_max_sec`(24시간).
  공용 계정 로그인에만 적용 — 사번·관리 토큰은 종전 `ip_failures` 규칙.
- **보이게** 로그 `api.login.locked … seconds=<실제 길이> [repeat=n]`, `/healthz` `login: {guest: ok|locked}`(`Login.lock_state`, 계약
  `docs/contracts/healthz-status.md`). `docs/openapi.json` 은 `/healthz` 설명만 바뀜.
- **문서** `docs/pilot-guide.md` §6.2(아이디 예시는 `<아이디>` 로), CLAUDE.md 한 줄.

## 남은 것
- 공용 계정의 하루 AI 호출 상한(Gemini 요금·KIPRIS 한도 보호, 닿으면 공용 계정만 막음)과 그 상태 표시 — 별도 PR.
- 관리자 화면 띠에 잠금 표시(지금은 `/healthz` 와 로그만). 웹 `HealthOut` 에 `login` 칸을 더하면 된다.
- 운영 반영 뒤 `rra auth guest set --id <아이디>` 로 공용 계정을 설정한다(사람 작업). 외부 주소는 위 상한 PR 까지 배포된 뒤에 연다.
