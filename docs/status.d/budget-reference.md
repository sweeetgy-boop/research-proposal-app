# feat/budget-reference (2026-12-24, ADR 0118) 전달 사항

## 전달한 것
- 규칙 `domain/rules/budget_reference`·꼴 `domain/models/budget_reference`·흐름 `usecases/budget_reference.ReferenceFinder`.
- REST `POST /v1/budget/{doc_id}/ai/reference`, `GET /v1/budget/{doc_id}` 응답의 `reference`(없거나 공유받은 사람이면 null).
- 저장 자리 `meta.budget_reference`(공유 응답·공유 본문에 나가지 않는 칸).
- 설정 `config/budget.yaml reference {min_krw, max_krw}`.
- 웹 편집기 패널 `ReferencePanel`(표 위), e2e `budget-reference.spec.ts`.

## 남은 것
- 운영 자료로 한 건 돌려 보기(배포 뒤): 연구비 단위, 뺀 과제 건수, 같은 과제 묶임, 걸린 시간.
- 물가·연구기간 보정은 없다(안내 문구만).
