# feat/patent-filed-mark (2026-12-21, E1 — ADR 0104 덧붙임) 전달 사항

## 전달한 것
- 과제 폴더 **[특허 출원 완료] 표시**(켬/끔, 켠 날짜만) — 패널 "특허 출원 완료 표시"(모든 과제), 켤 때 확인 창.
- REST `GET/PUT /v1/patents/projects/{project_id}/filing`, 과제 응답 칸 `patents = {filed, filed_on}`.
- 저장 `data/patents/filing/<소유자 키>/<과제 id>.json`(700/600, 깨진 파일 `*.corrupt-<시각>` 격리).
- 홍보문(E2)이 읽는 서비스: `ctx.services["patents"].patent_filing(owner, project_id)`·`ctx.services["outcomes"].chose_patent(owner, project_id)`.

## 메인이 할 것
- 백업 묶음 줄 `_FEATURE_BACKUP_DIRS["patents"] = ("patents", "filing")`, openapi 재생성, import-linter 계약(특허 표시 저장소는 문서·AI 를 읽지 않는다).
