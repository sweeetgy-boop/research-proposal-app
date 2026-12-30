# 계약 — 보면서 고치는 편집 화면 (ADR 0132, 2026-12-30)

서버(KE-A)·웹(KE-B)·AI 고치기(KE-C)·나머지 문서(KE-D)가 서로 기다리지 않게 먼저 정한 것. 모델은 `src/rra/domain/models/edit_doc.py`,
주소는 `src/rra/entrypoints/api/ext/editor.py`, 설정은 `config/editor.yaml`. 스위치가 꺼져 있으면 아래 주소는 모두 404 이고 `/healthz features.editor`
가 `false` 다. 되는 문서는 제안서·연구계획서와 작업 문서 아홉 종류(10절)다.

**2026-12-30 바뀐 곳(독립 검토 반영)**: `leftover` 가 목록이 됐다(1·6절) · 저장 응답에 `late`(4절) · 새 알림 `text_cleaned`·`memo_unreadable`·
`leftover_many`(3·7절) · 413 `edit_too_large`·503 `edit_unavailable`(5절) · 한 요청에 같은 칸 두 번은 422(4절) · `DELETE …/working` 의 `what`·`id`(4절) ·
`rev` 는 큰 수일 수 있다(4절) · 되돌린 뒤에는 다시 연다(4절).
**재확인 반영**: 새 알림 `evidence_dropped`(3절) · `DELETE …/working` 의 `id` 는 `what=leftover` 와 함께만, 아니면 422(4절) · ④ 가 불러와 함께 돌려보낸 글은 ④ 의 글로 치지 않는다(6절).
**나머지 문서(ADR 0136)**: 문단에 `mark`, 칸에 `empty`(1절) · 새 알림 `claim_shifted`(3절) · 10절.

원칙 하나: **저장의 진실은 지금 있는 것뿐이다**(제안서 문장, 작업 문서 `content`). 중립 문서는 주고받는 꼴이고, 편집기(Tiptap)의 JSON·HTML 은 서버로
오지 않는다.

## 1. 중립 문서

`GET /v1/editor/{ref}` 의 응답. `ref` 는 제안서 번호 또는 작업 문서 번호 그대로다(꼴이 달라 섞이지 않는다).

```json
{
  "ref": "20261230101500-0a1b2c3d",
  "kind": "proposal", "kind_label": "제안서",
  "title": "선로 점검 자동화 연구",
  "version": 3,
  "rev": 7,
  "saved_at": "2026-12-30T10:12:00+09:00",
  "editable": true, "ai": false, "reason": "",
  "notices": [],
  "working": {"saved_at": "2026-12-30T10:15:00+09:00", "cells": ["objective"]},
  "leftover": [],
  "cells": [
    {
      "key": "objective", "title": "연구목적", "group": "2. 연구배경 및 목적(제안사유)",
      "state": "editable", "reason": "", "shape": "lines", "bullet": "○", "required": true,
      "allow": {"blocks": ["paragraph"], "bold": true, "max_blocks": 200, "max_chars": 4000},
      "blocks": [
        {"kind": "paragraph", "id": "s3:objective:0",
         "runs": [{"text": "점검 시간을 ", "bold": false}, {"text": "절반으로", "bold": true}, {"text": " 줄인다.", "bold": false}]},
        {"kind": "figure", "id": "g:f1", "source": "figure", "caption": "추진 체계", "figure_id": "f1"}
      ]
    }
  ]
}
```

`kind_label` 은 문서 종류의 화면 이름이다(그대로 보인다 — 화면에 종류 이름표를 두지 않는다). `kind` 는 갈래를 나눌 때만 쓴다.

| 블록 `kind` | 칸 | 뜻 |
|---|---|---|
| `paragraph` | `id`·`runs`·`from?`·`locked?`·`mark?` | 한글 파일의 단락 하나(제안서는 문장 한 개 = "○ " 단락 하나). **"○ " 는 글에 넣지 않는다** — 화면이 칸의 `bullet`(서식·`slots.yaml` 이 정한 머리표, 없으면 빈 글)을 붙여 보인다. `locked: true` 는 앱이 뒤에 붙이는 글(제안자 특이사항) — 보기만. 서버는 자기가 준 잠긴 문단의 번호만 잠긴 것으로 본다 — 다른 문단에 `locked: true` 를 붙여 보내면 보통 글로 저장한다. `mark` 는 파일에서 문단 뒤에 붙는 출처 번호("[1][3]") — 보기만, 보내도 서버가 무시한다 |
| `heading` | `id`·`level`(1~3)·`runs` | 지금 두 문서에는 허용한 칸이 없다(보내면 문단으로 바뀐다). K2 가 쓴다 |
| `list` | `id`·`ordered`·`items`(runs 목록) | 위와 같다 |
| `table` | `id`·`columns[{key,title}]`·`rows[{key,title,cells{열 key: 글}}]`·`fixed_rows`·`max_rows` | `fixed_rows` 면 행이 정해진 표 — 더하거나 지울 수 없고 `key` 로 맞춘다. 아니면 순서대로 `max_rows` 까지. 칸의 글은 문자열(줄바꿈 가능, 꾸밈 없음) |
| `choice` | `id`·`options[{key,label}]`·`multiple`·`selected` | 선택 칸(설계 목록에 없어 더했다) |
| `figure` | `id`·`source`(`figure`·`photo`)·`caption`·`figure_id` | 보기만. 저장할 때 보내도 안 보내도 된다(서버가 무시한다) — 그림·사진은 기존 화면·주소로 바꾼다 |

`shape`: `line`(한 줄 칸 — 문단 하나)·`lines`(문단 여럿)·`table`·`choice`·`blank`. 빈 칸은 `blocks: []`(표·선택 칸은 빈 표·빈 선택).
칸의 `empty` 는 비워 두면 파일에 대신 나가는 글이다(없으면 빈 글). `bullet` 에 `{n}` 이 있으면 순서 번호가 들어간다("【청구항 {n}】").

칸의 `spans`(`[{row, col, rows, cols}]`)는 표에서 합쳐진 칸이다 — 왼쪽 위 자리와 크기. 화면은 가려진 자리를 그리지 않고, 저장할 때는 받은 표의 모양 그대로(가려진
자리의 값도) 보낸다. 합친 모양은 이 화면에서 바꾸지 못한다. 칸의 `places`(`{요소 번호: 문단 번호}`)는 문서 안 요소(연구보고서의 문단)가 이 칸의 어느 문단인지다 —
자리로 바로 가기에만 쓴다. 둘 다 없을 수 있다.

### 문단 번호(`id`)와 근거

- 서버가 준 번호는 `s<버전>:<칸>:<순서>` 다. **화면은 뜻을 풀지 말고 그대로 돌려보낸다** — 그 문단의 근거·출처·검토 표시가 이 번호로 이어진다.
- 새 문단의 번호는 화면이 만든다(`n:` 으로 시작, 40자까지, 한 문서 안에서 겹치지 않게).
- 문단을 **나누면** 앞 조각은 원래 번호, 뒤 조각은 새 번호 + `"from": "<원래 번호>"`. 조각이 원래 글에 그대로 있으면 근거를 이어받는다(같은 번호를 두 번 보내도 나눔으로 본다).
- **합치면** 남은 문단의 번호만 보내면 된다 — 사라진 문단의 글이 합친 문단에 그대로 들어 있으면 그 근거도 더해진다. 남은 문단에 **전부터 있던 말**이면
  합친 것이 아니다(근거를 더하지 않는다). 짧은 문단(공백 포함 10자 미만)은 합쳐도 근거를 잇지 않는다 — 그 문단에
  근거가 있었으면 `evidence_dropped` 로 알린다.
- 바로 앞 버전의 번호(`s<앞 버전>:…`)로 보내도 마지막 [저장]의 번호 표로 이어 준다. 그래도 응답의 `id_map` 은 바로 적용한다.
- 번호를 모르는 문단은 글이 같은 원래 문단이 있으면 그것으로 본다(기존 `versions.py` 규칙), 아니면 제안자가 쓴 새 글이다.
- 문단 안 줄바꿈은 제안서·연구계획서에서 **문단 나눔으로 저장**된다(한 줄 칸은 빈칸 하나로). Shift+Enter 를 새 문단으로 다루는 편이 낫다.

## 2. 칸 상태

`state` 와 화면에 그대로 보일 `reason`. 서식 등록(`config/forms`)·렌더 설정·기존 저장 규칙의 상수에서 판정한다 — 화면에 목록을 두지 않는다.

| `notes` | 직접 적은 요청 가운데 따르지 않은 것(없는 수·출처·내세우는 말, 완료로 바꾸기)과 부탁한 길이와의 차이. 한 줄씩 그대로 보인다 |
| `state` | 뜻 | `reason` 의 예 |
|---|---|---|
| `editable` | 고칠 수 있다 | (빈 글) |
| `fixed` | 다른 자리에서 정하는 칸 | "제안 입력에서 고치는 칸입니다." · "마무리 단계에서 고르는 칸입니다." · "유사과제 확인 결과로 앱이 채우는 칸입니다." · "아직 작성되지 않은 항목입니다. …" · "내용을 읽지 못한 칸이라 볼 수만 있습니다." |
| `computed` | 계산 칸 | "연구개발비 입력에서 계산하는 칸입니다." |
| `signature` | 비워 두는 칸 | "서명·날인 칸이라 비워 둡니다." · "마무리할 때 적는 칸이며 저장하지 않습니다." · "사람이 확정하는 칸이라 비워 둡니다." |

문서 전체를 고칠 수 없으면 `editable: false` + `reason`(작성 중·검토 중·이전 양식). 그때 칸의 `state` 는 그대로 두니 화면은 **둘 다** 본다.
연구계획서 참여연구원 표의 성명은 지금처럼 보이고 고칠 수 있다.

## 3. 허용 꾸밈

칸마다 `allow` — 한글 파일로 나가는 것만(`config/editor.yaml`). 붙여 넣은 글을 화면이 먼저 깎고, 서버도 한 번 더 깎아 `notices` 로 알린다.
글이 길면 자르지 않고 422 로 돌려준다. **전부터 상한을 넘던 문단·문단 수**는 그대로 둘 수 있다 — 그 칸의 다른 문단을 고쳐 저장할 수 있고, 긴 문단 자체를
고칠 때만 상한을 본다(문단 수는 지금보다 늘릴 때만).

**굵게**는 화면에서 막지 않고 **까닭을 돌려준다**. 저장한 뒤 화면·한글 파일에 실제로 나가는 굵게는 하나(`emphasis.shown_all`)이고, 거기서 빠지는 구절이
`notices` 에 온다. 화면은 그 구절의 굵게를 풀고 `message` 를 보인다.

```json
{"code": "bold_too_long", "cell": "objective", "block": "s3:objective:0", "text": "…빠진 구절…", "message": "굵게는 한 구절에 40자까지입니다."}
```

`code`: `bold_too_short`·`bold_too_long`·`bold_whole`(문단의 60% 넘음)·`bold_not_first`(문단 안 같은 말의 첫 자리가 아님)·`bold_paragraph_limit`(문단에 2곳)·
`bold_cell_limit`(칸 전체 문단 수)·`bold_repeated`(문서에서 이미 굵은 구절)·`bold_app_text`(앱이 쓴 문장)·`bold_not_allowed`(그 칸은 굵게 없음)·
`block_changed`(제목·목록·표를 문단으로 바꿈)·`text_cleaned`(글 안의 `**` 나 자료 출처 표시를 지우고 저장함 — `text` 에 저장된 글의 앞 200자. 화면은 그 문단의
글을 저장된 글로 바꿔 보이거나 알리기만 한다. 띄어쓰기만 정리한 것은 알리지 않는다)·`evidence_dropped`(짧은 문단을 합치면서 그 근거 연결이 빠짐 — `block` 은 합친 문단, `text` 는 합쳐진 짧은 글.
자동 저장에서는 처음 한 번, [저장]에서는 늘 알린다)·`check_dropped`(견주어 볼 문장의 표시가 그 문장을 고치거나 고쳐 옮기면서 빠짐 — 처음 한 번. 연구보고서는 옮긴 것인지 가릴 수 없어 잇지 않은 문장의 출처도 `evidence_dropped` 로 알린다)·`evidence_mixed`(연구보고서 — 출처를 이은 문단에 새로 쓴 글이 섞여 있음, 처음 한 번)·`claim_shifted`(앞에 항이 끼거나 빠져 청구항이 인용한 번호가 다른 항을 가리킴 — 글은 바꾸지 않는다). 연구계획서는 한글 파일에 굵게가 나가지 않아 굵게를 받지 않는다.

## 4. 주소

모두 로그인 필요, **자기 문서만**(남의 것·없는 것 404, 공유받은 사람도 404 — 공유 화면은 그대로). 관리자는 기존 편집 주소와 같은 범위. AI 를 부르지 않는다.

| 주소 | 몸통 | 응답 |
|---|---|---|
| `GET /v1/editor/{ref}` | | 중립 문서(자동 저장해 둔 글을 얹은 것) |
| `GET /v1/editor/{ref}?version=N` | | 그 버전의 중립 문서, `editable: false`, 작업 사본 없이 |
| `PUT /v1/editor/{ref}/working` | `{base_version, base_rev, screen, seq, cells}` | **자동 저장** `{version, rev, saved, late, saved_at, rebased, id_map, notices}` |
| `DELETE /v1/editor/{ref}/working?base_version=&base_rev=&what=&id=` | | 버리기 `{version, rev}`. `what`: `all`(기본 — 자동 저장해 둔 글과 남은 글 모두)·`working`(자동 저장해 둔 글만)·`leftover`(남은 글만, `id` 를 주면 그 하나만). `id` 를 `what=leftover` 없이 보내면 422 — 아무것도 지우지 않는다. 번호가 다르면 409 — 보지 못한 글을 지우지 않는다 |
| `POST /v1/editor/{ref}/versions` | 위와 같음 + `note`(200자) | **[저장]** `{version, rev, saved, late, saved_at, rebased, id_map, notices}` — 같은 내용이면 `saved: false, late: false`, 버전 그대로 |
| `POST /v1/editor/{ref}/restore` | `{version, base_version, base_rev}` | 그 버전의 내용으로 새 버전 `{version, rev, saved}`. 글이 통째로 바뀌므로 번호 표가 없다 — **화면은 `GET` 으로 다시 연다**. 쓰던 글은 `leftover` 로 간다 |

- `cells`: `[{"key": "objective", "blocks": [ … ]}]` — **지금 버전에서 달라진 칸만** 보낸다(칸은 통째로). 보내지 않은 칸은 자동 저장해 둔 것이 그대로다.
  `versions` 의 `cells` 는 비워도 된다(자동 저장해 둔 것을 버전으로). 한 요청에 같은 칸을 두 번 넣으면 422 — 아무것도 저장되지 않는다.
- 몸통은 `config/editor.yaml max_body_bytes`(6 MB)까지 — 글 칸 하나를 허용한 만큼 가득 채워도 들어간다. 넘으면 413 `edit_too_large`: 칸을 나눠 자동 저장한 뒤
  `versions` 를 빈 `cells` 로 보낸다. 작업 문서는 문서 전체 상한(`projects.yaml max_doc_bytes`)이 따로 있어 [저장]이 422 일 수 있다.
- 버전 목록·비교는 기존 주소: 제안서 `GET /v1/runs/{id}/versions`·`/versions/diff`, 작업 문서 `GET /v1/docs/{id}/versions`. 되돌리기도 제안서는 기존
  복원(`RunManager.revert`), 작업 문서는 옛 내용을 기존 저장 규칙에 통과시켜 새 버전으로 남긴다. 기록은 지워지지 않는다.
- 응답에는 문서 내용이 없다. **저장 응답이 와도 편집기 내용을 다시 넣지 않는다**(한글 조합이 깨진다). `id_map`(`{옛 번호: 새 번호}`)으로 번호만 바꾸고,
  `notices` 의 굵게만 푼다. 번호를 못 바꿨어도 글이 같으면 이어진다.

### 자리로 바로 가기

편집 화면 주소에 `?at=<칸 key 나 요소 번호>` 를 붙이면 그 자리에서 연다(`web/src/features/editor/places.ts`, 단추는 `EditorLink at=`). 문서 종류를 묻지 않는다.
찾는 차례는 그 key 의 칸 → `places` 에 그 번호가 있는 문단 → `<at>.` 으로 시작하는 첫 칸이다. 글 칸은 그 문단의 끝에 커서를 두고, 고칠 수 없는 칸은 칸에 초점을
둔다. 한 번 가면 주소에서 지운다. 없는 자리면 맨 위에서 열고 "찾는 자리가 없어졌습니다" 한 줄을 보인다.

### 같은 화면의 자동 저장

`screen` 은 화면을 열 때 만드는 임의 글자(40자까지), `seq` 는 그 화면이 보낼 때마다 1씩 느는 수다(자동 저장·[저장] 공용).

- 응답의 `rev` 를 다음 `base_rev` 로 쓴다. 응답을 잃어 옛 `base_rev` 를 보내도, 그 뒤의 저장이 모두 **같은 `screen`** 것이면 받는다.
- `seq` 가 이미 받은 것보다 크지 않은 저장(늦게 도착한 것·같은 요청의 재시도)은 받지 않고 `saved: false, late: true` 로 지금 번호를 돌려준다.
  **`late: true` 는 "이 요청으로는 아무것도 저장하지 않았다"** 는 뜻이다. 화면은 받은 `version`·`rev`·`id_map` 을 적용하고, 지금 화면의 글을 **새 `seq`** 로 다시
  보낸다([저장]이었으면 [저장]으로) — 이미 들어간 글이면 `saved: false, late: false` 로 끝나므로 두 번 저장되지 않는다. [저장] 단추의 "저장됐습니다"는 `late: false` 일 때만.
- `saved: false, late: false` 는 "지금 버전과 같은 글이라 새 버전이 없다"는 뜻이다(잃은 것이 없다).
- 늦은 저장이라도 그 사이 **다른 화면의 새 버전**이 생겼으면 409 다(자기 화면의 마지막 [저장]으로 이어질 때만 위 응답이 온다).
- `rev` 는 1씩 느는 수가 아닐 수 있다(기록 파일을 새로 만들면 아주 큰 수에서 시작한다 — `Number.MAX_SAFE_INTEGER` 안). 견주거나 계산하지 말고 그대로 돌려보낸다.

## 5. 오류 (problem+json)

| 상태·`code` | 언제 | 화면이 할 일 |
|---|---|---|
| 409 `edit_conflict` | 다른 화면이 먼저 저장(버전 또는 자동 저장), AI 다시 쓰기가 **끝나** 글이 바뀜 | 아래 |
| 409 `edit_locked` | 작성·다시 쓰기·검토가 **도는 중**이거나 이전 양식 | `detail` 을 보이고 읽기 전용. 내 글은 지우지 않는다 |
| 409 `doc_locked` | 이 버전이 모르는 문서(ADR 0108) | 기존과 같다 |
| 422 `cell_not_editable` | 고칠 수 없는 칸을 바꿔 보냄 | `detail` = 칸 이름과 까닭. 아무것도 저장되지 않는다 |
| 422 `edit_rejected` | 칸·표·선택의 꼴이 맞지 않음, 글이 너무 김, 문서의 저장 규칙이 거절 | `detail` 을 보인다 |
| 413 `edit_too_large` | 몸통이 상한을 넘음(4절) | `detail` 을 보이고 칸을 나눠 보낸다 |
| 503 `edit_unavailable` | 자동 저장 기록을 읽거나 쓰지 못함(디스크 등) | 글을 쥔 채 잠시 뒤 다시 보낸다. 아무것도 저장되지 않았다 |
| 422 `editor_unsupported` | 아직 이 화면에서 못 여는 문서 종류 | 기존 화면으로 |
| 404 | 남의 것·없는 것·스위치 꺼짐 | |

409 `edit_conflict` 에는 `conflict` 가 붙는다. 서버는 **아무것도 덮어쓰지 않는다**.

```json
{"status": 409, "code": "edit_conflict", "detail": "다른 화면에서 고쳤습니다. 내 글은 지우지 않았습니다.",
 "conflict": {"kind": "version", "version": 4, "rev": 9, "base_version": 3, "saved_at": "…", "by": "ai",
              "cells": [{"key": "method", "title": "연구 방법 및 주요내용"}]}}
```

`kind`: `version`(새 버전) · `working`(다른 화면의 자동 저장). `by`: `person`·`ai`·`unknown`. `cells` 는 달라진 고칠 수 있는 칸.
화면은 내 글을 쥔 채 [내 글 보관]·[최신 열기]·[비교]를 보인다. 비교는 `GET` 으로 최신을 받아 화면에서 한다. 내 글로 계속하려면 최신의 `version`·`rev` 로 다시
보낸다 — 사람이 고른 뒤에만.

## 6. 보고 있는 동안 AI·다른 동작이 문서를 바꾼 경우

| 일 | 서버 | 화면 |
|---|---|---|
| 그림이 뒤늦게 붙음·그림/사진/근거 표시를 바꿈(고칠 수 있는 칸의 글은 같음) | 충돌이 아니다. 자동 저장해 둔 글을 새 버전 위로 옮기고 `rebased: true` + `id_map` | 번호·버전만 바꾼다. 새 그림은 다음에 열 때 |
| 그림 그리는 중 | 고칠 수 있다. `notices` 에 `figures_drawing` | 안내만 |
| 사람이 비운 동향 구획이 있음 | 고칠 수 있다. `notices` 에 `layout_note`. 출처 없는 새 글이 있으면 [저장] 전체가 422 — `detail` 이 그 구획과 고칠 곳을 말한다 | 안내만 |
| 1차·최종 검토 중, 처음 작성 중 | 열면 `editable: false`, 저장은 409 `edit_locked`. 자동 저장해 둔 글은 남는다 | 끝나면 다시 연다 |
| 자동 저장해 둔 글이 있을 때 최종 검토·마무리 | 기존 규칙대로 시작이 거절된다(먼저 저장하거나 버린다) — 굵게만 바꾼 것도 같다 | |
| 다시 쓰기(`POST /v1/runs/{id}/regenerate`) | **자동 저장해 둔 글이 있으면 다시 쓰기 요청 쪽이 409 로 거절된다**("저장하지 않은 임시 편집이 있습니다 …" — 이 주소의 응답이라 `edit_conflict` 가 아니다). 시작된 뒤 도는 동안의 저장은 409 `edit_locked`(열면 `editable: false`), 끝나 글이 바뀐 뒤의 저장은 409 `edit_conflict`(`by: "ai"`) | 다시 쓰기 전에 [저장] 또는 버리기를 고르게 한다. 그 밖은 위 5절 |
| 검토 의견 반영, 다른 화면의 편집 저장 | 글이 바뀌었으므로 409 `edit_conflict` | 위 5절 |
| 최종 검토를 받은 뒤 고쳐 저장 | 기존대로 "최종 검토 이후 수정" 건수가 오른다 | |

### 남은 글(`leftover`)

자동 저장해 둔 글을 더는 문서 위에 얹을 수 없게 되면 버리지 않고 `leftover` 목록에 쌓는다(새 것 먼저, 없으면 `[]`). 화면은 "저장하지 않은 이전 글이 있습니다" 와 함께 보이고,
사용자가 지울 때 `DELETE …/working?what=leftover&id=…` 를 부른다.

```json
"leftover": [{"id": "l12", "base_version": 3, "saved_at": "…", "cells": [{"key": "method", "title": "연구 방법 및 주요내용", "text": "문단마다 한 줄"}]}]
```

- 생기는 때: 글이 바뀐 새 버전이 생김 · 되돌리기 · 기존 ④ 화면이 임시 저장을 바꿔 쓰거나 버림(④ 의 새 임시 저장에 없거나 글이 다른 칸) · 설정이 바뀌어 얹을 수 없게 됨.
- 지금 버전의 글과 같은 칸, 이미 목록에 있는 같은 글은 다시 쌓지 않는다. ④ 화면이 **자기가** 둔 임시 저장을 고치거나 버린 것도 쌓지 않는다.
  ④ 가 편집 화면의 글을 불러와 그대로 함께 돌려보낸 것은 여전히 편집 화면의 글이다 — 뒤에 ④ 가 빼거나 바꾸면 쌓는다.
- 20묶음까지. 넘으면 가장 오래된 둘을 한 묶음으로 **합친다**(글은 지우지 않는다) — 이때부터 `notices` 에 `leftover_many`. 서버가 스스로 지우는 일은 없다.

기존 ④ 편집 화면이 임시 저장을 바꾸면 그 글이 여기에도 보인다(같은 작업 사본을 쓴다). 열려 있던 편집 화면의 다음 저장은 409 `working` 이다.

## 7. 저장되는 자리

- 제안서: 버전·임시 저장 파일의 꼴은 그대로다. 작업 문서: `content` 의 꼴은 그대로다.
- 새 파일 하나 — 그 제안서·문서 폴더 안의 `editor_working.json`(번호 `rev`·자동 저장해 둔 칸·남은 글). 옛 코드는 이 파일을 모르고 지나간다. 폴더와 함께
  백업되고 지워진다.
- 그 파일이 깨졌으면 `editor_working.json.corrupt-<시각>` 으로 남기고 읽을 수 있는 데까지 살려 새로 시작한다 — `notices` 에 `memo_unreadable` 이 다음 [저장]·버리기까지 온다.
  저장된 버전에는 영향이 없다. 잠깐 읽지 못한 것(디스크 오류)은 깨진 것이 아니다 — 503.

## 8. AI 고치기·다른 문서가 쓰는 자리

- AI 고치기: 9절. 저장하지 않는다 — 화면에 적용한 글은 위 자동 저장으로 온다.
- 다른 문서: 10절. 작업 문서가 아닌 것(새 저장 방식)만 `EditableDocPort` 구현을 더하고 포트 시험(`tests/application/test_editable_doc_port.py`)에 한 줄을 넣는다.

## 9. 고른 문단을 AI 로 고치기 (ADR 0134·0145)

**아무것도 저장하지 않는다.** 후보와 차이만 준다. 자기 문서만(공유받은 사람은 404). 화면을 떠나거나 [취소]하면 요청을 끊는다 — 서버가 AI 호출을 멈춘다(499). 공용 계정의 AI 사용량으로 센다.

`GET /v1/editor/ai/actions` — 고치는 방식과 상한. `config/editor.yaml ai` 의 것이라 화면에 적어 두지 않는다.

```json
{"actions": [{"key": "shorten", "label": "짧게", "description": "뜻은 그대로 두고 군더더기를 덜어 냅니다.", "instruction": false},
             {"key": "custom", "label": "직접 입력", "description": "어떻게 고칠지 직접 적습니다.", "instruction": true}],
 "max_paragraphs": 10, "max_chars": 4000, "max_instruction_chars": 300}
```

`POST /v1/editor/{ref}/ai/rewrite`

```json
{"base_version": 3, "base_rev": 7, "cell": "method", "action": "official", "instruction": "",
 "blocks": [{"kind": "paragraph", "id": "s3:method:0", "runs": [{"text": "점검 체계를 구축한다. 역 두 곳에서 해 본다."}]}]}
```

- `blocks` = 고른 문단의 **지금 화면의 글**(저장하지 않은 글도 된다). 글 칸(`line`·`lines`)의 문단만. 잠긴 문단·예상 성과(안) 줄은 받지 않는다. `from` 이 있으면 함께 보낸다(근거를 찾는다).
- `instruction` 은 `instruction: true` 인 방식에서만 쓰고 비면 422. 다른 방식에 적은 것은 보지 않는다.
- `base_rev` 가 서버와 달라도 된다(저장하지 않으므로). `base_version` 이 옛 것이면 그 칸의 글이 같을 때만 되고, 다르면 409 `edit_conflict`(5절).

응답 200:

```json
{"cell": "method", "action": "official", "status": "ok", "message": "", "notes": [],
 "changes": [{"id": "s3:method:0", "state": "changed", "before": "점검 체계를 구축한다. 역 두 곳에서 해 본다.",
   "blocks": [{"kind": "paragraph", "id": "s3:method:0", "from": null, "locked": false, "runs": [{"text": "점검 체계를 구축한다.", "bold": false}]}],
   "diff": [{"op": "same", "text": "점검 체계를 구축한다."}, {"op": "del", "text": " 역 두 곳에서 해 본다."}],
   "notices": [{"code": "number_lost", "level": "warn", "message": "원래 글에 있던 수가 없어졌습니다.", "items": ["두 곳"],
     "spots": [{"before": "역 두 곳에서 해 본다.", "after": ""}]}],
   "dropped": [{"text": "역 5곳에서 시험한다.", "reason": "number", "message": "원래 글에 없는 수가 들어 있습니다."}]}]}
```

| 칸 | 뜻 |
|---|---|
| `status` | `ok` 적용할 것이 있다 · `none` 받아들일 글이 없다(`message` 를 보인다) · `failed` AI 가 답하지 못했다(`message`, `changes` 는 빈 목록) |
| `state` | `changed` · `same` 고칠 것이 없었다 · `kept` 원래 글을 둔다 |
| `blocks` | 그 자리에 들어갈 문단들. 첫 문단이 원래 번호를 잇고, 나뉜 나머지는 새 번호 + `from`. 저장할 때 그대로 보낸다. `changed` 가 아니면 보낸 문단 그대로 |
| `diff` | 낱말 단위. `same`+`del` 을 이으면 `before`, `same`+`add` 를 이으면 고친 글(문단 사이는 줄바꿈). 화면은 다시 셈하지 않는다 |
| `notices` | 적용하기 전에 볼 것. 막지 않는다. `message`·`items` 와 `spots`(원래 글과 고친 글의 자리 — 한쪽에만 있으면 다른 쪽은 빈 글)를 보인다(`code` 는 보이지 않는다). `level`: `warn` 뜻이 바뀌었을 수 있다 · `faint` 꾸밈말이 더해지거나 빠졌거나 결만 다르다. 경고가 먼저 온다. 화면은 준 단계대로 나누어 보이기만 한다 |
| `dropped` | 받아들이지 않고 뺀 문장과 까닭. 허용 글 어디에도 없는 수·기관·출처·사람 이름(법령·제품 이름, 인터넷 주소 포함)과 글이 아닌 것뿐이다. 그 밖의 다름은 버리지 않고 `notices` 로 알린다. `message` 를 보인다(`reason` 은 보이지 않는다) |

단계는 서버가 정한다(`rules/edit_levels`, ADR 0148).

- **경고**: 대상·수·단위·짝·조건·한정·부정·때(예정·규칙·완료)·할 일·기관·출처가 바뀐 것, 없던 장비·장소·방법·조직·자료·횟수·때가 끼어든 것, 조건이나 할 일이 빠진 것.
- **옅은 표시**: 꾸밈말이 더해지거나 빠진 것, 결만 달라진 것. 두 구절을 `spots` 로 준다.
- 같은 뜻의 다른 꼴("10mm보다 짧으면" ↔ "10mm 미만이면")은 어느 쪽도 띄우지 않는다.

규칙이 바뀌었다고 아는 것은 늘 보인다. 규칙이 의심만 하는 것은 견주는 AI(`stages.editor_compare`)에 무엇이 바뀌었는지 갈래와 구절로 묻는다: 수·부정·조건·때·기관·출처의 의심은 그 갈래가 같다고 콕 집어 답했을 때만, 나머지는 쓸 수 있는 답이 아무것도 짚지 않았거나 바로 그 자리를 짚었을 때 사라진다. AI 가 옅게 본 것도 규칙이 조건·때·기관·출처·대상·방향이 바뀐 것으로 보면 경고로 올린다. 구절이 실제 글에 없는 답은 쓰지 않는다. 쓸 수 있는 답이 없으면 의심을 모두 경고로 보이고 견주지 못했다고 적는다.

오류는 5절과 같다: 404 · 409 `edit_locked`·`edit_conflict`·`doc_locked` · 422 `cell_not_editable`·`edit_rejected`. AI 의 실패는 오류가 아니라 `status: failed` 다.

[적용]하는 쪽: 편집기의 지금 글이 보낸 글과 굵게까지 같을 때만 바꾸고, 아니면 바꾸지 않고 알린다. 여러 문단을 한 동작으로 바꾼다(실행 취소 한 번). 바꾼 뒤의 저장은 여느 편집과 같다.

칸의 `allow.ai` 가 `false` 면(청구항, 이름·연락처 칸) 단추를 보이지 않는다. 그래도 보내면 422 `edit_rejected`. 이름·연락처 칸은 서식 등록에 `personal: true` 로 적는다.

근거: 제안서는 인용한 자료의 글, 작업 문서는 문서에 적혀 있는 것만(`rules/edit_grounds` — ADR 0136 의 표). 근거를 적어 두지 않는 종류는 고른 글과 같은 칸의 글만으로 고친다.

사내 자료를 외부로 보내지 않는 설정(`external_llm.include_internal: false`)이면 사내 자료를 인용한 문단과, 글의 출처를 알 수 없는 문서(연구계획서와, 연구동향보고서가 아닌 작업 문서)는 AI 를 부르지 않고 `status: none` 과 안내를 준다.

## 10. 작업 문서의 칸 (ADR 0136)

칸 표는 `src/rra/domain/rules/edit_tables.py`, 여는 종류와 허용 꾸밈은 `config/editor.yaml documents`. 저장은 공용 `PUT /v1/docs/{id}` 와 같은 길
(`entrypoints/api/doc_content.checked_content` — 글자 정리 → 서식 값 → 그 기능의 저장 규칙 → 보고서 규칙)을 지난다. 거절 문구는 422 `edit_rejected` 의 `detail` 이다.
자동 저장은 저장 규칙을 지나지 않는다(쓰던 글을 막지 않는다) — 거절은 [저장]·되돌리기에서만 온다.

| 종류 | 고치는 칸 | 보기만 |
|---|---|---|
| `report` | 별지 제6호의 글·선택·표 | 서명 |
| `feasibility_review` | 글 칸 | 확정 등급·사유 등 비워 두는 칸 |
| `refined_proposal` | 최종 글(고치면 "직접 고침") | 제안자 정보 |
| `trend_report` | 문장이 있는 구획(출처 번호는 `mark`) | 주제·찾은 자료원·출처 목록, 만들 때부터 문장이 없는 구획(사람이 비운 구획은 고칠 수 있다) |
| `prior_art` | 요약, 대비 표 | 검색 결과 표 등 앱이 가져온 칸 |
| `invention_disclosure` | 글 칸 | 앱 칸, 발명자·기여도 등 사람이 적는 칸 |
| `patent_spec` | 명세서 글, 부호 표, 청구항 | 부호·청구항 점검 |
| `promo` | 만든 갈래의 제목·본문·장면 | 문의처 |
| `slides` | 슬라이드마다 글머리 | 표, 발표자·부서 |
| `final_report` | 표지·서지의 글, 요약문, 장·절·부록 제목, 본문, 표(칸의 글·제목·주석), 그림 제목·주석, 참고문헌, 실용화 추진제안서 | 서론·결론의 장 제목, 그림 파일, 셈하는 값(번호·면수 …) |

- `final_report` 는 표·그림 사이의 글이 칸 하나다(`<절 번호>.<순서>`). 글 속의 "표 2.1" 은 저장할 때 표식으로 되돌린다. 저장은 공용 길이 아니라 그 기능의 저장
  길(포트 `OwnSavePort`)을 지난다. 주인만 연다(관리자·공유받은 사람 404), 쓰는 중이면 보기만, 스위치가 꺼지면 422. 문단의 `mark` 는 출처와 "확인 필요 …"·까닭이다.

- 청구항 문단은 인용을 글 앞에 적는다: "제2항에 있어서, …". 앞의 번호("【청구항 3】")는 화면이 붙이고, 글에 적으면 지운다(`text_cleaned`).
- [저장]이 새 버전을 만들면 `state` 가 `editable` 이 아닌 칸과 `mark` 가 바뀔 수 있다 — `GET ?version=<새 버전>` 으로 그것만 다시 읽는다.
- 열지 않는 종류: `budget_estimate`·`expected_outcomes`·`self_check`·`plan_self_eval` — 422 `editor_unsupported`.
- 문서를 더하려면: `edit_tables` 에 표 하나, `compose_ext/editor.py profiles` 한 줄, `config/editor.yaml documents` 한 구획, 그 화면에 `EditorLink` 한 줄,
  `tests/entrypoints/editor_doc_cases.CASES` 한 줄(빠지면 시험이 실패한다).
