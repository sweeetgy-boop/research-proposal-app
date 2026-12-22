# chore/commit-identity-check (2026-12-22) 전달 사항

## 전달한 것
- **규칙** `tools/git_identity.py`(표준 라이브러리만): 작성자·커미터 메일은 GitHub noreply, 커미터에 한해 GitHub 웹 커밋 주소 허용,
  빈 값·그 밖은 거절. 명령 `pre-push <원격>`·`range <base> <head> [--exclude <ref>]`·`current`. 종료 0 통과 / 1 어긋남 / 2 검사 못 함.
- **push 전 훅** `tools/git-hooks/pre-push`(+ `.git/hooks` 훅을 이어 부르는 `pre-commit`). 켜기 `git config core.hooksPath tools/git-hooks`.
- **worktree 스크립트** `tools/new_worktree.sh <이름> <브랜치> [<기준>] [--venv] [--web]`·`--identity-only`.
- **CI** job `commit-identity`(PR 의 새 커밋만) — 모음 job `backend` 가 기다린다. `backend-unit` 이 `tests/tools` 도 돌린다.
- 문서: `CONTRIBUTING.md` "커밋 신원", ADR 0109.

## 병합 뒤 메인이 할 일
- dev 클론에서 `tools/new_worktree.sh --identity-only` 한 번(신원·훅 켜기). 운영 폴더에서는 돌리지 않는다.
- 열려 있는 다른 PR 은 main 을 merge 하면 이 검사를 받는다(그 병합 커밋도 noreply 신원으로).

## 사람이 할 일
- GitHub 계정 설정 "Keep my email addresses private" — 병합 단추가 만드는 병합 커밋의 작성자 칸은 훅·CI 로 막지 못한다(ADR 0109).
