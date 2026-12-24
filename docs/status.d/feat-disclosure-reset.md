# feat/disclosure-reset (2026-12-24, ADR 0112) 전달 사항

## 전달한 것
- **처음 상태로 되돌리기**: 관리자 화면 › 원문공개 확인 — 줄의 [처음 상태로](잠긴 줄은 [켜기] 자리에), [고른 n건 처음 상태로],
  [보이는 잠긴 n건 처음 상태로], 확인 창. 켬 목록·근거 기록에서 지운다(두 파일의 꼴 그대로). 어느 상태에서든 되고 켜지는 것은 없다.
- **되돌린 것은 골라야 다시 채운다**: 되돌린 기록 `data/promo/disclosure_reset.json`(번호·날짜만, 700/600, 백업 묶음 `promo` 에
  함께). [알리오 자료로 채우기]는 되돌린 적 있는 요약문을 연구기간 끝 연도로 맞아도 고른 것만 채운다. 골라 채우거나 손으로 켜고 끄면
  그 기록을 지운다.
- REST `POST /v1/promo/admin/disclosure/reset {doc_ids}`(관리자 토큰만, 1~500건). 줄 응답 `reset`·`reset_at`, 요약 `reset_count`,
  채우기 응답 `awaiting_reset_pick`·줄의 `was_reset`·`pick_note`.
- 규칙 `domain/rules/promo_disclosure.py`(`reset_step`·`reset_since`·`plan_fill(reset=)`·`manual_clears_reset`), 흐름
  `DisclosureDesk.reset_many`, 포트 `DisclosureResetPort`, 어댑터 `adapters/promo/reset_store.py`.

## 시험
- pytest +88(규칙 40·저장 16·흐름 15·REST 17 — 백업 묶음에 함께 드는지 포함, 기존 경로 목록 시험에 새 경로 한 줄), vitest +7(`disclosureReset.test.tsx`),
  e2e `promo_disclosure.then-reset.spec.ts` 3건(넓은 화면 흐름 1 + 390·360px). 기존 시험의 기대값은 경로 목록 한 줄 말고 그대로.

## 남은 것
- openapi 재생성·웹 타입(메인). CLAUDE.md "원문공개 확인 채우기" 단락에 덧붙일 말(메인).
- 가짜 모드에는 비공개 알리오 항목이 없어 e2e 가 잠긴 줄을 만들지 못한다(잠긴 줄은 REST·화면 단위 시험).
- 되돌린 기록 파일이 깨지면 '되돌린 적 있음' 표시를 잃는다(안내는 보인다 — ADR 0112 한계).
- 운영의 알리오 항목은 0건이라 지금 되돌릴 잠긴 줄도 없다. 실제 알리오 자료로 확인한 적은 없다.
