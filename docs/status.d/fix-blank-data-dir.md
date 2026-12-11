# fix/blank-data-dir (2026-11-18) 전달 사항

## 전달한 것
- **빈 값 = 없음** `Settings.data_dir`(`RRA_DATA_DIR`)의 빈 문자열·공백은 None 으로 읽는다(`settings._blank_data_dir_is_unset`).
  종전에는 빈 문자열이 `Path('.')` 가 되어 `config_loader.resolve_data_dir` 가 cwd(저장소 뿌리)를 데이터 폴더로 돌려줬다.
- **`.env.example`** `RRA_DATA_DIR=` 줄을 주석으로 바꿨다 — 그대로 복사해도 기본값(원 저장소 `data/`)이다. 다른 곳에 둘 때만 풀고 절대 경로.
- **시험** `tests/test_data_dir.py` — 빈 환경변수(3종), `.env` 의 빈 줄(주석 달린 줄 포함)에서 DB·계정 경로가 `data/` 아래,
  `.env.example` 을 그대로 복사했을 때 `data_locations` 전부가 `data/` 아래.
- **설치 안내** `deploy/README.md` §1 4) 에 한 줄.

## 남은 것
- 다른 경로 설정(`RRA_DB_PATH`·`RRA_RUNS_DIR`·`RRA_CONFIG_DIR`·`RRA_STATIC_DIR`)도 빈 값이면 `Path('.')` 가 된다. `.env.example` 에는 값이
  채워져 있어 같은 사고는 나지 않지만, 한꺼번에 막으려면 `SettingsConfigDict(env_ignore_empty=True)` 를 검토한다(빈 환경변수로 `.env`
  값을 덮는 쓰임이 없는지 확인 뒤).
- 운영 반영 전까지는 `.env` 에 `RRA_DATA_DIR=` 를 빈 값으로 두지 않는다(운영 `.env` 는 2026-11-18 주석 처리함).
