# feat/plan-gate-precheck (2026-12-14) 전달 사항

## 전달한 것
- **'같다' 과제안 제외** `RecommendProjects._check_cards` — 한 번 다시 받아도 AI 가 '같다' 로 본 안은 `discarded`(`self_overlap`)로.
  모두 빠지면 `no_recommendation_reason` = "추천할 과제 없음 — 만든 과제안 n건이 모두 기존 과제와 겹쳐 뺐습니다."
- **미리 보기** `entrypoints/api/app._with_gate_titles` — 카드마다 `card_request`(고른 뒤의 입력)로 `_gate_rows`(생성 게이트와 같은
  판정) → `gate_titles` → 웹 `PlanCards` "기존 과제와 일부 겹침: 「…」". [더 만들기] 로 보탠 안에도.
- 판정 기준·임계값은 그대로 (ADR 0076).

## 남은 것
- 과제안이 ② 표 밖의 과제 쪽으로 옮겨 가는 것 자체는 막지 않는다(뒤에 알아채 표시·제외).
- 생성 때도 AI 판정을 돌릴지는 소유자 결정.
