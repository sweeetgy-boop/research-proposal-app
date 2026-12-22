#!/usr/bin/env python3
"""커밋 신원 검사 — 작성자·커미터 메일이 GitHub noreply 인지 본다 (ADR 0109).

규칙은 이 파일 한 곳에만 있다. push 전 훅(`tools/git-hooks/pre-push`)·CI(job `commit-identity`)·
worktree 스크립트(`tools/new_worktree.sh`)·시험이 모두 이 파일을 쓴다. 표준 라이브러리만 쓴다
(앱 `.venv` 없이 시스템 python3 로 돈다).

    python3 tools/git_identity.py pre-push <원격 이름> [<주소>]   # stdin: git 이 훅에 주는 줄
    python3 tools/git_identity.py range <base> <head> [--exclude <ref>]…   # CI: PR 이 더한 커밋만
    python3 tools/git_identity.py current                        # 지금 커밋하면 쓰일 신원

종료 코드: 0 = 통과, 1 = 어긋난 커밋 있음, 2 = 검사하지 못함(훅·CI 는 0 이 아니면 거절).
출력에는 커밋 해시 앞 7자·어느 칸·사유만 적는다 — 메일 값은 찍지 않는다.
"""

from __future__ import annotations

import os
import re
import subprocess  # noqa: S404 — git 만 부른다(인자 목록, 셸 없음)
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

# ── 규칙 ────────────────────────────────────────────────────────────────────
# 작성자·커미터 모두: GitHub 가 계정마다 주는 noreply 주소(`<id>+<login>@…` 또는 옛 꼴 `<login>@…`).
# 숫자는 ASCII 만(`\d` 는 다른 문자 체계의 숫자도 받는다).
NOREPLY = re.compile(r"([0-9]+\+)?[A-Za-z0-9-]+@users\.noreply\.github\.com")
# 커미터에 한해: GitHub 가 웹에서 만든 커밋(병합 단추·웹 편집)의 커미터.
WEB_COMMITTER = "noreply@github.com"

AUTHOR = "author"
COMMITTER = "committer"
ROLE_LABEL = {AUTHOR: "작성자", COMMITTER: "커미터"}

EMPTY = "empty"
NOT_NOREPLY = "not_noreply"
REASON_LABEL = {EMPTY: "비어 있음", NOT_NOREPLY: "GitHub noreply 가 아님"}

FIX_HINT = (
    "고치는 법: 신원을 맞추고(tools/new_worktree.sh --identity-only) 새 커밋으로 올리십시오 — "
    "이 저장소는 이력 고쳐 쓰기·강제 푸시를 하지 않으므로, 그 커밋이 든 브랜치를 버리고 "
    "새 브랜치에서 다시 커밋합니다."
)
# push 전 훅에서만 FIX_HINT 앞에 붙인다 — 추적 브랜치가 낡으면 원격의 옛 커밋이 새 커밋으로 보인다.
FETCH_HINT = (
    "먼저 `git fetch {remote}` 뒤 다시 push 해 보십시오"
    "(원격에 이미 있는 옛 커밋이 걸린 것일 수 있습니다). 그래도 걸리면 —"
)
MAX_LINES = 20
SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def email_problem(email: str, role: str) -> str | None:
    """메일 한 칸의 문제(`EMPTY`·`NOT_NOREPLY`), 없으면 None. 앞뒤 공백도 허용하지 않는다."""
    if role not in ROLE_LABEL:
        raise ValueError(f"unknown role: {role}")
    if not email:
        return EMPTY
    if NOREPLY.fullmatch(email):
        return None
    if role == COMMITTER and email == WEB_COMMITTER:
        return None
    return NOT_NOREPLY


@dataclass(frozen=True)
class Finding:
    sha: str
    role: str
    reason: str

    def line(self) -> str:
        return f"  {self.sha[:7]} {ROLE_LABEL[self.role]} 메일: {REASON_LABEL[self.reason]}"


def check_commits(rows: Iterable[tuple[str, str, str]]) -> list[Finding]:
    """(해시, 작성자 메일, 커미터 메일) 줄들에서 어긋난 칸을 모은다. 같은 커밋은 한 번만."""
    found: list[Finding] = []
    seen: set[str] = set()
    for sha, author, committer in rows:
        if sha in seen:
            continue
        seen.add(sha)
        for role, email in ((AUTHOR, author), (COMMITTER, committer)):
            reason = email_problem(email, role)
            if reason:
                found.append(Finding(sha, role, reason))
    return found


def is_zero(sha: str) -> bool:
    """git 이 '없음'을 뜻할 때 주는 0 만으로 된 해시(SHA-1 40자·SHA-256 64자)."""
    return bool(sha) and set(sha) == {"0"}


def parse_push_lines(text: str) -> list[tuple[str, str, str, str]]:
    """pre-push stdin 줄(`<local ref> <local sha> <remote ref> <remote sha>`) — 꼴이 다르면 오류."""
    out = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        parts = raw.split()
        if len(parts) != 4:
            raise ValueError("pre-push 입력 줄의 칸 수가 4 가 아니다")
        out.append((parts[0], parts[1], parts[2], parts[3]))
    return out


def push_scope(remote: str, remotes: Sequence[str], urls: dict[str, Sequence[str]]) -> list[str]:
    """push 대상이 가리키는 원격 이름들. 이름으로 주면 그 이름, 주소로 주면 주소가 같은 원격.

    어느 원격인지 알 수 없으면 빈 목록 — 그때는 모든 원격의 추적 브랜치를 기존 이력으로 본다.
    """
    if remote in remotes:
        return [remote]
    return [name for name in remotes if remote in urls.get(name, ())]


def new_commit_args(
    local_sha: str, remote_sha: str, scope: Sequence[str], *, have_remote_sha: bool
) -> list[str] | None:
    """한 ref 를 올릴 때 '새로 올라가는 커밋'을 고르는 rev-list 인자. 브랜치 지우기면 None.

    그 원격(`scope`)에 이미 있는 이력(원격 추적 브랜치 전부)은 뺀다 — 새 브랜치라 remote sha 가
    0 이어도 main 의 옛 커밋을 다시 보지 않는다. 어느 원격인지 모르면(`scope` 가 빔) 모든 원격의
    추적 브랜치를 뺀다. 원격 쪽 끝 커밋을 이 저장소가 알면 그것도 뺀다.
    """
    if is_zero(local_sha):
        return None
    args = [local_sha, "--not"]
    args.extend(f"--remotes={name}" for name in scope)
    if not scope:
        args.append("--remotes")
    if not is_zero(remote_sha) and have_remote_sha:
        args.append(remote_sha)
    return args


def parse_log_records(out: str) -> list[tuple[str, str, str]]:
    """`git log -z --format=%H%x00%ae%x00%ce` 출력 → (해시, 작성자 메일, 커미터 메일) 줄들.

    칸은 NUL 로만 가른다(메일 안의 줄 바꿈 비슷한 글자·구분 글자에 속지 않게). 칸 수가 3 의 배수가
    아니거나 해시 꼴이 아니면 ValueError — 알아보지 못한 출력은 통과시키지 않는다.
    """
    if not out:
        return []
    if not out.endswith("\0"):
        raise ValueError("git log 출력이 끝까지 오지 않았다")
    fields = out[:-1].split("\0")
    if len(fields) % 3:
        raise ValueError("git log 출력의 칸 수가 맞지 않는다")
    rows = []
    for i in range(0, len(fields), 3):
        sha, author, committer = fields[i : i + 3]
        if not SHA.fullmatch(sha):
            raise ValueError("git log 출력에서 커밋 해시를 알아보지 못했다")
        rows.append((sha, author, committer))
    return rows


# ── git ─────────────────────────────────────────────────────────────────────
class GitError(RuntimeError):
    pass


def _git(*args: str) -> str:
    try:
        done = subprocess.run(  # noqa: S603 — 인자 목록, 셸 없음
            ["git", *args],  # noqa: S607 — PATH 의 git
            check=False,
            capture_output=True,
            # replace ref 는 무시한다 — 올라가는 것은 바꿔치기 전의 원래 커밋이다.
            env={**os.environ, "GIT_NO_REPLACE_OBJECTS": "1"},
        )
    except OSError as exc:
        raise GitError(f"git 을 실행하지 못했다: {exc.__class__.__name__}") from exc
    if done.returncode != 0:
        # git 의 오류 글에는 ref 이름이 들어갈 수 있을 뿐 메일은 없다 — 첫 줄만 옮긴다.
        first = done.stderr.decode("utf-8", "replace").strip().splitlines()[:1]
        raise GitError(f"git {args[0]} 실패: {first[0] if first else done.returncode}")
    return done.stdout.decode("utf-8", "replace")


def read_commits(rev_args: Sequence[str]) -> list[tuple[str, str, str]]:
    """rev-list 인자가 고르는 커밋의 (해시, 작성자 메일, 커미터 메일). mailmap 은 쓰지 않는다."""
    out = _git("log", "-z", "--no-show-signature", "--format=%H%x00%ae%x00%ce", *rev_args, "--")
    return parse_log_records(out)


def _remote_urls(remotes: Sequence[str]) -> dict[str, list[str]]:
    """원격 이름 → 그 원격의 주소들(가져오기·올리기). 읽지 못한 원격은 빈 목록."""
    urls: dict[str, list[str]] = {}
    for name in remotes:
        found: list[str] = []
        for flags in (("--all",), ("--push", "--all")):
            try:
                found.extend(_git("remote", "get-url", *flags, name).split())
            except GitError:
                pass
        urls[name] = found
    return urls


def _has_commit(sha: str) -> bool:
    try:
        _git("cat-file", "-e", f"{sha}^{{commit}}")
    except GitError:
        return False
    return True


def _ident_email(var: str) -> str:
    """`git var GIT_AUTHOR_IDENT` 꼴(`이름 <메일> 시각 시간대`)의 메일. 못 읽으면 빈 글."""
    try:
        ident = _git("var", var)
    except GitError:
        return ""
    start, end = ident.rfind("<"), ident.rfind(">")
    return ident[start + 1 : end] if 0 <= start < end else ""


# ── 명령 ────────────────────────────────────────────────────────────────────
def _say(text: str) -> None:
    print(text, file=sys.stderr)


def _report(found: list[Finding], head: str, *, before_hint: str = "") -> None:
    _say(head)
    for item in found[:MAX_LINES]:
        _say(item.line())
    if len(found) > MAX_LINES:
        _say(f"  … 외 {len(found) - MAX_LINES}건")
    if before_hint:
        _say(before_hint)
    _say(FIX_HINT)


def cmd_pre_push(remote: str, stdin_text: str) -> int:
    remotes = _git("remote").split()
    scope = push_scope(remote, remotes, {} if remote in remotes else _remote_urls(remotes))
    rows: list[tuple[str, str, str]] = []
    for _local_ref, local_sha, _remote_ref, remote_sha in parse_push_lines(stdin_text):
        have = not is_zero(remote_sha) and _has_commit(remote_sha)
        args = new_commit_args(local_sha, remote_sha, scope, have_remote_sha=have)
        if args is not None:
            rows.extend(read_commits(args))
    found = check_commits(rows)
    if not found:
        return 0
    bad = len({item.sha for item in found})
    # 주소로 준 push 면 주소(비밀이 들어 있을 수 있다)를 찍지 않고 이름만 쓴다.
    fetch_from = " ".join(scope) if len(scope) == 1 else "<원격>"
    _report(
        found,
        f"push 거절 — 새 커밋 {bad}개의 작성자·커미터 메일이 허용 꼴이 아닙니다 (ADR 0109).",
        before_hint=FETCH_HINT.format(remote=fetch_from),
    )
    return 1


def cmd_range(base: str, head: str, excludes: Sequence[str]) -> int:
    rows = read_commits([head, "--not", base, *excludes])
    found = check_commits(rows)
    if not found:
        print(f"커밋 신원 검사 통과 — 새 커밋 {len(rows)}개, 작성자·커미터 모두 허용 꼴.")
        return 0
    bad = len({item.sha for item in found})
    _report(
        found,
        f"커밋 신원 검사 실패 — 새 커밋 {len(rows)}개 중 {bad}개가 허용 꼴이 아닙니다 (ADR 0109).",
    )
    return 1


def cmd_current() -> int:
    found = check_commits(
        [("현재 설정", _ident_email("GIT_AUTHOR_IDENT"), _ident_email("GIT_COMMITTER_IDENT"))]
    )
    if not found:
        print("커밋 신원 확인 — 작성자·커미터 모두 GitHub noreply 꼴입니다.")
        return 0
    _say("커밋 신원 확인 실패 — 지금 커밋하면 push 가 거절됩니다.")
    for item in found:
        _say(f"  {ROLE_LABEL[item.role]} 메일: {REASON_LABEL[item.reason]}")
    _say(
        "설정(user.email)이나 환경변수(GIT_AUTHOR_EMAIL·GIT_COMMITTER_EMAIL)를 확인하십시오 — "
        "tools/new_worktree.sh --identity-only 가 설정을 맞춰 줍니다."
    )
    return 1


USAGE = (
    "사용법: git_identity.py pre-push <원격> [<주소>] | "
    "range <base> <head> [--exclude <ref>]… | current"
)


def main(argv: Sequence[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, ValueError):
            pass
    try:
        if len(argv) >= 2 and argv[0] == "pre-push":
            return cmd_pre_push(argv[1], sys.stdin.read())
        if len(argv) >= 3 and argv[0] == "range":
            rest = list(argv[3:])
            excludes: list[str] = []
            while rest:
                if rest[0] != "--exclude" or len(rest) < 2:
                    _say(USAGE)
                    return 2
                excludes.append(rest[1])
                rest = rest[2:]
            return cmd_range(argv[1], argv[2], excludes)
        if list(argv) == ["current"]:
            return cmd_current()
    except (GitError, ValueError) as exc:
        _say(f"커밋 신원 검사를 하지 못했습니다 — {exc}")
        return 2
    _say(USAGE)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
