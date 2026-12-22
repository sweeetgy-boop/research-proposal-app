# feat/rollback-safety (2026-12-22, ADR 0108) 전달 사항

## 전달한 것
- **모르는 문서는 잠근다** — 작업 문서의 규칙 표식 `meta.needs`(`<기능>.<규칙>`), 아는 규칙은 켜진 기능 경로 모듈의 `CAPS`.
  판정 `domain/rules/doc_lock.py`, 잠금이 걸리는 한 곳 `ProjectManager`(`get_doc` → `DocLocked`, `list_docs` 는 뺀다),
  REST 는 `ApiContext.own_doc`·`read_doc` 이 409 `code=doc_locked`. 기능 코드는 고치지 않았다.
- **이번에 표식을 단 문서** 과제 문서로 만든 연구과제 홍보문(시작·중간·종료) — `promo.confirm`.
- **되돌리기 시험** `tests/entrypoints/test_rollback_safety.py` — `rollback_app(tmp_path, forget=…|off=…)`, `CASES` 에 한 줄씩.
- **웹** 과제 폴더의 잠김 줄·[지우기], 내 과제의 "잠긴 문서", 기능 화면의 잠김 안내(`ProblemBanner`).

## 새 규칙을 더하는 사람이 할 일
1. 문서를 만들 때 `meta = doc_lock.with_needs(meta, "<기능>.<규칙>")`.
2. 경로 모듈에 `CAPS = ("<기능>.<규칙>", …)`.
3. `test_rollback_safety.CASES` 에 한 줄.
4. `WorkDoc` 에 최상위 칸을 더하지 않는다(새 정보는 `meta`·`content` 안에), 저장 파일의 꼴을 바꾸지 않는다.

## 남은 것
- 지나간 버전(15cac56 과 그 앞)으로 되돌리면 잠기지 않는다 — 이 버전 뒤의 규칙부터 지켜진다.
- F1(원문공개 확인)·F4(보고서 올리기)가 문서에 새 규칙을 걸었으면 통합 때 표식·`CAPS`·`CASES` 를 잇는다.
