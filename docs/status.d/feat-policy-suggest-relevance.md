# feat/policy-suggest-relevance (2026-12-11) 전달 사항

## 전달한 것
- **관련도 등급** `domain/rules/policy_phrases.py` — `RelevanceRule`·`grade`·`score_query`. 점수는 `TextScorerPort.score_texts`
  (재순위 모델 `adapters/reranking`, 가짜 모드는 `adapters/fake/scorer.ScriptedTextScorer`). `PolicySuggestion` 에 `relevance`·`strength`·`preselect`.
- **순서** 등급 → 점수 → 온전한 문장. 개조식 계획 문구(마침표 없음)도 점수가 높으면 위로 온다. 미리 체크(`preselect`)는 strong 가운데 온전하고
  20자 이상인 1순위 한 건.
- **설정** `config/policy_suggest.yaml` — `relevance`(show_min 0.05·confident_min 0.30·strong_min_chars 20·weak_min_keywords 2·max_weak 3),
  `generic_terms`(겹친 키워드로 세지 않는 말), `search_pool` 60. 실측 근거는 그 파일 주석.
- **화면** `web/src/features/idea/PolicyPickDialog.tsx` — 서버가 `preselect` 로 고른 한 건만 체크, strong 이 없으면 "맞는 정책 근거를 찾지 못했습니다" +
  나머지는 체크 없이, weak 는 "참고 문구 n건 (관련 낮음)" 으로 접어 둔다. 등급을 주지 않는 이전 서버 응답은 종전대로(1순위 체크).
- **응답** `POST /v1/ideas/policy-suggestions` 의 각 항목에 `relevance`·`strength`·`preselect` (선택 칸, 스키마는 자유 객체 그대로).

## 남은 것
- 기준값은 표본 4개로 잰 값이다. 비둘기의 "오염" 한 낱말 겹침(0.22)과 작업자 안전의 맞는 문구(0.13~0.24)는 점수만으로 갈리지 않아, 0.05~0.30 구간은
  "보이지만 미리 체크하지 않음"으로 뒀다. 자료가 늘면 다시 잰다.
- 재순위 모델이 없으면(`~/models/bge-reranker-v2-m3` 없음) 등급 없이 종전 순위로 나오고 아무것도 미리 체크하지 않는다.
- ③ 정책적 중요도 작성안(`policy_cards`)은 이 등급을 쓰지 않는다(종전 규칙 그대로).
- 응답 시간: 운영 DB 사본에서 첫 호출 3.4초(모델 적재 포함), 이후 0.7~1.0초.
