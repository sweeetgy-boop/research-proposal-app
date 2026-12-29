"""tools/rollback.sh (ADR 0126) — 임시 git 저장소에서 끝까지 돌린다.

launchctl·curl·npm·rra·sleep 은 가짜다. 가짜 launchctl 은 저장소에 놓인 코드로 저장소에 놓인 설정을
실제로 읽어 보고, 읽지 못하면 뜨지 않는다 — 운영에서 코드만
되돌리면 앱이 안 뜨는 것과 같은 조건이다.
"""

import importlib.util
import json
import os
import plistlib
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import textwrap
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
_spec = importlib.util.spec_from_file_location("rollback_check", ROOT / "tools/rollback_check.py")
rollback_check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rollback_check)
BASH = "/bin/bash" if Path("/bin/bash").exists() else "bash"  # macOS 는 3.2
TOOLS = ("rollback.sh", "deploy.sh", "deploy_lib.sh", "rollback_check.py", "check_deps.py")
RECORDS = "docs/history/deploys"

SETTINGS = """
import os
from pathlib import Path
from types import SimpleNamespace
def load_settings():
    return SimpleNamespace(config_dir=Path(os.environ.get("RRA_CONFIG_DIR", "config")))
Settings = load_settings
"""
LOADER = """
import os
from pathlib import Path
import yaml
KNOWN = {known}
def data_locations(settings):
    return {{"db": Path(os.environ["RRA_DB_PATH"])}}
def outcomes(settings):
    path = Path(settings.config_dir) / "outcomes.yaml"
    unknown = set(yaml.safe_load(path.read_text())) - KNOWN
    if unknown:
        raise ValueError(f"config/outcomes.yaml 에 모르는 키: {{sorted(unknown)}}")
"""
CLI = """
import json, subprocess
from pathlib import Path
import uvicorn
from rra import config_loader
from rra.settings import load_settings
def main(argv):
    config_loader.outcomes(load_settings())
    here = Path(__file__).resolve().parents[3]
    {extra}
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=here, capture_output=True, text=True)
    body = {{"status": "ok", "version": {{"commit": head.stdout.strip()}}}}
    async def app(scope, receive, send):
        await send({{"type": "http.response.start", "status": 200, "headers": []}})
        await send({{"type": "http.response.body", "body": json.dumps(body).encode()}})
    uvicorn.run(app)
    return 0
"""
IN_PLACE_ONLY = 'if (here / ".git").exists(): raise ValueError("제자리에서만 실패")'

# 앱(자식) ← rollback_check.py ← rollback.sh: 두 단계 위에 TERM 을 보낸다
KILL_IN_PLACE = """
    if (here / ".git").exists():
        import os
        ps = ["ps", "-o", "ppid=", "-p", str(os.getppid())]
        os.kill(int(subprocess.run(ps, capture_output=True, text=True).stdout), 15)
"""

FAKES = {
    # 재시작 = 지금 놓인 코드로 지금 놓인 설정을 읽는다. 읽히면 version.json 의 커밋이 뜬다
    "launchctl": """
        echo "$*" >> "$FAKE/launchctl.log"
        cat "$PROD/data/deploy/.lock/pid" >> "$FAKE/lock.log"
        if [ -e "$FAKE/at_restart" ]; then . "$FAKE/at_restart"; rm "$FAKE/at_restart"; fi
        if [ -e "$FAKE/kickstart_fails" ]; then rm "$FAKE/kickstart_fails"; exit 1; fi
        ps -o args= -p "$PPID" >> "$FAKE/caller.log"
        rm -f "$FAKE/serving"
        cd "$PROD" && RRA_CONFIG_DIR="$PROD/config" .venv/bin/python -B -c \
          'from rra import config_loader as c, settings as s; c.outcomes(s.load_settings())' \
          2>> "$FAKE/boot.err" || exit 0
        sha="$(grep '"commit"' data/deploy/version.json | grep -oE '[0-9a-f]{40}')"
        grep -qs "$sha" "$FAKE/broken" || echo "$sha" > "$FAKE/serving"
        """,
    "curl": """
        for a; do url="$a"; done
        case "$url" in http://external*) [ ! -e "$FAKE/external_down" ] || exit 7
          grep -qsF "$(cat "$FAKE/serving")" "$FAKE/external_broken" && exit 7
          if grep -qsF "$(cat "$FAKE/serving")" "$FAKE/external_flaky"; then  # 한 줄에 한 번씩 실패
            tail -n +2 "$FAKE/external_flaky" > "$FAKE/f"; mv "$FAKE/f" "$FAKE/external_flaky"
            exit 7
          fi ;; esac
        [ -s "$FAKE/serving" ] || exit 7
        case "$url" in
          */login) code=200
            grep -qsF "$(cat "$FAKE/serving")" "$FAKE/login_broken" && code=500
            printf "$code" ;;
          */healthz) printf '{"status":"ok","version":{"commit":"%s"}}' "$(cat "$FAKE/serving")" ;;
        esac
        """,
    "npm": """
        echo "$PWD $*" >> "$FAKE/npm.log"
        [ ! -e "$FAKE/npm_fails" ] || exit 1
        [ "$1" = run ] || { mkdir -p node_modules; exit 0; }
        mkdir -p dist && cp page.txt dist/index.html
        """,
    "sleep": 'echo "$1" >> "$FAKE/sleep.log"\n',
    # mv_stop = "<앞 이름> <뒤 이름> <fail|TERM>" 인 옮기기에서 한 번 실패하거나 끊긴다
    "mv": """
        if [ "$#" = 2 ] && [ -e "$FAKE/mv_stop" ]; then
          read -r from to how < "$FAKE/mv_stop"
          if [ "$from $to" = "$(basename "$1") $(basename "$2")" ]; then
            rm "$FAKE/mv_stop"
            [ "$how" = fail ] && exit 1
            kill -TERM "$PPID"
          fi
        fi
        echo "$*" >> "$FAKE/mv.log"
        exec /bin/mv "$@"
        """,
}
RRA = """
echo "$*" >> "$FAKE/rra.log"
[ ! -e "$FAKE/app_broken" ] || { echo "ImportError" >&2; exit 1; }
case "$1" in
  runs) n="$(head -1 "$FAKE/active")"; echo "{\\"count\\": $n}"
        [ "$(wc -l < "$FAKE/active")" -gt 1 ] || exit 0  # 여러 줄이면 부를 때마다 다음 줄
        tail -n +2 "$FAKE/active" > "$FAKE/a"; mv "$FAKE/a" "$FAKE/active" ;;
  db) [ ! -e "$FAKE/meanwhile" ] || . "$FAKE/meanwhile"
      [ ! -e "$FAKE/backup_fails" ] || exit 1 ;;
esac
"""


def _exe(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!{BASH}\n{textwrap.dedent(body)}", encoding="utf-8")
    path.chmod(0o755)


class Prod:
    """가짜 운영 폴더 하나. old → new(코드·설정·화면) → cfg(설정 값만) → 문서 커밋(main)."""

    def __init__(self, base: Path) -> None:
        self.fake, self.root = base / "fake", base / "prod"
        self.origin = base / "origin.git"
        self.home, self.tmp = base / "home", base / "tmp"
        for path in (self.fake, self.root, self.home, self.tmp):
            path.mkdir()
        self.env = {
            "PATH": f"{base / 'bin'}:{os.environ['PATH']}",
            "HOME": str(self.home),
            "TMPDIR": str(self.tmp),
            "FAKE": str(self.fake),
            "PROD": str(self.root),
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_SYSTEM": "/dev/null",
            "RRA_DEPLOY_LOCAL_URL": "http://local",
            "RRA_DEPLOY_EXTERNAL_URL": "http://external",
            "RRA_TAILSCALE_BIN": str(base / "bin/none"),
            "RRA_DEPLOY_PLIST": str(base / "api.plist"),
        }
        for name, body in FAKES.items():
            _exe(base / "bin" / name, body)
        (self.fake / "active").write_text("0\n")
        self.sha: dict[str, str] = {}
        self._history(base)
        self.plist(RRA_CONFIG_DIR=str(self.root / "config"))

    # ── 준비 ──
    def plist(self, work: Path | None = None, **env: str) -> None:
        work = work or self.root
        with Path(self.env["RRA_DEPLOY_PLIST"]).open("wb") as f:
            plistlib.dump(
                {
                    "ProgramArguments": [str(work / ".venv/bin/rra"), "api", "--port", "8000"],
                    "WorkingDirectory": str(work),
                    "EnvironmentVariables": env,
                },
                f,
            )

    def git(self, *args: str) -> str:
        cmd = ["git", *args]
        return subprocess.run(  # noqa: S603
            cmd, cwd=self.root, env=self.env, capture_output=True, text=True, check=True
        ).stdout.strip()

    def put(self, name: str, text: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self, name: str) -> str:
        self.git("add", "-A")
        self.git("commit", "-qm", name)
        self.sha[name] = self.git("rev-parse", "HEAD")
        return self.sha[name]

    def version(self, known: set[str], config: str, page: str, extra: str = "pass") -> None:
        self.put("src/rra/config_loader.py", LOADER.format(known=known))
        self.put("src/rra/entrypoints/cli.py", CLI.format(extra=extra))
        self.put("config/outcomes.yaml", config)
        self.put("web/page.txt", page)

    def _history(self, base: Path) -> None:
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "user.name", "t")
        self.put(
            ".gitignore",
            ".venv*/\n/data/\n/web/dist/\nnode_modules/\n/config/templates/form.hwpx\n",
        )
        self.put(
            "pyproject.toml", '[project]\nname="mini"\n[project.optional-dependencies]\nserver=[]\n'
        )
        self.put("web/package.json", "{}")
        self.put(f"{RECORDS}/pending.md", "# 반영 대기\n\n- #1 하나\n")
        self.put("config/same.yaml", "a: 1\n")
        self.put("src/rra/__init__.py", "")
        self.put("src/rra/entrypoints/__init__.py", "")
        self.put("src/rra/settings.py", SETTINGS)
        self.put("src/uvicorn.py", "def run(app, **kw): raise SystemExit('포트를 열려 했다')\n")
        # old 에는 되돌리기 스크립트가 없다 — 운영의 첫 되돌리기와 같다
        self.version({"enabled"}, "enabled: true\n", "old page\n")
        self.commit("old")
        for name in TOOLS:
            self.put(f"tools/{name}", (ROOT / "tools" / name).read_text(encoding="utf-8"))
        for name in ("deploy.sh", "rollback.sh"):
            (self.root / "tools" / name).chmod(0o755)
        self.version({"enabled", "kinds"}, "enabled: true\nkinds: [1]\n", "new page\n")
        self.commit("new")
        self.put("config/outcomes.yaml", "enabled: true\nkinds: [1, 2]\n")
        self.commit("cfg")
        for n, (now, before) in enumerate((("new", "old"), ("cfg", "new"))):
            row = f"| 커밋 | `{self.sha[now]}` (이전 `{self.sha[before]}`) |\n"
            self.put(f"{RECORDS}/2026-01-0{n + 1}-1000.md", f"# 배포\n\n{row}")
        self.commit("records")
        self.git("switch", "-qc", "pr", self.sha["cfg"])
        self.git("commit", "-q", "--allow-empty", "-m", "pr")
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "Merge pull request #9 from x", "pr")
        self.git("branch", "-qD", "pr")
        self.sha["docs"] = self.head
        self.git("init", "-q", "--bare", str(self.origin))
        self.git("remote", "add", "origin", str(self.origin))
        self.git("push", "-q", "origin", "main")
        # 추적하지 않는 것들
        _exe(self.root / ".venv/bin/rra", RRA)
        python = f'PYTHONPATH="${{PYTHONPATH:-{self.root}/src}}" exec {sys.executable} "$@"\n'
        _exe(self.root / ".venv/bin/python", python)
        self.put("config/templates/form.hwpx", "양식 원본")
        self.put("web/dist/index.html", "new page\n")
        (self.root / "web/node_modules").mkdir()
        self.serve("cfg")

    def serve(self, name: str) -> None:
        body = {"commit": self.sha[name], "short": self.sha[name][:7], "prs": ["#1"]}
        self.put("data/deploy/version.json", json.dumps(body))
        (self.fake / "serving").write_text(self.sha[name] + "\n")

    def database(self, path, rows: int = 2) -> None:
        with sqlite3.connect(self.root / path) as con:
            con.execute("CREATE TABLE t (n)")
            con.executemany("INSERT INTO t VALUES (?)", [(n + 1,) for n in range(rows)])
        con.close()

    def flag(self, name: str, text: str = "x") -> None:
        (self.fake / name).write_text(text + "\n")

    # ── 돌리기·보기 ──
    def run(self, *args: str, script: str = "rollback.sh") -> subprocess.CompletedProcess:
        return subprocess.run(  # noqa: S603
            [BASH, f"tools/{script}", *args],
            cwd=self.root,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
            # 뒤에서 도는 셸이 띄운 pytest 는 SIGINT 를 무시한 채 물려준다 — 터미널에서처럼 되돌린다
            preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
            start_new_session=True,  # 시험이 프로세스 묶음에 보내는 Ctrl-C 가 pytest 에 닿지 않게
        )

    def lines(self, name: str) -> list[str]:
        path = self.fake / f"{name}.log"
        return path.read_text().splitlines() if path.exists() else []

    def read(self, name: str) -> str:
        return (self.root / name).read_text(encoding="utf-8")

    @property
    def head(self) -> str:
        return self.git("rev-parse", "HEAD")

    @property
    def serving(self) -> str:
        path = self.fake / "serving"
        return path.read_text().strip() if path.exists() else ""

    def state(self) -> dict[str, str]:
        """저장소·데이터 폴더의 모든 파일(.git 제외) + 브랜치."""
        files = {
            str(p.relative_to(self.root)): p.read_bytes().hex()
            for p in sorted(self.root.rglob("*"))
            if p.is_file() and ".git" not in p.relative_to(self.root).parts
        }
        files["HEAD"] = self.git("symbolic-ref", "HEAD") + self.head
        return files


@pytest.fixture
def prod(tmp_path):
    if not shutil.which("git"):
        pytest.skip("git 없음")
    return Prod(tmp_path)


def _rows(path: Path) -> list[tuple]:
    con = sqlite3.connect(path)
    try:
        return con.execute("SELECT n FROM t").fetchall()
    finally:
        con.close()


def _records(prod: Prod) -> list[Path]:
    known = {"2026-01-01-1000.md", "2026-01-02-1000.md"}
    return [p for p in (prod.root / RECORDS).glob("[0-9]*.md") if p.name not in known]


def _untouched(prod: Prod, before: dict[str, str], done: subprocess.CompletedProcess) -> None:
    assert done.returncode == 1, done.stdout + done.stderr
    assert prod.state() == before
    assert prod.lines("launchctl") == []
    assert list(prod.tmp.iterdir()) == []


# ── 되돌리기 ──────────────────────────────────────────────
def test_code_config_and_page_go_back_together(prod):
    done = prod.run(prod.sha["old"][:7])
    assert done.returncode == 0, done.stdout + done.stderr
    assert prod.head == prod.serving == prod.sha["old"]
    assert prod.read("config/outcomes.yaml") == "enabled: true\n"
    assert "kinds" not in prod.read("src/rra/config_loader.py")
    assert prod.read("web/dist/index.html") == "old page\n"
    # 추적하지 않는 양식 원본·브랜치·이력은 그대로
    assert prod.read("config/templates/form.hwpx") == "양식 원본"
    assert prod.git("rev-parse", "main") == prod.git("rev-parse", "origin/main") == prod.sha["docs"]
    version = json.loads(prod.read("data/deploy/version.json"))
    assert (version["commit"], version["previous"]) == (prod.sha["old"], prod.sha["cfg"])
    # 백업은 재시작 전에, 생성 0건 확인 뒤에
    assert prod.lines("rra")[:2] == [
        "runs active --json",
        "db backup --out data/backups-predeploy --keep 5",
    ]
    assert prod.lines("launchctl") == [f"kickstart -k gui/{os.getuid()}/com.rra.api"]
    # 작업 트리의 파일이 아니라 임시 사본이 돌고 있었다
    assert f"{prod.tmp}/rra-rollback." in prod.lines("caller")[0]
    assert "ADR 0125" not in done.stdout and "DB 의 틀" not in done.stdout
    assert not (prod.root / "data/deploy/.lock").exists()
    (record,) = _records(prod)
    text = record.read_text(encoding="utf-8")
    assert text.startswith("# 되돌리기 ") and prod.sha["old"] in text and "| healthz | ok |" in text
    assert "git switch main" in done.stdout and "잠김" in done.stdout
    assert list(prod.tmp.iterdir()) == []


def test_config_only_change_goes_back_without_a_build(prod):
    done = prod.run()  # 커밋을 적지 않으면 기록에서 직전 배포(new)
    assert done.returncode == 0, done.stdout + done.stderr
    assert prod.head == prod.serving == prod.sha["new"]
    assert prod.read("config/outcomes.yaml") == "enabled: true\nkinds: [1]\n"
    assert prod.lines("npm") == []


def test_code_alone_does_not_start_with_the_new_config(prod):
    """되돌리기 스크립트가 필요한 까닭 — src 만 옛것이면 같은 시험·같은 재시작이 실패한다."""
    prod.git("checkout", "-q", prod.sha["old"], "--", "src")
    check = [prod.root / ".venv/bin/python", "-B", ROOT / "tools/rollback_check.py", "probe"]
    probe = [*check, prod.env["RRA_DEPLOY_PLIST"], prod.root, prod.root, prod.tmp / "p"]
    done = subprocess.run(  # noqa: S603
        list(map(str, probe)), env=prod.env, capture_output=True, text=True, check=False
    )
    assert done.returncode == 1 and "모르는 키: ['kinds']" in done.stderr
    subprocess.run(["launchctl", "kickstart"], env=prod.env, check=True)  # noqa: S603, S607
    assert prod.serving == ""


def test_back_then_forward_again(prod):
    assert prod.run(prod.sha["old"]).returncode == 0
    prod.git("switch", "-q", "main")
    done = prod.run("--no-external", script="deploy.sh")
    assert done.returncode == 0, done.stdout + done.stderr
    assert prod.serving == prod.sha["docs"] and prod.read("web/dist/index.html") == "new page\n"
    # 배포가 직전 버전을 적어 두므로 다음 되돌리기의 기본 대상이 된다
    assert json.loads(prod.read("data/deploy/version.json"))["previous"] == prod.sha["old"]
    again = prod.run("--dry-run")
    assert f"되돌릴 버전 {prod.sha['old'][:7]}" in again.stdout, again.stdout + again.stderr


def test_deploying_the_same_commit_again_just_restarts(prod):
    """병합 커밋이 하나도 없는 구간 — PR 목록이 비어도 말없이 끝나지 않는다."""
    assert prod.run(prod.sha["new"]).returncode == 0
    prod.git("switch", "-q", "main")
    assert prod.run("--no-external", script="deploy.sh").returncode == 0
    prod.git("checkout", "-q", "--", RECORDS)
    done = prod.run("--no-external", script="deploy.sh")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "재시작만 합니다" in done.stdout and len(prod.lines("launchctl")) == 3
    # 되돌리기의 기본 대상은 지워지지 않는다
    assert json.loads(prod.read("data/deploy/version.json"))["previous"] == prod.sha["new"]


def test_deploying_without_merge_commits_works(prod):
    prod.put("config/outcomes.yaml", "enabled: true\nkinds: [7]\n")
    direct = prod.commit("direct")
    prod.git("push", "-q", "origin", "main")
    prod.serve("docs")
    done = prod.run("--no-external", script="deploy.sh")
    assert done.returncode == 0, done.stdout + done.stderr
    assert prod.serving == direct
    (record,) = _records(prod)
    assert "| 반영 PR | 없음 |" in record.read_text(encoding="utf-8")


def test_records_of_the_same_minute_do_not_overwrite_each_other(prod, tmp_path):
    fixed = 'case "$1" in *%H%M) echo 2026-02-01-1000 ;; *) echo 2026-02-01T10:00:00+0900 ;; esac\n'
    _exe(tmp_path / "bin/date", fixed)
    assert prod.run(prod.sha["old"]).returncode == 0
    prod.git("switch", "-q", "main")
    assert prod.run("--no-external", script="deploy.sh").returncode == 0
    prod.git("checkout", "-q", "--", RECORDS)
    assert prod.run(prod.sha["new"]).returncode == 0
    names = [f"2026-02-01-1000{n}.md" for n in ("", "-2", "-3")]
    assert sorted(p.name for p in _records(prod)) == sorted(names)
    first = [prod.read(f"{RECORDS}/{n}").splitlines()[0].split()[1] for n in names]
    assert first == ["되돌리기", "배포", "되돌리기"]


def test_previous_version_reads_same_minute_records_in_order(prod):
    """`-10` 은 `-2` 뒤, 번호 없는 것이 맨 앞 — 글자 순서로 읽으면 옛 기록이 먼저 나온다."""
    (prod.root / "data/deploy/version.json").write_text(json.dumps({"commit": prod.sha["cfg"]}))
    row = f"| 커밋 | `{prod.sha['cfg']}` (이전 `{{}}`) |\n"
    target = {"": "old", "-2": "old", "-10": "new"}
    for suffix, name in target.items():
        prod.put(f"{RECORDS}/2026-02-01-1000{suffix}.md", row.format(prod.sha[name]))
    version = prod.root / "data/deploy/version.json"
    assert rollback_check.previous(version, prod.root) == prod.sha["new"]
    (prod.root / RECORDS / "2026-02-01-1000-10.md").unlink()
    prod.put(f"{RECORDS}/2026-02-01-1000.md", row.format(prod.sha["new"]))
    assert (
        rollback_check.previous(version, prod.root) == prod.sha["old"]
    )  # -2 가 번호 없는 것보다 나중이다


def test_default_target_after_a_rollback_is_never_the_newer_version(prod):
    assert prod.run().returncode == 0  # cfg → new, version.json previous = cfg(더 새것)
    done = prod.run("--dry-run")
    assert f"되돌릴 버전 {prod.sha['old'][:7]}" in done.stdout, done.stdout + done.stderr


def test_right_after_a_deploy_the_emptied_pending_list_does_not_block(prod):
    """deploy.sh 는 추적 파일 pending.md 를 비운다 — 되돌리기가 가장 필요한 때가 바로 그때다."""
    prod.put(f"{RECORDS}/pending.md", "# 반영 대기\n")
    done = prod.run(prod.sha["old"])
    assert done.returncode == 0, done.stdout + done.stderr
    assert prod.serving == prod.sha["old"]
    assert "#1 하나" in prod.read(f"{RECORDS}/pending.md")  # 되돌린 PR 은 다시 반영 대기다


# ── 바꾸기 전에 멈춤 ──────────────────────────────────────
def test_dry_run_changes_nothing(prod):
    before = prod.state()
    done = prod.run(prod.sha["old"], "--dry-run")
    assert done.returncode == 0, done.stdout + done.stderr
    assert prod.state() == before
    assert prod.lines("launchctl") == prod.lines("npm") == []
    assert prod.lines("rra") == ["runs active --json"]
    assert "config/outcomes.yaml" in done.stdout


@pytest.mark.parametrize("name", ["config/outcomes.yaml", f"{RECORDS}/pending.md"])
def test_edited_tracked_file_stops_and_is_named(prod, name):
    prod.put(name, prod.read(name) + "# 손댐\n")
    before = prod.state()
    done = prod.run(prod.sha["old"], "--force")
    _untouched(prod, before, done)
    assert name in done.stderr


@pytest.mark.parametrize("name", ["config/forms/extra.yaml", "src/rra/extra.py"])
def test_stray_file_the_old_version_might_read_stops(prod, name):
    prod.put(name, "a = 1\n")
    before = prod.state()
    done = prod.run(prod.sha["old"])
    _untouched(prod, before, done)
    assert name in done.stderr


def test_config_edit_hidden_from_git_status_stops(prod):
    prod.git("update-index", "--skip-worktree", "config/same.yaml")
    prod.put("config/same.yaml", "a: 2\n")
    before = prod.state()
    done = prod.run(prod.sha["old"])
    _untouched(prod, before, done)
    assert "config/same.yaml" in done.stderr


def test_running_generation_stops_or_is_waited_for(prod):
    prod.flag("active", "1")
    before = prod.state()
    _untouched(prod, before, prod.run(prod.sha["old"]))
    assert not any(line.startswith("db backup") for line in prod.lines("rra"))
    _untouched(prod, before, prod.run(prod.sha["old"], "--wait", "--wait-max", "40"))
    prod.flag("active", "1\n1\n0")
    done = prod.run(prod.sha["old"], "--wait")
    assert done.returncode == 0 and prod.serving == prod.sha["old"]


def test_unreadable_generation_state_stops_unless_forced(prod):
    prod.flag("active", "?")
    before = prod.state()
    _untouched(prod, before, prod.run(prod.sha["old"]))
    assert prod.run(prod.sha["old"], "--force").returncode == 0


def test_generation_started_during_the_backup_stops(prod):
    prod.flag("active", "0\n1")
    before = prod.state()
    _untouched(prod, before, prod.run(prod.sha["old"]))


@pytest.mark.parametrize("db", [None, b"not a database" * 100])
def test_failed_backup_stops(prod, db):
    """`rra db backup` 도, 앱 없이 하는 복사도 안 되면 멈춘다 — DB 가 없거나 깨졌다."""
    prod.flag("backup_fails")
    if db is not None:
        (prod.root / "data/rra.sqlite").write_bytes(db)
    before = prod.state()
    done = prod.run(prod.sha["old"], "--force")
    _untouched(prod, before, done)
    assert "DB 백업 실패" in done.stderr


def test_broken_app_does_not_block_the_rollback(prod):
    """지금 버전의 rra 가 아예 돌지 않아도 DB 를 옮겨 두고 되돌린다."""
    prod.database("data/rra.sqlite")
    prod.flag("app_broken")
    before = prod.state()
    done = prod.run(prod.sha["old"])  # 생성 작업이 있는지 모르므로 먼저 멈춰 묻는다
    _untouched(prod, before, done)
    assert "생성 작업이 있는지 확인하지 못했습니다" in done.stderr and "--force" in done.stderr
    # 온전한 백업들 — 이 사본 때문에 지워지면 안 된다
    folder = prod.root / "data/backups-predeploy"
    kept = [f"rra-2026010{n}-000000.sqlite" for n in range(1, 6)]
    for name in kept:
        prod.put(f"data/backups-predeploy/{name}", "x")
    done = prod.run(prod.sha["old"], "--force")
    assert done.returncode == 0, done.stdout + done.stderr
    assert prod.serving == prod.sha["old"]
    (copy,) = folder.glob("dbonly-*")
    assert copy.stat().st_mode & 0o777 == 0o600 and folder.stat().st_mode & 0o777 == 0o700
    assert _rows(copy) == [(1,), (2,)]
    assert sorted(p.name for p in folder.iterdir()) == sorted([*kept, copy.name])
    (record,) = _records(prod)
    text = record.read_text(encoding="utf-8")
    assert "앱을 쓰지 않고" in done.stdout
    assert "DB 만 직접 복사" in text and copy.name in text


def test_copy_uses_the_database_launchd_uses(prod, tmp_path):
    prod.database("data/rra.sqlite")
    elsewhere = tmp_path / "live.sqlite"
    prod.database(elsewhere, rows=5)
    prod.plist(RRA_CONFIG_DIR=str(prod.root / "config"), RRA_DB_PATH=str(elsewhere))
    prod.flag("backup_fails")
    assert prod.run(prod.sha["old"]).returncode == 0
    (copy,) = (prod.root / "data/backups-predeploy").glob("dbonly-*")
    assert len(_rows(copy)) == 5


async def test_copy_of_a_real_database_in_use_survives_the_next_cleanup(tmp_path):
    """앱이 열어 둔 진짜 DB(FTS5·벡터·WAL)를 복사하고, 그 뒤의 정리가 어느 쪽도 해치지 않는다."""
    from rra.adapters.backup import BackupShelf
    from rra.adapters.persistence import SQLiteDocumentRepository
    from rra.application.usecases.maintain_db import BackupDatabase
    from tests.adapters.test_sqlite_repo import make_chunks, make_docs
    from tests.fakes import DeterministicEmbedding

    repo = SQLiteDocumentRepository(tmp_path / "data/rra.sqlite", DeterministicEmbedding())
    await repo.upsert(make_docs(), make_chunks())
    plist = tmp_path / "api.plist"
    plist.write_bytes(plistlib.dumps({"EnvironmentVariables": {}}))
    folder = tmp_path / "data/backups-predeploy"
    for day in (1, 2):
        clock = datetime(2026, 1, day)
        await BackupDatabase(repo, clock=lambda clock=clock: clock, shelf=BackupShelf())(
            folder, keep=2
        )
    copy = rollback_check.copy_db(plist, tmp_path)
    count = "SELECT count(*) FROM documents"
    assert sqlite3.connect(copy).execute(count).fetchone() == (len(make_docs()),)
    report = await BackupDatabase(repo, clock=lambda: datetime(2026, 1, 3), shelf=BackupShelf())(
        folder, keep=2
    )
    assert [p.name for p in report.removed] == ["rra-20260101-000000.sqlite"]
    assert copy.exists()


def test_damaged_copy_is_not_accepted_as_a_backup(prod):
    """복사는 되지만 안이 깨진 DB — quick_check 가 걸러 멈추고 사본을 남기지 않는다."""
    prod.database("data/rra.sqlite", rows=5000)
    db = prod.root / "data/rra.sqlite"
    raw = bytearray(db.read_bytes())
    size = int.from_bytes(raw[16:18], "big")
    third, fourth = slice(3 * size, 4 * size), slice(4 * size, 5 * size)
    raw[third], raw[fourth] = raw[fourth], raw[third]  # 표의 쪽 둘이 뒤바뀌었다
    db.write_bytes(raw)
    prod.flag("backup_fails")
    before = prod.state()
    done = prod.run(prod.sha["old"])
    _untouched(prod, before, done)
    assert "quick_check" in done.stderr


def test_failed_build_stops(prod):
    prod.flag("npm_fails")
    before = prod.state()
    _untouched(prod, before, prod.run(prod.sha["old"]))


def test_config_folder_outside_the_repo_stops(prod, tmp_path):
    before = prod.state()
    prod.plist(RRA_CONFIG_DIR=str(tmp_path / "elsewhere"))
    done = prod.run(prod.sha["old"])
    _untouched(prod, before, done)
    assert "저장소 밖의 설정 폴더" in done.stderr
    prod.plist(work=tmp_path / "other", RRA_CONFIG_DIR=str(prod.root / "config"))
    _untouched(prod, before, prod.run(prod.sha["old"]))
    prod.plist()  # plist 에 없으면 앱에 묻는다 — 기본값 config/
    assert prod.run(prod.sha["old"], "--dry-run").returncode == 0


def test_target_must_be_an_earlier_version_of_main(prod):
    prod.git("switch", "-qc", "side", prod.sha["old"])
    prod.put("config/outcomes.yaml", "enabled: false\n")
    side = prod.commit("side")
    prod.git("switch", "-q", "main")
    before = prod.state()
    for target in (side, prod.sha["docs"], "없는커밋"):
        _untouched(prod, before, prod.run(target))
    assert prod.run("--unknown").returncode == 2


def test_unpushed_version_is_refused(prod):
    prod.put("web/page.txt", "x\n")
    local = prod.commit("local")
    prod.put("web/page.txt", "y\n")
    prod.commit("local2")
    prod.serve("local2")
    before = prod.state()
    done = prod.run(local)
    _untouched(prod, before, done)
    assert "origin/main" in done.stderr


def test_version_that_cannot_read_its_own_config_is_refused_untouched(prod):
    prod.put("config/outcomes.yaml", "enabled: true\nmystery: 1\n")
    bad = prod.commit("bad")
    prod.put("config/outcomes.yaml", "enabled: true\nkinds: [3]\n")
    prod.commit("good")
    prod.git("push", "-q", "origin", "main")
    prod.serve("good")
    before = prod.state()
    done = prod.run(bad)
    _untouched(prod, before, done)
    assert "mystery" in done.stderr
    assert prod.run(bad, "--dry-run").returncode == 1  # 확인만 해도 알 수 있다


# ── 바꾼 뒤 실패 → 원래 버전으로 ──────────────────────────
def _with_in_place_failure(prod: Prod, extra: str = IN_PLACE_ONLY) -> str:
    prod.version({"enabled", "kinds"}, "enabled: true\n", "x\n", extra=extra)
    bad = prod.commit("bad")
    prod.version({"enabled", "kinds"}, "enabled: true\nkinds: [3]\n", "new page\n")
    prod.commit("good")
    prod.git("push", "-q", "origin", "main")
    prod.serve("good")
    return bad


def test_failure_after_the_switch_restores_everything_without_a_restart(prod):
    bad = _with_in_place_failure(prod)
    prod.put(f"{RECORDS}/pending.md", "# 반영 대기\n")
    before = prod.state()
    done = prod.run(bad)
    assert "원래대로 돌아왔습니다" in done.stdout, done.stdout + done.stderr
    _untouched(prod, before, done)


def test_interrupted_after_the_switch_goes_back(prod):
    """바꾼 뒤에 끊어도(Ctrl-C·터미널 닫힘) 반쯤 바뀐 채로 남지 않는다."""
    bad = _with_in_place_failure(prod, extra=KILL_IN_PLACE)
    before = prod.state()
    done = prod.run(bad)
    assert done.returncode == 143, done.stdout + done.stderr
    assert prod.state() == before
    assert prod.lines("launchctl") == []


def test_untracked_file_in_the_way_is_not_overwritten(prod):
    """대상 버전이 추적하는 자리에 무시되는 파일이 있으면 git 은 기본으로 덮는다 — 막는다."""
    prod.git("rm", "-q", "--cached", "config/outcomes.yaml")
    prod.put(".gitignore", prod.read(".gitignore") + "/config/outcomes.yaml\n")
    prod.commit("ignored")
    prod.git("push", "-q", "origin", "main")
    prod.serve("ignored")
    before = prod.state()
    _untouched(prod, before, prod.run(prod.sha["old"]))


@pytest.mark.parametrize("flag", ["broken", "login_broken", "external_broken"])
def test_failed_check_after_restart_goes_back_and_starts_again(prod, flag):
    prod.flag(flag, prod.sha["old"])
    before = prod.state()
    done = prod.run(prod.sha["old"])
    assert done.returncode == 1, done.stdout + done.stderr
    assert prod.serving == prod.sha["cfg"]
    assert len(prod.lines("launchctl")) == 2
    (record,) = _records(prod)
    assert "자동 복귀" in record.read_text(encoding="utf-8")
    record.unlink()
    assert prod.state() == before
    # 남은 version.json 이 반쯤 쓰인 것일 수 없게 이름 바꾸기로 되살린다
    file = f"{prod.root}/data/deploy/version.json"
    assert f"-f {file}.tmp {file}" in prod.lines("mv")


# ── 바꾸는 도중에 끊김·실패 ───────────────────────────────
def _stop_in_the_middle(prod: Prod, tmp_path: Path, action: str) -> None:
    """설정은 바뀌었고 코드는 아직인 순간에 git switch 를 멈춘다."""
    body = f"""
        if ps -o args= -p "$PPID" | grep -q -- --no-overwrite-ignore; then
          cat "$PROD/config/outcomes.yaml" >> "$FAKE/middle.log"
          trap '' INT
          {action}
        fi
        cat
        """
    _exe(tmp_path / "bin/smudge", body)
    prod.git("config", "filter.stop.smudge", str(tmp_path / "bin/smudge"))
    prod.git("config", "filter.stop.clean", "cat")
    prod.git("config", "filter.stop.required", "true")
    (prod.root / ".git/info/attributes").write_text("src/rra/entrypoints/cli.py filter=stop\n")


@pytest.mark.parametrize("emptied", [False, True])
@pytest.mark.parametrize(("action", "code"), [("kill -INT 0", 130), ("exit 1", 1)])
def test_stopped_in_the_middle_of_the_switch_leaves_no_mix(prod, tmp_path, action, code, emptied):
    # 되돌릴 버전에만 있는 파일도 남지 않아야 한다
    prod.git("switch", "-q", "main")
    prod.put("config/aaa_only_old.yaml", "a: 1\n")
    target = prod.commit("with-extra")
    prod.git("rm", "-q", "config/aaa_only_old.yaml")
    prod.version({"enabled", "kinds"}, "enabled: true\nkinds: [5]\n", "p\n", extra="here = here")
    prod.commit("without")
    prod.git("push", "-q", "origin", "main")
    prod.serve("without")
    if emptied:
        prod.put(f"{RECORDS}/pending.md", "# 반영 대기\n")
    _stop_in_the_middle(prod, tmp_path, action)
    before = prod.state()
    done = prod.run(target)
    assert done.returncode == code, done.stdout + done.stderr
    assert "kinds: [1, 2]" in prod.lines("middle")  # 정말 섞인 순간이었다
    assert "원래대로 돌아왔습니다" in done.stdout
    assert prod.state() == before
    assert prod.git("status", "--porcelain").split() == (
        ["M", f"{RECORDS}/pending.md"] if emptied else []
    )
    assert prod.lines("launchctl") == [] and list(prod.tmp.iterdir()) == []


def test_mix_that_cannot_be_undone_is_reported_with_commands_that_work(prod, tmp_path):
    """git 이 강제로 죽어 잠금 파일이 남으면 되돌아올 수 없다 — 돌아왔다고 말하지 않는다."""
    target = _target(prod, "here = here")
    _stop_in_the_middle(prod, tmp_path, 'kill -9 "$PPID"')
    before = prod.state()
    done = prod.run(target)
    assert done.returncode == 3, done.stdout + done.stderr
    assert "원래대로 돌아왔습니다" not in done.stdout
    assert "git switch --discard-changes main" in done.stderr
    assert "launchctl kickstart" not in done.stderr  # 떠 있는 앱은 건드린 적이 없다
    assert prod.state() != before
    (prod.root / ".git/index.lock").unlink()
    prod.git("switch", "-q", "--discard-changes", "main")
    assert prod.state() == before


@pytest.mark.parametrize("emptied", [False, True])
def test_git_that_could_not_start_is_a_plain_stop(prod, emptied):
    if emptied:
        prod.put(f"{RECORDS}/pending.md", "# 반영 대기\n")
    (prod.root / ".git/index.lock").write_text("")
    before = prod.state()
    done = prod.run(prod.sha["old"])
    _untouched(prod, before, done)
    assert "다른 git" in done.stderr and "launchctl" not in done.stderr


# ── 확인한 뒤에 생긴 고침 ─────────────────────────────────
@pytest.mark.parametrize(
    "change",
    [
        "echo 'a: 2' > config/same.yaml",
        "echo x > web/package.json",
        "echo 'a = 1' > src/rra/extra.py",
        "git switch -qc other",
        "git -c user.name=t -c user.email=t@example.invalid commit -q --allow-empty -m mine",
    ],
)
def test_change_made_while_building_or_waiting_stops_before_the_switch(prod, tmp_path, change):
    prod.flag("meanwhile", f'cd "$PROD" && {change}')
    done = prod.run(prod.sha["old"])
    after = prod.state()
    assert done.returncode == 1, done.stdout + done.stderr
    assert "원래 버전으로 돌아갑니다" not in done.stdout  # 바꾸기 시작하지도 않았다
    assert after["config/outcomes.yaml"] == b"enabled: true\nkinds: [1, 2]\n".hex()
    assert prod.lines("launchctl") == [] and list(prod.tmp.iterdir()) == []
    if "same.yaml" in change:
        assert prod.read("config/same.yaml") == "a: 2\n"  # 남의 고침을 버리지 않는다
    if "extra.py" in change:
        assert (prod.root / "src/rra/extra.py").exists()


def test_change_made_right_after_the_switch_is_noticed_and_kept_aside(prod):
    """src·config 밖의 추적 파일이라도 그 커밋 그대로가 아니면 재시작하지 않는다."""
    hook = """
        [ ! -e "$FAKE/edit" ] || { rm "$FAKE/edit"; echo mine > web/package.json; }
        """
    _exe(prod.root / ".git/hooks/post-checkout", hook)
    prod.flag("edit")
    before = prod.state()
    done = prod.run(prod.sha["old"])
    assert done.returncode == 1 and "web/package.json" in done.stderr
    assert prod.lines("launchctl") == []
    (patch,) = (prod.root / "data/deploy").glob("rollback-discarded-*.patch")
    assert "+mine" in patch.read_text() and patch.stat().st_mode & 0o777 == 0o600
    patch.unlink()
    assert prod.state() == before


def test_going_back_is_not_claimed_while_stray_files_remain(prod):
    _exe(prod.root / ".git/hooks/post-checkout", "echo 'a = 1' > src/rra/extra.py\n")
    done = prod.run(prod.sha["old"])
    assert done.returncode == 3, done.stdout + done.stderr
    assert "원래대로 돌아왔습니다" not in done.stdout
    assert "git status --short config src" in done.stderr
    assert (prod.root / "src/rra/extra.py").exists()  # 누구 것인지 모르므로 지우지 않는다


def test_edit_during_the_restart_does_not_ride_along_to_the_deployed_version(prod):
    prod.put("config/outcomes.yaml", "enabled: true\nkinds: [9]\n")
    prod.commit("undeployed")
    prod.git("push", "-q", "origin", "main")
    prod.flag("broken", prod.sha["old"])
    prod.flag("at_restart", 'echo mine > "$PROD/web/package.json"')
    prod.put(f"{RECORDS}/pending.md", "# 반영 대기\n")
    done = prod.run(prod.sha["old"])
    assert done.returncode == 1, done.stdout + done.stderr
    assert prod.head == prod.serving == prod.sha["cfg"]
    assert prod.git("status", "--porcelain", "--untracked-files=no") == ""
    assert "pending.md 는 그 커밋의 모습입니다" in done.stdout
    (patch,) = (prod.root / "data/deploy").glob("rollback-discarded-*.patch")
    assert "+mine" in patch.read_text()


# ── 화면 ──────────────────────────────────────────────────
@pytest.mark.parametrize("how", ["fail", "TERM"])
@pytest.mark.parametrize(
    "move",
    ["dist .dist-new-rollback", "dist .dist-before-rollback", ".dist-new-rollback dist"],
)
def test_page_survives_a_stop_at_any_move(prod, move, how):
    prod.flag("mv_stop", f"{move} {how}")
    before = prod.state()
    done = prod.run(prod.sha["old"])
    assert done.returncode == (1 if how == "fail" else 143), done.stdout + done.stderr
    assert not (prod.fake / "mv_stop").exists()
    assert prod.state() == before
    assert "원래대로 돌아왔습니다" in done.stdout


def test_page_that_was_not_there_is_not_left_behind(prod):
    shutil.rmtree(prod.root / "web/dist")
    prod.flag("mv_stop", ".dist-new-rollback dist TERM")
    before = prod.state()
    assert prod.run(prod.sha["old"]).returncode == 143
    assert prod.state() == before


def test_page_left_by_a_killed_run_is_not_overwritten(prod):
    prod.put("web/.dist-before-rollback/index.html", "남은 화면\n")
    before = prod.state()
    done = prod.run(prod.sha["old"])
    _untouched(prod, before, done)
    assert ".dist-before-rollback" in done.stderr


# ── 재시작·외부 주소 ──────────────────────────────────────
def test_failed_kickstart_goes_back(prod):
    prod.flag("kickstart_fails")
    done = prod.run(prod.sha["old"])
    assert done.returncode == 1 and "kickstart 실패" in done.stderr
    assert prod.head == prod.sha["docs"] and prod.serving == prod.sha["cfg"]


@pytest.mark.parametrize(("failures", "code"), [(1, 0), (5, 0), (6, 1)])
def test_external_address_is_asked_again_before_giving_up(prod, failures, code):
    prod.flag("external_flaky", "\n".join([prod.sha["old"]] * failures))
    done = prod.run(prod.sha["old"])
    assert done.returncode == code, done.stdout + done.stderr
    assert prod.serving == prod.sha["cfg" if code else "old"]
    (record,) = _records(prod)
    text = record.read_text(encoding="utf-8")
    assert ("자동 복귀" in text) == bool(code)


# ── 한 번에 하나만 ────────────────────────────────────────
@pytest.mark.parametrize("script", ["rollback.sh", "deploy.sh"])
def test_only_one_deploy_or_rollback_at_a_time(prod, tmp_path, script):
    args = [prod.sha["old"]] if script == "rollback.sh" else ["--no-external"]
    lock = prod.root / "data/deploy/.lock"
    _exe(tmp_path / "other/deploy.sh", "read -r _\n")
    other = subprocess.Popen(  # noqa: S603
        [BASH, str(tmp_path / "other/deploy.sh")], stdin=subprocess.PIPE
    )
    try:
        for pid in (str(other.pid), None):  # 도는 중 · 번호를 아직 적지 않은 순간
            shutil.rmtree(lock, ignore_errors=True)
            lock.mkdir()
            if pid:
                (lock / "pid").write_text(pid)
            before = prod.state()
            done = prod.run(*args, script=script)
            _untouched(prod, before, done)
            assert "돌고 있습니다" in done.stderr and (pid or "") in done.stderr
            assert lock.exists()  # 남의 잠금을 풀지 않는다
            assert prod.run("--dry-run", prod.sha["old"]).returncode == 0  # 확인만은 언제든
    finally:
        other.stdin.close()
        other.wait()


@pytest.mark.parametrize("script", ["rollback.sh", "deploy.sh"])
@pytest.mark.parametrize("reused", [False, True])
def test_lock_of_a_dead_run_is_cleared(prod, script, reused):
    gone = subprocess.Popen(["true"])  # noqa: S603, S607
    gone.wait()
    lock = prod.root / "data/deploy/.lock"
    lock.mkdir()
    # 재부팅 뒤에는 같은 번호를 다른 프로그램이 쓰고 있을 수 있다
    (lock / "pid").write_text(str(os.getpid() if reused else gone.pid))
    args = [prod.sha["old"]] if script == "rollback.sh" else ["--no-external"]
    done = prod.run(*args, script=script)
    assert done.returncode == 0, done.stdout + done.stderr
    assert prod.lines("lock")  # 재시작할 때 잠겨 있었다
    assert not list((prod.root / "data/deploy").glob(".lock*"))


# ── 알림 ──────────────────────────────────────────────────
def test_version_before_the_sharing_rule_is_warned_about(prod):
    prod.put("src/rra/domain/rules/shared_view.py", "x = 1\n")
    shared = prod.commit("shared")
    prod.put("config/same.yaml", "a: 3\n")
    prod.commit("later")
    prod.git("push", "-q", "origin", "main")
    prod.serve("later")
    warning = "경고: 이 버전은 공유받은 사람에게 화면에 없는 내용까지 보냅니다(ADR 0125 이전)."
    assert warning not in prod.run(shared, "--dry-run").stdout
    assert prod.run(prod.sha["old"], "--dry-run").stdout.count(warning) == 1
    done = prod.run(prod.sha["old"])
    assert done.returncode == 0, done.stdout + done.stderr  # 막지는 않는다
    assert done.stdout.count(warning) == 2 and warning in done.stdout.splitlines()[-1]
    (record,) = _records(prod)
    assert f"| 공유 응답 | {warning}" in record.read_text(encoding="utf-8")


def test_changed_database_layout_is_warned_about(prod):
    prod.put("src/rra/adapters/persistence/migrations/009.sql", "-- x\n")
    prod.commit("migration")
    prod.git("push", "-q", "origin", "main")
    prod.serve("migration")
    assert "DB 의 틀이 바뀌었습니다" in prod.run(prod.sha["old"], "--dry-run").stdout


def test_missing_package_is_found_before_anything_changes(prod):
    text = prod.read("pyproject.toml")
    prod.put("pyproject.toml", text.replace("server=[]", 'server=["zz-not-installed>=1"]'))
    bad = prod.commit("needs-package")
    prod.put("pyproject.toml", text)
    prod.commit("no-package")
    prod.git("push", "-q", "origin", "main")
    prod.serve("no-package")
    before = prod.state()
    done = prod.run(bad)
    _untouched(prod, before, done)
    assert "그 버전에 필요한 패키지" in done.stderr


# ── 뜨는지 시험의 안전장치 ────────────────────────────────
def _target(prod: Prod, extra: str) -> str:
    prod.version({"enabled", "kinds"}, "enabled: true\n", "new page\n", extra=extra)
    prod.commit("probed")
    target = prod.sha["probed"]
    prod.version({"enabled", "kinds"}, "enabled: true\nkinds: [4]\n", "new page\n")
    prod.commit("now")
    prod.git("push", "-q", "origin", "main")
    prod.serve("now")
    return target


@pytest.mark.parametrize(
    "call",
    [
        "s.socket().connect(('127.0.0.1', PORT))",
        "s.socket().connect_ex(('127.0.0.1', PORT))",
        "s.socket().bind(('127.0.0.1', 0))",
        "s.getaddrinfo('127.0.0.1', PORT)",
    ],
)
def test_probe_cannot_use_the_network(prod, call):
    with socket.create_server(("127.0.0.1", 0)) as server:
        call = call.replace("PORT", str(server.getsockname()[1]))
        extra = f"""
    import os, socket as s
    note = Path(os.environ["HOME"]) / "note"
    try:
        {call}
        note.write_text("reached")
    except OSError:
        note.write_text("blocked")
"""
        done = prod.run(_target(prod, extra), "--dry-run")
    assert done.returncode == 0, done.stdout + done.stderr
    assert (prod.home / "note").read_text() == "blocked"


@pytest.mark.parametrize("name", ["RRA_DATA_DIR", "RRA_RUNS_DIR", "RRA_DB_PATH"])
def test_probe_writes_only_to_its_own_folder(prod, name):
    extra = f"""
    import os
    place = Path(os.environ["{name}"])
    place.parent.mkdir(parents=True, exist_ok=True)
    (place.parent / (place.name + "-touched")).write_text("x")
"""
    target = _target(prod, extra)
    prod.plist(RRA_CONFIG_DIR=str(prod.root / "config"), **{name: str(prod.root / "data/live")})
    before = prod.state()
    done = prod.run(target, "--dry-run")
    assert done.returncode == 0, done.stdout + done.stderr
    assert prod.state() == before


def test_probe_refuses_a_version_that_would_open_live_data(prod):
    target = _target(prod, "pass")
    live = f'{{"runs": Path("{prod.root}/data/runs"), "db": Path(os.environ["RRA_DB_PATH"])}}'
    loader = prod.read("src/rra/config_loader.py")
    fixed = loader.replace('{"db": Path(os.environ["RRA_DB_PATH"])}', live)
    assert fixed != loader
    prod.put("src/rra/config_loader.py", fixed)
    target = prod.commit("fixed-path")
    prod.put("src/rra/config_loader.py", loader)
    prod.commit("free-path")
    prod.git("push", "-q", "origin", "main")
    prod.serve("free-path")
    before = prod.state()
    done = prod.run(target)
    _untouched(prod, before, done)
    assert "운영 자료를 건드리지 않고 시험할 수 없습니다: runs" in done.stderr


@pytest.mark.parametrize(
    ("extra", "reason"),
    [
        ('json.dumps = lambda body: \'{"status": "degraded"}\'', "/healthz 가 정상이 아닙니다"),
        (
            'subprocess.run = lambda *a, **k: type("R", (), {"stdout": "0" * 40})',
            "다른 버전이 떴습니다: 0000000",
        ),
    ],
)
def test_probe_judges_what_the_app_answers(prod, extra, reason):
    target = _target(prod, extra)
    before = prod.state()
    done = prod.run(target)
    _untouched(prod, before, done)
    assert reason in done.stderr


def test_external_address_already_down_is_only_reported(prod):
    prod.flag("external_down")
    done = prod.run(prod.sha["old"])
    assert done.returncode == 0 and prod.serving == prod.sha["old"]
    assert "외부 주소 http://external 확인 실패" in done.stdout


def test_going_back_does_not_start_code_that_was_never_deployed(prod):
    """main 을 받아만 두고 배포하지 않았으면, 복귀할 곳은 그 main 이 아니라 떠 있던 버전이다."""
    prod.put("config/outcomes.yaml", "enabled: true\nkinds: [9]\n")
    prod.commit("undeployed")
    prod.git("push", "-q", "origin", "main")
    prod.flag("broken", prod.sha["old"])
    done = prod.run(prod.sha["old"])
    assert done.returncode == 1
    assert prod.head == prod.serving == prod.sha["cfg"]
    assert "git switch main" in done.stdout


def test_when_even_going_back_fails_it_says_what_to_do(prod):
    prod.flag("broken", f"{prod.sha['old']}\n{prod.sha['cfg']}")
    done = prod.run(prod.sha["old"])
    assert done.returncode == 3
    assert "launchctl kickstart -k" in done.stderr
    (kept,) = prod.tmp.iterdir()  # 바꾸기 전의 version.json 을 남긴다
    assert (kept / "version.before").exists()


# ── 글 ────────────────────────────────────────────────────
def test_env_values_are_not_printed(prod):
    prod.put("config/outcomes.yaml", "enabled: true\nzz-secret-value: 1\n")
    bad = prod.commit("bad")
    prod.put("config/outcomes.yaml", "enabled: true\n")
    prod.commit("good")
    prod.git("push", "-q", "origin", "main")
    prod.serve("good")
    (prod.root / ".git/info/exclude").write_text(".env\n")
    prod.put(".env", "RRA_API_TOKEN='zz-secret-value'\n")
    done = prod.run(bad)
    assert done.returncode == 1 and "***" in done.stderr
    assert "zz-secret-value" not in done.stdout + done.stderr


def test_scripts_parse_share_one_copy_and_never_rewrite_history():
    texts = {
        n: (ROOT / "tools" / n).read_text(encoding="utf-8") for n in TOOLS if n.endswith(".sh")
    }
    for name in texts:
        subprocess.run([BASH, "-n", str(ROOT / "tools" / name)], check=True)  # noqa: S603
    assert os.access(ROOT / "tools/rollback.sh", os.X_OK)
    for function in ("check_health", "wait_idle", "write_version", "verify_running", "restart_api"):
        owners = [n for n, t in texts.items() if f"\n{function}() {{" in t]
        assert owners == ["deploy_lib.sh"], function
        assert all(function in texts[n] for n in ("deploy.sh", "rollback.sh")) or (
            function == "check_health"
        )
    for banned in ("reset --hard", "push", "--force-with-lease", "branch -f", "stash", "clean -"):
        assert banned not in texts["rollback.sh"], banned
    assert "| tar" not in texts["rollback.sh"]  # pipefail + SIGPIPE 로 가끔 141 이 된다
    out = subprocess.run(  # noqa: S603
        [BASH, str(ROOT / "tools/rollback.sh"), "--help"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "tools/rollback.sh [<커밋>]" in out.stdout
