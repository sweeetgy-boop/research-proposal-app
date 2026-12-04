# chore/korail-web-no-press (2026-12-04) 전달 사항

## 전달한 것
- **보도자료 제외** `config/korail_web.yaml` 의 `press` 메뉴(홍보센터 > 보도자료, doc_type `korail_news`)를 주석으로 뺐다. 다시 받으려면 주석을 푼다.
- **시험** `tests/adapters/korail_web/test_crawler.py::test_shipped_config_skips_press_releases` — 배포 설정에 `korail_news` 메뉴가 없고 나머지 메뉴는 그대로.
- **문서** `docs/korail-web-crawl.md` §3 에 한 단락.

## 남은 것
- 운영 반영(배포) 뒤에 `rra crawl korail --download` → `rra ingest --source korail_web` 을 손으로 한 번 돌린다(예약 없음). 이미지 판독(`rra vision`)은 하지 않는다.
- `korail_news` 를 다루는 코드(doc_category·retrieval_mix `overlap_exclude`·vision 그룹)는 그대로 둔다 — 자료가 없을 뿐이다.
- 적재 방침 결정 기록은 ADR 0066(PR #168).
