# feat/feedback (2026-12-20, ADR 0098) 전달 사항

## 전달한 것
- **오류·건의 접수** `POST /v1/feedback`(로그인한 누구나, AI 없음) → 201 `{id}`. 저장 5항목(내용·화면 위치[화면 이름 + 번호를 가린 경로]·
  계정 종류·시각·앱 버전) + 상태, `data/feedback/reports/reports.jsonl`(700/600, 기존 `data/feedback/*.jsonl` 는 건드리지 않음).
- **관리자** `GET /v1/admin/feedback`(최근순, 소유자 키 없음)·`POST …/{id}/status`(seen|done)·`GET …/summary?since&until`(`{bug, idea}`).
- **알림** 접수마다 관리자 알림 1건(`actor` = 보낸 사람 소유자 키 → 메일 1분 1통), 메일은 알림 포트가 뒤에서 보내고 실패하면 기록 + 1회 다시.
  알림이 꺼지거나 실패해도 접수 201.
- **웹** `features/feedback` — 떠 있는 단추(`globalButtons`, 아래 막대 위로), 메뉴 자리 `feedback`, 관리자 탭(order 10).
- 스위치 `config/feedback.yaml enabled`, 과제 폴더가 꺼져도 산다(`NEEDS_PROJECTS = False`).

## 다른 기능이 쓰는 법
- 사용 실적(B8): `await ctx.services["feedback"].count(since: date | None, until: date | None) -> {"bug": n, "idea": n}`(async, 한국 날짜, 양끝 포함)
  — 기능이 꺼져 있으면 `"feedback" not in ctx.services`. REST 로는 `GET /v1/admin/feedback/summary?since=YYYY-MM-DD&until=YYYY-MM-DD`.

## 남은 것
- 백업 묶음에 `data/feedback/reports/` 가 들지 않는다(메인 몫).
- 공용 계정은 접수 간격·하루 상한을 세션(쿠키 해시)마다 세고, 계정 전체에 하루 200건 상한(`guest_per_day`).
