# feat/precheck-relevance-fold (2026-12-14) 전달 사항

## 전달한 것
- **접기** `OverlapAlert.weak`(judge) → 응답 `fold` → 웹 "관련 낮은 자료 n건 더 보기". 설정 `overlap.yaml rerank.show_min_score`·`show_min_keywords`.
- **이유 한 줄** 응답 `why`·`match`·`widened`, 웹 행마다 표시. 남는 행이 없으면 "유사과제 없음".

## 남은 것
- 무관한 행이 일부 남는다(운영 30행 중 4행). 재순위 점수가 깨끗이 가르지 못한다 — 표본이 쌓이면 값을 조정.
- "관련 연구" 5건은 유사도 순 그대로.
