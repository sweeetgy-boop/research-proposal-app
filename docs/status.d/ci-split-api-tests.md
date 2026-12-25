# chore/ci-split-api-tests (2026-12-25, ADR 0121) 전달 사항

## 전달한 것
- `tools/ci_split.py`(`files`·`plan`·`count`·`durations`), 시간 표 `tests/ci_durations.json`, CI job `backend-api-1`·`backend-api-2`·
  `backend-api-count`. 모음 job `backend` 가 셋을 모두 기다린다(이름 그대로).
- 시험 `tests/tools/test_ci_split.py`, `test_git_identity.py` 의 모음 job 기대 집합. `CONTRIBUTING.md` 에 표를 다시 만드는 때·명령.
- 나누기 전 781~1296초 한 job → 두 job 동시, 951건 = 951건(`backend-api-count`), 시험 +29

## 병합 뒤 메인이 할 일
- 없음(#276 에서 반영).

## 사람이 할 일
- 없음(main 보호 규칙은 2026-12-25 켰다).
