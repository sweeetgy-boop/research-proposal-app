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
