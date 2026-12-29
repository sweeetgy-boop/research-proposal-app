"""[특허 출원 완료] 표시 서비스 (E1, ADR 0104 덧붙임) — 가짜 저장소·가짜 과제 폴더.

켜기·끄기·다시 켜기(날짜), 같은 요청 두 번, 지운 뒤 같은 id 로 다시 생긴 과제, 깨진 파일, 남의 과제,
`patent_filing(owner, project_id)` 은 예외 없이 (특허 문서 있음, 출원 완료). 자료는 지어낸 것.
"""

from __future__ import annotations

from datetime import date

import pytest

from rra.adapters import system
from rra.adapters.fake.patents import MemoryPatentFilingStore
from rra.adapters.patents import FilePatentFilingStore
from rra.application.ports import ProjectNotFound
from rra.application.ports.patent_filing_store import FilingStoreUnreadable
from rra.application.services.patent_filing import PatentFiling
from rra.application.usecases.patents import PatentDesk
from rra.domain.models.project import DocLink, Project

OWNER, OTHER = "staff-aaaaaaaaaaaa", "staff-bbbbbbbbbbbb"
PID = "p-aaaaaaaaaaaa"


def project(*kinds: str, created: str = "2026-12-01T00:00:00+00:00", user: str = OWNER) -> Project:
    docs = [DocLink(doc_id=f"d-{i:012d}", kind=k) for i, k in enumerate(kinds)]
    return Project(id=PID, user=user, title="지어낸 과제", created_at=created, documents=docs)


class FakeProjects:
    def __init__(self) -> None:
        self.items: dict[tuple[str, str], Project] = {}
        self.broken = False

    def add(self, p: Project) -> Project:
        self.items[(p.user, p.id)] = p
        return p

    def get_project(self, user: str, project_id: str) -> Project:
        if self.broken:
            raise OSError("디스크")
        try:
            return self.items[(user, project_id)]
        except KeyError:
            raise ProjectNotFound(project_id) from None


class Clock:
    def __init__(self) -> None:
        self.day = date(2026, 12, 21)

    def __call__(self) -> date:
        return self.day


@pytest.fixture
def parts():
    projects, clock = FakeProjects(), Clock()
    return PatentFiling(MemoryPatentFilingStore(), projects, today=clock), projects, clock


def test_on_off_on_again_records_only_the_day_it_was_turned_on(parts):
    filing, projects, clock = parts
    p = projects.add(project("prior_art"))
    assert filing.patent_filing(OWNER, PID) == (True, False)
    st = filing.set(OWNER, p, filed=True)
    assert (st.has_patent_docs, st.filed, st.filed_on) == (True, True, date(2026, 12, 21))
    assert filing.patent_filing(OWNER, PID) == (True, True)
    assert filing.field(OWNER, p) == {"filed": True, "filed_on": "2026-12-21"}

    clock.day = date(2026, 12, 23)
    assert filing.set(OWNER, p, filed=True).filed_on == date(2026, 12, 21)  # 다시 보내도 그 날짜

    st = filing.set(OWNER, p, filed=False)
    assert (st.filed, st.filed_on) == (False, None)
    assert filing.patent_filing(OWNER, PID) == (True, False)
    assert filing.set(OWNER, p, filed=False).filed is False  # 꺼진 것을 또 꺼도 된다

    clock.day = date(2026, 12, 24)
    assert filing.set(OWNER, p, filed=True).filed_on == date(2026, 12, 24)  # 다시 켠 날


def test_projects_without_patent_docs_can_be_marked(parts):
    filing, projects, _ = parts
    p = projects.add(project("proposal", "research_plan"))
    assert filing.patent_filing(OWNER, PID) == (False, False)
    filing.set(OWNER, p, filed=True)
    assert filing.patent_filing(OWNER, PID) == (False, True)


@pytest.mark.parametrize("kind", ["prior_art", "invention_disclosure", "patent_spec"])
def test_each_patent_doc_kind_counts(parts, kind):
    filing, projects, _ = parts
    projects.add(project("proposal", kind))
    assert filing.patent_filing(OWNER, PID) == (True, False)


def test_a_recreated_project_with_the_same_id_does_not_inherit_the_mark(parts):
    filing, projects, _ = parts
    old = projects.add(project("prior_art"))
    filing.set(OWNER, old, filed=True)
    new = projects.add(project("prior_art", created="2026-12-20T00:00:00+00:00"))
    assert filing.patent_filing(OWNER, PID) == (True, False)
    assert filing.status(OWNER, new).filed is False
    assert filing.set(OWNER, new, filed=True).filed is True  # 새 표시로 바뀐다


def test_other_owner_and_missing_project(parts):
    filing, projects, _ = parts
    filing.set(OWNER, projects.add(project("prior_art")), filed=True)
    assert filing.patent_filing(OTHER, PID) == (False, False)  # 남의 과제 — 없는 것과 같다
    assert filing.patent_filing(OWNER, "p-zzzzzzzzzzzz") == (False, False)
    assert filing.patent_filing("", PID) == (False, False)
    assert filing.patent_filing(OWNER, "") == (False, False)
    projects.broken = True
    assert filing.patent_filing(OWNER, PID) == (True, False)  # 읽지 못하면 주의 쪽, 예외 없음


def test_corrupt_mark_file_never_raises_from_the_service_function(tmp_path):
    projects = FakeProjects()
    root = tmp_path / "filing"
    filing = PatentFiling(FilePatentFilingStore(root), projects, today=lambda: date(2026, 12, 21))
    p = projects.add(project("patent_spec"))
    (root / OWNER).mkdir(parents=True)
    (root / OWNER / f"{PID}.json").write_text("{깨짐", encoding="utf-8")
    assert filing.patent_filing(OWNER, PID) == (True, False)  # 주의를 띄우는 쪽으로
    with pytest.raises(FilingStoreUnreadable):
        filing.status(OWNER, p)
    with pytest.raises(FilingStoreUnreadable):
        filing.set(OWNER, p, filed=True)  # 깨진 파일 위에 쓰지 않는다
    with pytest.raises(FilingStoreUnreadable):
        filing.field(OWNER, p)


def test_patent_desk_hands_over_and_never_raises():
    desk = PatentDesk.__new__(PatentDesk)
    desk.filing = None
    assert desk.patent_filing(OWNER, PID) == (False, False)

    class Boom:
        def patent_filing(self, owner, project_id):
            raise RuntimeError("x")

    desk.filing = Boom()
    assert desk.patent_filing(OWNER, PID) == (False, False)

    projects = FakeProjects()
    projects.add(project("prior_art"))
    desk.filing = PatentFiling(MemoryPatentFilingStore(), projects, today=system.today)
    assert desk.patent_filing(OWNER, PID) == (True, False)
