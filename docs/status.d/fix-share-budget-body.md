# fix/share-budget-body (2026-12-24, ADR 0115 덧붙임) 전달 사항

## 전달한 것
- 산출내역(`budget_estimate`)의 공유 본문: `domain/rules/budget_share.share_items` — 연구기간·총괄표·두 합계·비목별 명세.
- 문서 종류마다 본문 읽는 법을 끼우는 자리: `ShareDesk(readers={종류: 함수(content)})`(조립은 `compose_ext/shares._readers`).
  다른 종류도 "글 칸만 모으기"로 모자라면 여기에 함수 하나를 더한다 — 함수는 `content` 만 받는다(`meta` 는 넘기지 않는다).
- `budget_appendix` 의 도우미 셋을 함께 쓰려고 이름에서 밑줄을 뗐다(`is_none`·`number_text`·`entered_amount`, 동작 그대로).

## 남은 것
- 받은 사람의 한글 파일 내려받기(범위 밖).
