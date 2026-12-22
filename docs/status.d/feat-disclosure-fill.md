# feat/disclosure-fill (2026-12-22, ADR 0107) 전달 사항

## 전달한 것
- **원문공개 확인 채우기**: 관리자 화면 › 원문공개 확인 › [알리오 자료로 채우기] — 앱에 들어온 알리오 자료(알리오 요약 문서·공시 목록
  CSV)의 공개 여부와 과제명(완전 일치)·연도가 양쪽에서 유일하게 맞는 요약문만 켠다. 알리오 비공개는 잠금, 손으로 한 것은 그대로, 멱등.
  규칙 `domain/rules/promo_disclosure.py`, 흐름 `application/usecases/promo_disclosure.py`, 근거 `data/promo/disclosure_evidence.json`.
- **여러 건 켜고 끄기**: `POST /v1/promo/admin/disclosure {doc_ids, on}`(500건, 켤 수 없는 것만 건너뛰고 사유별 건수), 탭에 줄 고르기·
  찾기·[보이는 것 모두 고르기]·확인 창.
- 응답 요약 `count`·`on_count`·`hidden_count` + `auto_on_count`·`alio_closed_count`·`alio_items`·`alio_seen`.
- 작은 수정: 공개 확인·다시 만들기 경로의 깨진 문서 409, `data/patents` 폴더 700, `config/promo.yaml` 주석.

## 시험
- pytest +145(규칙·저장·카탈로그·흐름·REST·깨진 문서·폴더 권한), vitest 관리자 탭 8건(전의 1건을 고쳐 쓰고 7건 더함), e2e `promo_disclosure.spec.ts` 3건.

## 남은 것
- openapi 재생성(메인). 운영에 알리오 자료가 0건이라 지금 자동 채움은 0건 — 공시 목록 CSV(공개 여부 열)나 알리오 요약 자료를 넣은 뒤 채운다.
- 공시 목록 CSV 의 공개 여부 열 머리글·값 표기는 실제 CSV 확인 후 확정(지금은 후보 머리글 + "공개"/"비공개").
- **알리오 요약 글을 공시 목록 CSV 없이 적재하면 같은 제목의 사내 요약문이 덮인다**(문서 번호가 같아진다 — 적재 쪽, 이 PR 에서 고치지 않음). 권하는 길은 공시 목록 CSV 하나.
- 공시 연도로 견줄 때 목록에 같은 제목의 줄이 하나뿐이면 전년도(또는 다음 해) 과제의 줄과 가를 수 없다(ADR 0107 한계) — 그래서 공시 연도 기준으로 맞춘 것은 자동으로 채우지 않고 미리보기에서 관리자가 고른 것만 채운다(`fill {apply, doc_ids}`).
