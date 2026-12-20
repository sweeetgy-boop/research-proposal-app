# ADR 0103 — 공유와 의견: 작업 문서를 보기만·의견 쓰기로 공유, 항목별 의견·해결 표시 (2026-12-21, feat/shares)

## 맥락
작업 문서(검토서·연구계획서·연구동향보고서·다듬기 …)를 동료에게 보여 주고 의견을 받는 길이 앱 안에 없었다 — 한글 파일을 메일·
메신저로 돌리고 의견이 흩어졌다. 소유자 요구:

- **사번 계정 사용자에게** 문서를 **보기만** 또는 **의견 쓰기** 권한으로 공유한다.
- **항목별 의견**과 **해결 표시**.
- **받은 사람은 본문을 고칠 수 없다.**
- 알림은 **알림 포트**로(ADR 0093).
- **공용 계정은 공유 대상·공유하는 사람에서 제외.**
- **권한은 도메인 규칙 + 시험.**
- 만들지 말 것: **여러 명 동시 편집.**

과제 폴더 틀(ADR 0092)이 공유의 자리를 이미 두었다 — `ctx.add_doc_access(name, fn)` 이 허락한 사람에게 `ctx.read_doc` 이
**지금 버전의 본문과 한글 파일만** 연다(옛 버전·버전 목록·첨부·과제·고치기·지우기는 404). 이 기능은 그 판정을 꽂고, 공유 목록·
의견·알림을 더한다.

## 선택지
**받는 사람을 어떻게 지정하나**
1. 사용자 목록에서 고르기 — 사번 계정은 HMAC 가명만 있어 이름 목록이 없다. 목록을 만들면 누가 쓰는지 다 보인다.
2. **사번을 넣는다** — 서버가 로그인과 같은 정규화·HMAC(`AuthStorePort.verify_staff`)으로 소유자 키(`staff-<12자>`)를 만들어
   **그 키만** 저장한다. 사번 원문은 저장·응답·로그에 없다. 화면에서는 "직원 1"·"직원 2"(+ 공유한 사람이 붙인 메모 이름).
   → 2. 로그인 저장소에 새 메서드는 필요 없었다(`verify_staff` 가 이미 "등록된 사번이면 다이제스트, 아니면 None").

**무엇을 공유하나**
1. 과제 단위 — 과제에 든 모든 문서가 열린다. 제안서(run)는 소유자 격리가 깊어(파일 저장소·RunManager) 손이 크다.
2. **작업 문서 단위만** — 틀의 `read_doc` 그대로. 제안서 공유는 남은 일.

**의견을 어디에 다나**
1. 문장 단위 — 문서 종류마다 문장 번호가 다르고 본문이 바뀌면 어긋난다.
2. **항목 단위** — 서식 문서는 서식 항목 key, 연구동향보고서는 구획 key, 문서 다듬기는 최종 글의 제안서 서식 항목 key,
   그 밖은 '문서 전체'(`whole`). 맨 끝에 늘 '문서 전체'. 본문이 바뀌어 항목이 없어지면 그 의견은 '문서 전체' 아래에 보인다.

**저장** — 파일(`data/shares/shares.json` + `comments/<문서 id>.json`, 700/600, flock·바꿔치기). SQLite 는 수집 문서 전용.

**사번 맞히기** — 등록되지 않은 사번에 422 를 돌려주면 등록 여부를 캐 볼 수 있다 → 한 사람이 한 시간에
`lookup_failures_per_hour`(10)번 틀리면 429(맞는 사번도 잠시 막는다). 문구에 사번을 되돌려 쓰지 않는다.

## 결정
### 도메인 (순수)
- **모델** `domain/models/shares.py`: `Share{id s-…, doc_id, owner, recipient, level: view|comment, seq, memo, created_at,
  updated_at}`, `ShareComment{id c-…, doc_id, item_key, author, author_seq(0 = 문서 주인), body, created_at, updated_at,
  resolved_at, resolved_by}`, `ShareItem{key, title, text, group}`, `SharesSettings`(config).
- **권한 표** `domain/rules/shares.py` — `role_of(doc_owner, viewer, kind, level)` → owner|commenter|viewer|admin|none,
  `allows(role, action, kind=)`:

  | 할 일 | owner | commenter | viewer | admin | none(남·공용 계정) |
  |---|---|---|---|---|---|
  | read(본문·의견 읽기) | ○ | ○ | ○ | ○ | × |
  | comment | ○ | ○ | × | × | × |
  | edit_own_comment(고치기·지우기) | ○ | ○ | × | × | × |
  | edit_others_comment | × | × | × | × | × |
  | delete_others_comment(남의 의견 지우기) | ○ | × | × | × | × |
  | resolve(해결·다시 열기) | ○ | × | × | × | × |
  | edit_body | ○ | × | × | ○(틀 규칙) | × |
  | manage(공유 만들기·바꾸기·거두기) | ○ | × | × | × | × |

  공유·의견 일은 사번 계정만 — 공용 계정이 주인인 문서도 본문 읽기·고치기(틀)만 남는다. 해결 표시가 붙은 의견은 다시 연 뒤에
  고친다(`can_change_comment`). 문서 주인은 자기 문서에 달린 남의 의견을 **지울** 수 있다(부적절한 글을 내리는 자리 —
  해결 표시와 관계없이, 화면은 확인 창을 거친다, `can_delete_comment`). 고치기는 여전히 아무도 남의 의견을 못 한다
  (2026-12-21 검토 뒤 메인 결정). '보기만' 받은 사람도 다른 받은 사람의 의견을 "직원 n" 으로 읽는다(그대로 둔다). 받는 사람 확인 `check_target`(등록 안 됨·자기 자신·사번 계정 아님 → `ShareRejected`), 순번
  `seq_for`(전에 의견을 남긴 사람은 같은 순번, 거둔 사람의 순번은 남에게 다시 주지 않는다), 이름표 `author_label`("나"·
  "문서 작성자"·"직원 n"(+ 메모는 주인에게만)), 글 정리 `clean_comment`·`clean_memo`, 본문 항목 `body_items`, 알림 문구
  `notice_title`.
- 문서 주인의 의견 쓰기도 허락했다(받은 사람의 의견에 답하는 자리). 소유자 요구의 "소유자: 공유 관리·해결·의견 읽기"에 더한 것.

### 포트·흐름·어댑터
- 포트 `application/ports/share_store.py ShareStorePort`(shares·save_share·delete_share·comments·save_comment·delete_comment·
  drop_doc). 구현 `adapters/shares/file_store.py FileShareStore`(운영), `adapters/fake/shares.py MemoryShareStore`(가짜 모드·시험).
- 창구 `application/services/share_desk.py ShareDesk` — `readable(doc, who)`(틀 훅), `role`, `items`, `share`·`update_share`·
  `revoke`·`received`·`project_summary`, `comments`·`add_comment`·`edit_comment`·`delete_comment`·`resolve`. 알림
  (`Notification(audience="user", kind="share", link="/shares/docs/<id>", actor=보낸 사람)`): 공유받음 → 받은 사람, 받은 사람의
  새 의견 → 문서 주인, 해결 → 의견 쓴 사람. 알림이 실패해도 공유·의견은 된다. 같은 사람에게 다시 공유하면 권한·메모만 바뀌고
  (200, 알림 없음) 새 공유가 아니다.
- 조립 `compose_ext/shares.py`(운영: `FileShareStore(parts.data_dir("shares"))` + `build_auth_store`, 가짜 모드: 메모리 +
  e2e 고정 계정 `ScriptedAuthStore`).
- 문서가 지워지면(정리 `ShareDesk.sweep`): 공유 목록의 문서와 의견 파일이 있는 문서(`ShareStorePort.comment_doc_ids`)를
  모두 훑고, 문서 주인(공유의 `owner`·의견의 `doc_owner` — 문서는 주인을 옮기지 않는다, 모르면 `find_doc_owner`)의
  저장소에 그 문서가 없으면 공유·의견을 지운다(`drop_doc`). 받은 문서 목록·주인의 공유 목록을 열 때는 늘, 과제 응답의
  `shares` 칸(과제마다 불린다)에서는 `sweep_interval_seconds`(60) 에 한 번. 마지막 공유를 거둘 때도 그 문서를 확인한다.
  의견 파일 600개·공유 300건 한 번 훑기 0.1초(시험은 1초 상한). 공유를 거둔 뒤 문서를 지운 경우·공유한 적 없는 문서에
  주인만 의견을 남긴 경우도 정리된다(검토 재현 시험). 지운 문서는 틀이 이미 열지 않는다(404).
- 깨진 저장 파일: `shares.json`·의견 파일이 JSON 이 아니거나 모양이 다르면 빈 목록으로 읽지 않는다(다음 저장이 기존 공유를
  덮어쓰므로). 옆에 `<이름>.corrupt-<시각>` 으로 옮기고 `ShareStoreUnreadable` — 그 파일이 남아 있는 동안 그 파일의
  읽기·쓰기는 닫힌다(공유 경로 409 "공유 정보를 읽지 못했습니다 — 관리자에게 알려 주십시오.", 공유받은 사람의 읽기는
  404, 과제 화면은 그 칸만 빠짐). 의견 파일이 깨지면 그 문서의 의견만 닫힌다. 다른 디스크 오류(`OSError`)도 같은 예외(500
  아님). 로그는 `shares.store_corrupt kind=shares|comments`·`shares.store_failed op=… error=<종류>` 뿐. 관리자가 옮긴 파일을
  살펴 치우면 다시 열린다.

### REST (`entrypoints/api/ext/shares.py`) — 사번 계정·관리자만(공용 계정 403), 관리자는 읽기만
- `POST /v1/shares {doc_id, staff_no, level, memo?}`(201 / 다시 공유 200, 422·429), `GET /v1/shares?doc_id=`(주인·관리자),
  `PATCH|DELETE /v1/shares/{id}`(주인), `GET /v1/shares/received`, `GET /v1/shares/docs/{doc_id}`(공유 보기 — 본문 항목·`can`),
  `GET|POST /v1/shares/docs/{doc_id}/comments`, `PATCH|DELETE …/comments/{id}`, `POST …/comments/{id}/resolve|reopen`.
  POST 는 모두 `/ai/` 없는 일반 요청(`guest_cap.FEATURE_PREFIXES` 에 `shares` 가 이미 있다).
- 메모 이름은 공유한 사람(문서 주인)에게만 — 관리자가 보는 공유 목록·의견 이름표에도 없다.
- 훅: `ctx.add_doc_access("shares", svc.readable)`, `ctx.add_project_field("shares", svc.project_summary)` — 과제 응답
  `project.shares = {문서 id: {shares, open_comments}}`(과제 주인·관리자, 공용 계정은 null).
- 요청 모델 `SharesCreateIn`·`SharesPatchIn`·`SharesCommentIn`·`SharesCommentPatchIn`.

### 웹 (`web/src/features/shares/`)
- 과제 폴더 패널 "문서 공유와 의견"(`projectPanels`, 사번 계정만) — 작업 문서마다 "공유 n명 · 열린 의견 m건"과 [공유·의견].
- `/shares/docs/:docId` 공유 문서 화면 — 본문 항목 읽기 전용(비어 있는 항목은 "비어 있는 항목 n개 보기"로 접음), 항목마다 의견·
  [의견 남기기](치는 동안 보내지 않는다), 주인에게는 공유 관리(사번 칸은 보낸 뒤 비운다)·[해결 표시]·문서 화면 링크, 받은
  사람에게는 "본문은 고칠 수 없습니다" 안내와 [한글 파일 내려받기]만 — 본문 고치기 단추 없음.
- `/shares/received` 공유받은 문서 목록, 위쪽 막대 [공유받은 문서](`topBarItems`, 사번 계정만, API 를 부르지 않는다).
  새 공유는 알림 종으로 온다. 메뉴 자리는 쓰지 않는다.

### 설정 `config/shares.yaml`
`enabled`, `comment_max_chars`(2000), `max_shares_per_doc`(20), `max_comments_per_doc`(500), `memo_max_chars`(20),
`lookup_failures_per_hour`(10), `sweep_interval_seconds`(60).

## 결과
- 받은 사람은 지금 버전 본문·한글 파일만 읽고 고칠 수 없다(틀의 `read_doc` + 권한 표, 시험 둘 다).
- 사번 원문은 응답·저장·로그에 없다(API 시험이 caplog·저장값·응답을, 창구 시험이 저장 파일을 본다).
- 시험: domain 권한 표 전체(6명 × 7가지)·글·이름표·본문 항목, 창구(파일 저장소), 저장소 적합성(파일·메모리), REST(흐름·권한·
  스위치 off·사번 맞히기), 웹 vitest, e2e(사번 둘, 390px).

## 되돌리는 법
`config/shares.yaml enabled: false` → `/v1/shares` 아래 404, 패널·화면·위쪽 막대 단추가 숨고 공유받은 사람은 문서를 열 수 없다.
저장된 공유·의견(`data/shares/`)은 그대로 — 다시 켜면 돌아온다. 코드를 빼려면 이 ADR 의 파일 목록(조립·경로·도메인·포트·창구·
어댑터·웹 폴더·config)을 지운다(공용 파일은 고치지 않았다).

## 남은 것
- 제안서(run) 공유 — 소유자 격리가 깊어 이번 범위 밖.
- 문서 지우기 때 바로 공유·의견을 지우는 훅(틀에 "문서 지움" 훅이 없다 — 지금은 정리 `sweep`).
- 백업 묶음에 `data/shares/` 넣기(`composition._FEATURE_BACKUP_DIRS` 한 줄 — 메인 몫).
- 의견 글 안의 사번·이름은 거르지 않는다(사람이 쓴 글 — 화면이 안내하지 않는다).
