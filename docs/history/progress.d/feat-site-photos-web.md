# feat/site-photos-web — 현황 사진 웹 화면 (갈래 다, ADR 0086)

- 2026-12-15 오전: 계약 9절 웹 화면 구현.
  - `web/src/api/types-photos.ts`(schemas_photos.py 모양), `features/photos/`(model·api·PhotoSection·PhotoUploader·PhotoGroupEditor·
    PhotoCropDialog·PhotoGroupView·RunPhotos·usePhotoStaging), ①·③ 접힌 칸, ③ 초안 보기·④ 직접 수정 제자리 묶음, 버전 비교 "사진 변경",
    제출 전 점검 `route:photos`, 알림 코드 4개(labels.ts), 작성 가이드·pilot-guide §5.6.
  - 격자·이름표·칸 비율·자르기·번호는 `tests/fixtures/photos/layout_cases.json` 으로 화면 계산을 시험(파이썬 round 와 같은 짝수 반올림).
  - 시험: vitest 63 파일 458건 통과(사진 +6 파일), e2e photos.spec 2건(사진 API 는 page.route 흉내) + 기존 flow·working-draft·versions-nav·edit-ai 통과.
  - 통합 때 맞출 것: labels.ts 사진 알림 문구 ↔ problem_labels.py, 초안·버전 응답 `photos` 모양, 버전 비교 `photos_changed` 모양.
