# feat/editor-ai (2026-12-30, ADR 0134) 전달 사항

## 전달한 것
- `POST /v1/editor/{ref}/ai/rewrite`(후보와 차이, 저장 없음)·`GET /v1/editor/ai/actions`, 계약 `docs/contracts/editor.md` 9절. 제안서와 연구계획서의 글 칸.
- 검사 규칙 `domain/rules/edit_{rewrite,measures,tense,meaning,words}.py`, 종류·상한 `config/editor.yaml ai`, 단계 `llm.yaml stages.editor`, import-linter 계약 2건.
- 웹 부품 `RewritePanel`·`DiffText`(단위 시험까지). 편집 화면에 붙이는 것은 #304.

## 남은 일
- (끝남 — ADR 0136, #304) #297(편집 화면) 병합 뒤 편집기에 끼운다: `<RewritePanel docRef version rev passage={desk.passage()} onApply onClose />`. `onApply(cell, changes)` 는 편집기의 지금 글이 `before` 와 같을 때만
  그 문단을 `blocks` 로 바꾸고, 다르면 화면에 보일 까닭을 돌려준다. 새 문단의 `from` 을 버리지 않는다. 한 번에 되돌릴 수 있게 한 동작으로 넣는다.
- 배포 뒤 실제 AI 로 종류마다 재기: 버려진 문장의 비율과 까닭, 정상 문장이 버려진 것, 알림이 뜨는 비율, 걸린 시간. 지어낸 새 표본에서도 정상 문단의 다섯에 하나가 문장을 잃었다(ADR 0134). 정상 문장이 자주 버려지는 까닭이 있으면 표본에 더하고 규칙을 고친다.
