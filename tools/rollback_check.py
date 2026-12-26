"""tools/rollback.sh 의 판정 — 되돌릴 버전 찾기·설정 폴더 확인·설정 대조·뜨는지 시험 (ADR 0126).

rollback.sh 가 임시 사본으로 옮겨 `.venv/bin/python -B` 로 부른다. 표준 라이브러리만 쓰고, 앱 코드는
`_boot` 자식 프로세스만 불러온다. 되돌릴 버전의 저장소에는 이 파일이 없을 수 있다.

    previous <version.json> <저장소>                    # 직전에 배포했던 커밋
    service  <plist> <저장소>                           # launchd 가 이 저장소를 쓰는지
    emptied  <pending.md 원본> <지금 파일>              # deploy.sh 가 비운 것뿐인지
    dbcopy   <plist> <저장소>                           # 앱 없이 DB 사본 → 만든 파일 이름
    config   <저장소> <커밋>                            # config/ 가 그 커밋과 완전히 같은지
    probe    <plist> <저장소> <코드 뿌리> <빈 폴더> [<커밋>]  # 그 코드가 그 설정을 읽고 조립되는지

`probe` 는 launchd 와 같은 환경변수로 `rra api` 를 부르되 uvicorn 이 포트를 열기 직전에 멈춘다.
데이터·제안서 폴더는 빈 임시 폴더로 바꾸고 네트워크는 막는다 — 운영 자료·포트·AI 를 건드리지 않는다.
종료 코드: 0 = 통과, 1 = 아님(까닭은 stderr), 2 = 쓰는 법이 틀림. `.env` 의 값은 찍지 않는다.
"""

from __future__ import annotations

import json
import os
import plistlib
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path

RECORDS = "docs/history/deploys"
PROBE_TIMEOUT_SEC = 180
_ROW = re.compile(r"^\| 커밋 \| `([0-9a-f]{7,40})` \(이전 `([0-9a-f]{7,40})`\)", re.M)
# Finder 가 만드는 파일 — 설정으로 읽히지 않는다
_HARMLESS = {".DS_Store"}


class Stop(Exception):
    """화면에 보일 까닭 한 줄."""


def _git(repo: Path, *args: str, stdin: str | None = None) -> str:
    done = subprocess.run(  # noqa: S603 — 고정 인자
        ["git", "-c", "core.quotePath=false", *args],  # noqa: S607
        cwd=repo,
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        raise Stop(f"git {args[0]} 실패: {done.stderr.strip()[:300]}")
    return done.stdout


def _is_ancestor(repo: Path, old: str, new: str) -> bool:
    done = subprocess.run(  # noqa: S603
        ["git", "merge-base", "--is-ancestor", old, new],  # noqa: S607
        cwd=repo,
        capture_output=True,
        check=False,
    )
    return done.returncode == 0


# ── 직전에 배포했던 버전 ───────────────────────────────────
_NAME = re.compile(r"^(\d{4}-\d\d-\d\d-\d{4})(?:-(\d+))?\.md$")


def _order(name: str) -> tuple[str, int]:
    """`<시각>.md` 가 첫째, 같은 분의 `<시각>-2.md` … `-10.md` 가 그 뒤 (글자 순으로는 거꾸로다)."""
    match = _NAME.match(name)
    return (match.group(1), int(match.group(2) or 1)) if match else ("", 0)


def record_texts(repo: Path) -> list[str]:
    """배포 기록 글, 새것부터. origin/main 의 것과 이 폴더에만 있는 것(커밋 전)을 함께."""
    texts: dict[str, str] = {}
    try:
        names = _git(repo, "ls-tree", "--name-only", "origin/main", f"{RECORDS}/").split("\n")
        for name in names:
            if _NAME.match(Path(name).name):
                texts[Path(name).name] = _git(repo, "show", f"origin/main:{name}")
    except Stop:
        pass  # origin/main 이 없으면 이 폴더의 기록만
    for path in (repo / RECORDS).glob("*.md"):
        if _NAME.match(path.name):
            texts[path.name] = path.read_text(encoding="utf-8", errors="replace")
    return [texts[name] for name in sorted(texts, key=_order, reverse=True)]


def previous(version_file: Path, repo: Path) -> str:
    try:
        data = json.loads(version_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    current = str(data.get("commit") or "") or _git(repo, "rev-parse", "HEAD").strip()
    candidates = [str(data.get("previous") or "")]
    for text in record_texts(repo):
        row = _ROW.search(text)
        if row and current.startswith(row.group(1)):
            candidates.append(row.group(2))
    for commit in candidates:
        # 되돌린 기록의 "이전"은 더 새 버전이다 — 지금보다 앞선 것만 고른다
        if commit and not current.startswith(commit) and _is_ancestor(repo, commit, current):
            return _git(repo, "rev-parse", f"{commit}^{{commit}}").strip()
    raise Stop("직전에 배포했던 버전을 기록에서 찾지 못했습니다. 되돌릴 커밋을 적어 주십시오.")


# ── launchd 가 쓰는 폴더 ───────────────────────────────────
def _service(plist: Path) -> dict:
    try:
        with plist.open("rb") as f:
            return plistlib.load(f)
    except (OSError, ValueError, plistlib.InvalidFileException) as exc:
        raise Stop(f"launchd 등록 파일을 읽지 못했습니다: {plist}") from exc


def _launch_env(service: dict) -> dict[str, str]:
    """launchd 가 주는 것과 같은 환경 — 이 셸의 RRA_* 가 섞이지 않게 처음부터 만든다."""
    base = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME", "TMPDIR") if k in os.environ}
    base["PATH"] = "/usr/bin:/bin"
    base.update({k: str(v) for k, v in (service.get("EnvironmentVariables") or {}).items()})
    return base


def _python(repo: Path) -> str:
    return str(repo / ".venv/bin/python")  # launchd 가 띄우는 rra 와 같은 가상환경


_CONFIG_DIR = (
    "from pathlib import Path; from rra.settings import Settings; "
    "print(Path(Settings().config_dir).resolve())"
)


def check_service(plist: Path, repo: Path) -> None:
    service = _service(plist)
    root = repo.resolve()
    work = Path(str(service.get("WorkingDirectory") or "/")).resolve()
    program = Path(str((service.get("ProgramArguments") or [""])[0]))
    if work != root or not program.is_relative_to(service["WorkingDirectory"]):
        raise Stop(f"launchd 가 다른 폴더의 앱을 띄웁니다: {work} (여기는 {root})")
    env = _launch_env(service)
    configured = env.get("RRA_CONFIG_DIR")
    if not configured:  # plist 에 없으면 .env 나 기본값 — 앱의 설정 읽기에 묻는다
        done = subprocess.run(  # noqa: S603
            [_python(root), "-B", "-c", _CONFIG_DIR],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if done.returncode != 0:
            raise Stop("앱이 쓰는 설정 폴더를 알아내지 못했습니다.")
        configured = done.stdout.strip().splitlines()[-1]
    if (root / configured).resolve() != root / "config":
        raise Stop(
            f"앱이 저장소 밖의 설정 폴더를 씁니다: {configured} — 설정이 함께 되돌아가지 않습니다."
        )


# ── 앱 없이 DB 백업 ───────────────────────────────────────
BACKUPS = "backups-predeploy"  # `rra db backup --out data/backups-predeploy` 와 같은 폴더


def _setting(name: str, service: dict, repo: Path) -> str:
    """앱을 불러오지 않고 경로 설정 하나를 찾는다 — launchd > 이 셸 > .env (비밀은 찾지 않는다)."""
    for env in (service.get("EnvironmentVariables") or {}, os.environ):
        if env.get(name):
            return str(env[name])
    try:
        lines = (repo / ".env").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    values = [x.split("=", 1)[1].strip().strip("'\"") for x in lines if x.startswith(f"{name}=")]
    return values[-1] if values else ""


def copy_db(plist: Path, repo: Path) -> Path:
    """`rra db backup` 이 안 될 때 표준 라이브러리만으로 만드는 DB 사본(SQLite 온라인 백업).

    이름을 `rra-…` 로 하지 않는다: 그 이름은 다음 `rra db backup --keep` 이 벌 수에 넣어,
    DB 뿐인 이 사본 때문에 제안서 폴더까지 든 온전한 백업이 먼저 지워진다. 여기서는 아무것도
    지우지 않는다."""
    service = _service(plist)
    data = repo / (_setting("RRA_DATA_DIR", service, repo) or "data")
    db = Path(_setting("RRA_DB_PATH", service, repo) or "data/rra.sqlite")
    if not db.is_absolute():  # 앱과 같은 규칙 — 앞의 data/ 는 데이터 폴더다
        db = data.joinpath(*(db.parts[1:] if db.parts[0] == "data" else db.parts))
    if not db.is_file():
        raise Stop(f"DB 파일이 없습니다: {db}")
    folder = data / BACKUPS
    out = folder / f"dbonly-{datetime.now():%Y%m%d-%H%M%S}.sqlite"
    part = out.with_suffix(".part")
    old_mask = os.umask(0o077)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        folder.chmod(0o700)
        os.close(os.open(part, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        with (
            closing(
                sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True, timeout=30)
            ) as src,
            closing(sqlite3.connect(part)) as dst,
        ):
            src.backup(dst)
            result = [str(row[0]) for row in dst.execute("PRAGMA quick_check")]
        if result != ["ok"]:
            raise Stop("DB 사본이 온전하지 않습니다(quick_check).")
        part.rename(out)
    except (OSError, sqlite3.Error) as exc:
        raise Stop(f"DB 를 직접 복사하지 못했습니다: {exc}") from exc
    finally:
        os.umask(old_mask)
        for left in folder.glob(f"{part.name}*"):
            left.unlink()
    return out


# ── pending.md ────────────────────────────────────────────
def emptied(original: Path, now: Path) -> bool:
    """deploy.sh 가 `- ` 줄을 지운 것 말고는 손댄 것이 없는가."""
    lines = original.read_text(encoding="utf-8").splitlines()
    kept = "\n".join(x for x in lines if not x.startswith("- ")).rstrip("\n") + "\n"
    return now.read_text(encoding="utf-8") == kept


# ── config/ 대조 ──────────────────────────────────────────
def check_config(repo: Path, commit: str) -> None:
    """파일 내용을 견준다 — `git status` 는 skip-worktree 로 감춘 고침을 알리지 않는다."""
    want: dict[str, str] = {}
    for line in _git(repo, "ls-tree", "-r", commit, "--", "config").splitlines():
        meta, name = line.split("\t", 1)
        want[name] = meta.split()[2]
    if not want:
        raise Stop("그 버전에 config/ 가 없습니다.")
    names = [n for n in want if (repo / n).is_file()]
    hashes = _git(repo, "hash-object", "--stdin-paths", stdin="\n".join(names) + "\n").split()
    have = dict(zip(names, hashes, strict=True))
    wrong = sorted(n for n, sha in want.items() if have.get(n) != sha)
    extra = sorted(
        n
        for n in _git(repo, "ls-files", "-o", "--exclude-standard", "--", "config").splitlines()
        if Path(n).name not in _HARMLESS
    )
    if wrong or extra:
        raise Stop("config/ 가 그 버전과 다릅니다: " + ", ".join([*wrong, *extra][:10]))


# ── 뜨는지 시험 ───────────────────────────────────────────
def probe(plist: Path, repo: Path, code: Path, scratch: Path, commit: str) -> None:
    service = _service(plist)
    repo, code = repo.resolve(), code.resolve()
    env = _launch_env(service)
    env.update(
        RRA_DATA_DIR=str(scratch / "data"),
        RRA_DB_PATH=str(scratch / "data/rra.sqlite"),
        RRA_RUNS_DIR=str(scratch / "runs"),
        HF_HUB_OFFLINE="1",
    )
    if code != repo:  # 임시로 푼 코드 — 그 코드가 그 설정을 읽게
        env.update(RRA_CONFIG_DIR=str(code / "config"), PYTHONPATH=str(code / "src"))
    (scratch / "data").mkdir(parents=True, exist_ok=True)
    args = [str(a) for a in service.get("ProgramArguments") or []][1:]
    boot = [_python(repo), "-B", str(Path(__file__).resolve()), "_boot"]
    try:
        done = subprocess.run(  # noqa: S603
            [*boot, str(code), str(scratch), commit, *args],
            cwd=repo,  # .env 는 운영과 같은 것
            env=env,
            capture_output=True,
            text=True,
            timeout=PROBE_TIMEOUT_SEC,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise Stop(f"{PROBE_TIMEOUT_SEC}초 안에 조립되지 않았습니다.") from exc
    if done.returncode != 0:
        tail = [x for x in _redact(done.stderr, repo).splitlines() if x.strip()][-4:]
        raise Stop("그 버전의 앱이 그 설정으로 뜨지 않습니다:\n    " + "\n    ".join(tail))


def _redact(text: str, repo: Path) -> str:
    """오류 글에 `.env` 의 값이 섞여 나오지 않게(보안 D)."""
    try:
        lines = (repo / ".env").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return text
    values = {x.split("=", 1)[1].strip().strip("'\"") for x in lines if "=" in x}
    for value in sorted(values, key=len, reverse=True):
        if len(value) >= 4:
            text = text.replace(value, "***")
    return text


def _boot(code: Path, scratch: Path, commit: str, argv: list[str]) -> None:
    """자식 프로세스 — 그 버전의 `rra api` 를 포트를 열기 직전까지 돌리고 /healthz 를 묻는다."""
    import asyncio
    import inspect
    import socket

    def blocked(*_args: object, **_kwargs: object) -> None:
        raise OSError("시험 중에는 네트워크를 쓰지 않습니다")

    for name in ("connect", "connect_ex", "bind"):
        setattr(socket.socket, name, blocked)
    socket.getaddrinfo = blocked  # type: ignore[assignment]

    import uvicorn
    import yaml

    from rra import config_loader
    from rra.entrypoints import cli
    from rra.settings import load_settings

    if not Path(config_loader.__file__).resolve().is_relative_to(code / "src"):
        raise Stop(f"가상환경이 다른 폴더의 코드를 씁니다: {config_loader.__file__}")
    settings = load_settings()
    if Path(settings.config_dir).resolve() != code / "config":
        raise Stop(f"다른 설정 폴더를 읽습니다: {settings.config_dir}")
    outside = [
        key
        for key, path in config_loader.data_locations(settings).items()
        if not Path(path).resolve().is_relative_to(scratch.resolve())
    ]
    if outside:
        raise Stop("운영 자료를 건드리지 않고 시험할 수 없습니다: " + ", ".join(outside))

    for path in sorted((code / "config").rglob("*.yaml")):
        yaml.safe_load(path.read_text(encoding="utf-8"))
    for name, read in sorted(vars(config_loader).items()):  # 설정 하나씩 읽는 함수 전부
        if name.startswith("_") or not inspect.isfunction(read):
            continue
        if read.__module__ != config_loader.__name__:
            continue
        params = inspect.signature(read).parameters.values()
        needed = [p.name for p in params if p.default is p.empty and p.kind.name[:3] != "VAR"]
        if needed == ["settings"]:
            read(settings)

    # 기능별 설정(config/<기능>.yaml)은 앱을 조립할 때 읽힌다 — 실제 명령 그대로 부른다
    started: dict[str, object] = {}
    uvicorn.run = lambda app, **_kwargs: started.update(app=app)  # type: ignore[assignment]
    status = cli.main(argv)
    if status or "app" not in started:
        raise Stop(f"`rra {' '.join(argv)}` 가 끝까지 가지 않았습니다 (종료 코드 {status})")

    http_status, body = asyncio.run(_get(started["app"], "/healthz"))
    health = json.loads(body) if http_status == 200 else {}
    if health.get("status") != "ok":
        raise Stop(f"/healthz 가 정상이 아닙니다 (응답 {http_status})")
    got = (health.get("version") or {}).get("commit")
    if commit and got != commit:
        raise Stop(f"다른 버전이 떴습니다: {str(got)[:7]}")


async def _get(app: object, path: str) -> tuple[int, bytes]:
    sent: list[dict] = []

    async def receive() -> dict:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"127.0.0.1")],
        "client": ("127.0.0.1", 1),
        "server": ("127.0.0.1", 80),
    }
    await app(scope, receive, send)  # type: ignore[operator]
    return sent[0]["status"], b"".join(m.get("body", b"") for m in sent[1:])


def main(argv: list[str]) -> int:
    try:
        match argv:
            case ["previous", version_file, repo]:
                print(previous(Path(version_file), Path(repo)))
            case ["service", plist, repo]:
                check_service(Path(plist), Path(repo))
            case ["dbcopy", plist, repo]:
                print(copy_db(Path(plist), Path(repo)))
            case ["emptied", original, now]:
                return 0 if emptied(Path(original), Path(now)) else 1
            case ["config", repo, commit]:
                check_config(Path(repo), commit)
            case ["probe", plist, repo, code, scratch, *commit]:
                probe(Path(plist), Path(repo), Path(code), Path(scratch), "".join(commit))
            case ["_boot", code, scratch, commit, *args]:
                _boot(Path(code), Path(scratch), commit, args)
            case _:
                print(__doc__, file=sys.stderr)
                return 2
    except Stop as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
