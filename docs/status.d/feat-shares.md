# feat/shares (2026-12-21, ADR 0103) 전달 사항

## 전달한 것
- **공유** `POST /v1/shares {doc_id, staff_no, level: view|comment, memo?}` — 작업 문서를 사번 계정 사용자에게. 사번은 로그인과 같은
  정규화·HMAC 소유자 키로만 저장(원문 저장·응답·로그 없음), 화면엔 "직원 n"(+ 공유한 사람만 보는 메모 이름). 등록 안 된 사번·자기 자신 422,
  한 시간 10번 틀리면 429. `GET /v1/shares?doc_id=`·`PATCH|DELETE /v1/shares/{id}`(주인), `GET /v1/shares/received`.
- **공유 보기·의견** `GET /v1/shares/docs/{id}`(본문 항목 읽기 전용 + `can`), `…/comments` GET·POST, `…/comments/{id}` PATCH·DELETE(자기 의견,
  해결 전), `…/resolve|reopen`(주인). 관리자는 읽기만, 공용 계정 403.
- **알림**(알림 포트, kind `share`, 링크 `/shares/docs/<id>`): 공유받음 → 받은 사람, 새 의견 → 문서 주인, 해결 → 의견 쓴 사람.
- **틀 훅** `ctx.add_doc_access("shares", …)`(받은 사람에게 지금 버전 본문·한글 파일만), `ctx.add_project_field("shares", …)`
  (과제 응답 `shares: {문서 id: {shares, open_comments}}`).
- **웹** `features/shares` — 과제 폴더 패널 "문서 공유와 의견", `/shares/docs/:docId`, `/shares/received`, 위쪽 막대 [공유받은 문서].
- 저장 `data/shares/`(700/600), 스위치 `config/shares.yaml enabled`.

## 다른 기능이 쓰는 법
- 공유 여부: `ctx.services["shares"].readable(doc, principal) -> bool`. 기능 화면이 공유받은 사람에게 본문을 열 때는 틀의 `ctx.read_doc`
  (이미 이 판정을 쓴다)만 쓰면 된다.

## 남은 것
- 제안서(run) 공유(범위 밖), 문서 지움 훅(지금은 받은 목록을 읽을 때 정리), 백업 묶음 `shares`(메인 몫).
