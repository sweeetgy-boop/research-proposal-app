# feat/policy-suggest-per-direction (2026-12-11) 전달 사항

## 전달한 것
- **갈래별 검색** `usecases/policy_suggest.PolicySuggest` — `DIRECTION_SOURCES`(정부 계획: molit·rnd_notice / 공사 전략: korail_web / 감사: bai·mofe)마다
  따로 `hybrid_search` 하고 후보를 합쳐 점수를 매긴다.
- **최소 보장** `domain/rules/policy_phrases.grade(direction=, minimum=)` — 갈래마다 `minimum` 건의 자리를 먼저 잡는다. 추천 기준을 넘으면 추천 목록에,
  못 미치면 `guarantee_min`(0.015) 이상이고 겹친 키워드가 있는 문구를 참고 문구에(그 몫은 `max_weak` 와 별도). 없으면 비워 둔다.
- **설정** `config/policy_suggest.yaml` — `min_per_direction`, `relevance.guarantee_min`, `relevance.show_min` 0.05 → 0.08(국토부의 무관한 문구 0.07 이
  추천 목록에 들어와서).

## 남은 것
- 국토부 자료가 6건(37조각)뿐이라 국가 계획이 "추천 목록"에 드는 것은 표본 4개 중 궤도 하나다. 에너지·안전 주제의 국가 계획(탄소중립·철도안전 관련
  계획 원문)을 더 넣어야 정책적 중요도 근거로 바로 쓸 문구가 나온다 — 자료 보강은 따로 정한다.
- 감사 갈래(감사원·기재부)는 자료가 없어 늘 비어 있다.
- 검색을 세 번 하고 후보가 늘어 응답이 0.7~1.0초 → 1.2~1.7초(운영 DB 사본, 모델 적재 뒤).
