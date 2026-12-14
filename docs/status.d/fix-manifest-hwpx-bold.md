# fix/manifest-hwpx-bold (2026-12-14) 전달 사항

## 전달한 것
- `adapters/logging/file_run_log.HWPX_FORMAT_KEYS` 에 `bold`(굵게 만든 구절 수, 정수만) 추가 — #188 배포 뒤 최종 마무리가 500 으로 실패하던 문제.
- 시험: 렌더러의 `last_format` 키가 허용목록 안이고 `check_manifest` 를 통과하는지(템플릿·생성 모드).

## 남은 것
- run 기록(manifest)에 새 키를 더할 때는 허용목록도 함께 — 가짜 모드(메모리 기록)는 이 검사를 지나지 않는다.
