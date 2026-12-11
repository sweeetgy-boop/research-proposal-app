# ADR 0067 — 자료원 등록 IP 목록은 저장소 밖(.env)에 둔다, 받는 자료원에는 "차단" 을 적지 않는다 (2026-12-11, chore/ntis-ips-outside-repo)

## 맥락
- ADR 0025 는 NTIS 활용신청에 등록한 서버 IP 를 `config/sources.yaml ntis.registered_ips` 에 적고 `rra sources check` 가 현재 공인 IP 와
  대조하게 했다. 이 저장소는 공개라 서버의 공인 IP 가 그대로 드러난다.
- 2026-11-17 Mac mini 로 옮긴 뒤 활용신청 IP 를 바꿨고 2026-12-11 에 왕복 ok 를 확인했다. 목록은 옛 값 그대로였다.
- 그 상태에서 `rra sources check --source ntis` 는 왕복이 ok 인데도 "등록 IP 에 없습니다" 안내를 가용 상태 파일
  (`data/cache/source_availability.json`)에 적었고, 실시간 검색은 그 안내가 있는 60분(`live_search.yaml ip_block_recheck_minutes`)
  동안 NTIS 를 부르지 않았다. 정상인 자료원이 점검 한 번에 한 시간 빠졌다.

## 선택지
1. 목록을 새 IP 로 고쳐 커밋한다 — 서버 IP 가 공개 저장소에 올라간다.
2. **목록을 `.env` 에서 읽는다. 저장소에는 빈 자리표시만 둔다.**
3. 대조 기능을 없앤다 — IP 가 바뀌었을 때 "왜 막혔는지"를 바로 알려 주던 안내가 사라진다.

## 결정
2 를 택한다(소유자 결정, 2026-12-11).
- `.env` 의 `RRA_NTIS_REGISTERED_IPS=<IP>[,<IP>…]`(`Settings.ntis_registered_ips`, 쉼표·공백 구분)가 있으면 그 목록만 쓴다
  (`config_loader.source_ip_policy`, `domain/rules/source_ip.split_ips`). `sources.yaml` 은 `registered_ips: []`.
- 목록이 비어 있으면 대조하지 않는다(`ip_registered` → None). 안내는 API 가 실제로 IP 거부를 돌려줬을 때만 낸다.
- `rra sources check` 는 왕복이 ok 면 가용 상태 파일의 안내를 지운다. 목록 불일치 안내는 화면 출력에만 남는다.

## 이유
- 등록 IP 는 비밀은 아니지만 서버 위치를 알려 주는 값이라 공개할 이유가 없다. 기기마다 다른 값이라는 점도 `.env` 와 맞다
  (`RRA_SCIENCEON_MAC` 과 같은 자리).
- "막혔다"는 기록은 자료원이 실제로 거부했을 때만 남아야 한다. 설정 목록이 낡은 것은 설정의 문제이지 자료원의 상태가 아니다.

## 결과
- 운영 기기는 `.env` 에 `RRA_NTIS_REGISTERED_IPS` 한 줄을 넣어야 대조 안내가 다시 동작한다. 넣지 않아도 수집·검색은 그대로 된다.
- 옛 IP 는 git 기록과 그날의 점검 문서(`docs/final-check-2026-10-27.md` 등)에 남아 있다 — 지난 회선 값이라 고치지 않았다.
- 시험의 IP 는 문서용 주소(198.51.100.0/24, 203.0.113.0/24)만 쓴다. `tests/test_composition.py` 가 배포 설정에 IP 가 없음을 검사한다.
