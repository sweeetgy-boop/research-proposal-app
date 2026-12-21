# feat/promo-stages (2026-12-21, ADR 0106 덧붙임) 전달 사항

## 전달한 것
- 이름 "연구과제 홍보문"(메뉴·화면·한글 파일·문서 종류 이름표·사용 실적), id·경로·kind `promo` 그대로. `stage` 없는 기존 문서 = 종료(읽기 정규화만).
- 단계 규칙 `domain/rules/promo_stages.py`: `default_stage`·`patent_notice`(none/caution/filed_notice — 출원 완료 표시면 모든 단계 filed_notice, 화면에만)·`needs_confirm`·`start_problem`·`interim_problem`·
  `method_only_terms`·자료 칸 표(`PLAN_FIELDS`·`PROPOSAL_FIELDS`·`REPORT_FIELDS`)·`report_phase`(별지 제6호서식에 중간/완료 칸이 없어 제목으로, 못 가르면 안 씀).
- REST `GET /v1/promo/stages`·`POST /v1/promo/ai/draft {stage?, source_ref?, source_docs?, project_id?}`(옛 요청 그대로)·`POST /v1/promo/{id}/confirm`·
  관리자 `GET/POST /v1/promo/admin/disclosure`. 한글 파일 정리본 렌더러 `adapters/rendering/promo_hwpx`(첫 줄 "홍보 단계: …"), 공개 확인 전 409.
- 특허 상태는 `ctx.services.get("patents"|"outcomes")` 를 `application/ports/promo_inputs` Protocol 로 확인(E1 인터페이스) — 없으면 거짓.
- 공개 확인 목록 `data/promo/disclosure_ok.json`(doc_id·켠 날짜만, 700/600, 원자적, 깨진 파일은 옮기고 쓰기 거절).

- 소유자 지시 반영: 보고서 중간·완료 사용자 고르기(`domain/rules/report_phase`, 과제 폴더 패널 `web/src/features/reports`, 홍보문 화면에서 묻기), 시작 단계 배경 문장 완화(측정 67/70/50% → 33/30/25%), 작성 가이드·pilot-guide 고침.

## 남은 것
- openapi 재생성·CLAUDE.md 단락·백업 묶음 줄(`data/promo`)·import-linter 계약(메인). E1 병합 뒤 e2e 에서 실제 특허 경고 확인.
