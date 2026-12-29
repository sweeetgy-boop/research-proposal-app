# ADR 0136 — 보면서 고치는 편집 화면을 나머지 문서로: 칸 표 하나로 읽는다 (2026-12-30, feat/editor-docs)

계약은 `docs/contracts/editor.md`, 서버는 ADR 0132, 화면은 ADR 0133. 스위치 `config/editor.yaml enabled` 는 꺼진 채다.

## 배치
| 층 | 파일 | 하는 일 | 모르는 것 |
|---|---|---|---|
| domain/rules | `edit_tables.py` | **칸 표** — 문서 종류마다 어느 자리의 값이 어떤 모양의 칸인지, 왜 잠기는지. 상한·이름은 그 기능의 규칙에서 가져온다 | 저장소, 화면, 설정 파일 |
| domain/rules | `edit_slots.py` | 칸 표로 저장된 내용을 읽고, 고친 칸만 제자리에 되돌려 놓는다(출처·청구항·행의 딸린 값을 잇는다) | 문서 종류 |
| domain/rules | `report_phase.py`(기존) | 보고서 저장 규칙 한 자리 — 공용 저장 길과 편집 화면이 함께 쓴다 | |
| application | 없음 | `EditableDocPort`·`EditDocument` 를 그대로 쓴다 | |
| adapters/editing | `form_doc.py`(기존) | 작업 문서 어댑터 하나 — 칸 표를 받아 읽고, 넘겨받은 저장 규칙을 지나 저장한다 | 문서 종류, 업무 규칙 |
| compose_ext | `editor.py`(기존) | 종류 → 칸 표를 잇는다 | |
| entrypoints/api/ext | `editor.py`(기존) | 저장 규칙 훅을 넘긴다 | 규칙의 내용 |
| config | `editor.yaml documents` | 어느 종류를 열고 무엇을 허용하는가 | |
| web/features | `editor/`(기존), 문서 화면마다 `EditorLink` 한 줄 | 단추. 업무 규칙은 다시 셈하지 않는다 | |
