# feat/llm-light-tier (2026-12-30, ADR 0146) 전달 사항

## 전달한 것
- 그림 명세·발표자료·홍보문·문서 다듬기를 이름표 `light` 로, 쓸 수 없는 답이면 main 이 한 번 대신한다(`usecases/model_turns` 한 곳). 기록은 문서 `meta.ai_model`·로그 `rra.model_turns`.
- 캐시 쓰기 끄기(`cache_write: false`)를 손해인 단계 다섯에만.

## 병합 뒤 메인이 할 일
- `docs/history/decisions/README.md` 표와 CLAUDE.md 의 "외부 모델 이름표" 줄에 ADR 0146 을 더한다(import-linter 계약 51건, `max_tokens` 배수는 이름표의 `max_tokens_factor`).
- 배포한 뒤 `rra-api.err.log` 의 `model_turns.handed_over` 수를 며칠 본다.

## 사람이 할 일
- 2027-01-12 뒤 구글 청구에서 캐시 쓰기 요금이 붙지 않는지 본다.
