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
- pytest +79(규칙 39·저장 11·카탈로그 5·흐름 9·REST 12·깨진 문서 3·폴더 권한 2 — 흐름에는 운영 모드 조립 + 지어낸 CSV 1건), vitest 관리자 탭 5건(전의 1건을 고쳐 쓰고 4건 더함), e2e `promo_disclosure.spec.ts` 3건.

## 남은 것
- openapi 재생성(메인). 운영에 알리오 자료가 0건이라 지금 자동 채움은 0건 — 공시 목록 CSV(공개 여부 열)나 알리오 요약 자료를 넣은 뒤 채운다.
- 공시 목록 CSV 의 공개 여부 열 머리글·값 표기는 실제 CSV 확인 후 확정(지금은 후보 머리글 + "공개"/"비공개").
