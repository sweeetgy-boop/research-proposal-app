# feat/editor-server (2026-12-30, ADR 0132) 전달 사항

## 전달한 것
- `/v1/editor/{ref}` 다섯 주소(열기·자동 저장·버리기·저장·되돌리기), 계약 `docs/contracts/editor.md`. 제안서와 연구계획서. `config/editor.yaml enabled: false`.
- 변환·판정·충돌 규칙(`domain/rules/edit_{map,cells,conflict}`), 포트 `EditableDocPort` 와 공용 시험, import-linter 계약 3건.
- 공용 파일: `versions.section_from_pieces`, `emphasis.drop_reason`, `review.SectionReplace`, `RunManager.save_working(marks_changed=)`·`apply_edit_request` 분기,
  `RunStorePort.item_dir`(구현 3개), `guest_cap.FEATURE_PREFIXES` 의 `editor`, `composition._workspace_body_limits`(편집 저장 두 주소의 몸통 상한 — 켰을 때만).
- 공용 글 정리: `emphasis.extract`·`llm_output.strip_doc_fragments` 의 식을 되돌아가지 않게 바꿨다(결과는 같다) — 짧은 글 하나로 서버가 멈추던 문제는 **운영 중인 ④ 저장에도 있었다**.
- 공유 점검 시험: 꺼진 기능의 주소(틀이 늘 404)를 "숨긴 경로"로 세지 않게 한 줄, `shared_crawl.SHAPED` 에 `cells`. 편집 화면을 켠 앱으로도 같은 점검을 돌린다.

## 병합 뒤 메인이 할 일
- `CLAUDE.md`·`docs/status.md`·ADR 목록·`pending.md` 한 줄씩. 스위치가 꺼져 있어 `openapi.json`·`schema.d.ts` 는 바뀌지 않는다(KE-B 가 켤 때 다시 만든다).
- KE-B 가 스위치를 켤 때 `tests/entrypoints/test_shared_view_api.py FREE_BODIES` 에 두 줄(표 칸의 글)을 더한다 — 내용은 `test_editor_api.py test_free_bodies_with_the_editor_on`.
