"""정기 보고서 보관함 — 파일 (ADR 0147).

    <root>/numbers.json                 {"weekly": {"1": "weekly-20270104"}, "monthly": {}}
    <root>/<호>/issue.json              지금 고치는 것
    <root>/<호>/versions/v<판>.json·pdf  확정본 — issue.published 를 넘는 판은 끝나지 못한 것이다
    <root>/<호>/drafts/v<버전>.json      통째로 바꾸기 전의 초안 (`rra periodicals put`)
    <root>/<호>/covers/<sha256>.jpg
    <root>/<호>/job.json · .job.lock     뒤에서 도는 일 (연구 후보의 일은 study_job.json)
    <root>/<호>/studies.json            연구 칸·시사점의 후보 (담당자만 본다)
    <root>/schedule.json · watchers.json 예약 실행의 기록, 알림을 켠 사람
    <root>/schedule_warned.json          기록을 읽지 못한다고 마지막으로 알린 날

폴더 700·파일 600. 읽고 고쳐 쓰는 일은 `<root>/.lock` 안에서 한다 — 다른 프로세스와도 겹치지 않는다.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from rra.adapters.runs._fs import FILE_MODE, ensure_dir, read_json, write_bytes, write_json
from rra.adapters.runs.locks import FileLockClaim, is_locked, try_lock
from rra.application.ports.periodical_store import (
    PeriodicalConflict,
    PeriodicalNotFound,
    PeriodicalReadOnly,
    PeriodicalUnreadable,
)
from rra.domain.models.periodical import (
    FORMAT,
    ISSUE_ID,
    OLD_JOBS,
    Issue,
    IssueKind,
    PeriodicalJob,
    ScheduledTry,
)
from rra.domain.models.periodical_studies import StudyWork
from rra.domain.rules.periodical_flow import next_number
from rra.domain.rules.periodical_period import newest_first

STUDY_JOB = "study_job.json"  # 앞 버전의 앱이 모르는 일
BROKEN = "보고서 파일을 읽거나 쓰지 못했습니다. 관리자에게 알려 주십시오."


@contextlib.contextmanager
def _disk() -> Iterator[None]:
    """디스크 오류의 글에는 경로가 들어 있다 — 정해진 말로 바꾼다."""
    try:
        yield
    except OSError:
        raise PeriodicalUnreadable(BROKEN) from None


def _loaded[M: BaseModel](model: type[M], data: Any) -> M:
    """더 새 모양이면 아는 칸만 읽는다."""
    try:
        newer = isinstance(data, dict) and int(data.get("format", 1)) > FORMAT
        return model.model_validate(data, extra="ignore" if newer else None)
    except (ValidationError, TypeError, ValueError):
        raise PeriodicalUnreadable(BROKEN) from None  # 검증 오류의 글에는 내용이 들어 있다


def _dump(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json")


class _Root:
    def __init__(self, root: Path):
        self.root = Path(root)

    def __repr__(self) -> str:
        return f"{type(self).__name__}()"

    @contextlib.contextmanager
    def _locked(self) -> Iterator[None]:
        with _disk():
            ensure_dir(self.root)
            fd = os.open(self.root / ".lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, FILE_MODE)
        try:
            with _disk():
                fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def _json(self, path: Path, missing: Any = None) -> Any:
        """없으면 `missing`."""
        with _disk():
            try:
                return read_json(path)
            except FileNotFoundError:
                return missing
            except ValueError:
                raise PeriodicalUnreadable(BROKEN) from None

    def _write(self, path: Path, data: Any) -> None:
        with _disk():
            ensure_dir(self.root)
            ensure_dir(path.parent)
            write_json(path, data)


class FilePeriodicalStore(_Root):
    """PeriodicalStorePort 구현."""

    def _dir(self, issue_id: str) -> Path:
        if not re.fullmatch(ISSUE_ID, issue_id):
            raise PeriodicalNotFound("없는 호입니다.")
        return self.root / issue_id

    def ids(self) -> list[str]:
        with _disk():
            if not self.root.exists():
                return []
            found = [
                p.name
                for p in self.root.iterdir()
                if re.fullmatch(ISSUE_ID, p.name) and (p / "issue.json").exists()
            ]
        return newest_first(found)

    def get(self, issue_id: str) -> Issue:
        return self._issue(issue_id, self._dir(issue_id) / "issue.json")

    def _issue(self, issue_id: str, path: Path) -> Issue:
        data = self._json(path)
        if data is None:
            raise PeriodicalNotFound("없는 호입니다.")
        issue = _loaded(Issue, data)
        if issue.id != issue_id:
            raise PeriodicalUnreadable(BROKEN)
        return issue

    def create(self, issue: Issue) -> tuple[Issue, bool]:
        with self._locked():
            path = self._dir(issue.id) / "issue.json"
            with contextlib.suppress(PeriodicalNotFound):
                return self._issue(issue.id, path), False
            made = issue.model_copy(update={"format": FORMAT})
            self._write(path, _dump(made))
            return made, True

    def _writable(self, issue_id: str) -> Issue:
        now = self.get(issue_id)
        if now.format > FORMAT:
            raise PeriodicalReadOnly
        return now

    def _current(self, issue_id: str, base_version: int) -> Issue:
        now = self._writable(issue_id)
        if now.version != base_version:
            raise PeriodicalConflict("그사이 다른 곳에서 고쳤습니다. 화면을 새로 고쳐 주십시오.")
        return now

    def save(self, issue: Issue, *, base_version: int) -> Issue:
        with self._locked():
            self._current(issue.id, base_version)
            saved = issue.model_copy(update={"version": base_version + 1, "format": FORMAT})
            self._write(self._dir(issue.id) / "issue.json", _dump(saved))
            return saved

    def discard(self, issue_id: str, *, base_version: int) -> None:
        with self._locked():
            now, folder = self._current(issue_id, base_version), self._dir(issue_id)
            with _disk():
                if (
                    now.items
                    or now.published
                    or any((folder / name).exists() for name in ("versions", "covers"))
                ):
                    raise PeriodicalConflict("내용이 있는 호는 없앨 수 없습니다.")
                (folder / "issue.json").unlink()
                for name in ("job.json", STUDY_JOB, "studies.json", "trail.json"):
                    (folder / name).unlink(missing_ok=True)

    def _draft_file(self, issue_id: str, version: int) -> Path:
        return self._dir(issue_id) / "drafts" / f"v{version}.json"

    def keep_draft(self, issue_id: str, *, base_version: int) -> None:
        with self._locked():
            now, path = (
                self._current(issue_id, base_version),
                self._draft_file(issue_id, base_version),
            )
            if self._json(path) is None:
                self._write(path, _dump(now))

    def draft(self, issue_id: str, version: int) -> Issue:
        return self._issue(issue_id, self._draft_file(issue_id, version))

    def fix(self, issue: Issue, pdf: bytes, *, base_version: int) -> Issue:
        with self._locked():
            now = self._current(issue.id, base_version)
            if (
                issue.number is None
                or self._numbers(issue.kind).get(issue.number) != issue.id
                or issue.edition != now.published + 1
            ):
                raise PeriodicalConflict("호수나 판이 어긋났습니다. 다시 확정해 주십시오.")
            fixed = issue.model_copy(
                update={
                    "format": FORMAT,
                    "status": "fixed",
                    "version": base_version + 1,
                    "published": issue.edition,
                }
            )
            folder = self._dir(issue.id)
            with _disk():
                ensure_dir(folder / "versions")
                write_bytes(folder / "versions" / f"v{issue.edition}.pdf", pdf)
            self._write(folder / "versions" / f"v{issue.edition}.json", _dump(fixed))
            self._write(folder / "issue.json", _dump(fixed))
            return fixed

    # ── 호수 ─────────────────────────────────────────────
    def _numbers(self, kind: IssueKind) -> dict[int, str]:
        """장부와 호에 적힌 호수를 함께 본다 — 장부가 없어져도 같은 번호를 다시 매기지 않는다."""
        data = self._json(self.root / "numbers.json") or {}
        try:
            taken = {int(n): str(i) for n, i in data.get(kind, {}).items()}
        except (AttributeError, TypeError, ValueError):
            raise PeriodicalUnreadable(BROKEN) from None
        for issue_id in self.ids():
            if not issue_id.startswith(f"{kind}-") or issue_id in taken.values():
                continue
            number = self.get(issue_id).number  # 읽지 못하면 매기지 않는다
            if number is not None:
                if number in taken:
                    raise PeriodicalUnreadable(BROKEN)
                taken[number] = issue_id
        return taken

    def reserve_number(self, issue_id: str, kind: IssueKind) -> int:
        with self._locked():
            if self._writable(issue_id).kind != kind:
                raise PeriodicalConflict("호의 종류가 다릅니다.")
            taken = self._numbers(kind)
            number = next_number(taken, issue_id)
            if taken.get(number) != issue_id:
                taken[number] = issue_id
                data = self._json(self.root / "numbers.json") or {}
                data[kind] = {str(n): i for n, i in sorted(taken.items())}
                self._write(self.root / "numbers.json", data)
            return number

    # ── 확정본 ───────────────────────────────────────────
    def _edition_file(self, issue_id: str, edition: int, suffix: str) -> Path:
        if not 1 <= edition <= self.get(issue_id).published:
            raise PeriodicalNotFound("없는 판입니다.")
        return self._dir(issue_id) / "versions" / f"v{edition}.{suffix}"

    def edition(self, issue_id: str, edition: int) -> Issue:
        return self._issue(issue_id, self._edition_file(issue_id, edition, "json"))

    def pdf(self, issue_id: str, edition: int) -> bytes:
        return self._bytes(self._edition_file(issue_id, edition, "pdf"))

    def _bytes(self, path: Path) -> bytes:
        with _disk():
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
            except FileNotFoundError:
                raise PeriodicalNotFound("없는 파일입니다.") from None
            with os.fdopen(fd, "rb") as f:
                return f.read()

    # ── 그림 ─────────────────────────────────────────────
    def put_image(self, issue_id: str, data: bytes) -> str:
        self._writable(issue_id)
        sha = hashlib.sha256(data).hexdigest()
        path = self._dir(issue_id) / "covers" / f"{sha}.jpg"
        with _disk():
            ensure_dir(path.parent)
            if not path.exists():
                write_bytes(path, data)
        return sha

    def image(self, issue_id: str, sha: str) -> bytes:
        if len(sha) != 64 or not set(sha) <= set("0123456789abcdef"):
            raise PeriodicalNotFound("없는 그림입니다.")
        return self._bytes(self._dir(issue_id) / "covers" / f"{sha}.jpg")

    # ── 뒤에서 도는 일 ────────────────────────────────────
    def job(self, issue_id: str) -> PeriodicalJob | None:
        folder = self._dir(issue_id)
        data = self._json(folder / STUDY_JOB) or self._json(folder / "job.json")
        return None if data is None else _loaded(PeriodicalJob, data)

    def save_job(self, issue_id: str, job: PeriodicalJob) -> None:
        folder = self._dir(issue_id)
        old = job.kind in OLD_JOBS
        self._write(folder / ("job.json" if old else STUDY_JOB), _dump(job))
        if old:  # 남아 있는 동안은 그것이 가장 새 일이다
            with _disk():
                (folder / STUDY_JOB).unlink(missing_ok=True)

    def work(self, issue_id: str) -> StudyWork:
        self.get(issue_id)
        data = self._json(self._dir(issue_id) / "studies.json")
        return StudyWork() if data is None else _loaded(StudyWork, data)

    def save_work(self, issue_id: str, work: StudyWork) -> None:
        self._writable(issue_id)
        self._write(self._dir(issue_id) / "studies.json", _dump(work))

    def claim(self, issue_id: str) -> FileLockClaim | None:
        with _disk():
            fd = try_lock(self._dir(issue_id) / ".job.lock")
        return None if fd is None else FileLockClaim(fd)

    def alive(self, issue_id: str) -> bool:
        with _disk():
            return is_locked(self._dir(issue_id) / ".job.lock")


def working_issues(root: Path) -> list[str]:
    """지금 뒤에서 일이 도는 호."""
    store = FilePeriodicalStore(root)
    return [i for i in store.ids() if store.alive(i)]


def active_issues(root: Path) -> list[str]:
    """지금 뒤에서 일이 도는 호 — 배포가 재시작하기 전에 본다. 예약 실행은 걸음 사이에 잡은 호가
    없을 때도 하나로 센다."""
    running = working_issues(root)
    return running or (["schedule"] if FilePeriodicalSchedule(root).held() else [])


class FilePeriodicalSchedule(_Root):
    """PeriodicalSchedulePort 구현."""

    def _change(self, name: str, key: str, change: Callable[[dict], bool]) -> bool:
        with self._locked():
            data = self._part(name, key)
            done = change(data)
            if done:
                self._write(self.root / name, {"format": 1, key: data})
            return done

    def _part(self, name: str, key: str) -> dict:
        data = self._json(self.root / name, {key: {}})  # 파일은 있는데 null 이면 깨진 것이다
        if not isinstance(data, dict) or not isinstance(data.get(key), dict):
            raise PeriodicalUnreadable(BROKEN)
        return data[key]

    def hold(self) -> FileLockClaim | None:
        with _disk():
            ensure_dir(self.root)
            fd = try_lock(self.root / ".schedule.lock")
        return None if fd is None else FileLockClaim(fd)

    def held(self) -> bool:
        with _disk():
            return is_locked(self.root / ".schedule.lock")

    def tries(self) -> list[ScheduledTry]:
        rows = self._part("schedule.json", "tries")
        return [_loaded(ScheduledTry, row) for row in rows.values()]

    def begin(self, found: ScheduledTry) -> bool:
        def add(rows: dict) -> bool:
            if found.issue in rows:
                return False
            rows[found.issue] = json.loads(found.model_dump_json())
            return True

        return self._change("schedule.json", "tries", add)

    def finish(self, found: ScheduledTry) -> None:
        def put(rows: dict) -> bool:
            rows[found.issue] = json.loads(found.model_dump_json())
            return True

        self._change("schedule.json", "tries", put)

    def explain(self, issue: str, why: str) -> None:
        def put(rows: dict) -> bool:
            rows[issue] = why
            return True

        self._change("schedule_whys.json", "whys", put)

    def whys(self) -> dict[str, str]:
        try:
            rows = self._part("schedule_whys.json", "whys")
        except PeriodicalUnreadable:
            return {}
        return {str(k): v for k, v in rows.items() if isinstance(v, str)}

    def warned_on(self) -> str:
        try:
            data = self._json(self.root / "schedule_warned.json")
        except PeriodicalUnreadable:
            return ""
        return str(data.get("day", "")) if isinstance(data, dict) else ""

    def warned(self, day: str) -> None:
        self._write(self.root / "schedule_warned.json", {"format": 1, "day": day})

    def watchers(self) -> list[str]:
        return sorted(self._part("watchers.json", "owners"))

    def watch(self, owner: str, on: bool) -> None:
        def put(rows: dict) -> bool:
            if on == (owner in rows):
                return False
            if on:
                rows[owner] = True
            else:
                del rows[owner]
            return True

        self._change("watchers.json", "owners", put)
