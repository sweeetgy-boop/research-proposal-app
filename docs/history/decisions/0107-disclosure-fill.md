# ADR 0107 — 원문공개 확인 채우기: 앱에 들어온 알리오 자료로, 확실히 맞는 것만 (2026-12-22, feat/disclosure-fill)

## 맥락
연구과제 홍보문 종료 단계는 원문공개 칸이 없는 공시 요약문을 기본으로 뺀다(ADR 0106 덧붙임 — 비공개 과제인지 알 수 없다).
운영의 공시 요약문 대부분이 그 꼴이라(공시용 서식에 칸이 없다) 관리자가 건별로 켜야 했다. 소유자 요구:

1. 원문공개 칸이 없는 요약문을 **앱이 수집한 알리오 자료의 공개 여부와 과제명·연도로 맞춰 자동으로 채운다. 확실히 맞는 것만, 맞춘
   근거(알리오 항목)를 기록.**
2. 알리오로도 확인 안 되는 것은 관리자 탭에서 **여러 건을 골라 한꺼번에** 켜고 끈다.
3. 결과를 `count`·`on_count`·`hidden_count` 로 보고.

전제(메인이 운영에서 건수만 확인): 지금 운영에는 알리오에서 들어온 항목이 **0건**이다(공시 목록 CSV 없음, 알리오 요약 inbox 0개).
그래서 지금 자동으로 채워지는 건수는 0건이다 — 기능은 알리오 자료가 들어오면 바로 채워지게 만든다. **새 수집 경로(크롤러·예약 수집·
새 허용 도메인)는 만들지 않는다**(작업 규칙: 자료 자동 수집 금지, 보안 C).

## 결정
**맞출 상대(알리오 항목)** — 앱에 이미 있는 두 경로뿐:
- 알리오 요약 inbox 로 적재된 문서(`adapters/sources/alio/summary.py`) — `source == "alio"`, `raw.origin` 이 own_docs 가 아니고
  `raw.disclosure` 칸이 있는 것(`domain/rules/promo_disclosure.summary_item`). 연도는 연구기간 끝, 없으면 공시·발행 연도.
- 공시 목록(카탈로그 CSV, `adapters/sources/alio/catalog.py`) 한 행 — **원문 공개 여부 열을 선택 매핑**으로 더했다
  (`DEFAULT_COLUMNS["disclosure_status"]` — 후보 머리글 "원문공개여부"·"원문공개 여부"·"원문 공개 여부"·"공개여부", 설정
  `sources.yaml alio.catalog.columns` 로 바꿈). `CatalogEntry` 는 그대로이고 `FileCatalog.disclosures() -> {공시 번호: 글}` 만 늘었다.
  **실제 CSV 를 본 적이 없다** — 머리글·값 표기는 실제 CSV 확인 후 확정. 연도는 공시·발행 연도.
- 같은 공시를 가리키는 자료(요약 문서의 `raw.catalog_id` = 목록 행의 공시 번호)는 하나로 묶는다(`merge_items` — 요약 문서를 앞세우고,
  연도는 연구기간 끝이 있는 쪽, 공개 여부는 읽힌 값이 하나일 때만 — 엇갈리면 `conflict`).
- 공개 여부 글의 해석(`read_status`): "비공개"가 들면 closed, 글 전체가 "공개"(·"전체공개"·"원문공개")일 때만 open. "부분공개"·
  "Y" 같은 다른 표기는 읽지 않는다(추측하지 않는다).

**맞추기 규칙** — 순수 함수 `domain/rules/promo_disclosure.match_all(요약문 전부, 알리오 항목)`:
1. 과제명: 공백·문장부호·전각/반각(NFKC)·대소문자만 정규화한 **완전 일치**(`title_key`). 괄호 속 부제·"연구" 꼬리말은 지우지 않는다.
2. 연도: 요약문의 연구기간 끝 연도 = 알리오 항목의 연도(연구기간 끝, 없으면 공시 연도). 요약문에 연구기간이 없거나 알리오 항목에
   연도가 없으면 맞추지 않는다. 알리오 항목에 연구기간이 있으면 공시 연도로는 견주지 않는다(같은 제목의 다음 해 과제와 섞이지 않게).
3. **양쪽에서 유일**: 제목·연도가 같은 요약문이 둘 이상(원문공개 칸이 있는 요약문도 센다)이거나 알리오 항목이 둘 이상이면 맞추지 않는다.
4. 기관: 양쪽에 기관 표시가 있는데 겹치지 않으면 후보에서 뺀다.
- 결과: `matched_open` / `matched_closed` / `ambiguous`(many_summaries·many_items·conflict) / `none`(no_title·no_year·no_item·no_status).

**채우기** — `plan_fill`(순수) → `application/usecases/promo_disclosure.DisclosureDesk.fill(apply=)`:
- `matched_open` → 공개 확인을 켠다(출처 alio). `matched_closed` → 켜지 않고 **잠근다** — 관리자가 손으로도 켤 수 없다(422 "알리오에서
  원문 비공개로 확인된 요약문입니다…"). `ineligible(doc, today, disclosure_ok, alio_closed)` 는 잠금 목록도 인자로 받는 순수 함수이고,
  원문공개 칸이 없는 요약문이 잠금 목록에 있으면 켬 목록에 있어도 `closed_original`(잠금이 이긴다).
- **손으로 한 것은 건드리지 않는다**: 관리자가 켠 것은 알리오가 공개여도 출처를 바꾸지 않고, 비공개여도 끄지 않는다(건수로 알린다 —
  `admin_conflict`). 알리오로 켜진 것을 관리자가 끄면 '관리자가 끔' 기록이 남아 다시 채워도 켜지지 않는다(`kept_off`).
- **멱등**: 반영한 뒤 다시 돌리면 바꿀 것이 없고 파일도 그대로다.
- **맞는 자료가 없어졌다고 되돌리지 않는다**(공시 목록 파일을 바꿔 넣어도 전에 확인한 것이 꺼지지 않게). 지금 자료가 확실히 반대로
  말할 때만 알리오로 채운 것을 따라 바꾼다(공개 → 비공개면 끄고 잠금, 비공개 → 공개면 풀고 켬).

**근거 기록** — 새 파일 `data/promo/disclosure_evidence.json`(`adapters/promo/evidence_store.FileDisclosureEvidence`, 700/600, 임시 파일 +
바꿔치기, 켬 목록과 같은 폴더 잠금, 깨진 파일은 `.broken-<시각>` 으로 옮기고 그 쓰기 거절 409):
`{요약문 doc_id: {source: alio|admin, status: open|closed, alio: {kind: summary|catalog, id, number, year, basis}, at}}`.
알리오 항목의 **제목은 저장하지 않는다**(번호·연도만 — 미리보기는 그때 읽어서 보인다).
- **`disclosure_ok.json` 의 꼴(`items: {doc_id: 날짜}`)은 바꾸지 않았다.** 직전 운영 버전(15cac56)의 파서를 시험에 옮겨 "새 코드가 쓴
  파일을 옛 파서가 읽는다"를 고정했다(`tests/adapters/test_promo_evidence_store.py`). 여러 건 쓰기는 `set_many`(한 번의 쓰기).
- 쓰는 순서: 두 파일이 읽히는지 먼저 본다(`check` — 읽기 `load` 가 깨진 파일을 조용히 옮긴 뒤 빈 목록 위에 쓰는 일이 없게) → 켬 목록 →
  근거 기록. 근거 기록이 사라지면 알리오로 켠 것은 '관리자가 켬'으로 읽히고(켜진 채), 잠금은 풀려 '알 수 없음'(기본 제외)으로
  돌아간다 — 다시 채우면 잠긴다.

**REST**(관리자 토큰만, AI·외부 호출 없음, 경로에 `ai` 구간 없음):
- `GET /v1/promo/admin/disclosure` — 행마다 `source`(alio|admin|null)·`locked`·`note`·`alio`(종류 이름·공시 번호·연도·공개 여부 — 문서
  번호 없음), 요약에 `count`·`on_count`·`hidden_count`(뜻 그대로) + `auto_on_count`·`alio_closed_count`·`alio_items`(공개 여부를 읽은
  알리오 항목 수)·`alio_seen`(앱에 들어온 알리오 항목 수)·`alio_notice`.
- `POST /v1/promo/admin/disclosure/fill {apply}` — false 는 미리보기(저장 없음), true 는 채움. 응답 `fill`(matched_open·matched_closed·
  ambiguous·unmatched·turned_on·locked·turned_off·admin_conflict·kept_off)·`preview`(맞춘 줄 200줄까지)·`notice` + 위 요약.
- `POST /v1/promo/admin/disclosure` — `{doc_id, on}`(처음 그대로) 또는 `{doc_ids: […], on}`(500건, 켤 수 없는 것은 그 건만 건너뛰고
  `skipped {locked, not_unknown, missing}` 건수).

**웹** `features/promo/DisclosureTab.tsx`: 줄 체크박스(고르기)·제목 찾기(화면에서만 거름)·[보이는 것 모두 고르기]·[고른 n건 공개 확인
켜기]/[끄기](확인 창)·줄마다 [켜기]/[끄기](한 건)·[알리오 자료로 채우기](열면 미리보기 → [n건 채우기]). 잠긴 줄은 고를 수 없고
"켤 수 없음". 화면 규칙은 `features/promo/disclosure.ts`.

**알리오 공시 목록을 읽는 자리** `adapters/promo/alio_items.CatalogAlioItems` — 카탈로그 어댑터를 import 하지 않고(계약 "promo store …
never read documents" — `adapters.sources` 금지) 조립이 준 함수로 받는다. 폴더의 CSV 가 바뀌었을 때만 다시 읽는다(API 재시작 없이).
읽지 못하면 빈 목록 + 안내.

## 작은 수정 (같은 PR)
- `POST /v1/promo/{id}/confirm`·`/ai/redraft`: 저장하면서 문서를 다시 읽을 때 파일이 깨져 있으면 `DocUnreadable` 이 잡히지 않아 500 —
  재현 시험을 먼저 쓰고 다른 경로와 같은 409 `doc_unreadable` 로 고쳤다.
- `config/promo.yaml` 주석의 옛 이름을 지금 이름·지금 규칙으로.
- `adapters/patents/filing_store`: 기능 폴더(`data/patents`)도 700 — 이미 755 로 만들어진 폴더는 다음 쓰기·지우기 때 고친다.

## 운영에 알리오 자료를 넣는 법 (코드에서 확인한 것만)
- 공시 목록: `data/catalog/` 에 CSV(가장 최근 파일을 쓴다) — 직접 넣거나 `sources.yaml alio.catalog.fetch_url` 을 채우고
  `rra alio catalog --fetch`. 원문 공개 여부 열이 있어야 채워진다. 적재 명령은 필요 없다(채우기가 요청 때 읽는다).
- 알리오 요약: `data/inbox/alio_summary/<공시 번호>.txt`(상세 페이지 글 복사 — "원문공개" 줄) → `rra ingest --source alio_summary`.
  파일 이름이 공시 목록의 번호와 맞아야 별도 문서(`alio:<공시 번호>`)로 남는다.
- 그 뒤 관리자 화면 › 원문공개 확인 › [알리오 자료로 채우기].

## 되돌리기
- 직전 버전(15cac56)으로 코드를 되돌려도: 켬 목록 파일은 같은 꼴이라 그대로 읽힌다(알리오로 켠 것은 켜진 채). 근거 기록 파일은 옛
  코드가 읽지 않는다 — 잠긴(알리오 비공개) 요약문은 켬 목록에 없으므로 **기본 제외 그대로**다(옛 코드는 잠금을 몰라 관리자가 손으로
  켤 수는 있다 — 다시 새 코드로 오면 잠금이 이긴다). 옛 코드에서 손으로 끈 '알리오로 켠 것'은 새 코드가 '관리자가 끔'으로 읽는다.
- 자동 채움을 모두 되돌리려면 근거 기록 파일에서 `source: alio` 인 요약문을 관리자 탭에서 끄거나(여러 건 끄기), 두 파일을 지운다
  (모두 기본 제외).
- 잘못 잠긴 요약문은(완전 일치 + 유일 조건이라 드물다) 근거 기록 파일에서 그 줄을 지운다 — 화면에서 푸는 길은 두지 않았다.

## 한계
- 실제 알리오 자료(공시 목록 CSV·상세 페이지 복사본)로 맞춰 본 적이 없다 — 지어낸 자료로만 시험했다. 공시 목록의 공개 여부 열
  머리글·값 표기가 다르면 읽히지 않는다(설정으로 머리글을 바꿀 수 있고, 값은 "공개"/"비공개"만 읽는다).
- 공시 연도로 견줄 때(목록 행) 연구가 끝난 다음 해에 공시된 과제는 맞지 않는다(맞추지 않는 쪽 — 관리자가 손으로 켠다).
- 제목이 한 글자라도 다르면(오탈자·부제 차이) 맞추지 않는다.
