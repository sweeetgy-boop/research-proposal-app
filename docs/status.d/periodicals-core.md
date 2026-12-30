# feat/periodicals-core (2026-12-31, ADR 0147) 전달 사항

## 전달한 것
- 주간·월간 정기 보고서의 서버 뼈대: 모양·규칙·포트·보관함(`data/periodicals/`, 백업 묶음 `periodicals`)·흐름·`/v1/periodicals` 주소·가짜 어댑터. 스위치는 모두 꺼짐(`config/periodicals.yaml`).
- import-linter 계약 3건 추가(49 → 52). `rra runs active` 가 도는 정기 보고서도 센다.
- 계약 `docs/contracts/periodicals.md`.

## 남은 것
- 글쓰기 어댑터(`compose_ext/_periodical_parts.writer`)와 표지 그림(`painter`)은 None 이다. 글쓰기가 없으면 켜도 뜨지 않는다.
- 자료원·쪽 만들기 어댑터는 이름만 이어 두었다. 그 PR 들이 합쳐져야 있다.
- 예약 실행은 설정·기록 자리만 있다. 화면은 없다.

## 병합 뒤 메인이 할 일
- `docs/openapi.json`·`web/src/api/schema.d.ts` 다시 만들기, `CLAUDE.md`·`docs/status.md`·ADR 목록·`pending.md`.
