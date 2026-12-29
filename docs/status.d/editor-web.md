# feat/editor-web (2026-12-30, ADR 0133) 전달 사항

## 전달한 것
- `/editor/:docRef` 화면(`web/src/features/editor/`)과 ④·연구계획서의 [문서 모양으로 고치기]. 스위치 `config/editor.yaml enabled` 는 꺼진 채.
- 서버에 작은 것 하나: 칸의 머리표 `EditCell.bullet`(계약 문서도 함께).
- 공용 웹 파일: `api/client.ts`(409 의 `conflict` 를 남김, `keepalive`), 로그인 창 `open(next, {again})`(세션만 끊겼을 때), eslint 규칙 1건.
- e2e: 편집 화면 시험은 켠 설정 사본으로 띄운 두 번째 서버에서 돈다(`playwright.config.ts` project `editor`).
- 새 npm 꾸러미: `docs/third-party-licenses.md` §4.

## 병합 뒤 메인이 할 일
- `CLAUDE.md`·`docs/status.md`·ADR 목록·`pending.md` 한 줄씩.
- **배포 전에 운영 폴더의 `web/` 에서 `npm ci` 를 직접** 돌린다 — `tools/deploy.sh` 는 `node_modules` 가 이미 있으면 새 꾸러미를 받지 않아 화면 빌드가 실패한다(파이썬 의존성은 없다).
- 스위치를 켤 때: 기본 project 의 `e2e/edit-doc-off.spec.ts` 를 지우고, ADR 0132 전달 사항의 `FREE_BODIES` 두 줄과 `openapi.json`·`schema.d.ts` 다시 만들기.

## 사람이 할 일
- 스위치를 켜기 전에 ADR 0133 "손으로 볼 것" 표를 한 번.
