# fix/scienceon-token-401 (2026-12-11) 전달 사항

## 전달한 것
- **401 = 토큰이 다른 발급으로 무효** `adapters/sources/scienceon/client.py TOKEN_REPLACED` — refresh 가 아니라 새로 발급받아 한 번 다시 조회
  (`TokenManager.invalidate(reissue=True)`). 두 번째도 401 이면 종전처럼 오류.
- **프로세스 안 토큰 공유** `TokenManager(store=…)` — 조립(`composition._SCIENCEON_TOKENS`)이 한 저장소를 넘겨 실시간 검색·새로움 확인·야간 적재
  인스턴스가 토큰을 한 번만 받는다. 시험(가짜 transport)은 따로.
- **걸린 시간 로그** `live.session_done` 줄이 `자료원=상태:건수:초` 형식 — 어느 자료원이 느려서 빠지는지 볼 수 있다.

## 확인한 사실 (2026-12-11 실호출)
- 발급 A → 조회 ok, 발급 B → 조회 ok, 다시 A 로 조회 → `code=401`, B 는 계속 ok. 발급이 앞 토큰을 무효로 만든다.

## 남은 것
- 프로세스가 다르면(API 와 터미널의 `rra sources check`·`rra ingest --source scienceon`) 여전히 서로의 토큰을 지운다. 이제는 다음 조회에서
  한 번 재발급해 이어 가므로 빠지지 않지만, 번갈아 쓰면 조회마다 발급이 한 번씩 더 든다.
- KIPRIS 시간 초과(자료원 제한 10초)는 원인 미확정이다. 하루 한도는 아니었다(그 시각 10/500). 며칠 로그의 초를 보고
  `live_search.yaml per_source_timeout_seconds` 를 자료원별로 둘지 정한다.
