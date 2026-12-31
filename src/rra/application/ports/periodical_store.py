"""정기 보고서의 보관함 포트 (ADR 0147).

- 동기 함수다. 큰 파일을 다루는 곳은 부르는 쪽이 `to_thread` 로 돌린다.
- 저장은 모두 `base_version` 을 받고, 어긋나면 `PeriodicalConflict`. 저장하면 `version` 이
  하나 는다.
- 호수는 보관함이 매긴다 — 두 프로세스가 함께 확정해도 겹치지 않는다. 한 번 매긴 호수는 그 호의
  것이다.
- 깨진 호는 `PeriodicalUnreadable`. 더 새 모양의 호(`format` 이 `FORMAT` 보다 큰 것)는 아는 칸만
  읽고, 저장하거나 호수를 매기거나 그림을 넣으면 `PeriodicalReadOnly`. 어느 쪽도 덮어쓰지
  않는다.
- 예외의 글에 이름·경로를 넣지 않는다.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from rra.application.ports.run_store import RunClaim
from rra.domain.models.periodical import Issue, IssueKind, PeriodicalJob
from rra.domain.models.periodical_studies import StudyWork


class PeriodicalNotFound(LookupError):
    """없는 호·판·그림."""


class PeriodicalConflict(Exception):
    """그사이 다른 저장이 있었다."""


class PeriodicalUnreadable(Exception):
    """파일이 깨졌거나 디스크 오류."""


class PeriodicalReadOnly(Exception):
    """더 새 버전의 앱이 저장한 호 — 고칠 수 없다."""

    def __init__(self) -> None:
        super().__init__("더 새 버전의 앱이 저장한 호라 고칠 수 없습니다.")


@runtime_checkable
class PeriodicalStorePort(Protocol):
    def ids(self) -> list[str]:
        """있는 호의 번호 — 기간이 새것부터. 깨진 호도 들어 있다."""
        ...

    def get(self, issue_id: str) -> Issue: ...

    def create(self, issue: Issue) -> tuple[Issue, bool]:
        """(저장된 호, 새로 만들었는가). 같은 번호가 있으면 있는 것을 그대로 돌려준다."""
        ...

    def discard(self, issue_id: str, *, base_version: int) -> None:
        """자료가 없어 만들지 않기로 한 빈 호를 없앤다. 그사이 고쳤거나 확정본·그림이 있으면
        `PeriodicalConflict`."""
        ...

    def save(self, issue: Issue, *, base_version: int) -> Issue: ...

    def keep_draft(self, issue_id: str, *, base_version: int) -> None:
        """지금 초안을 그 버전의 이름으로 따로 남긴다 — 통째로 바꾸기 전에. 이미 있으면 그대로."""
        ...

    def draft(self, issue_id: str, version: int) -> Issue:
        """남겨 둔 초안. 없으면 `PeriodicalNotFound`."""
        ...

    def fix(self, issue: Issue, pdf: bytes, *, base_version: int) -> Issue:
        """호수를 매기고(이미 있으면 그대로) 그 판의 확정본과 PDF 를 남긴 뒤 `fixed` 로 저장한다.
        중간에 죽으면 확정되지 않은 것으로 보인다. PDF 에 호수가 찍히므로 부르는 쪽은 먼저
        `reserve_number` 로 받은 호수를 `issue.number` 에 넣고 찍는다."""
        ...

    def reserve_number(self, issue_id: str, kind: IssueKind) -> int:
        """이 호의 호수. 처음이면 종류마다 이어지는 다음 번호를 잡아 둔다. 같은 호가 다시 물으면
        같은 번호다."""
        ...

    def edition(self, issue_id: str, edition: int) -> Issue:
        """확정본 — `issue.published` 를 넘는 판은 없는 것이다."""
        ...

    def pdf(self, issue_id: str, edition: int) -> bytes: ...

    def put_image(self, issue_id: str, data: bytes) -> str:
        """sha256 이름으로 넣는다. 같은 그림이 있으면 그대로."""
        ...

    def image(self, issue_id: str, sha: str) -> bytes: ...

    def job(self, issue_id: str) -> PeriodicalJob | None: ...

    def save_job(self, issue_id: str, job: PeriodicalJob) -> None: ...

    def work(self, issue_id: str) -> StudyWork:
        """연구 후보를 두는 작업 자리. 없으면 빈 것."""
        ...

    def save_work(self, issue_id: str, work: StudyWork) -> None:
        """부르는 쪽이 `claim` 을 쥐고 있어야 한다."""
        ...

    def claim(self, issue_id: str) -> RunClaim | None:
        """그 호에서 도는 일은 하나. None 이면 다른 프로세스를 포함해 누군가 하고 있다. 잡은 쪽이
        죽으면 저절로 풀린다."""
        ...

    def alive(self, issue_id: str) -> bool: ...
