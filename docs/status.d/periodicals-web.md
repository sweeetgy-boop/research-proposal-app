# feat/periodicals-web (2026-12-31, ADR 0147) 전달 사항

## 전달한 것
- 화면 `web/src/features/periodicals/`(`/trends/periodicals`, `/trends/periodicals/:id`), 연구동향보고서의 탭 `TrendTabs`. `/healthz features.periodicals` 가 켜졌을 때만 보인다.
- 모델 타입은 서버 모델에서 만든다: `npm run gen:periodicals`(연구보고서와 같은 도구, `tests/test_web_model_types.py` 가 어긋남을 막는다).
- 쪽 보기는 스크립트가 돌지 않는 iframe 안에서만. 보안 미들웨어에 `/v1/periodicals/<호>/pages` 200 응답 하나의 예외(`PAGES_HEADERS`)를 두었다. 다른 주소는 그대로다.
- 서버의 작은 더하기 하나: `/about` 의 `kinds[]` 에 `palette`·`strip`.

## 남은 것
- "자동으로 만든 초안" 표시 — 서버 응답에 예약으로 만든 호인지가 없다.
- 초안 알림 받기 — 화면은 `about.notify`(켬·끔)가 오면 보이고 `PUT /v1/periodicals/notify {on}` 을 부른다. 서버 주소가 생기면 맞춘다.
- 진짜 쪽 모양(#328·#330)과 합친 뒤의 확인, 실제 한글 입력기로 고치기 확인.

## 병합 뒤 메인이 할 일
- `docs/openapi.json`·`web/src/api/schema.d.ts` 다시 만들기, `docs/pilot-guide.md`·작성 가이드의 쓰는 법은 스위치를 켤 때.
