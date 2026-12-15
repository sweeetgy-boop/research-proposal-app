# feat/site-photos — 현황 사진 (ADR 0086)

- 2026-12-15 1단계(설계·계약·도메인 모델·REST 뼈대). origin/main 25e9afd 기준 worktree `rra-wt-photos`.
  - 읽은 것: 그림 [G](§4.20, ADR 0029·0045), 쪽 채우기(§4.27, ADR 0079), 양식 원본 채움(ADR 0077), 버전·임시 저장(§4.6, ADR 0078),
    샌드박스(`adapters/sources/_sandbox`·`_worker`), 백업(`maintain_db`)·삭제(`purge_runs`), 공용 계정 상한 표(`guest_cap`).
  - 만든 것: `docs/contracts/site-photos.md`, `domain/models/photo.py`, `domain/rules/photos.py`·`photo_intake.py`,
    `ProposalRequest.photos`(FORM_ONLY)·`DraftVersion.photos`, `entrypoints/api/schemas_photos.py`·`photo_routes.py`(501, 앱에 붙이지 않음),
    공용 시험 표 `tests/fixtures/photos/layout_cases.json`(+ 만드는 도구 `tests/tools/photo_layout_cases.py`).
  - 시험: 새 시험 90건(모델 10 · 규칙 52 · 공용 시험 표 2 · 올리기 규칙 21 · REST 뼈대 5), `tests/domain`·`tests/contracts` 전체 통과,
    `lint-imports` 8 kept, `ruff check src tests` 통과. 전체 시험은 돌리지 않았다(1단계 범위).
  - 확인한 사실: run 폴더는 `data/` 밖이고 백업에 없다 → 사진은 `data/photos`. REST 에 제안서 삭제 경로가 없다(`rra runs purge` 뿐).
    전역 몸통 상한 64KB → 올리기 경로만 푼다. `python-multipart` 는 간접 의존성뿐 → 몸통 그대로 받는다. 수치 검사가 "(사진 1)" 의 1 을
    근거 없는 수치로 잡는다 → 표시를 뗀 글로 검사. python-hwpx 의 테두리 선 종류에 NONE 이 없다 → (나) 가 직접 더한다.
    `pillow-heif` 휠은 GPLv2(x265), `pillow>=13` 요구.
  - 이 venv 에서 `tests/test_data_dir.py::test_blank_line_in_env_file_resolves_to_repo_data` 가 origin/main 그대로도 실패한다
    (사진과 무관 — `.env` 의 주석 달린 빈 값 해석).
  - `uv sync` 가 `uv.lock` 을 고쳐 써서 되돌렸다(잠금 파일이 pyproject 보다 뒤처져 있다 — 사진과 무관).
  - architecture 절 번호: 지시는 §4.29 였으나 §4.29~§4.31 이 이미 있다 → 통합 때 정한다(1단계에서는 architecture.md 를 고치지 않음).
- 다음: 계약 검토 → 0단계(포트·설정·웹 타입) → (가) 백엔드 · (나) HWPX · (다) 웹 병렬.
- 2026-12-15 2단계 백엔드(가)·HWPX(나) — 같은 worktree, 브랜치 `feat/site-photos`.
  - 0단계: `application/ports/photos.py`(PhotoStorePort·PhotoIntakePort·PhotoUploadLogPort·StoredPhoto·ProcessedPhoto·PhotoRejected·SweepReport),
    `ports/renderer.py` `PhotoGroupFiles`·`render_with_figures(…, photos=)` 3개 반환, `config/photos.yaml`·`config_loader.photos_config`·위치 표
    `photos`·`photo_uploads`, `tests/fakes.py` `FakePhotoStore`(forbid_load)·`FakePhotoIntake`, 선택 의존성 `photos`(pillow>=13·pillow-heif, dev 에 포함 —
    CI 는 `.[dev]` 를 깔므로 그대로 들어간다). Pillow 12.3 → 13.0, streamlit 1.65 → 1.68(uv lock 이 함께 올림). 그림 시험 60건 통과.
  - 포트 모양 차이(계약 3.1 대비): `backup_files()` 는 `(상대 경로, 절대 경로)` 목록, `sweep(…, dry_run=)` 추가, 올리기 횟수 기록 포트
    `PhotoUploadLogPort` 추가(`data/cache/photo_uploads.json`).
  - (가) 사진 파일이 나가지 않음: import-linter 계약 2건 추가(adapters.photos ↛ adapters.llm·httpx, adapters.llm ↛ adapters.photos) → 10 kept.
  - (나) HWPX 는 포크 에이전트가 같은 worktree 에서(ee0cdea·0839d97). 조립 한 줄(`build_renderer photo_hwpx=`)은 (가) 가 넣음.
  - **웹 영향** (웹 갈래가 맞출 것 / 리드 확인):
    - 알림 문구는 웹 갈래(4362020) 문구로 맞췄다: photo_unreferenced "본문이 가리키지 않는 사진", photo_ref_unknown "없는 사진 번호를 가리킴",
      photo_ref_form "사진 표시는 문장 끝 괄호로", photo_claim "사진 문장에 설명·입력에 없는 수치·장소".
    - 초안(`GET /v1/runs/{id}/draft`)·버전 응답의 `photos` 는 `PhotoGroupOut[]`(문서 순서). `GET /v1/runs/{id}/photos` 는 `RunPhotosOut`.
    - 버전 비교 `photos_changed[]` = `{number, change: added|removed|changed|moved, change_label: 추가|삭제|변경|순서 변경, caption}`.
    - 버전 목록 항목에 `photos`(묶음 수) 추가.
    - 사진 거절 problem+json 은 `code` 를 싣는다: photo_type·photo_too_large·photo_unreadable·photo_heic_unavailable·photo_rate·photo_disk·
      photo_staging_full·photo_run_full·photo_missing·photo_caption·photo_unsaved_edits·photos_off 와 새 코드 둘 — `photo_limit`(422, 묶음 상한·
      중복; detail 은 도메인 문구), `photo_order`(422, 순서 목록이 지금 묶음과 다름). 411·404(남의 것·없는 것)·409(상태·기준 버전 —
      VersionConflict 기존 문구)는 `code` 없음.
    - 몸통 상한 413(`/v1/photos` 경로)은 미들웨어가 `code: photo_too_large` 로 준다.
    - 이미지 응답의 `cache-control` 은 보안 헤더 미들웨어가 `no-store` 를 덧붙인다(그림 파일과 같음 — 브라우저 캐시 없음).
    - `PUT …/photos/{group_id}` 몸통의 `group.id` 는 비우거나 경로와 같아야 한다(다르면 422). 넣을 항목을 바꾸고 `after` 를 그대로 보내면
      항목 끝(null)으로 돌린다.
    - `POST /v1/runs` 는 사진 설명·파일 확인을 판정(AI) 전에 한다 → 422 `photo_caption`(detail "사진 설명을 적어 주세요 (사진 n).")·`photo_missing`.
