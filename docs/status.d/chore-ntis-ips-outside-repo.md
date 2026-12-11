# chore/ntis-ips-outside-repo (2026-12-11) 전달 사항

## 전달한 것
- **등록 IP 는 `.env`** `RRA_NTIS_REGISTERED_IPS=<IP>[,<IP>]` → `Settings.ntis_registered_ips` → `config_loader.source_ip_policy`
  (`REGISTERED_IPS_SETTING`). `config/sources.yaml ntis.registered_ips` 는 `[]`(자리표시). `.env.example` 에 한 줄.
- **목록 없음 = 대조 안 함** `domain/rules/source_ip.ip_registered` 는 제한 자료원이라도 목록이 비면 None. 안내는 IP 거부 응답일 때만.
- **왕복 ok 면 차단 기록 없음** `usecases/diagnostics.CheckSources` — ok 면 가용 상태 파일의 안내를 지운다(목록 불일치 안내는 출력에만).
- **시험** domain·diagnostics·composition. 시험의 IP 는 문서용 주소로 바꿨다. **결정 기록** ADR 0067.

## 남은 것
- 운영 `.env` 에 `RRA_NTIS_REGISTERED_IPS` 를 넣는 일은 사람 작업(넣지 않아도 동작한다 — 대조 안내만 없다).
- 운영 반영 전까지는 `rra sources check --source ntis` 를 돌리지 않는다(돌리면 종전 코드가 안내를 적어 60분 건너뜀).
- `docs/final-check-2026-10-27.md`·`-28.md`·`overnight-2026-10-27.md`·`tests/fixtures/ntis/README.md` 의 옛 IP 는 그날 기록이라 그대로 뒀다.
