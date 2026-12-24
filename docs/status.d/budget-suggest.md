# feat/budget-suggest (2026-12-24, ADR 0119) 전달 사항

## 전달한 것
- `POST /v1/budget/{doc_id}/ai/suggest`(저장 없음) — `domain/rules/budget_suggest`(숫자 막기·검증), `usecases/budget_suggest`, 프롬프트
  `budget_suggest.md`, 가짜 답 `adapters/fake/budget.py`. 웹 `SuggestPanel.tsx`.
- 도움말 `config/budget.yaml help` → `GET /v1/budget/config` 의 `help` → 웹 `HelpPanel.tsx`.
- 편집기의 장비·위탁 표에 비고 칸(제안 문구가 들어가는 자리).

## 고시·매뉴얼 파일이 오면
`config/budget.yaml help` 만 고친다: `effective_on`·`checked_on`·`notice_no`, `note`, `tips[].lines[]{text, article}`, 매뉴얼은 `manuals`.
조문 번호는 읽고 확인한 것만. API 를 재시작하면 화면에 나온다.

## 남은 것
- 실제 AI 로 돌려 본 적이 없다 — 숫자 때문에 버려지는 비율을 배포 뒤 한 건으로 본다(로그 `budget.suggested kept= dropped= numbers=`).
- 고시 본문을 읽지 못했다.
