# fix/live-search-widen (2026-12-14) 전달 사항

## 전달한 것
- **넓힌 검색어** `usecases/live_search.LiveSearch._widen` + `domain/rules/live_search`(`widened_queries`·`relevance_query`·`keep_widened`):
  한 자료원의 결과가 10건 미만이면 핵심어 1~2개로 다시 찾고 재순위 점수로 거른다. 설정 `config/live_search.yaml widen`.
- **표시** `LiveSourceResult.widened`·`widened_dropped`·`widened_queries` → 웹 `LiveSearchPanel` "넓힌 검색어로 찾음".
- **시간** 전체 제한·기다리는 상한 15 → 25초.

## 남은 것
- 걸러도 무관한 자료가 일부 들어온다(비둘기 실측 7건 중 2건). `min_score`·`weak_ratio` 는 표본이 쌓이면 조정.
- 한 키워드만 0건이고 다른 키워드가 채우면 넓히지 않는다. 결과가 충분할 때도 짧은 검색어를 함께 쓰는 방식은 소유자 결정 필요.
- 새로움 확인·유추 검색은 넓히지 않는다.
