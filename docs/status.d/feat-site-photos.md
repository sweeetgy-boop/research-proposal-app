# feat/site-photos (2026-12-15, ADR 0086) 전달 사항 — 백엔드(가)·HWPX(나)

## 전달한 것
- **보관함 올리기** `POST /v1/photos`(몸통 그대로) → 앞머리 형식 판별(JPG·PNG·HEIC) → 격리 자식(`adapters/photos/_intake_worker`, 기존 샌드박스)이
  판별 형식으로만 열기·회전 반영·sRGB·긴 변 2,000px·새로 인코딩(EXIF·GPS·XMP 없음) → 부모 재확인 → `data/photos/<소유자>/staging`(700/600).
  제한(디코딩 전): 크기 10MB(413) → 10분 30회·하루 200회(실패도 셈, 429) → 디스크 여유 5GB(507) → 보관함 40장(409). HEIC 디코더가 없으면 HEIC 만 415.
- **보관함** `GET /v1/photos/config`·`GET /v1/photos?ids=`·`GET /v1/photos/{id}/image`·`DELETE /v1/photos/{id}` — 남의 것·없는 것은 같은 404.
  72시간 정리: 올릴 때마다·`rra db backup` 앞·`rra photos sweep [--dry-run]`.
- **제안서** `POST /v1/runs` 가 사진 설명·파일을 판정 전에 확인(422 code) → 제안서 폴더로 하드 링크 → v1 에서 본문 "(사진 n)" 정리·붙이기.
  묶음 추가·바꾸기·삭제·순서·표시 넣기/빼기 = 새 버전(같은 내용이면 없음, 임시 저장이 있으면 409 `photo_unsaved_edits`), 다른 버전은 묶음을
  이어받고 위치가 문단을 따라간다. 최종 검토 이후 사진 변경도 "수정 n건" 에 센다. 복원·비교(`photos_changed`) 포함.
- **AI 에는 설명 글만** `[현황 사진 설명]` — 초안 작성·AI 다시 쓰기·입력 변경 다시 쓰기(그 항목 묶음만, 표시 규칙), 진단·과제안 추천·최종 검토
  (전체, 인용 없음). 사진 설명이 있으면 문제 정의 카드 공용 캐시를 읽지도 쓰지도 않는다. import-linter 계약 2건 추가(10 kept).
- **HWPX** 표식 단락 → 테두리 없는 표(사진 칸·화살표 칸·이름표 줄) + "사진 n. 설명", pageBreak NONE·keepWithNext, 쪽 채우기를 묶음 높이로
  (템플릿 모드), 생성 모드는 높이 상한만. 마무리가 그 버전의 묶음과 저장본을 렌더러에 넘긴다.
- **백업·삭제** `rra db backup` 이 사본 폴더에 `photos/` 창고(없는 것만 복사) + 사본별 `<stem>.photos.json`, 오래된 사본 정리 때 어느 목록에도 없는
  창고 파일을 지운다. `rra runs purge` 가 run 을 지우면 그 사진 폴더도 지운다.
- **run 기록** `photos`(건수)·`photo_refs`(표시 정리 건수)·`photo_placements`(번호·유형·장수·mm·배율) — 허용목록·형태 검사 함께.

## 사람이 할 일
- pillow-heif 휠 라이선스(GPLv2, x265 포함) 소유자 확인 — 서버 내부 사용·재배포 없음 전제.
- 한/글로 사진 표 HWPX 를 열어 표 통째 넘김·이름표 줄 높이 확인(3단계).
- 배포 뒤 `uv pip install -e ".[dev]"`(또는 `.[photos]`)로 pillow-heif 설치 — 없으면 HEIC 만 거절된다.

## 시험
- 새 시험: (가) 어댑터 18(격리 다시 인코딩 10·저장소 8) · 유스케이스 8 · RunManager 10 · REST 7 · 도메인 5, (나) HWPX 30.
