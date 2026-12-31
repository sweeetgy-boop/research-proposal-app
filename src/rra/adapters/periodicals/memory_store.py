"""정기 보고서 보관함 — 메모리 (가짜 모드·시험). 파일 보관함과 같은 계약 시험을 지난다."""

from __future__ import annotations

import hashlib
import threading

from rra.application.ports.periodical_store import (
    PeriodicalConflict,
    PeriodicalNotFound,
    PeriodicalReadOnly,
)
from rra.domain.models.periodical import (
    FORMAT,
    Issue,
    IssueKind,
    PeriodicalJob,
    ScheduledTry,
)
from rra.domain.models.periodical_studies import StudyWork
from rra.domain.rules.periodical_flow import next_number
from rra.domain.rules.periodical_period import newest_first


class _Claim:
    def __init__(self, held: set[str], key: str):
        self._held, self._key = held, key
        self._mine = True

    def release(self) -> None:
        if self._mine:
            self._mine = False
            self._held.discard(self._key)


class MemoryPeriodicalStore:
    def __init__(self) -> None:
        self._issues: dict[str, Issue] = {}
        self._editions: dict[tuple[str, int], tuple[Issue, bytes]] = {}
        self._drafts: dict[tuple[str, int], Issue] = {}
        self._images: dict[tuple[str, str], bytes] = {}
        self._jobs: dict[str, PeriodicalJob] = {}
        self._works: dict[str, StudyWork] = {}
        self._numbers: dict[str, dict[int, str]] = {}
        self._held: set[str] = set()
        self._lock = threading.RLock()

    def ids(self) -> list[str]:
        return newest_first(self._issues)

    def get(self, issue_id: str) -> Issue:
        try:
            return self._issues[issue_id].model_copy(deep=True)
        except KeyError:
            raise PeriodicalNotFound("없는 호입니다.") from None

    def create(self, issue: Issue) -> tuple[Issue, bool]:
        with self._lock:
            new = issue.id not in self._issues
            if new:
                self._put(issue)
            return self.get(issue.id), new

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

    def _put(self, issue: Issue, **update: object) -> Issue:
        self._issues[issue.id] = issue.model_copy(update={**update, "format": FORMAT}, deep=True)
        return self.get(issue.id)

    def save(self, issue: Issue, *, base_version: int) -> Issue:
        with self._lock:
            self._current(issue.id, base_version)
            return self._put(issue, version=base_version + 1)

    def discard(self, issue_id: str, *, base_version: int) -> None:
        with self._lock:
            now = self._current(issue_id, base_version)
            if now.items or now.published or any(i == issue_id for i, _ in self._images):
                raise PeriodicalConflict("내용이 있는 호는 없앨 수 없습니다.")
            del self._issues[issue_id]
            self._jobs.pop(issue_id, None)
            self._works.pop(issue_id, None)

    def keep_draft(self, issue_id: str, *, base_version: int) -> None:
        with self._lock:
            self._drafts.setdefault((issue_id, base_version), self._current(issue_id, base_version))

    def draft(self, issue_id: str, version: int) -> Issue:
        try:
            return self._drafts[issue_id, version].model_copy(deep=True)
        except KeyError:
            raise PeriodicalNotFound("없는 초안입니다.") from None

    def fix(self, issue: Issue, pdf: bytes, *, base_version: int) -> Issue:
        with self._lock:
            now = self._current(issue.id, base_version)
            taken = self._numbers.get(issue.kind, {})
            if (
                issue.number is None
                or taken.get(issue.number) != issue.id
                or issue.edition != now.published + 1
            ):
                raise PeriodicalConflict("호수나 판이 어긋났습니다. 다시 확정해 주십시오.")
            fixed = self._put(
                issue, status="fixed", version=base_version + 1, published=issue.edition
            )
            self._editions[issue.id, issue.edition] = (fixed, pdf)
            return self.get(issue.id)

    def reserve_number(self, issue_id: str, kind: IssueKind) -> int:
        with self._lock:
            if self._writable(issue_id).kind != kind:
                raise PeriodicalConflict("호의 종류가 다릅니다.")
            taken = self._numbers.setdefault(kind, {})
            number = next_number(taken, issue_id)
            taken[number] = issue_id
            return number

    def _edition(self, issue_id: str, edition: int) -> tuple[Issue, bytes]:
        self.get(issue_id)
        try:
            return self._editions[issue_id, edition]
        except KeyError:
            raise PeriodicalNotFound("없는 판입니다.") from None

    def edition(self, issue_id: str, edition: int) -> Issue:
        return self._edition(issue_id, edition)[0].model_copy(deep=True)

    def pdf(self, issue_id: str, edition: int) -> bytes:
        return self._edition(issue_id, edition)[1]

    def put_image(self, issue_id: str, data: bytes) -> str:
        self._writable(issue_id)
        sha = hashlib.sha256(data).hexdigest()
        self._images[issue_id, sha] = data
        return sha

    def image(self, issue_id: str, sha: str) -> bytes:
        try:
            return self._images[issue_id, sha]
        except KeyError:
            raise PeriodicalNotFound("없는 그림입니다.") from None

    def job(self, issue_id: str) -> PeriodicalJob | None:
        return self._jobs.get(issue_id)

    def save_job(self, issue_id: str, job: PeriodicalJob) -> None:
        self._jobs[issue_id] = job.model_copy(deep=True)

    def work(self, issue_id: str) -> StudyWork:
        self.get(issue_id)
        return self._works.get(issue_id, StudyWork()).model_copy(deep=True)

    def save_work(self, issue_id: str, work: StudyWork) -> None:
        self._writable(issue_id)
        self._works[issue_id] = work.model_copy(deep=True)

    def claim(self, issue_id: str) -> _Claim | None:
        with self._lock:
            if issue_id in self._held:
                return None
            self._held.add(issue_id)
            return _Claim(self._held, issue_id)

    def alive(self, issue_id: str) -> bool:
        return issue_id in self._held


class MemoryPeriodicalSchedule:
    def __init__(self) -> None:
        self._tries: dict[str, ScheduledTry] = {}
        self._whys: dict[str, str] = {}
        self._watchers: set[str] = set()
        self._warned = ""
        self._held: set[str] = set()

    def hold(self) -> _Claim | None:
        if self._held:
            return None
        self._held.add("schedule")
        return _Claim(self._held, "schedule")

    def held(self) -> bool:
        return bool(self._held)

    def tries(self) -> list[ScheduledTry]:
        return list(self._tries.values())

    def begin(self, found: ScheduledTry) -> bool:
        return self._tries.setdefault(found.issue, found) is found

    def finish(self, found: ScheduledTry) -> None:
        self._tries[found.issue] = found

    def explain(self, issue: str, why: str) -> None:
        self._whys[issue] = why

    def whys(self) -> dict[str, str]:
        return dict(self._whys)

    def warned_on(self) -> str:
        return self._warned

    def warned(self, day: str) -> None:
        self._warned = day

    def watchers(self) -> list[str]:
        return sorted(self._watchers)

    def watch(self, owner: str, on: bool) -> None:
        (self._watchers.add if on else self._watchers.discard)(owner)
