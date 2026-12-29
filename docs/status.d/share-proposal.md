# feat/share-proposal (2026-12-29, ADR 0128) 전달 사항

## 전달한 것
- 제안서 공유와 항목별 의견 — 스위치 `config/shares.yaml proposals.enabled`(꺼 둔 채 전달). 허용 목록 `domain/rules/shared_proposal`, 읽기·정리
  `application/services/proposal_shares`, 저장 `data/shares/proposals/`, 그림·사진 `GET /v1/shares/docs/{doc_id}/images/{key}`.
- 화면: 과제 폴더 패널의 제안서, 공유 문서 화면의 제안서 본문, 켜졌을 때만 바뀌는 안내.

## 남은 일
- 독립 노출 시험 → 스위치 켜는 PR → 배포. 켜기 전에 켜진 서버로 `web/e2e/shares-proposal.spec.ts` 를 한 번 돌린다(`RRA_CONFIG_DIR` 로 설정 사본).
