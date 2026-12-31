# 주간·월간 정기 보고서 계약 (ADR 0147)

서버 `src/rra/entrypoints/api/ext/periodicals.py`, 흐름 `src/rra/application/services/periodical_desk.py`. 기능 이름은 `periodicals`(= `/healthz features` = 웹 manifest id).

## 흐름
기간 고르기 → 자료 찾기 → 소식 고르기 → (월간: 핵심·심층 고르기) → 글쓰기 → 표지 주제·그림 고르기 → 고치기 → 확정(= 발행)

## 주소 (`/v1/periodicals` 아래)
권한: **모두** = 로그인한 누구나, **관리자** = 관리자 토큰만. 아니면 403 이고, 관리자 전용 주소는 본문과 주소를 읽기 전에 거절한다(`api/gated.py` — 값이 틀려도 422 가 아니라 403). 누가 만든 호든 관리자가 이어서 고친다.

직원과 공용 계정은 **확정본만** 읽고 내려받는다. 확정한 적 없는 호는 목록에 없고 번호를 넣어도 404 다(쪽·PDF·한글·그림도). 한 번 확정한 호를 다시 고치는 동안에는 전의 확정본이 그대로 보인다. 응답은 읽는 모양뿐이라 재료·까닭·고치는 상태가 없다. `periodicals.yaml staff_sees_draft: true` 면 직원(공용 계정 아님)이 한 번도 확정하지 않은 초안도 읽는 모양으로 본다 — 기본은 false(2026-12-31 소유자 결정).

소식의 `facts`(대조용 수)는 누구의 응답에도 없다. 저장 파일과 서버의 숫자 대조는 그대로이고, 걸리면 까닭에 "원문에서 확인되지 않는 숫자: ○○" 처럼 걸린 수만 적는다.

| 주소 | 권한 | 보내는 것 | 하는 일 |
|---|---|---|---|
| `GET /about` | 모두 | | 종류·갈래·분야·자료원·색·글자 수 상한, `can_make`. 관리자가 아니면 `{can_make: false}` 뿐이다(`notify` 는 아래 예약). `limits.pictures_per_round`(한 번에 그리는 장수)와 `picture_usd`(한 장의 예상 비용, 그릴 수 없으면 없음). `kinds` 에 처음 색 묶음(`palette`)과 머리 띠 자리(`strip`) |
| `GET /periods?kind=` | 관리자 | | 끝난 기간, 가장 새것부터(첫째가 기본값). 오늘이 말일이면 이달이 둘째에 `over: false` 로 있다 |
| `GET ""` | 모두 | | 지난 호 목록. 관리자에게는 고치는 중인 호(`working`)와, 읽지 못한 호(`{id, unreadable: true}`)도 |
| `POST ""` | 관리자 | `{kind, day}` | 새 호 201, 이미 있으면 그 호 200 |
| `GET /{id}?edition=` | 모두 | | 관리자는 고치는 모양, 남과 `edition` 을 준 요청은 읽는 모양 |
| `GET /{id}/pages`·`/pdf`·`/hwpx` | 모두 | `edition` 선택 | 화면 미리보기(HTML)·PDF·한글 파일. `/pages` 의 200 응답만 우리 화면의 iframe 에 뜬다 — 스크립트를 막는 헤더(`sandbox` 포함)는 보안 미들웨어의 `PAGES_HEADERS` 가 붙인다 |
| `GET /{id}/images/{sha\|default}` | 모두 | | 표지 그림(JPEG). 관리자가 아니면 확정본에 쓴 것만 |
| `POST /{id}/ai/find` | 관리자 | `{more}` | 202. `more` = 월간에서 달 전체를 더 찾기 |
| `POST /{id}/ai/plan` | 관리자 | | 202. 월간의 핵심·심층 후보 |
| `POST /{id}/ai/write` | 관리자 | `{replace, fill}` | 202. 고친 글이 있으면 `replace` 없이는 422 `hand_written`. `fill: true` 는 월간에서 비어 있는 묶음(응답의 `to_write`)만 이어 쓴다 |
| `POST /{id}/ai/topics`·`/ai/cover` | 관리자 | | 202. 표지 주제 후보 3개·그림 2장 |
| `POST /{id}/ai/compare` | 관리자 | | 202. 아직 견주지 않은 글만 자료와 견준다. 글은 바꾸지 않는다 |
| `POST /{id}/ai/items` | 관리자 | `{base_version, url, title, outlet, published, lane, field, why, text, replace?}` | 201. 직접 넣기. 응답에 `entered`(번호)·`notices`. 늘 따로 한 줄이다. 같은 주소(#조각까지)를 이미 넣었으면 422 `same_entry` — `replace: true` 로 다시 보내면 그 번호의 것을 바꾼다 |
| `PUT /{id}/items/{n}` | 관리자 | `{base_version, title}` | 출처 제목에서 사람 이름과 직함 빼기. 새 제목의 낱말은 모두 원래 제목에 있고 차례가 같아야 한다. 이름이 남거나, 없던 말을 넣거나, 수나 뜻을 바꾸는 말("연기"·"검토")을 빼면 422 `entry_rejected`. `items[].retitled`·`title_before`(빼기 전의 제목, 이름은 ○○○). 그쪽이 제목을 바꾸지 않는 한 다시 찾아도 남고, 확정 전 알림에 "출처 제목을 고침"으로 나온다 |
| `DELETE /{id}/items/{n}?base_version=` | 관리자 | | 직접 넣은 자료 빼기 |
| `PUT /{id}/picks` | 관리자 | `{base_version, picks, lead}` | 소식 고르기 |
| `PUT /{id}/layout` | 관리자 | `{base_version, layout: "fields6"\|""}` | 초안의 모양 바꾸기(아래 "분야 쪽"). 앞 모양의 글은 호에 남고 되돌리면 그대로 나온다. 응답에 `notices`. 꺼져 있으면 422 `layout_off`, `""` 로 되돌리기는 꺼져 있어도 된다 |
| `PUT /{id}/items/{n}/field` | 관리자 | `{base_version, field, tags, related}` | 소식의 분야를 옮기고 꼬리표를 단다. 이미 쓴 글의 자리는 옮기지 않는다 |
| `PUT /{id}/weeks` | 관리자 | `{base_version, weeks: [{start, choice: ""\|find\|skip}]}` | 빠진 주 |
| `PUT /{id}/weeks/kept` | 관리자 | `{base_version, issues}` | 모은 뒤 바뀐 주간호(1~6개)를 그대로 두기 |
| `PUT /{id}/as-of` | 관리자 | `{base_version, on}` | 월간의 기준 시각을 지금으로 하거나(`true`) 지우기(`false` — 끝나지 않은 달이면 422 `period`). 응답의 `as_of` 는 "12월 31일 오전 기준" 이나 빈칸, `over` 는 기간이 끝났는가 |
| `PUT /{id}/lowered` | 관리자 | `{base_version, piece}` | `piece` = `lowered[].id`. 쪽을 맞추느라 내린 글 되찾기 |
| `PUT /{id}/plan` | 관리자 | `{base_version, picks, topic}` | 월간 핵심·심층 |
| `PUT /{id}/cover` | 관리자 | `{base_version, topic?, title?, subtitle?, image?, palette?, strip?}` | 보낸 칸만 바꾼다 |
| `PUT /{id}/content` | 관리자 | `{base_version, content}` | 글 고치기(내용 전체). 흐름표 줄의 `day`+`happened: true` 는 그 소식의 자료에 있는 날일 때만 — 아니면 422 `event_day`. 시사점도 저장으로는 확인되지 않는다 |
| `PUT /{id}/proposals` | 관리자 | `{base_version, slot, checked}` | AI 제안 확인 |
| `PUT /{id}/compared` | 관리자 | `{base_version, keys, checked}` | 자료와 다르거나 견주지 못한 글을 "확인함". 보이는 줄(`compare.rows`)의 `key` 만, 500개까지 — 아니면 422 `unknown_item` |
| `PUT /{id}/names` | 관리자 | `{base_version, key, checked}` | 사람 이름으로 보인 말을 "사람 이름이 아님"(또는 되돌리기). `key` = `problems[].names[].key` 나 `not_names[].key`. 지금 글에 없으면 422 `unknown_item` |
| `GET /{id}/progress` | 관리자 | | `{version, job}` |
| `POST /{id}/stop` | 관리자 | | 도는 일 멈춤 |
| `POST /{id}/check` | 관리자 | | `{problems, advice}`. 저장하지 않는다 |
| `POST /{id}/fix`·`/reopen` | 관리자 | `{base_version}` | 확정·다음 판 열기 |

- 일의 상태 `job.status`: `queued running stopping` 은 도는 중, `done failed stopped interrupted` 는 끝.
- 바꾸는 요청은 새 한 호를 돌려준다. 다음 요청의 `base_version` 은 그 `version` 이다. 뒤에서 도는 일도 `version` 을 올리므로 끝나면 다시 읽는다.
- `content` 의 모양은 `domain/models/periodical_content`(`kind` 로 갈린다). `hand_edited`(사람이 무엇이든 고쳤다), `Sentence.by`, 제안의 `checked` 는 보내도 듣지 않는다. `Sentence.bold` 는 글에 그대로 있는 구절 두 곳까지.
- `slots`: 자리 이름 → 화면 이름. `problems[].slot` 과 PDF 의 `data-slot` 이 같은 이름이다.
- 응답의 글은 비신뢰다(`trust: untrusted`).

## 분야 쪽 (`periodicals.yaml field_pages`, ADR 0149)
`Issue.layout` 이 `""` 이면 종전 모양(주간 4쪽·월간 8쪽)이고 `fields6` 이면 분야마다 한 쪽이다.

- 주간 10쪽: 표지 / 한눈에 / 핵심 기사 / 4~9 분야 / 10 출처. 월간 13쪽: 표지 / 핵심 5 / 흐름 / 4~5 심층 / 6~11 분야 / 12 시사점 / 13 출처.
- 분야와 차례는 설정 `fields` — 정책·차량·궤도·토목·전기·신호·안전·운영. AI·데이터는 꼬리표(`tags`)다.
- 한 쪽의 칸(`content.field_pages[]`): `summary`·`figure`·`figure_note`·`title`·`body`·`diagram`·`others`(4건까지)·`elsewhere`·`meaning`. 빈 칸은 찍지 않고, 소식이 없으면 "확인된 자료 없음"과 찾아본 자료원을 찍는다. `past`·`ahead` 는 자리만 있고 보내면 거절한다.
- 자리 이름은 `fields.<분야>.<칸>`(`others` 는 `.<번호>` 까지). 모든 칸이 다른 글과 같은 길로 출처·수·조건을 대조받고, 분야마다의 `meaning` 은 담당자가 확인해야 확정된다. "n쪽에서 다뤘다"의 쪽 번호도 견준다.
- `enabled` = 담당자가 초안을 바꿀 수 있다. `for_new` = 새 호도 이 모양(분야 쪽을 AI 가 쓰게 되면 켠다). `fields6` 인 호에서 `POST /{id}/ai/write` 는 422 다. `research6` 인 호는 AI 가 분야마다 한 쪽씩 쓴다(ADR 0152): 월간의 묶음 이름은 "<분야> 분야" 이고, 호 하나의 글쓰기 비용과 한 일의 시간이 `schedule.max_cost_usd`·`limit_minutes` 를 넘으면 멈춘다(422 `cost_cap`).
- 저장 판 번호는 4. 앞 버전의 앱은 새로 저장한 호를 읽기만 하고, `research6` 인 호는 열지 못한다.

### 연구 칸과 쪽 아래 출처 (`research6`, `field_pages.research`, ADR 0150)
- `field_pages[].research`·주간 `lead.research` = `{topic, entries [{id, item, title, body}]}`. `meaning` 과 과제 제안은 이 모양에 없다. 두 건보다 적으면 찍지 않는다.
- `item` 은 `issue.studies` 의 자료다. 그 칸의 문장은 모두 `item` 을 출처로 달고, 함께 다는 것도 `studies` 의 자료여야 한다.
- 월간 `implications` = `{lead, point, rows [{id, title, facts, reading, checked}]}`. 해석의 수는 위의 사실에 있는 것만. 담당자가 확인해야 확정된다.
- 쪽 아래 출처는 그 쪽의 문장에서 센다 — 보내는 칸이 없다.
- 고치는 모양의 응답에는 실은 연구의 목록 `studies`(번호·제목·기관·링크·출처 줄)가 있다. 고를 때의 기록은 `GET /{id}/studies` 에만 있다.
- `problems` 의 코드 `ahead`: 자료는 예정인데 끝난 일로 쓴 글. 확정을 막는다. 소식의 `ahead`·`done` 은 자료를 읽을 때 서버가 적는다.
- `studies[].study.fit`(같은 기술·까닭·핵심 장치와 근거·장단점)과 `results`(요약에 결과가 있는가)는 고를 때 쓰는 기록이고 인쇄하지 않는다.
- `field_pages[].infographic` = `{title, subtitle, cards [{id, tag, title, steps, figures, bars, body}], sides [{id, better, title, body}], caution}`. `research` 와 함께 둘 수 없다. 출처는 `studies` 의 자료만. `bars[].against` 는 `""`(값) 또는 `base`(값 없음)·`more`·`less`(기준보다 몇 %). `caution` 이 비면 확정하지 못한다.

### 연구 칸의 후보 (ADR 0152, `research6` 인 호만)

모두 관리자만이다. 다른 모양의 호에서는 422 `layout`. 호를 바꾸지 않으므로 `base_version` 을 받지 않는다.

| 경로 | 하는 일 |
|---|---|
| `GET /{id}/studies` | `{seats: [...]}` — 자리마다 검색어(`query {topic, ko, en}`)·후보(`candidates`: 제목·기관과 날짜·링크·초록·`fit`(까닭·근거·장단점)·`usable`·`notes`)·연결하지 못한 자료원(`failed`)·`picks`·`chosen`. `stale` = 찾은 뒤 대표 소식이 바뀌었다 |
| `POST /{id}/ai/studies` | `{slot?, topic?, ko?, en?, replace?}` 202. 비면 아직 찾지 않은 자리 모두. 검색어를 주려면 `slot` 도 준다(422 `no_slot`). 이미 고른 것은 남는다 |
| `PUT /{id}/studies` | `{slot, picks}` — 월간은 해외·국내 2건씩, 주간은 3건까지. 한 건만은 422 `picks`. 빈 목록은 그 칸을 뺀다는 뜻 |
| `POST /{id}/ai/study-text` | `{slot?, replace?}` 202. 고른 것의 글을 호에 넣는다. 고른 것이 없으면 422 `no_picks` |
| `POST /{id}/ai/implied` | 월간만(주간 422 `kind`). 202. 이 호의 문장을 둘씩 묶은 시사점 후보. `GET /{id}/studies` 의 `implied {lead, point, rows}` 로 나온다(찾기 전에는 null) |
| `PUT /{id}/implied` | `{base_version, picks}` — 두세 개. 호의 `content.implications` 에 확인 전으로 들어간다. 확인은 `PUT /{id}/proposals` |

## 월간의 흐름
1. `POST ""` `{kind: "monthly", day}` → `weeks` 에 그 달의 주(월~일로 자르고 양 끝은 그 달의 날만, 4~6개)가 차례대로 있다. `start` 가 그 주의 열쇠다.

   ```json
   {"start": "2027-01-04", "end": "2027-01-10", "label": "2주 (2027. 1. 4. ~ 1. 10.)", "issue": "확정한 주간호의 id, 없으면 빈칸",
    "number": 3, "edition": 1,
    "state": "fixed|draft|none", "choice": "|find|skip"}
   ```

   `fixed` 만 재료가 된다. `draft`(만들었지만 확정하지 않음)와 `none`(없음)은 `choice` 를 골라야 한다: `find` = 그 주의 자료를 새로 찾기, `skip` = 빼고 진행. 하나라도 비면 `ai/find` 가 422 `weeks`. 예약이 만든 초안에는 고르지 않은 주가 빈칸으로 남아 있을 수 있고, 그동안 `problems` 에 `weeks` 가 있어 확정되지 않는다. `find` 로 고르기만 하고 아직 찾지 않은 주도 같다.
2. `POST /{id}/ai/find` → 확정한 주간호가 고른 소식은 모두, 새로 찾은 주에서는 주마다 기본 선택만 `picks` 에 든다. `more: true` 로 더 찾은 것은 후보로만 온다. 담당자가 뺀 소식은 다시 찾아도 고르지 않는다. `items[].weight` 는 그 주에서의 무게다: 2 핵심 기사(새로 찾은 주는 가장 큰 소식 — `ai/plan` 때 정한다), 1 한눈에, 0 그 밖. 모은 뒤 주간호가 바뀌면 `made_from[].changed` 에 까닭이 있다 — 다시 모으거나 `PUT /{id}/weeks/kept` 로 그대로 둔다(`kept: true`).
3. `POST /{id}/ai/plan` → `plan {highlights, topics, picks, topic}`. `picks` 의 처음 값은 첫 심층 후보를 말하는 핵심이 맨 앞이다. `topic` 은 비어 있다. 담당자가 `PUT /{id}/plan` 으로 고른다.
4. `POST /{id}/ai/write` → 여섯 묶음을 따로 쓴다: 이달의 핵심, 한 달의 흐름, 심층 주제 앞쪽·뒤쪽, 분야별 소식, 시사점과 과제 제안. 일부가 실패해도 `job.status` 는 `done` 이고, 어느 묶음을 쓰지 못했는지와 앞의 글을 그대로 둔 묶음이 `job.notices` 에 있다. 모자란 묶음은 `to_write` 에 있고, 비어 있지 않으면 `fill: true` 로 그것만 이어 쓴다. 심층 글이 지금 고른 주제의 것이 아니면 `problems` 에 `other_topic` 이 있어 확정되지 않는다. 심층 주제(앞쪽)나 이달의 핵심이 끝내 비면 `failed` 이고 저장하지 않는다(다시 쓸 때 앞의 글이 있으면 그것으로 채운 뒤에 본다). 심층 주제의 소식이 고른 소식에 하나도 없으면 `failed` — 후보를 다시 만든다.
5. 쪽에 넘쳐 내린 글은 `job.notices` 에 "한 달의 흐름 1주 1건" 처럼 칸과 건수로 온다. 고른 소식(`picks`)은 그대로다. 내린 글은 `lowered [{id, label, text}]` 에 남고 하나씩 되찾는다. 사람이 고친 글과 주간호의 핵심 기사 줄은 내리지 않는다. 덜어도 넘치면 글을 그대로 두고 `problems` 가 칸을 알린다.

흐름표에서 줄이 없는 주는 까닭을 나눠 적는다(`wording.empty_week`·`unlisted_week`·`skipped_week`·`waiting_week` "아직 확정되지 않은 주"). 재료가 된 주간호와 모으지 않은 주는 마지막 쪽 "읽기 전에"에 나온다.

## 예약 (`compose_ext/periodical_schedule`)
| 주소 | 누가 | 무엇 |
|---|---|---|
| `GET /v1/periodicals/schedule` | 관리자 | `{kinds: [{kind, label, enabled, next_at, last, missed}]}`. `last` 는 `{issue, label, at, result, result_label, why, cost_usd}` 또는 null. `why` 는 끝내지 못한 까닭의 우리말(없으면 빈칸). `missed` 는 끝내 시작하지 못한 차례 `{label, text}` 또는 null. `next_at` 은 한국 시간 ISO(꺼져 있으면 null) — 미룬 차례가 있으면 다음에 시작할 수 있는 때 |
| `PUT /v1/periodicals/notify` `{on}` | `schedule.staff_notices` 가 켜졌을 때의 사번 계정 | 초안 알림 받기 — 자기 것만. 응답 `{on}`. 꺼져 있으면(기본) 모두 403 |

- 초안 알림은 관리자에게만 간다. 전에 받기로 한 직원의 기록은 지우지 않고 보내지만 않는다. `schedule.staff_notices: true` 면 그 직원들에게 가고, `/about` 의 `notify` 가 사번 계정에 생겨 화면이 칸을 보인다.
- `result`: `running` · `made` · `existed`(이미 있음) · `taken`(담당자가 이어받음) · `no_items` · `no_weeklies`(확정된 주간호가 없어 월간호만 만들어 둠) · `cost_cap` · `failed`. 화면에는 `result_label` 을 쓴다.
- 예약이 만든 호의 만든 사람 자리는 `schedule` 이다. 그 자리는 응답에 없고, 관리자에게만 `scheduled`(예약이 만들고 아직 확정한 적 없는 초안)를 준다 — 목록의 줄과 고치는 모양의 한 호.
- 월간 예약은 확정된 주간호만 쓰고 자료원에 묻지 않는다. 확정되지 않은 주의 `choice` 는 빈칸으로 남는다. 담당자가 `PUT /{id}/weeks` 로 고른 뒤 `ai/find` → `ai/write` 로 잇는다. 고친 글이 있으면 `ai/write` 가 422 `hand_written` 이고 `replace: true` 일 때만 새로 쓴다. 담당자가 새로 찾은 주는 `advice` 에 있다.
- 비용 상한에 닿은 월간은 이미 쓴 묶음을 저장한다. 비어 있는 묶음은 `advice` 와 알림함의 글에 "글이 없는 묶음: …" 으로 있다.
- 시작은 `schedule.window`(01:00~03:30) 안에서, 백업·배포·제안서·연구보고서·사람이 만드는 정기 보고서가 돌지 않을 때만 한다. 밖에서 불렸거나 기다리다 시간이 지나면 차례를 적지 않는다 — 다음 날 01:00 에 한다. `catch_up_days` 를 넘기면 `missed` 다. 화면의 단추는 시각과 관계없다.
- 끝내지 못한 까닭의 갈래(`time`·`sources`·`ai`·`ai_limit`·`cut_off`·`not_saved`·`other`)는 `schedule_whys.json` 에 따로 적는다. `schedule.json` 의 꼴은 그대로다. 비용 상한은 `result: cost_cap` 이다.
- 연결하지 못한 자료원에 다시 물을 때, 앞에서 본 소식은 AI 에 다시 보내지 않는다.
- 명령은 `rra periodicals run-due`. 미뤘으면 그렇게 적고 0이다. 실패나 비용 상한이면 종료 코드 1. 예약 기록을 읽지 못해도 1이고, 다른 실행이 도는 중이면 그렇게 적고 0이다.

## 비용 (ADR 0153)
- 호의 응답(관리자): `cost.total_usd`(이 호에 든 모두 — 멈추거나 버려진 일도)와 `cost.notice`(`schedule.notice_cost_usd` 를 넘었을 때의 한 줄, 아니면 빈칸). 도는 일의 응답에는 `cost_notice`.
- 상한 `schedule.max_cost_usd` 는 모든 모양의 모든 단계(그림·직접 넣기·예약 포함)에 건다. 닿았으면 새 일이 422 `cost_cap`.
- `GET /v1/periodicals/costs`(관리자만, 직원 403): 호마다 든 비용과 이번 달(한국 시간) 합계. 기록을 시작하기 전에 쓴 돈은 따로 있고 이번 달 합계에 넣지 않는다.
- 기록은 `payments.jsonl` 에 돈을 낼 때마다 한 줄 — 날짜·호·종류·금액만. 값을 모르는 호출은 건수로 보인다.

## 다 만든 호의 점검 (`rra periodicals review`, ADR 0153)
`rra periodicals review <호> [--against <견줄 호>] --out <폴더>` — 서버 컴퓨터에서만. 저장된 호를 읽기만 하고 AI 를 부르지 않는다. 화면에는 건수만, 글이 든 표와 PDF 는 `--out` 폴더에만 쓴다(앱의 자료 폴더 안은 거절). 사람이 고친 칸은 `<호>/trail.json` 과 견준다 — 그 기록 앞에 만든 호는 "기록 없음"이다.

## 준비한 호 넣기 (`rra periodicals put`, ADR 0151)
`rra periodicals put <파일> --base <버전> [--dry-run]` — 서버 컴퓨터의 터미널에서만. REST 에는 없다.

- 파일은 `Issue` 의 JSON(20 MB 까지). 그 호가 이미 있어야 하고, 넣은 것은 다음 버전의 **초안**이다. 확정하지 않는다.
- 받는 것: 글(`content`)·모양(`layout`)·고른 소식(`picks`·`lead`)·연구 자료(`studies`)·새 소식·표지의 제목과 부제와 색·월간의 기준 시각(`as_of`), 이미 있는 소식의 `short_title`·`field`·`tags`·`ahead`·`done`. 나머지(판·호수·상태·비용·그림·담당자의 확인·이미 있는 소식의 제목과 수)는 저장된 것을 쓴다.
- 소식은 주소로 맞추고 번호는 저장된 호의 것으로 바꾼다. 파일에 없는 소식은 고르지 않은 채 남는다.
- 고칠 때와 확정할 때의 검사(출처·수·조건·예정·빈칸·주)와 넘침까지 지나야 저장한다. 담당자의 일(AI 제안과 이름 확인, 표지 그림, 주 고르기, 견주기 확인)은 막지 않고 남긴다.
- 거절: 버전이 다름, 확정한 호, 만드는 중(예약 실행 포함), 꺼진 모양(`field_pages.research`), 다른 호의 파일, 검사에 걸림. 종료 코드 1.
- 앞의 초안은 `<호>/drafts/v<버전>.json` 에 남는다. 화면에는 보이지 않는다.
- 출력은 건수와 문제의 코드와 자리뿐이다. `--dry-run` 은 아무것도 쓰지 않는다.

## 자료와 견주기 (`periodicals.yaml compare.enabled`)
고치는 모양의 한 호에만 `compare` 가 있다(읽는 모양에는 없다).

```json
{"enabled": true, "needed": 2,
 "rows": [{"key": "16자리", "slot": "lead.title", "label": "핵심 기사 제목", "text": "글", "by": "ai|person",
           "state": "different|unknown|unread", "confirmed": false,
           "found": [{"kind": "part", "text": "까닭(화면에 그대로)", "mine": "글의 구절", "theirs": "자료의 구절"}],
           "sources": ["견준 소식의 번호"]}]}
```

- `needed`: 아직 견주지 않은 글의 수. 0 이 아니면 `[자료와 견주기]` = `POST /{id}/ai/compare` 를 부르고 `progress` 를 기다린다. 확정 전 점검을 열 때 화면이 저절로 불러도 된다 — 새로 볼 글이 없으면 AI 를 부르지 않는다.
- `rows`: 다르거나(`different`) 답을 받지 못한(`unknown`) 글. `mine`·`theirs` 는 빈칸일 수 있다. 답을 받지 못한 줄은 여러 개를 한 번에 확인할 수 있다(`keys`).
- 큰 숫자는 "제목 — 38 %", 도해는 "도해 제목 — 칸 이름 — 값" 과 "도해 제목: 칸 → 칸" 으로 이어 물으므로 `text` 가 칸의 글과 꼭 같지는 않다.
- 소식의 요약도 줄이 된다(자리 `items.<번호>`): 본문과 견주지 못한 요약(`unknown`), 글을 쓸 때 본문을 다시 읽지 못해 그 소식을 쓴 글을 요약과만 견준 것(`unread`). 본문을 저장하지 않으므로 다시 물을 수 없고, 자료를 보고 확인한다.
- 앱은 묶음마다 뜻을 바꾼 글 하나를 끼워 묻는다. AI 가 그것을 놓치면 그 묶음의 글은 모두 `unknown` 이다. 끼운 글은 응답·저장·알림에 나오지 않는다.
- 같은 문단의 앞 글이 바뀌면 뒤 글도 다시 견준다.
- 글이나 바탕 자료가 바뀌면 `key` 가 달라지고 확인도 풀린다. 자리만 옮기면 그대로다.
- 확정을 막는 것: `compare_needed`(호에 하나), `compare_different`·`compare_unknown`(글마다 — `unread` 는 `compare_unknown` 이고 글이 다르다, `problems[].key` = 줄의 `key`). 확인하면 사라진다. 수·조건·이름의 문제는 확인으로 풀리지 않는다.
- 가짜 모드에서는 글에 "거꾸로" 가 있으면 다르다고, "모르는" 이 있으면 답하지 않는다(서버를 띄울 때 `compare.enabled: true`).

## 거절
`{status, detail, code}`. `detail` 은 화면에 그대로 보이는 말이다. *는 `problems` 목록이 함께 온다.

| 상태 | code | 뜻 |
|---|---|---|
| 409 | `version_conflict` | 그사이 고쳤다 — 다시 읽는다 |
| 409 | `busy` | 이 호에서 다른 일이 돈다 |
| 409 | `cannot_fix`* | 확정할 수 없는 까닭 모두 |
| 409 | `read_only`·`periodical_unreadable` | 더 새 모양의 파일(보기만 되고 어떤 파일도 쓰지 않는다)·깨진 파일 |
| 422 | `text_rejected`* | 출처에 없는 수, 출처 없음, 사람 이름 |
| 422 | `entry_rejected` | 직접 넣은 자료나 고친 제목의 잘못 |
| 422 | `same_entry` | 같은 주소의 기사를 이미 넣었다 — 바꿀지 묻는다 |
| 422 | `period kind monthly_off weeks no_picks no_plan no_topic no_pictures no_painter compare_off no_content hand_written fixed not_fixed too_many unknown_item` | 지금 할 수 없는 일 |
| 503 | `print_failed` | 파일을 만들지 못했다 |

`cover_suggested`: 표지 제목이 AI 의 첫 후보 그대로다. 담당자가 주제를 고르거나 제목을 고쳐 써야 풀린다.

확정을 막는 것(`problems[].code`): `no_picks no_content no_cover no_cover_title cover_suggested unchecked no_source unknown_source dropped_source number condition person figure word diagram_value diagram_shape week item_title name overflow compare_needed compare_different compare_unknown`
- `week`(자리 `flow.<월요일>`): 흐름표에서 그 주의 소식이 아니거나 그 달에 없는 주의 줄. 저장할 때도 422 `text_rejected`.
- `name`·`item_title`(자리 `items.<번호>`): 사람 이름으로 보이는데 확인하지 않은 말. `names: [{key, word, near}]`(말과 앞뒤 글), `label` 은 쪽과 칸("3쪽 핵심 기사 글"). 글을 고치거나 `PUT /{id}/names` 로 확인한다. 출처 제목은 `PUT /{id}/items/{n}` 로도 고친다.
- 확인은 그 칸의 그 말과 앞뒤 글에만 유효하다. 지금 글에 있는 확인은 `not_names: [{key, word, near, label}]` — 누가 했는지는 싣지 않는다.

막지 않고 알리는 것(`advice`): 자료에서 찾지 못한 "세계 최초"·기관 이름(사람이 고친 글과 표지 제목), 모자란 구성(핵심 수·단계 수·시사점·제안·빈 칸), 글꼴에 없는 글자, 요약하지 못한 소식.

## 포트 (`application/ports`)
| 포트 | 하는 일 | 지킬 것 |
|---|---|---|
| `PeriodicalSourcePort` | `find(lane, period, fields)`, `read(item)` | 예외 대신 `failed`. `find.seconds_per_source` 안에 스스로 끝내고 받은 데까지 준다. 글을 저장하지 않는다 |
| `PeriodicalWriterPort` | `summarize`·`plan`·`write`·`topics` | AI 를 부르기 전에 `spending.check()`, 뒤에 `add()` |
| `SentenceComparePort` (ADR 0145) | `compare(items)` | 편집 화면과 같은 포트·유스케이스에 갈래와 지시문만 다르게 준다 |
| `PeriodicalRewritePort` | `rewrite(faults)` | 다르다고 한 글을 한 번 다시 쓴다. 못 쓰면 빈칸, 예외 없음 |
| `LLMCostMeterPort` | `measure()` | 견주기·다시 쓰기의 비용을 `Spending` 에 더한다. 조립의 `_periodical_parts.cost_meter` |
| `CoverPainterPort` | `paint(brief)` | 한 장씩. 못 그리면 `PainterFailed` |
| `PeriodicalPagesPort`·`PeriodicalPrinterPort`·`PeriodicalHwpxPort` | `html`·`missing`, `pdf`, `render` | `PeriodicalSheet` 의 글을 옮기기만 한다. 넘친 칸은 `Printed.overflows` |
| `PeriodicalStorePort` | 호·판·그림·일, 통째로 바꾸기 전의 초안(`keep_draft`·`draft`) | 저장 번호 견주기, 호수는 한 번만 |
| `PeriodicalSchedulePort` | 예약 차례 기록·알림 받을 사람 | `begin` 은 차례마다 한 번만 참. `hold` 는 한 실행만 |
| `ServerWorkPort` | 백업·배포가 도는지 | 보기만 한다. 알 수 없으면 없는 것으로 |

`WriterFailed`·`PainterFailed` 의 글은 "…니다."·"…십시오." 로 끝나는 우리말 문장일 때만 화면에 보인다. 그 밖(영문·숫자·따온 글)은 정해진 말로 바뀐다.

어댑터는 `compose_ext/_periodical_parts.py` 한 곳에서 고른다. 예약 실행은 `PeriodicalDesk.do(owner, id, Step(...), spending=)` 를 차례로 부르고 끝나면 `aclose()`(API 는 꺼질 때 스스로 부른다). 예약이 만드는 호의 owner 는 사람이 아니라 `periodical_flow.SCHEDULE_OWNER`("schedule")다.
