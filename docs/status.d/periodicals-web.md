# feat/periodicals-web (2026-12-31, ADR 0147) 전달 사항

## 전달한 것
- 화면 `web/src/features/periodicals/`(`/trends/periodicals`, `/trends/periodicals/:id`), 연구동향보고서의 탭 `TrendTabs`. `/healthz features.periodicals` 가 켜졌을 때만 보인다.
- 모델 타입은 서버 모델에서 만든다: `npm run gen:periodicals`(연구보고서와 같은 도구, `tests/test_web_model_types.py` 가 어긋남을 막는다).
- 쪽 보기는 스크립트가 돌지 않는 iframe 안에서만. 보안 미들웨어에 `/v1/periodicals/<호>/pages` 200 응답 하나의 예외(`PAGES_HEADERS`)를 두었다. 다른 주소는 그대로다.
- 서버의 작은 더하기 하나: `/about` 의 `kinds[]` 에 `palette`·`strip`.
- 저장하기 전의 것(본문·표지 제목·고르기·핵심과 심층·머리 띠·출처 제목)은 모두 `useDraft` 하나가 든다. 칸마다 기준·내 것·저장된 것을 견주고, 정하지 않은 겹침은 새 내용이 와도 이어진다. 새 칸을 더하면 화면에서 따로 막지 말고 이것을 쓴다.
- 이 창의 저장은 호마다 한 줄로 선다(`api.ts` `useChange`). 접속이 만료되거나 동료가 확정해 화면이 내려가면 쓰던 것을 이 창의 기억에 두었다가 잇는다(`kept.ts`, ADR 0142).

## 남은 것
- [AI로 그림 그리기] 옆의 장수와 예상 비용 — `/about` 의 `limits.pictures_per_round`(장)·`limits.picture_usd`(한 장)가 오면 "한 번에 2장, 약 $0.12"로 보인다. 서버가 아직 보내지 않아 지금은 보이지 않는다.
- "자동으로 만든 초안" 표시 — 서버 응답에 예약으로 만든 호인지가 없다.
- 초안 알림 받기 — 화면은 `about.notify`(켬·끔)가 오면 보이고 `PUT /v1/periodicals/notify {on}` 을 부른다. 서버 주소가 생기면 맞춘다.
- 진짜 쪽 모양(#328·#330)과 합친 뒤의 확인, 실제 한글 입력기로 고치기 확인.

## 병합 뒤 메인이 할 일
- `docs/openapi.json`·`web/src/api/schema.d.ts` 다시 만들기, `docs/pilot-guide.md`·작성 가이드의 쓰는 법은 스위치를 켤 때.
