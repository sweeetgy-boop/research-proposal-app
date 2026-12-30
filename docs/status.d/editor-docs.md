# feat/editor-docs (2026-12-30, ADR 0136) 전달 사항

## 전달한 것
- 편집 화면이 작업 문서 아홉 종류를 연다: `domain/rules/edit_{tables,slots}.py`(칸 표와 되돌리기), `config/editor.yaml documents` 아홉 구획. 스위치를 켠다(제안서·연구계획서도 함께 — 되돌리기는 `enabled: false` + API 재시작).
- 문서 화면 일곱 곳(타당성·동향·특허·홍보문·발표자료·다듬기·과제 폴더 보고서)에 [문서 모양으로 고치기].
- 공용 파일: `entrypoints/api/project_routes.py` 의 저장 전 검사를 `entrypoints/api/doc_content.py` 로 옮김(동작 그대로 — 편집 화면이 같은 길을 쓴다),
  `pyproject.toml` 계약 2건 추가·1건에 모듈 추가, 공유 견본에 자가 점검 목록 꼴과 발표자료 `placeholder`.
- [AI로 고치기]를 편집 화면에 끼움(ADR 0134 의 남은 일) — **스위치는 끈 채**. 켜면 아홉 종류 모두에서 되고, 청구항과 이름·연락처 칸은 맡기지 않는다. 서식 등록에 `personal: true`(별지 제6호 두 칸·수행기준 제2호 두 칸).
- 편집 화면의 빈틈 네 가지(띄어쓰기·자기 저장과의 충돌·다시 열기·받지 않은 칸 버리기)를 먼저 고침.
- 검토 뒤: 띄어쓰기로 저장이 거절되던 것, 늦은 저장이 닿을 때 한글 조합·빈 줄·굵게를 잇는 것(`web/e2e/editor-late.spec.ts`), 비운 동향 구획, 인용 없는 인용항.
- 사용 설명: `docs/pilot-guide.md` §2.5 와 작성 가이드(`features/guide/EditorNote.tsx`) "문서 모양으로 고치기".
- 휴대전화 폭에서 [오류·건의] 단추가 ④ 그림 카드의 단추를 가리던 좁은 구간(`FigureCard` 단추 줄의 오른쪽을 비움).

## 병합 뒤 메인이 할 일
- `CLAUDE.md`·`docs/status.md`·ADR 목록·`pending.md` 한 줄씩. `openapi.json`·`schema.d.ts` 는 스위치를 켜서 편집 화면의 주소가 더해졌다. 새 의존성·DB 변경 없음.

## 사람이 할 일
- 배포 뒤 ADR 0133 "손으로 볼 것" 표를 청구항·출처가 있는 문서로도 한 번. AI 고치기는 꺼 두었다(`ai.enabled: false` — 실제 AI 측정이 기준에 못 미침).
