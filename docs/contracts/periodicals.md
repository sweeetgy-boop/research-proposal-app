# 주간·월간 정기 보고서 계약 (ADR 0147)

서버 `src/rra/entrypoints/api/ext/periodicals.py`, 흐름 `src/rra/application/services/periodical_desk.py`. 기능 이름은 `periodicals`(= `/healthz features` = 웹 manifest id).

## 흐름
기간 고르기 → 자료 찾기 → 소식 고르기 → (월간: 핵심·심층 고르기) → 글쓰기 → 표지 주제·그림 고르기 → 고치기 → 확정(= 발행)

## 주소 (`/v1/periodicals` 아래)
권한: **모두** = 로그인한 누구나, **직원** = 사번 계정만, **보기** = 사번 계정과 관리자 토큰. 아니면 403. 관리자 토큰은 고치는 중인 호를 보기만 한다(`can_make`·`editable` 이 false).

| 주소 | 권한 | 보내는 것 | 하는 일 |
|---|---|---|---|
| `GET /about` | 모두 | | 종류·갈래·분야·자료원·색·글자 수 상한, `can_make`. `kinds` 에 처음 색 묶음(`palette`)과 머리 띠 자리(`strip`) |
| `GET /periods?kind=` | 보기 | | 끝난 기간, 가장 새것부터(첫째가 기본값) |
| `GET ""` | 모두 | | 지난 호 목록. 보기 권한에는 고치는 중인 호와, 읽지 못한 호(`{id, unreadable: true}`)도 |
| `POST ""` | 직원 | `{kind, day}` | 새 호 201, 이미 있으면 그 호 200 |
| `GET /{id}?edition=` | 모두 | | 보기 권한은 고치는 모양, 남과 `edition` 을 준 요청은 읽는 모양 |
| `GET /{id}/pages`·`/pdf`·`/hwpx` | 모두 | `edition` 선택 | 화면 미리보기(HTML)·PDF·한글 파일. `/pages` 의 200 응답만 우리 화면의 iframe 에 뜬다 — 스크립트를 막는 헤더(`sandbox` 포함)는 보안 미들웨어의 `PAGES_HEADERS` 가 붙인다 |
| `GET /{id}/images/{sha\|default}` | 모두 | | 표지 그림(JPEG). 공용 계정은 확정본에 쓴 것만 |
| `POST /{id}/ai/find` | 직원 | `{more}` | 202. `more` = 월간에서 달 전체를 더 찾기 |
| `POST /{id}/ai/plan` | 직원 | | 202. 월간의 핵심·심층 후보 |
| `POST /{id}/ai/write` | 직원 | `{replace}` | 202. 고친 글이 있으면 `replace` 없이는 422 `hand_written` |
| `POST /{id}/ai/topics`·`/ai/cover` | 직원 | | 202. 표지 주제 후보 3개·그림 2장 |
| `POST /{id}/ai/items` | 직원 | `{base_version, url, title, outlet, published, lane, field, why, text, replace?}` | 201. 직접 넣기. 응답에 `entered`(번호)·`notices`. 늘 따로 한 줄이다. 같은 주소(#조각까지)를 이미 넣었으면 422 `same_entry` — `replace: true` 로 다시 보내면 그 번호의 것을 바꾼다 |
| `PUT /{id}/items/{n}` | 직원 | `{base_version, title}` | 출처 제목에서 사람 이름과 직함 빼기. 새 제목의 낱말은 모두 원래 제목에 있고 차례가 같아야 한다. 이름이 남거나, 없던 말을 넣거나, 수나 뜻을 바꾸는 말("연기"·"검토")을 빼면 422 `entry_rejected`. `items[].retitled`·`title_before`(빼기 전의 제목, 이름은 ○○○). 그쪽이 제목을 바꾸지 않는 한 다시 찾아도 남고, 확정 전 알림에 "출처 제목을 고침"으로 나온다 |
| `DELETE /{id}/items/{n}?base_version=` | 직원 | | 직접 넣은 자료 빼기 |
| `PUT /{id}/picks` | 직원 | `{base_version, picks, lead}` | 소식 고르기 |
| `PUT /{id}/weeks` | 직원 | `{base_version, weeks: [{start, choice: ""\|find\|skip}]}` | 빠진 주 |
| `PUT /{id}/plan` | 직원 | `{base_version, picks, topic}` | 월간 핵심·심층 |
| `PUT /{id}/cover` | 직원 | `{base_version, topic?, title?, subtitle?, image?, palette?, strip?}` | 보낸 칸만 바꾼다 |
| `PUT /{id}/content` | 직원 | `{base_version, content}` | 글 고치기(내용 전체) |
| `PUT /{id}/proposals` | 직원 | `{base_version, slot, checked}` | AI 제안 확인 |
| `GET /{id}/progress` | 보기 | | `{version, job}` |
| `POST /{id}/stop` | 직원 | | 도는 일 멈춤 |
| `POST /{id}/check` | 보기 | | `{problems, advice}`. 저장하지 않는다 |
| `POST /{id}/fix`·`/reopen` | 직원 | `{base_version}` | 확정·다음 판 열기 |

- 일의 상태 `job.status`: `queued running stopping` 은 도는 중, `done failed stopped interrupted` 는 끝.
- 바꾸는 요청은 새 한 호를 돌려준다. 다음 요청의 `base_version` 은 그 `version` 이다. 뒤에서 도는 일도 `version` 을 올리므로 끝나면 다시 읽는다.
- `content` 의 모양은 `domain/models/periodical_content`(`kind` 로 갈린다). `hand_edited`(사람이 무엇이든 고쳤다), `Sentence.by`, 제안의 `checked` 는 보내도 듣지 않는다. `Sentence.bold` 는 글에 그대로 있는 구절 두 곳까지.
- `slots`: 자리 이름 → 화면 이름. `problems[].slot` 과 PDF 의 `data-slot` 이 같은 이름이다.
- 응답의 글은 비신뢰다(`trust: untrusted`).

## 예약 (`compose_ext/periodical_schedule`)
| 주소 | 누가 | 무엇 |
|---|---|---|
| `GET /v1/periodicals/schedule` | 직원·관리자 | `{kinds: [{kind, label, enabled, next_at, last}], can_watch, watching}`. `last` 는 `{issue, label, at, result, result_label, cost_usd}` 또는 null, `next_at` 은 한국 시간 ISO(꺼져 있으면 null) |
| `PUT /v1/periodicals/notify` `{on}` | 사번 계정 | 초안 알림 받기 — 자기 것만. 응답 `{on}` |

- `/about` 의 `notify` 는 사번 계정에만 있다. 없으면 화면이 칸을 보이지 않는다.
- `result`: `running` · `made` · `existed`(이미 있음) · `taken`(담당자가 이어받음) · `no_items` · `cost_cap` · `failed`. 화면에는 `result_label` 을 쓴다.
- 예약이 만든 호의 만든 사람 자리는 `schedule` 이다.
- 월간 예약은 확정한 주간호가 없는 주를 새로 찾는다. 어느 주인지는 호의 `advice` 에 있다(단추로 만든 월간도 같다).
- 명령은 `rra periodicals run-due`. 실패나 비용 상한이면 종료 코드 1. 예약 기록을 읽지 못해도 1이고, 다른 실행이 도는 중이면 그렇게 적고 0이다.

## 거절
`{status, detail, code}`. `detail` 은 화면에 그대로 보이는 말이다. *는 `problems` 목록이 함께 온다.

| 상태 | code | 뜻 |
|---|---|---|
| 409 | `version_conflict` | 그사이 고쳤다 — 다시 읽는다 |
| 409 | `busy` | 이 호에서 다른 일이 돈다 |
| 409 | `cannot_fix`* | 확정할 수 없는 까닭 모두 |
| 409 | `read_only`·`periodical_unreadable` | 더 새 모양의 파일·깨진 파일 |
| 422 | `text_rejected`* | 출처에 없는 수, 출처 없음, 사람 이름 |
| 422 | `entry_rejected` | 직접 넣은 자료나 고친 제목의 잘못 |
| 422 | `same_entry` | 같은 주소의 기사를 이미 넣었다 — 바꿀지 묻는다 |
| 422 | `period kind monthly_off weeks no_picks no_plan no_topic no_pictures no_painter hand_written fixed not_fixed too_many unknown_item` | 지금 할 수 없는 일 |
| 503 | `print_failed` | 파일을 만들지 못했다 |

확정을 막는 것(`problems[].code`): `no_picks no_content no_cover no_cover_title cover_suggested unchecked no_source unknown_source dropped_source number condition person figure word diagram_value diagram_shape week item_title overflow`
- `week`(자리 `flow.<월요일>`): 흐름표에서 그 주의 소식이 아니거나 그 달에 없는 주의 줄. 저장할 때도 422 `text_rejected`.
- `item_title`(자리 `items.<번호>`): 출처 제목에 사람 이름이 있다. `PUT /{id}/items/{n}` 로 고친다.

막지 않고 알리는 것(`advice`): 자료에서 찾지 못한 "세계 최초"·기관 이름(사람이 고친 글과 표지 제목), 모자란 구성(핵심 수·단계 수·시사점·제안·빈 칸), 글꼴에 없는 글자, 요약하지 못한 소식.

## 포트 (`application/ports`)
| 포트 | 하는 일 | 지킬 것 |
|---|---|---|
| `PeriodicalSourcePort` | `find(lane, period, fields)`, `read(item)` | 예외 대신 `failed`. `find.seconds_per_source` 안에 스스로 끝내고 받은 데까지 준다. 글을 저장하지 않는다 |
| `PeriodicalWriterPort` | `summarize`·`plan`·`write`·`topics` | AI 를 부르기 전에 `spending.check()`, 뒤에 `add()` |
| `CoverPainterPort` | `paint(brief)` | 한 장씩. 못 그리면 `PainterFailed` |
| `PeriodicalPagesPort`·`PeriodicalPrinterPort`·`PeriodicalHwpxPort` | `html`·`missing`, `pdf`, `render` | `PeriodicalSheet` 의 글을 옮기기만 한다. 넘친 칸은 `Printed.overflows` |
| `PeriodicalStorePort` | 호·판·그림·일 | 저장 번호 견주기, 호수는 한 번만 |
| `PeriodicalSchedulePort` | 예약 차례 기록·알림 받을 사람 | `begin` 은 차례마다 한 번만 참. `hold` 는 한 실행만 |
| `ServerWorkPort` | 백업·배포가 도는지 | 보기만 한다. 알 수 없으면 없는 것으로 |

`WriterFailed`·`PainterFailed` 의 글은 "…니다."·"…십시오." 로 끝나는 우리말 문장일 때만 화면에 보인다. 그 밖(영문·숫자·따온 글)은 정해진 말로 바뀐다.

어댑터는 `compose_ext/_periodical_parts.py` 한 곳에서 고른다. 예약 실행은 `PeriodicalDesk.do(owner, id, Step(...), spending=)` 를 차례로 부르고 끝나면 `aclose()`(API 는 꺼질 때 스스로 부른다). 예약이 만드는 호의 owner 는 사람이 아니라 `periodical_flow.SCHEDULE_OWNER`("schedule")다.
