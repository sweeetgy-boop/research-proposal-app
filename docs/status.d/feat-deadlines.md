# feat/deadlines (2026-12-20) 전달 사항 — B3 기한 관리 (ADR 0096)

## 전달한 것
- **규칙(순수 함수)** `domain/rules/research_deadlines.py`·`domain/models/research_deadline.py` — 착수보고회(착수일+30, 세칙 제27조①),
  분기 진도보고(분기 다음 달 5일, 수행기준 제20조①), 중간보고회(50% 경과 시점+30, 6개월 이내 생략 가능, 세칙 제29조①),
  최종보고회(완료예정일−15, 세칙 제30조①), 연구완료보고서 제출(완료예정일−5, 세칙 제31조①). 날짜가 없으면 그 기한은 내지 않고 안내.
  알림 시점 `notice_points`(14·7·1·0일 전, 지난 기한은 알리지 않음).
- **흐름** `application/usecases/deadlines.py Deadlines`(표·과제 응답 합치기·내 과제 전체·하루 일), 포트 `ports/deadline_notices.py`,
  어댑터 `adapters/deadlines/`(보낸 기록 `data/deadlines/sent/<날짜>.jsonl`, 700/600), 가짜 `adapters/fake/deadlines.py`.
- **REST** `GET /v1/deadlines`·`/v1/deadlines/rules`·`/v1/deadlines/projects/{id}`(로그인, 남의 과제 404, 관리자는 전부).
  과제 응답의 `deadlines`·`next_deadline` 에 합쳐진다(`ctx.add_deadline_source("deadlines")`), 하루 일 "기한 알림"(`ctx.add_daily_job`).
- **웹** `features/deadlines/` — 과제 폴더 패널 "규정 기한과 근거 조항", 동작 버튼 "내 과제 전체 기한 보기" → `/deadlines`(계산 방법 `#rules`).
- **스위치** `config/deadlines.yaml enabled`·`notice_days_before`. 끄면 경로 404·패널 숨김·과제 기한은 완료예정일만·알림 없음.

## 지금 보이는 것
- 과제 폴더에서 착수일·완료예정일을 넣으면 위쪽 "기한" 목록에 규정 기한이 합쳐지고(다음 기한 강조), 아래 패널에 근거 조항·생략 가능·
  덧붙임 표가 보인다. 날짜가 없으면 "착수일·완료예정일을 넣으면 기한을 계산합니다."
- 하루 한 번(08:00 뒤) 기한 14·7·1일 전·당일에 알림함으로 "착수보고회 7일 전입니다 — <과제 제목>". 메일은 알림 포트의 고정 문구.

## 남은 일
- 협약일 칸(공동연구·연구용역), 여러 해 과제의 해당 연도 완료예정일, 진도보고 생략 반영, 기한 알림만 끄기(ADR 0096 "남긴 것").
- 틀 시험 4개 파일(백엔드)·`web/src/app/registry.test.ts`·`web/e2e/projects.spec.ts` 가 이 기능과 부딪힌다 — PR 보고서 참고.
