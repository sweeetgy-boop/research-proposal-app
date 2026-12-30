"""커밋 신원 검사(ADR 0109) — 규칙·push 전 훅·CI 범위·worktree 스크립트.

모든 git 작업은 임시 폴더의 임시 저장소에서 한다(원격은 로컬 bare 저장소, 네트워크 없음).
이 저장소의 git 설정은 읽지도 바꾸지도 않는다 — 환경에서 GIT_* 를 걷어 내고 전역·시스템 설정을 끈다.
시험 속 메일은 지어낸 것뿐이다(example.com·지어낸 noreply 꼴).
"""

from __future__ import annotations

import importlib.util
import itertools
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
CHECKER = TOOLS / "git_identity.py"
HOOK = TOOLS / "git-hooks" / "pre-push"
PRE_COMMIT = TOOLS / "git-hooks" / "pre-commit"
SCRIPT = TOOLS / "new_worktree.sh"
CI = ROOT / ".github" / "workflows" / "ci.yml"

GOOD = "12345+test-user@users.noreply.github.com"
GOOD_OLD = "test-user@users.noreply.github.com"
WEB = "noreply@github.com"
OTHER = "someone@example.com"
HOST = "someone@build-host.local"

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None or shutil.which("bash") is None, reason="git·bash 필요"
)


def _load():
    spec = importlib.util.spec_from_file_location("git_identity", CHECKER)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


gi = _load()


# ── 규칙 (순수 함수) ─────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("email", "role", "expected"),
    [
        (GOOD, "author", None),
        (GOOD, "committer", None),
        (GOOD_OLD, "author", None),
        (GOOD_OLD, "committer", None),
        (WEB, "committer", None),
        (WEB, "author", "not_noreply"),
        ("", "author", "empty"),
        ("", "committer", "empty"),
        (OTHER, "author", "not_noreply"),
        (OTHER, "committer", "not_noreply"),
        (HOST, "author", "not_noreply"),
        # 비슷해 보이지만 아닌 것
        ("12345+test-user@users.noreply.github.com.example.com", "author", "not_noreply"),
        ("x@users.noreply.github.com@example.com", "author", "not_noreply"),
        ("someone@example.com+12345+test-user@users.noreply.github.com", "author", "not_noreply"),
        ("12345+test_user@users.noreply.github.com", "author", "not_noreply"),
        ("+test-user@users.noreply.github.com", "author", "not_noreply"),
        ("12345+@users.noreply.github.com", "author", "not_noreply"),
        ("\u0661\u0662\u0663+test-user@users.noreply.github.com", "author", "not_noreply"),
        ("\uff11\uff12+test-user@users.noreply.github.com", "committer", "not_noreply"),
        ("test-user@usersXnoreply.github.com", "author", "not_noreply"),
        ("test-user@USERS.NOREPLY.GITHUB.COM", "author", "not_noreply"),
        (GOOD + "\n", "author", "not_noreply"),
        (" " + GOOD, "author", "not_noreply"),
        ("noreply@github.com ", "committer", "not_noreply"),
    ],
)
def test_email_rule(email, role, expected):
    assert gi.email_problem(email, role) == expected


def test_email_rule_rejects_unknown_role():
    with pytest.raises(ValueError, match="unknown role"):
        gi.email_problem(GOOD, "co-author")


def test_check_commits_reports_each_field_once():
    rows = [
        ("a" * 40, GOOD, GOOD),
        ("b" * 40, OTHER, GOOD),
        ("c" * 40, GOOD, ""),
        ("b" * 40, OTHER, GOOD),  # 두 ref 에 걸쳐 같은 커밋
    ]
    found = gi.check_commits(rows)
    assert [(f.sha[0], f.role, f.reason) for f in found] == [
        ("b", "author", "not_noreply"),
        ("c", "committer", "empty"),
    ]
    assert found[0].line() == "  bbbbbbb 작성자 메일: GitHub noreply 가 아님"
    assert found[1].line() == "  ccccccc 커미터 메일: 비어 있음"


def test_parse_push_lines_and_zero():
    zero = "0" * 40
    text = (
        f"refs/heads/a {'1' * 40} refs/heads/a {zero}\n\n(delete) {zero} refs/heads/b {'2' * 40}\n"
    )
    assert gi.parse_push_lines(text) == [
        ("refs/heads/a", "1" * 40, "refs/heads/a", zero),
        ("(delete)", zero, "refs/heads/b", "2" * 40),
    ]
    assert gi.is_zero(zero) and gi.is_zero("0" * 64)
    assert not gi.is_zero("1" * 40) and not gi.is_zero("")
    with pytest.raises(ValueError, match="칸 수"):
        gi.parse_push_lines("refs/heads/a only-three-fields x\n")


def test_new_commit_args_scopes_to_the_pushed_remote():
    zero, new, old = "0" * 40, "1" * 40, "2" * 40
    args = gi.new_commit_args
    # 브랜치 지우기
    assert args(zero, old, ["origin"], have_remote_sha=True) is None
    # 새 브랜치 — 그 원격에 이미 있는 이력을 뺀다
    assert args(new, zero, ["origin"], have_remote_sha=False) == [new, "--not", "--remotes=origin"]
    # 있는 브랜치 — 원격 끝 커밋을 알면 그것도 뺀다
    assert args(new, old, ["origin"], have_remote_sha=True) == [
        new,
        "--not",
        "--remotes=origin",
        old,
    ]
    assert args(new, old, ["origin"], have_remote_sha=False)[-1] == "--remotes=origin"
    # 어느 원격인지 모르는 push — 모든 원격의 추적 브랜치를 뺀다
    assert args(new, zero, [], have_remote_sha=False) == [new, "--not", "--remotes"]
    # 주소가 두 원격과 같으면 둘 다
    assert args(new, zero, ["a", "b"], have_remote_sha=False) == [
        new,
        "--not",
        "--remotes=a",
        "--remotes=b",
    ]


def test_push_scope_narrows_a_url_to_the_remote_with_that_url():
    urls = {"origin": ["/srv/origin.git"], "fork": ["/srv/fork.git", "/srv/fork-push.git"]}
    assert gi.push_scope("origin", ["origin", "fork"], {}) == ["origin"]
    assert gi.push_scope("/srv/origin.git", ["origin", "fork"], urls) == ["origin"]
    assert gi.push_scope("/srv/fork-push.git", ["origin", "fork"], urls) == ["fork"]
    assert gi.push_scope("/srv/unknown.git", ["origin", "fork"], urls) == []
    assert gi.push_scope("/srv/origin.git", ["origin"], {}) == []


def test_parse_log_records_is_strict():
    a, b = "a" * 40, "b" * 64
    parse = gi.parse_log_records
    assert parse("") == []
    assert parse(f"{a}\0{GOOD}\0{GOOD}\0{b}\0\0{WEB}\0") == [(a, GOOD, GOOD), (b, "", WEB)]
    # 메일 안의 줄 바꿈 비슷한 글자·구분 글자는 칸을 가르지 못한다
    odd = f"{GOOD}\x1f{GOOD}\r{a}\x1f{GOOD}\u2028x\x0cy\x1ez\n"
    assert parse(f"{a}\0{odd}\0{GOOD}\0") == [(a, odd, GOOD)]
    for broken in (
        f"{a}\0{GOOD}\0{GOOD}",  # 끝 NUL 없음
        f"{a}\0{GOOD}\0",  # 칸 둘
        f"{a}\0{GOOD}\0{GOOD}\0{a}\0",  # 남는 칸
        f"gpg: Signature made\n{a}\0{GOOD}\0{GOOD}\0",  # 해시 앞에 다른 글
        f"{'A' * 40}\0{GOOD}\0{GOOD}\0",  # 해시 꼴이 아님
        f"{'a' * 39}\0{GOOD}\0{GOOD}\0",
    ):
        with pytest.raises(ValueError, match="git log 출력"):
            parse(broken)


# ── 임시 저장소 ──────────────────────────────────────────────────────────────
class Sandbox:
    """bare 원격 하나 + 훅을 켠 클론 하나 + 훅 없는 클론 하나(원격에 옛 이력을 심는 데 쓴다)."""

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.home = tmp / "home"
        self.home.mkdir()
        self.bin = tmp / "bin"
        self.bin.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(
            HOME=str(self.home),
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_TERMINAL_PROMPT="0",
            PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}",
        )
        self.env.pop("RRA_WT_DIR", None)
        self.origin = tmp / "origin.git"
        self.clone = tmp / "dev" / "clone"
        self.other = tmp / "other"
        self._n = 0

        self.git(tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
        self.clone.mkdir(parents=True)
        self.git(self.clone, "init", "-q", "-b", "main")
        self.git(self.clone, "remote", "add", "origin", str(self.origin))
        tools = self.clone / "tools"
        tools.mkdir()
        shutil.copytree(TOOLS / "git-hooks", tools / "git-hooks")
        shutil.copy2(CHECKER, tools / "git_identity.py")
        shutil.copy2(SCRIPT, tools / "new_worktree.sh")
        (self.clone / "web").mkdir()
        (self.clone / "web" / "package.json").write_text("{}\n", encoding="utf-8")
        self.git(self.clone, "add", "-A")
        self.git(self.clone, "commit", "-q", "-m", "init", ident=(GOOD, GOOD))
        self.git(self.clone, "push", "-q", "origin", "main")  # 훅을 켜기 전
        self.git(self.clone, "config", "core.hooksPath", "tools/git-hooks")
        self.git(tmp, "clone", "-q", str(self.origin), str(self.other))

    def run(self, cwd: Path, *args: str, ident=None, env=None, check=False, stdin=None):
        full = dict(self.env)
        if ident is not None:
            author, committer = ident
            full.update(
                GIT_AUTHOR_NAME="tester",
                GIT_COMMITTER_NAME="tester",
                GIT_AUTHOR_EMAIL=author,
                GIT_COMMITTER_EMAIL=committer,
            )
        full.update(env or {})
        return subprocess.run(  # noqa: S603 — 시험이 만든 인자 목록
            list(args), cwd=cwd, env=full, capture_output=True, text=True, check=check, input=stdin
        )

    def git(self, cwd: Path, *args: str, ident=None, env=None) -> str:
        return self.run(cwd, "git", *args, ident=ident, env=env, check=True).stdout.strip()

    def commit(self, cwd: Path, author: str, committer: str | None = None) -> str:
        self._n += 1
        name = f"f{self._n}.txt"
        (cwd / name).write_text(f"{self._n}\n", encoding="utf-8")
        self.git(cwd, "add", name)
        ident = (author, author if committer is None else committer)
        self.git(cwd, "commit", "-q", "-m", f"c{self._n}", ident=ident)
        return self.git(cwd, "rev-parse", "HEAD")

    def push(self, *args: str, cwd: Path | None = None):
        return self.run(cwd or self.clone, "git", "push", *args)

    def remote_sha(self, ref: str) -> str:
        done = self.run(
            self.tmp, "git", "--git-dir", str(self.origin), "rev-parse", "-q", "--verify", ref
        )
        return done.stdout.strip()

    def plant(
        self, branch: str, author: str, committer: str, *, merge_of: str | None = None
    ) -> str:
        """훅 없는 클론으로 원격에 커밋을 심는다(GitHub 웹 병합 같은, 이미 원격에 있는 이력)."""
        self.git(self.other, "fetch", "-q", "origin")
        self.git(self.other, "checkout", "-q", "-B", branch, f"origin/{branch}")
        if merge_of:
            self.git(
                self.other,
                "merge",
                "-q",
                "--no-ff",
                "-m",
                "merge pr",
                f"origin/{merge_of}",
                ident=(author, committer),
            )
            sha = self.git(self.other, "rev-parse", "HEAD")
        else:
            sha = self.commit(self.other, author, committer)
        self.git(self.other, "push", "-q", "origin", branch)
        return sha

    def checker(self, *args: str, cwd: Path | None = None, env=None, stdin=None, ident=None):
        return self.run(
            cwd or self.clone,
            sys.executable,
            "-I",
            str(CHECKER),
            *args,
            env=env,
            stdin=stdin,
            ident=ident,
        )


@pytest.fixture
def box(tmp_path: Path) -> Sandbox:
    return Sandbox(tmp_path)


def assert_no_email(text: str) -> None:
    for token in (OTHER, HOST, GOOD, "example.com", "build-host", "@"):
        assert token not in text, f"출력에 메일 값이 있다: {token!r}"


# ── push 전 훅 (실제 git push) ───────────────────────────────────────────────
def test_push_with_noreply_identity_passes(box: Sandbox):
    sha = box.commit(box.clone, GOOD)
    done = box.push("origin", "main")
    assert done.returncode == 0, done.stderr
    assert box.remote_sha("refs/heads/main") == sha


def test_push_with_old_style_noreply_passes(box: Sandbox):
    box.commit(box.clone, GOOD_OLD)
    assert box.push("origin", "main").returncode == 0


def test_push_with_other_domain_is_rejected_without_printing_email(box: Sandbox):
    before = box.remote_sha("refs/heads/main")
    sha = box.commit(box.clone, OTHER)
    done = box.push("origin", "main")
    assert done.returncode != 0
    assert box.remote_sha("refs/heads/main") == before
    out = done.stdout + done.stderr.replace(str(box.origin), "")
    assert f"  {sha[:7]} 작성자 메일: GitHub noreply 가 아님" in out
    assert f"  {sha[:7]} 커미터 메일: GitHub noreply 가 아님" in out
    assert sha[:8] not in out  # 앞 7자만
    assert "새 브랜치에서 다시 커밋" in out
    assert_no_email(out)


def test_push_with_empty_email_is_rejected(box: Sandbox):
    sha = box.commit(box.clone, "", GOOD)
    assert box.git(box.clone, "log", "-1", "--format=[%ae]") == "[]"
    done = box.push("origin", "main")
    assert done.returncode != 0
    assert f"  {sha[:7]} 작성자 메일: 비어 있음" in done.stderr
    assert "커미터 메일:" not in done.stderr


def test_push_with_only_committer_off_is_rejected(box: Sandbox):
    sha = box.commit(box.clone, GOOD, HOST)
    done = box.push("origin", "main")
    assert done.returncode != 0
    assert f"  {sha[:7]} 커미터 메일: GitHub noreply 가 아님" in done.stderr
    assert "작성자 메일:" not in done.stderr
    assert_no_email(done.stderr.replace(str(box.origin), ""))


def test_web_noreply_is_allowed_for_committer_only(box: Sandbox):
    box.commit(box.clone, GOOD, WEB)
    assert box.push("origin", "main").returncode == 0
    sha = box.commit(box.clone, WEB, GOOD)
    done = box.push("origin", "main")
    assert done.returncode != 0
    assert f"  {sha[:7]} 작성자 메일: GitHub noreply 가 아님" in done.stderr


def test_one_bad_commit_among_good_ones_blocks_the_push(box: Sandbox):
    box.commit(box.clone, GOOD)
    bad = box.commit(box.clone, OTHER, GOOD)
    good = box.commit(box.clone, GOOD)
    done = box.push("origin", "main")
    assert done.returncode != 0
    assert "새 커밋 1개" in done.stderr
    assert bad[:7] in done.stderr and good[:7] not in done.stderr


def test_existing_bad_history_on_remote_is_not_checked(box: Sandbox):
    """원격에 이미 있는 어긋난 옛 커밋(기존 이력)은 보지 않는다 — 그 위의 새 커밋만 본다."""
    box.plant("main", OTHER, OTHER)
    box.plant("main", "", "")
    box.git(box.clone, "pull", "-q", "--ff-only", "origin", "main")
    sha = box.commit(box.clone, GOOD)
    done = box.push("origin", "main")
    assert done.returncode == 0, done.stderr
    assert box.remote_sha("refs/heads/main") == sha


def test_first_push_of_new_branch_checks_only_its_own_commits(box: Sandbox):
    """새 브랜치(원격 쪽 해시가 0)여도 원격에 이미 있는 main 의 옛 커밋을 다시 보지 않는다."""
    box.plant("main", OTHER, OTHER)
    box.git(box.clone, "fetch", "-q", "origin")
    box.git(box.clone, "checkout", "-q", "-b", "feat/new", "origin/main")
    sha = box.commit(box.clone, GOOD)
    done = box.push("origin", "feat/new")
    assert done.returncode == 0, done.stderr
    assert box.remote_sha("refs/heads/feat/new") == sha

    box.git(box.clone, "checkout", "-q", "-b", "feat/bad", "origin/main")
    bad = box.commit(box.clone, OTHER)
    done = box.push("origin", "feat/bad")
    assert done.returncode != 0
    assert box.remote_sha("refs/heads/feat/bad") == ""
    assert "새 커밋 1개" in done.stderr and bad[:7] in done.stderr


def test_branch_delete_passes(box: Sandbox):
    box.plant("main", OTHER, OTHER)
    box.git(box.other, "push", "-q", "origin", "main:refs/heads/old-branch")
    box.git(box.clone, "fetch", "-q", "origin")
    done = box.push("origin", "--delete", "old-branch")
    assert done.returncode == 0, done.stderr
    assert box.remote_sha("refs/heads/old-branch") == ""


def test_merging_main_into_a_branch(box: Sandbox):
    """main 을 merge 해 맞출 때 — main 에서 온 커밋(웹 병합 포함)은 빼고 병합 커밋만 본다."""
    box.git(box.clone, "checkout", "-q", "-b", "feat/x")
    box.commit(box.clone, GOOD)
    assert box.push("origin", "feat/x").returncode == 0
    # main 이 앞서간다 — 다른 PR 의 커밋 + GitHub 웹 병합 커밋(작성자는 계정 메일, 커미터는 웹 주소)
    box.plant("main", OTHER, WEB)
    box.git(box.other, "push", "-q", "origin", "main:refs/heads/side")
    box.plant("side", GOOD, GOOD)
    web_merge = box.plant("main", OTHER, WEB, merge_of="side")

    box.git(box.clone, "fetch", "-q", "origin")
    box.git(
        box.clone, "merge", "-q", "--no-ff", "-m", "merge main", "origin/main", ident=(GOOD, GOOD)
    )
    done = box.push("origin", "feat/x")
    assert done.returncode == 0, done.stderr

    # 병합 커밋 자체의 신원이 어긋나면 그 커밋만 걸린다
    box.plant("main", OTHER, WEB)
    box.git(box.clone, "fetch", "-q", "origin")
    box.git(
        box.clone, "merge", "-q", "--no-ff", "-m", "merge main", "origin/main", ident=(HOST, HOST)
    )
    bad_merge = box.git(box.clone, "rev-parse", "HEAD")
    done = box.push("origin", "feat/x")
    assert done.returncode != 0
    assert "새 커밋 1개" in done.stderr
    assert bad_merge[:7] in done.stderr and web_merge[:7] not in done.stderr


def test_known_remote_tip_is_excluded_even_without_tracking_ref(box: Sandbox):
    """추적 브랜치가 없어도 git 이 알려 준 원격 끝 커밋 아래는 기존 이력이다."""
    box.plant("main", OTHER, OTHER)
    box.git(box.other, "push", "-q", "origin", "main:refs/heads/shared")
    box.git(box.clone, "fetch", "-q", "origin")
    box.git(box.clone, "checkout", "-q", "-b", "shared", "origin/shared")
    for ref in box.git(box.clone, "for-each-ref", "--format=%(refname)", "refs/remotes").split():
        box.git(box.clone, "update-ref", "-d", ref)
    box.commit(box.clone, GOOD)
    done = box.push("origin", "shared")
    assert done.returncode == 0, done.stderr


def test_push_by_url_uses_all_remote_tracking_refs(box: Sandbox):
    box.plant("main", OTHER, OTHER)
    box.git(box.clone, "pull", "-q", "--ff-only", "origin", "main")
    box.commit(box.clone, GOOD)
    done = box.push(str(box.origin), "HEAD:refs/heads/by-url")
    assert done.returncode == 0, done.stderr
    bad = box.commit(box.clone, OTHER)
    done = box.push(str(box.origin), "HEAD:refs/heads/by-url-2")
    assert done.returncode != 0 and bad[:7] in done.stderr


def test_several_refs_in_one_push(box: Sandbox):
    box.git(box.clone, "checkout", "-q", "-b", "one")
    box.commit(box.clone, GOOD)
    box.git(box.clone, "checkout", "-q", "-b", "two", "main")
    bad = box.commit(box.clone, GOOD, OTHER)
    done = box.push("origin", "one", "two")
    assert done.returncode != 0
    assert bad[:7] in done.stderr
    assert box.remote_sha("refs/heads/one") == ""  # 한 ref 라도 걸리면 push 전체가 멈춘다


def test_hook_rejects_when_python_is_missing(box: Sandbox, tmp_path: Path):
    """파이썬이 없으면 거절 쪽 — 검사 없이 올라가지 않는다."""
    bare_bin = tmp_path / "barebin"
    bare_bin.mkdir()
    for tool in ("cat", "dirname", "git"):
        os.symlink(shutil.which(tool), bare_bin / tool)
    line = f"refs/heads/main {'1' * 40} refs/heads/main {'0' * 40}\n"
    done = box.run(
        box.clone,
        shutil.which("bash"),
        str(box.clone / "tools" / "git-hooks" / "pre-push"),
        "origin",
        str(box.origin),
        env={"PATH": str(bare_bin)},
        stdin=line,
    )
    assert done.returncode == 1
    assert "python3 를 찾지 못했습니다" in done.stderr


def test_hook_rejects_when_checker_is_missing(box: Sandbox):
    (box.clone / "tools" / "git_identity.py").unlink()
    box.commit(box.clone, GOOD)
    done = box.push("origin", "main")
    assert done.returncode != 0
    assert "git_identity.py 를 찾지 못했습니다" in done.stderr


def test_checker_fails_closed_on_malformed_input(box: Sandbox):
    done = box.checker("pre-push", "origin", stdin="not a push line\n")
    assert done.returncode == 2
    assert "검사를 하지 못했습니다" in done.stderr
    unknown = f"refs/heads/main {'1' * 40} refs/heads/main {'0' * 40}\n"
    assert box.checker("pre-push", "origin", stdin=unknown).returncode == 2  # 없는 커밋
    assert box.checker("pre-push", "origin", stdin="").returncode == 0  # 올릴 것이 없음
    assert box.checker().returncode == 2
    assert box.checker("range", "main").returncode == 2
    assert box.checker("range", "main", "HEAD", "--bogus", "x").returncode == 2


def test_hook_chains_to_hooks_installed_in_git_dir(box: Sandbox):
    """core.hooksPath 를 켜도 .git/hooks 에 깔린 pre-push·pre-commit 은 계속 돈다."""
    hooks = box.clone / ".git" / "hooks"
    hooks.mkdir(exist_ok=True)
    for name in ("pre-push", "pre-commit"):
        path = hooks / name
        path.write_text(
            f'#!/usr/bin/env bash\necho ran >> "{box.tmp}/{name}.log"\n', encoding="utf-8"
        )
        path.chmod(0o755)
    box.commit(box.clone, GOOD)
    assert (box.tmp / "pre-commit.log").read_text(encoding="utf-8") == "ran\n"
    assert box.push("origin", "main").returncode == 0
    assert (box.tmp / "pre-push.log").read_text(encoding="utf-8") == "ran\n"
    # 신원 검사에서 걸리면 뒤의 훅은 돌지 않는다
    box.commit(box.clone, OTHER)
    assert box.push("origin", "main").returncode != 0
    assert (box.tmp / "pre-push.log").read_text(encoding="utf-8") == "ran\n"
    # 이어 부른 훅이 거절하면 push 도 거절
    (hooks / "pre-push").write_text("#!/usr/bin/env bash\nexit 3\n", encoding="utf-8")
    box.git(box.clone, "checkout", "-q", "-b", "chain", "origin/main")
    box.commit(box.clone, GOOD)
    assert box.push("origin", "chain").returncode != 0


# ── CI 범위 (range) ──────────────────────────────────────────────────────────
def test_range_checks_only_commits_the_pr_adds(box: Sandbox):
    box.plant("main", OTHER, OTHER)  # 기존 이력
    box.git(box.clone, "fetch", "-q", "origin")
    base = box.git(box.clone, "rev-parse", "origin/main")
    box.git(box.clone, "checkout", "-q", "-b", "pr", "origin/main")
    box.commit(box.clone, GOOD)
    head = box.commit(box.clone, GOOD, WEB)
    done = box.checker("range", base, head)
    assert done.returncode == 0, done.stderr
    assert "새 커밋 2개" in done.stdout

    bad = box.commit(box.clone, OTHER, GOOD)
    done = box.checker("range", base, bad)
    assert done.returncode == 1
    assert "새 커밋 3개 중 1개" in done.stderr
    assert f"  {bad[:7]} 작성자 메일: GitHub noreply 가 아님" in done.stderr
    assert_no_email(done.stdout + done.stderr)


def test_range_with_stale_base_needs_the_base_branch_excluded(box: Sandbox):
    """main 을 merge 한 PR — base sha 가 옛 것이어도 main 의 웹 병합 커밋은 걸리지 않는다."""
    box.git(box.clone, "checkout", "-q", "-b", "pr")
    box.commit(box.clone, GOOD)
    stale_base = box.git(box.clone, "rev-parse", "origin/main")
    box.git(box.other, "push", "-q", "origin", "main:refs/heads/side")
    box.plant("side", GOOD, GOOD)
    box.plant("main", OTHER, WEB, merge_of="side")  # GitHub 병합 단추가 만든 커밋 꼴
    box.git(box.clone, "fetch", "-q", "origin")
    box.git(
        box.clone, "merge", "-q", "--no-ff", "-m", "merge main", "origin/main", ident=(GOOD, GOOD)
    )
    head = box.git(box.clone, "rev-parse", "HEAD")

    assert (
        box.checker("range", stale_base, head).returncode == 1
    )  # base sha 만으로는 main 의 커밋이 섞인다
    done = box.checker("range", stale_base, head, "--exclude", "origin/main")
    assert done.returncode == 0, done.stderr
    assert "새 커밋 2개" in done.stdout  # PR 의 커밋 + 병합 커밋

    # 병합 커밋의 신원이 어긋나면 걸린다
    box.plant("main", GOOD, GOOD)
    box.git(box.clone, "fetch", "-q", "origin")
    box.git(
        box.clone, "merge", "-q", "--no-ff", "-m", "merge main", "origin/main", ident=(GOOD, HOST)
    )
    bad_merge = box.git(box.clone, "rev-parse", "HEAD")
    done = box.checker("range", stale_base, bad_merge, "--exclude", "origin/main")
    assert done.returncode == 1
    assert f"  {bad_merge[:7]} 커미터 메일: GitHub noreply 가 아님" in done.stderr


def test_range_fails_closed_on_unknown_refs(box: Sandbox):
    assert box.checker("range", "main", "HEAD", "--exclude", "origin/nope").returncode == 2
    assert box.checker("range", "0" * 40, "HEAD").returncode == 2


@pytest.mark.parametrize("sep", ["\r", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"])
def test_separator_characters_inside_an_email_do_not_fool_the_parser(box: Sandbox, sep):
    """메일에 줄 바꿈 비슷한 글자·구분 글자를 넣어 허용 꼴 커밋 둘로 보이게 하는 재현 — 거절."""
    base = box.git(box.clone, "rev-parse", "HEAD")
    forged = f"{GOOD}\x1f{GOOD}{sep}{'a' * 40}\x1f{GOOD}"
    head = box.commit(box.clone, forged, GOOD)
    raw = subprocess.run(  # noqa: S603 — 바이트 그대로(text 모드는 \r 을 줄 바꿈으로 바꾼다)
        ["git", "log", "-1", "--format=%ae"],  # noqa: S607
        cwd=box.clone,
        env=box.env,
        capture_output=True,
        check=True,
    ).stdout
    assert sep.encode() in raw, "git 이 글자를 지웠다 — 재현이 안 된다"
    done = box.checker("range", base, head)
    assert done.returncode == 1, done.stderr
    assert f"  {head[:7]} 작성자 메일: GitHub noreply 가 아님" in done.stderr
    assert "새 커밋 1개 중 1개" in done.stderr
    done = box.push("origin", "main")
    assert done.returncode != 0
    assert box.remote_sha("refs/heads/main") == base


def test_replace_refs_are_ignored(box: Sandbox):
    """replace ref 로 어긋난 커밋을 허용 꼴 커밋으로 바꿔 보이게 해도 원래 커밋을 본다."""
    base = box.git(box.clone, "rev-parse", "HEAD")
    bad = box.commit(box.clone, OTHER)
    tree = box.git(box.clone, "rev-parse", f"{bad}^{{tree}}")
    twin = box.git(box.clone, "commit-tree", tree, "-p", base, "-m", "twin", ident=(GOOD, GOOD))
    box.git(box.clone, "replace", bad, twin)
    assert box.git(box.clone, "log", "-1", "--format=%ae", bad) == GOOD  # 바꿔치기가 걸려 있다
    done = box.checker("range", base, bad)
    assert done.returncode == 1
    assert bad[:7] in done.stderr
    assert box.push("origin", "main").returncode != 0


def test_long_lists_are_cut_at_twenty_lines(box: Sandbox):
    base = box.git(box.clone, "rev-parse", "HEAD")
    for _ in range(11):  # 커밋마다 두 칸 — 22줄
        head = box.commit(box.clone, OTHER)
    done = box.checker("range", base, head)
    assert done.returncode == 1
    assert "새 커밋 11개 중 11개" in done.stderr
    assert len(re.findall(r"^  [0-9a-f]{7} \S+ 메일: ", done.stderr, flags=re.M)) == 20
    assert "  … 외 2건" in done.stderr
    done = box.checker("range", base, f"{head}~1")
    assert len(re.findall(r"^  [0-9a-f]{7} \S+ 메일: ", done.stderr, flags=re.M)) == 20
    assert "… 외" not in done.stderr  # 꼭 20줄이면 자르지 않는다


def test_fetch_hint_comes_first_on_push_only(box: Sandbox):
    """추적 브랜치가 낡았을 때를 위해 push 거절 안내는 fetch 부터 권한다. CI 출력에는 없다."""
    base = box.git(box.clone, "rev-parse", "HEAD")
    bad = box.commit(box.clone, OTHER)
    done = box.push("origin", "main")
    lines = [line for line in done.stderr.splitlines() if line.startswith(("먼저", "고치는 법"))]
    assert len(lines) == 2
    assert lines[0].startswith("먼저 `git fetch origin` 뒤 다시 push 해 보십시오")
    assert "원격에 이미 있는 옛 커밋이 걸린 것일 수 있습니다" in lines[0]
    assert lines[1].startswith("고치는 법: ")
    done = box.checker("range", base, bad)
    assert "git fetch" not in done.stderr and "고치는 법: " in done.stderr


def test_stale_tracking_ref_is_cured_by_fetch(box: Sandbox):
    """원격에는 있지만 이 클론이 모르는 옛 커밋 — fetch 전에는 걸리고, 안내대로 fetch 하면 통과."""
    old_bad = box.plant("main", OTHER, WEB)
    box.git(box.clone, "fetch", "-q", "origin")
    stale = box.git(box.clone, "rev-parse", "origin/main~1")
    box.git(box.clone, "update-ref", "refs/remotes/origin/main", stale)  # 낡은 추적 브랜치
    box.git(box.clone, "checkout", "-q", "-b", "feat/stale", old_bad)
    box.commit(box.clone, GOOD)
    done = box.push("origin", "feat/stale")
    assert done.returncode != 0
    assert old_bad[:7] in done.stderr and "먼저 `git fetch origin`" in done.stderr
    box.git(box.clone, "fetch", "-q", "origin")
    assert box.push("origin", "feat/stale").returncode == 0


def test_push_by_url_is_narrowed_to_the_remote_with_that_url(box: Sandbox):
    """주소가 origin 의 주소면 origin 의 이력만 기존 이력 — 다른 원격에만 있는 커밋은 새 커밋."""
    fork = box.tmp / "fork.git"
    box.git(box.tmp, "init", "-q", "--bare", "-b", "main", str(fork))
    box.git(box.other, "checkout", "-q", "-B", "side", "origin/main")
    only_on_fork = box.commit(box.other, OTHER)
    box.git(box.other, "push", "-q", str(fork), "side")
    box.git(box.clone, "remote", "add", "fork", str(fork))
    box.git(box.clone, "fetch", "-q", "fork")
    box.git(box.clone, "checkout", "-q", "-b", "from-fork", "fork/side")
    box.commit(box.clone, GOOD)

    done = box.push(str(box.origin), "HEAD:refs/heads/from-fork")
    assert done.returncode != 0
    assert only_on_fork[:7] in done.stderr
    assert "먼저 `git fetch origin`" in done.stderr
    assert str(box.origin) not in done.stderr.split("error:")[0]  # 주소는 안내에 찍지 않는다

    # 어느 원격의 주소도 아니면 모든 원격의 추적 브랜치를 기존 이력으로 본다(ADR 0109)
    third = box.tmp / "third.git"
    box.git(box.tmp, "init", "-q", "--bare", "-b", "main", str(third))
    done = box.push(str(third), "HEAD:refs/heads/from-fork")
    assert done.returncode == 0, done.stderr
    bad = box.commit(box.clone, OTHER)
    done = box.push(str(third), "HEAD:refs/heads/from-fork")
    assert done.returncode != 0 and bad[:7] in done.stderr
    assert "먼저 `git fetch <원격>`" in done.stderr


# ── 지금 쓰일 신원 (current) ─────────────────────────────────────────────────
def test_current_reads_config_and_environment(box: Sandbox):
    assert box.checker("current").returncode == 1  # 아무것도 정하지 않음(기기 이름 메일이거나 없음)
    box.git(box.clone, "config", "user.name", "tester")
    box.git(box.clone, "config", "user.email", GOOD)
    done = box.checker("current")
    assert done.returncode == 0 and "GitHub noreply 꼴" in done.stdout
    assert_no_email(done.stdout + done.stderr)
    # 환경변수가 설정을 덮으면 그것을 본다
    done = box.checker("current", env={"GIT_COMMITTER_EMAIL": OTHER})
    assert done.returncode == 1
    assert "커미터 메일: GitHub noreply 가 아님" in done.stderr
    assert "작성자 메일:" not in done.stderr
    assert_no_email(done.stderr)
    box.git(box.clone, "config", "user.email", OTHER)
    assert box.checker("current").returncode == 1
    assert box.checker("current", ident=(GOOD, GOOD)).returncode == 0


# ── worktree 스크립트 (가짜 gh) ──────────────────────────────────────────────
FAKE_GH = """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$FAKE_LOG"
case "${FAKE_GH_MODE:-ok}" in
  ok) echo "12345 test-user" ;;
  odd) echo "null null" ;;
  badlogin) echo "12345 test_user!" ;;
  spaced) echo "12345 test user" ;;
  noid) echo "test-user" ;;
  *) echo "gh: not logged in" >&2; exit 1 ;;
esac
"""
FAKE_TOOL = """#!/usr/bin/env bash
printf '%s|%s|%s\\n' "$(basename "$0")" "$PWD" "$*" >> "$FAKE_LOG"
"""


def _install(box: Sandbox, name: str, body: str) -> None:
    path = box.bin / name
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture
def wt(box: Sandbox):
    _install(box, "gh", FAKE_GH)
    box.env["FAKE_LOG"] = str(box.tmp / "fake.log")

    def run(*args: str, env=None):
        return box.run(box.clone, str(box.clone / "tools" / "new_worktree.sh"), *args, env=env)

    box.git(box.clone, "config", "--unset", "core.hooksPath")
    return run


def _config(box: Sandbox, key: str) -> str:
    return box.run(box.clone, "git", "config", "--local", "--get", key).stdout.strip()


def test_new_worktree_sets_identity_and_hook(box: Sandbox, wt):
    done = wt("lane-a", "feat/lane-a")
    assert done.returncode == 0, done.stderr
    path = box.tmp / "dev" / "wt" / "lane-a"  # 기본 위치 = <클론의 부모>/wt/<이름>
    assert (path / "tools" / "git_identity.py").is_file()
    assert _config(box, "user.email") == GOOD
    assert _config(box, "user.name") == "test-user"
    assert _config(box, "core.hooksPath") == "tools/git-hooks"
    assert box.git(path, "rev-parse", "--abbrev-ref", "HEAD") == "feat/lane-a"
    assert box.git(path, "rev-parse", "HEAD") == box.git(box.clone, "rev-parse", "origin/main")
    assert (
        box.run(path, "git", "rev-parse", "--abbrev-ref", "@{upstream}").returncode != 0
    )  # main 을 따르지 않는다
    lines = done.stdout.strip().splitlines()
    assert lines[-1] == "커밋 신원 확인 — 작성자·커미터 모두 GitHub noreply 꼴입니다."
    assert_no_email(done.stdout + done.stderr)
    assert "api user" in (box.tmp / "fake.log").read_text(encoding="utf-8")

    # 환경변수 없이 커밋해도 허용 꼴이고, 켜진 훅을 지나 올라간다
    (path / "note.txt").write_text("x\n", encoding="utf-8")
    box.git(path, "add", "note.txt")
    box.git(path, "commit", "-q", "-m", "note")
    assert box.git(path, "log", "-1", "--format=%ae %ce") == f"{GOOD} {GOOD}"
    assert box.push("origin", "feat/lane-a", cwd=path).returncode == 0
    # 그 worktree 에서 어긋난 신원으로 커밋하면 훅이 막는다(설정은 클론 공통)
    box.commit(path, OTHER)
    assert box.push("origin", "feat/lane-a", cwd=path).returncode != 0


def test_new_worktree_fetches_and_honours_base_and_dir(box: Sandbox, wt):
    newer = box.plant("main", GOOD, GOOD)  # 스크립트가 fetch 해야 보인다
    done = wt("lane-b", "feat/lane-b", env={"RRA_WT_DIR": str(box.tmp / "elsewhere")})
    assert done.returncode == 0, done.stderr
    path = box.tmp / "elsewhere" / "lane-b"
    assert box.git(path, "rev-parse", "HEAD") == newer
    first = box.git(box.clone, "rev-list", "--max-parents=0", "HEAD")
    done = wt("lane-c", "feat/lane-c", first)
    assert done.returncode == 0, done.stderr
    assert box.git(box.tmp / "dev" / "wt" / "lane-c", "rev-parse", "HEAD") == first


def test_new_worktree_stops_if_it_already_exists(box: Sandbox, wt):
    (box.tmp / "dev" / "wt" / "lane-a").mkdir(parents=True)
    done = wt("lane-a", "feat/lane-a")
    assert done.returncode == 1
    assert "이미 있습니다" in done.stderr
    assert _config(box, "user.email") == ""
    assert _config(box, "core.hooksPath") == ""
    assert (
        box.run(box.clone, "git", "show-ref", "--verify", "refs/heads/feat/lane-a").returncode != 0
    )
    assert not (box.tmp / "fake.log").exists()  # gh 도 부르지 않았다


@pytest.mark.parametrize(
    ("mode", "message"),
    [
        ("fail", "gh 로 GitHub 계정을 읽지 못했습니다"),
        ("odd", "계정 번호를 알아보지 못했습니다"),
        ("noid", "계정 번호를 알아보지 못했습니다"),
        ("badlogin", "계정 이름을 알아보지 못했습니다"),
        ("spaced", "계정 이름을 알아보지 못했습니다"),
    ],
)
def test_new_worktree_stops_without_guessing_when_gh_fails(box: Sandbox, wt, mode, message):
    done = wt("lane-a", "feat/lane-a", env={"FAKE_GH_MODE": mode})
    assert done.returncode == 1
    assert message in done.stderr
    assert "추측해서 넣지 않습니다" in done.stderr or "신원을 넣지 않고 멈춥니다" in done.stderr
    assert "worktree 는 만들어졌습니다" not in done.stderr
    assert not (box.tmp / "dev" / "wt" / "lane-a").exists()
    assert _config(box, "user.email") == ""
    assert _config(box, "user.name") == ""
    assert _config(box, "core.hooksPath") == ""


def test_new_worktree_stops_when_gh_is_not_installed(box: Sandbox, wt, tmp_path: Path):
    bare_bin = tmp_path / "barebin"
    bare_bin.mkdir()
    for tool in ("git", "python3", "dirname", "grep", "mkdir", "cat", "bash", "env"):
        found = shutil.which(tool)
        if found:
            os.symlink(found, bare_bin / tool)
    if shutil.which("gh", path=str(bare_bin)):
        pytest.skip("gh 를 PATH 에서 뺄 수 없다")
    done = box.run(
        box.clone,
        shutil.which("bash"),
        str(box.clone / "tools" / "new_worktree.sh"),
        "lane-a",
        "feat/lane-a",
        env={"PATH": str(bare_bin)},
    )
    assert done.returncode == 1
    assert "gh(GitHub CLI)가 없습니다" in done.stderr
    assert not (box.tmp / "dev" / "wt" / "lane-a").exists()
    assert _config(box, "user.email") == ""


def test_new_worktree_identity_only(box: Sandbox, wt):
    box.git(box.clone, "config", "user.email", OTHER)  # 잘못 들어가 있던 설정을 바로잡는다
    done = wt("--identity-only")
    assert done.returncode == 0, done.stderr
    assert _config(box, "user.email") == GOOD
    assert _config(box, "core.hooksPath") == "tools/git-hooks"
    assert not (box.tmp / "dev" / "wt").exists()
    assert box.git(box.clone, "worktree", "list").count("\n") == 0
    assert_no_email(done.stdout + done.stderr)


def test_new_worktree_reports_environment_override(box: Sandbox, wt):
    done = wt("--identity-only", env={"GIT_AUTHOR_EMAIL": OTHER})
    assert done.returncode == 1
    assert "환경변수" in done.stderr
    assert_no_email(done.stdout + done.stderr)


def test_new_worktree_optional_installs(box: Sandbox, wt):
    _install(box, "uv", FAKE_TOOL)
    _install(box, "npm", FAKE_TOOL)
    done = wt("lane-d", "feat/lane-d", "--venv", "--web")
    assert done.returncode == 0, done.stderr
    path = (box.tmp / "dev" / "wt" / "lane-d").resolve()
    log = (box.tmp / "fake.log").read_text(encoding="utf-8").splitlines()
    calls = [line.split("|") for line in log if "|" in line]
    resolved = [(tool, str(Path(cwd).resolve()), args) for tool, cwd, args in calls]
    assert resolved == [
        ("uv", str(path), "venv --python 3.12"),
        ("uv", str(path), "pip install -e .[dev,embedding]"),
        ("npm", str(path / "web"), "ci"),
    ]
    assert done.stdout.strip().splitlines()[-1].startswith("커밋 신원 확인 — ")


def test_new_worktree_reuses_existing_branches(box: Sandbox, wt):
    box.git(box.clone, "branch", "feat/local", "main")
    done = wt("lane-e", "feat/local")
    assert done.returncode == 0, done.stderr
    assert (
        box.git(box.tmp / "dev" / "wt" / "lane-e", "rev-parse", "--abbrev-ref", "HEAD")
        == "feat/local"
    )

    box.git(box.other, "push", "-q", "origin", "main:refs/heads/feat/remote")
    tip = box.plant("feat/remote", GOOD, GOOD)
    done = wt("lane-f", "feat/remote")
    assert done.returncode == 0, done.stderr
    path = box.tmp / "dev" / "wt" / "lane-f"
    assert box.git(path, "rev-parse", "HEAD") == tip
    assert box.git(path, "rev-parse", "--abbrev-ref", "@{upstream}") == "origin/feat/remote"


@pytest.mark.parametrize(
    "args",
    [
        (),
        ("only-name",),
        ("a", "b", "c", "d"),
        ("../up", "feat/x"),
        ("ok", "bad..name"),
        ("ok", "feat/x", "--nope"),
    ],
)
def test_new_worktree_rejects_bad_arguments(box: Sandbox, wt, args):
    done = wt(*args)
    assert done.returncode == 1
    assert _config(box, "user.email") == ""
    assert box.git(box.clone, "worktree", "list").count("\n") == 0


def test_new_worktree_unknown_base_leaves_nothing(box: Sandbox, wt):
    done = wt("lane-g", "feat/lane-g", "origin/no-such-branch")
    assert done.returncode == 1
    assert "기준을 찾지 못했습니다" in done.stderr
    assert not (box.tmp / "dev" / "wt" / "lane-g").exists()
    assert _config(box, "user.email") == ""


def test_new_worktree_stops_when_fetch_fails(box: Sandbox, wt):
    """fetch 가 실패하면 낡은 origin/main 에서 만들지 않고 멈춘다."""
    box.git(box.clone, "remote", "set-url", "origin", str(box.tmp / "gone.git"))
    done = wt("lane-h", "feat/lane-h")
    assert done.returncode == 1
    assert "git fetch origin 이 실패했습니다" in done.stderr
    assert not (box.tmp / "dev" / "wt" / "lane-h").exists()
    assert (
        box.run(box.clone, "git", "show-ref", "--verify", "refs/heads/feat/lane-h").returncode != 0
    )
    assert _config(box, "user.email") == ""
    assert _config(box, "core.hooksPath") == ""


@pytest.mark.parametrize("value", ["wt", "./wt", "../wt", "~/wt"])
def test_new_worktree_rejects_relative_wt_dir(box: Sandbox, wt, value):
    done = wt("lane-i", "feat/lane-i", env={"RRA_WT_DIR": value})
    assert done.returncode == 1
    assert "RRA_WT_DIR 는 절대 경로만" in done.stderr
    assert box.git(box.clone, "worktree", "list").count("\n") == 0
    assert not (box.clone / "wt").exists() and not (box.tmp / "dev" / "wt").exists()
    assert _config(box, "user.email") == ""
    assert not (box.tmp / "fake.log").exists()


def test_new_worktree_says_what_is_left_when_a_late_step_fails(box: Sandbox, wt):
    """worktree 를 만든 뒤 단계가 실패하면 만들어진 자리와 남은 단계를 알린다(지우지 않는다)."""
    _install(box, "uv", "#!/usr/bin/env bash\nexit 7\n")
    _install(box, "npm", FAKE_TOOL)
    done = wt("lane-j", "feat/lane-j", "--venv", "--web")
    assert done.returncode != 0
    path = box.tmp / "dev" / "wt" / "lane-j"
    assert path.is_dir()
    last = done.stderr.strip().splitlines()[-1]
    assert last.startswith(
        f"new_worktree: worktree 는 만들어졌습니다 — {path}. 남은 단계: --venv 설치, --web 설치"
    )
    assert (
        _config(box, "user.email") == GOOD and _config(box, "core.hooksPath") == "tools/git-hooks"
    )

    # 신원 확인에서 걸리면(환경변수가 설정을 덮음) 확인부터 남는다
    done = wt("lane-k", "feat/lane-k", "--web", env={"GIT_COMMITTER_EMAIL": OTHER})
    assert done.returncode == 1
    last = done.stderr.strip().splitlines()[-1]
    path = box.tmp / "dev" / "wt" / "lane-k"
    assert last.startswith(
        f"new_worktree: worktree 는 만들어졌습니다 — {path}. 남은 단계: 신원 확인, --web 설치"
    )
    assert_no_email(done.stdout + done.stderr)

    # 만들기 전에 멈추면 그 줄은 없다
    done = wt("lane-k", "feat/again")
    assert done.returncode == 1 and "worktree 는 만들어졌습니다" not in done.stderr


def test_new_worktree_reports_worktrees_without_the_hook_folder(box: Sandbox, wt):
    """훅 폴더가 없는 worktree(옛 브랜치)에서는 훅이 하나도 돌지 않는다 — 끝에 알린다."""
    done = wt("lane-l", "feat/lane-l")
    assert done.returncode == 0 and "tools/git-hooks 가 없는 worktree" not in done.stderr

    box.git(box.clone, "checkout", "-q", "-b", "old")
    box.git(box.clone, "rm", "-q", "-r", "tools/git-hooks")
    box.git(box.clone, "commit", "-q", "-m", "before hooks", ident=(GOOD, GOOD))
    box.git(box.clone, "push", "-q", "origin", "old")
    box.git(box.clone, "checkout", "-q", "main")
    done = wt("lane-m", "feat/lane-m", "origin/old")
    assert done.returncode == 0, done.stderr
    old_path = box.tmp / "dev" / "wt" / "lane-m"
    warning = done.stderr[done.stderr.index("주의: tools/git-hooks 가 없는 worktree") :]
    assert "push 전 검사도, .git/hooks 에 깔린 pre-commit 이어 부르기도 돌지 않습니다" in warning
    listed = [line.strip() for line in warning.splitlines()[1:]]
    assert [Path(item).resolve() for item in listed] == [old_path.resolve()]
    assert done.stdout.strip().splitlines()[-1].startswith("커밋 신원 확인 — ")

    # 실제로 그 worktree 에서는 .git/hooks 의 pre-commit 도, push 전 검사도 돌지 않는다
    hook = box.clone / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f'#!/usr/bin/env bash\necho ran >> "{box.tmp}/pc.log"\n', encoding="utf-8")
    hook.chmod(0o755)
    box.commit(old_path, OTHER)
    assert not (box.tmp / "pc.log").exists()
    assert box.push("origin", "feat/lane-m", cwd=old_path).returncode == 0  # CI 가 마지막 방어
    box.commit(box.tmp / "dev" / "wt" / "lane-l", GOOD)
    assert (box.tmp / "pc.log").read_text(encoding="utf-8") == "ran\n"


# ── 저장소 파일 ──────────────────────────────────────────────────────────────
@pytest.mark.parametrize("path", [HOOK, PRE_COMMIT, SCRIPT])
def test_scripts_are_executable_and_parse(path: Path):
    assert path.stat().st_mode & stat.S_IXUSR, f"{path.name} 에 실행 권한이 없다"
    assert path.read_text(encoding="utf-8").startswith("#!/usr/bin/env bash\n")
    done = subprocess.run(  # noqa: S603
        [shutil.which("bash"), "-n", str(path)], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr


def test_rule_lives_only_in_the_checker():
    """허용 규칙은 tools/git_identity.py 한 곳 — 훅·CI 는 부르기만 한다."""
    for path in (HOOK, PRE_COMMIT, CI):
        text = path.read_text(encoding="utf-8")
        assert "noreply.github.com" not in text and "noreply@github.com" not in text, path.name
    assert "git_identity.py" in HOOK.read_text(encoding="utf-8")
    assert "git_identity.py" in SCRIPT.read_text(encoding="utf-8")


def test_scripts_avoid_non_portable_shell():
    """macOS(bash 3.2)·WSL 양쪽 — GNU/BSD 가 갈리는 명령·bash 4 문법을 쓰지 않는다."""
    for path in (HOOK, PRE_COMMIT, SCRIPT):
        code = "\n".join(
            line
            for line in path.read_text(encoding="utf-8").splitlines()
            if not line.lstrip().startswith("#")
        )
        for banned in (
            "sed -i",
            "readlink -f",
            "realpath",
            "mapfile",
            "readarray",
            "declare -A",
            "${!",
        ):
            assert banned not in code, f"{path.name}: {banned}"
        assert "set -euo pipefail" in code


def _ci() -> dict:
    return yaml.safe_load(CI.read_text(encoding="utf-8"))


def test_ci_job_checks_only_the_pr_commits():
    doc = _ci()
    triggers = doc.get("on", doc.get(True))  # yaml 은 `on` 을 True 로 읽는다
    assert triggers["pull_request"] is None  # 경로·브랜치 필터 없음 — 문서만 바꾼 PR 에서도 돈다
    job = doc["jobs"]["commit-identity"]
    assert "if" not in job and "needs" not in job  # job 은 늘 돈다(push 는 단계만 건너뛴다)
    steps = job["steps"]
    checkout = next(s for s in steps if str(s.get("uses", "")).startswith("actions/checkout@"))
    assert checkout["with"]["fetch-depth"] == 0
    check = next(s for s in steps if "git_identity.py" in str(s.get("run", "")))
    assert check["if"] == "github.event_name == 'pull_request'"
    assert checkout["if"] == check["if"]
    assert check["env"] == {
        "BASE_SHA": "${{ github.event.pull_request.base.sha }}",
        "HEAD_SHA": "${{ github.event.pull_request.head.sha }}",
        "BASE_REF": "${{ github.base_ref }}",
    }
    # 단계는 검사 명령 하나뿐이다 — 뒤에 `; true`·`exit 0`·`|| true` 같은 것을 붙이지 않는다.
    assert check["run"].strip() == (
        'python3 -I tools/git_identity.py range "$BASE_SHA" "$HEAD_SHA" '
        '--exclude "origin/$BASE_REF"'
    )
    assert "${{" not in check["run"]  # 값은 env 로만 — 셸 글에 끼워 넣지 않는다
    assert "continue-on-error" not in check and "continue-on-error" not in job


def test_ci_job_is_part_of_a_required_check():
    """필수 검사 이름(backend)의 모음 job 이 새 job 을 기다리고 그 결과를 판정에 넣는다."""
    backend = _ci()["jobs"]["backend"]
    assert "commit-identity" in backend["needs"]
    assert backend["if"] == "always()"
    run = "\n".join(str(s.get("run", "")) for s in backend["steps"])
    assert 'test "${{ needs.commit-identity.result }}" = "success"' in run
    for name in backend["needs"]:
        assert f'test "${{{{ needs.{name}.result }}}}" = "success"' in run, name


GHA_SHELL = ("--noprofile", "--norc", "-eo", "pipefail")  # GitHub Actions 의 기본 bash 실행 방식
RESULTS = ("success", "failure", "cancelled", "skipped")


def _run_step(script: str, tmp: Path, *, cwd: Path | None = None, env=None):
    assert "${{" not in script, "바꿔 넣지 않은 식이 남았다"
    path = tmp / "step.sh"
    path.write_text(script, encoding="utf-8")
    full = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    full.update(env or {})
    return subprocess.run(  # noqa: S603
        [shutil.which("bash"), *GHA_SHELL, str(path)],
        cwd=cwd or tmp,
        env=full,
        capture_output=True,
        text=True,
        check=False,
    )


def _fill(script: str, values: dict[str, str]) -> str:
    return re.sub(r"\$\{\{\s*([^}]+?)\s*\}\}", lambda m: values[m.group(1)], script)


def test_backend_gate_passes_only_when_every_needed_job_succeeded(tmp_path: Path):
    """모음 job backend 의 run 글을 ci.yml 에서 읽어 실제로 돌린다 — 모든 조합(4^n)."""
    backend = _ci()["jobs"]["backend"]
    needs = backend["needs"]
    assert set(needs) == {
        "backend-unit",
        "backend-api-1",
        "backend-api-2",
        "backend-api-count",
        "commit-identity",
    }
    (step,) = backend["steps"]
    assert "shell" not in step and "continue-on-error" not in step
    wrong = []
    for combo in itertools.product(RESULTS, repeat=len(needs)):
        values = {f"needs.{name}.result": result for name, result in zip(needs, combo, strict=True)}
        done = _run_step(_fill(step["run"], values), tmp_path)
        if (done.returncode == 0) != all(result == "success" for result in combo):
            wrong.append((combo, done.returncode))
    assert wrong == []


def test_web_gate_passes_only_when_web_jobs_succeeded(tmp_path: Path):
    """모음 job web 의 run 글도 실제로 돌린다(web/ 가 없으면 통과는 종전 그대로).

    여섯 job 의 모든 조합(4^6)은 오래 걸려 둘씩의 모든 조합을 본다(하나만 어긋난 경우 포함).
    """
    web = _ci()["jobs"]["web"]
    (step,) = web["steps"]
    needs = [name for name in web["needs"] if name != "detect"]
    assert len(needs) == 6
    combos = {
        tuple({one: a, two: b}.get(name, "success") for name in needs)
        for one, two in itertools.combinations(needs, 2)
        for a, b in itertools.product(RESULTS, repeat=2)
    } | {(result,) * len(needs) for result in RESULTS}
    wrong = []
    for has_web in ("true", "false", ""):
        for combo in combos:
            values = {f"needs.{n}.result": r for n, r in zip(needs, combo, strict=True)}
            values["needs.detect.outputs.web"] = has_web
            done = _run_step(_fill(step["run"], values), tmp_path)
            expected = has_web != "true" or all(result == "success" for result in combo)
            if (done.returncode == 0) != expected:
                wrong.append((has_web, combo, done.returncode))
    assert wrong == []


@pytest.mark.skipif(shutil.which("python3") is None, reason="python3 필요")
def test_ci_check_step_fails_when_the_check_fails(box: Sandbox, tmp_path: Path):
    """commit-identity 검사 단계의 run 글을 그대로 돌린다 — 검사가 실패하면 단계도 실패해야 한다."""
    steps = _ci()["jobs"]["commit-identity"]["steps"]
    step = next(s for s in steps if "git_identity.py" in str(s.get("run", "")))
    assert "shell" not in step
    box.git(box.clone, "checkout", "-q", "-b", "pr")
    base = box.git(box.clone, "rev-parse", "origin/main")
    good = box.commit(box.clone, GOOD)
    bad = box.commit(box.clone, OTHER, GOOD)

    def run(head: str, base_ref: str = "main"):
        env = {**box.env, "BASE_SHA": base, "HEAD_SHA": head, "BASE_REF": base_ref}
        return _run_step(step["run"], tmp_path, cwd=box.clone, env=env)

    done = run(good)
    assert done.returncode == 0, done.stderr
    assert "커밋 신원 검사 통과 — 새 커밋 1개" in done.stdout
    done = run(bad)
    assert done.returncode != 0
    assert f"  {bad[:7]} 작성자 메일: GitHub noreply 가 아님" in done.stderr
    assert run(good, "no-such-branch").returncode != 0  # 검사하지 못하면 실패


def test_ci_runs_this_test_file():
    unit = _ci()["jobs"]["backend-unit"]
    run = "\n".join(str(s.get("run", "")) for s in unit["steps"])
    assert "tests/tools" in run
