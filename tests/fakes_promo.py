"""연구과제 홍보문 시험용 가짜 (ADR 0106 덧붙임) — 과제 폴더·한글 파일·다른 기능 상태.

공용 `tests/fakes.py` 에 넣지 않는다(다른 기능과 부딪히지 않게). 자료는 모두 지어낸 것이다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from rra.application.ports import DocNotFound, ProjectNotFound
from rra.domain.models.project import DocLink, Project
from rra.domain.models.promo import PromoFile

NOW = "2026-12-20T00:30:00+00:00"


@dataclass
class Doc:
    id: str
    user: str
    kind: str
    title: str
    project_id: str | None
    content: dict
    meta: dict = field(default_factory=dict)
    version: int = 1
    created_at: str = NOW
    updated_at: str = NOW
    form_id: str | None = None


@dataclass
class Saved:
    doc: Doc
    saved: bool


class FakeProjects:
    """ProjectManager 가운데 홍보문이 쓰는 것 — 과제·작업 문서(동기)."""

    def __init__(self):
        self.docs: dict[str, Doc] = {}
        self.projects: dict[str, Project] = {}
        self._tick = 0

    def _stamp(self) -> str:
        self._tick += 1
        return f"2026-12-20T00:{self._tick:02d}:00+00:00"

    def add_project(
        self,
        user: str,
        pid: str,
        title: str = "지어낸 배수 점검 과제",
        *,
        started_on: date | None = None,
        due_on: date | None = None,
        runs: tuple[str, ...] = (),
    ) -> Project:
        project = Project(
            id=pid,
            user=user,
            title=title,
            started_on=started_on,
            due_on=due_on,
            documents=[DocLink(doc_id=r, kind="proposal", source="run") for r in runs],
        )
        self.projects[pid] = project
        return project

    def get_project(self, user: str, project_id: str) -> Project:
        found = self.projects.get(project_id)
        if found is None or found.user != user:
            raise ProjectNotFound(project_id)
        links = [
            DocLink(doc_id=d.id, kind=d.kind)
            for d in self.docs.values()
            if d.project_id == project_id
        ]
        return found.model_copy(update={"documents": [*found.documents, *links]})

    def create_doc(
        self, user, *, kind, title="", project_id=None, content=None, meta=None, form_id=None, **_
    ):
        doc = Doc(
            f"d-{len(self.docs):012d}",
            user,
            kind,
            title,
            project_id,
            dict(content or {}),
            dict(meta or {}),
            form_id=form_id,
        )
        doc.updated_at = self._stamp()
        self.docs[doc.id] = doc
        return doc

    def get_doc(self, user, doc_id):
        doc = self.docs.get(doc_id)
        if doc is None or doc.user != user:
            raise DocNotFound(doc_id)
        return doc

    def save_doc(self, user, doc_id, *, base_version, content=None, meta=None, **_):
        doc = self.docs.get(doc_id)
        if doc is None or doc.user != user:
            raise DocNotFound(doc_id)
        assert base_version == doc.version
        if content is not None:
            doc.content = dict(content)
        if meta is not None:
            doc.meta = dict(meta)
        doc.version += 1
        doc.updated_at = self._stamp()
        return Saved(doc, True)

    def list_docs(self, user, *, kind=None, project_id=None):
        return [
            d
            for d in self.docs.values()
            if d.user == user
            and (kind is None or d.kind == kind)
            and (project_id is None or d.project_id == project_id)
        ]


class FakePromoRenderer:
    """PromoRendererPort 가짜 — 받은 글을 기억하고 첫 줄들을 바이트로."""

    def __init__(self):
        self.calls: list[PromoFile] = []

    def render(self, doc: PromoFile) -> bytes:
        self.calls.append(doc)
        return "\n".join(doc.lines).encode()


class FakePatents:
    """특허 문서 기능의 상태(E1 인터페이스 — `patent_filing(owner, project_id)`)."""

    def __init__(self, has_docs: bool = False, filed: bool = False, *, boom: bool = False):
        self.has_docs, self.filed, self.boom = has_docs, filed, boom
        self.calls: list[tuple[str, str]] = []

    def patent_filing(self, owner: str, project_id: str) -> tuple[bool, bool]:
        self.calls.append((owner, project_id))
        if self.boom:
            raise RuntimeError("읽지 못함")
        return self.has_docs, self.filed


class FakeOutcomes:
    """예상 성과 기능의 상태(E1 인터페이스 — `chose_patent(owner, project_id)`)."""

    def __init__(self, chose: bool = False, *, boom: bool = False):
        self.chose, self.boom = chose, boom

    def chose_patent(self, owner: str, project_id: str) -> bool:
        if self.boom:
            raise RuntimeError("읽지 못함")
        return self.chose


@dataclass
class FakeParsed:
    values: dict[str, Any]
    title: str = "지어낸 제안서"
    version: int = 1


class FakeProposalValues:
    """ProposalValues 가짜 — {run_id: 값}. 없는 것은 ProposalNotReady."""

    def __init__(self, by_run: dict[str, dict[str, Any]] | None = None):
        self.by_run = dict(by_run or {})

    async def __call__(self, owner: str, run_id: str):
        from rra.application.usecases.proposal_values import ProposalNotReady

        if run_id not in self.by_run:
            raise ProposalNotReady(run_id)
        return FakeParsed(values=self.by_run[run_id])


# 지어낸 연구계획서·제안서·보고서 값 (서식 key)
PLAN_VALUES: dict[str, Any] = {
    "project_title": "지어낸 선로 배수 영상 판독 연구",
    "importance_economic": ["배수 불량을 늦게 찾으면 노반 보수 비용이 늘어난다."],
    "importance_technical": ["사람이 영상을 하나씩 보는 점검은 시간이 오래 걸린다."],
    "final_goal": [
        "선로 배수로 막힘을 영상으로 자동 판독하는 기술을 만든다. 판독 정확도 90%를 목표로 한다."
    ],
    "yearly_goals": [
        {
            "year": "1차년도",
            "goal": "판독 기준 마련",
            "content": "LiDAR 점군 정합으로 배수로 경계를 분할한다",
            "scope": "시험 구간 12곳",
        }
    ],
    "period": "2027. 1. 1. ~ 2027. 12. 31. (12개월)",
    "effect_economic": ["배수 불량 구간을 빨리 찾아 보수 비용을 줄일 수 있다."],
    "effect_technical": ["점검 차량 영상을 판독에 쓸 수 있다."],
    "differentiation": ["CNN 기반 영상 분할 알고리즘을 쓴다."],
    "staff": [{"role": "책임", "name": "홍길동"}],
}
PROPOSAL_VALUES: dict[str, Any] = {
    "title": "지어낸 선로 배수 판독 제안",
    "tech_importance": ["배수로 점검을 사람이 하고 있어 시간이 오래 걸린다."],
    "objective": ["선로 배수로 막힘을 영상으로 판독하는 방법을 만든다."],
    "method": ["딥러닝 분할 모델로 배수로 경계를 찾는다."],
    "expected_management": ["점검 시간을 줄일 수 있다."],
    "expected_technology": ["영상 판독 기술을 확보할 수 있다."],
    "expected_standing": ["철도 시설 점검 방식을 알릴 수 있다."],
    "utilization": ["시설 점검 부서에서 쓴다."],
    "proposer_name": "김영희",
}
REPORT_VALUES: dict[str, Any] = {
    "project_title": "지어낸 선로 배수 영상 판독 연구",
    "background": ["사람이 영상을 하나씩 보는 점검은 시간이 오래 걸린다."],
    "goal": ["선로 배수로 막힘을 영상으로 자동 판독한다."],
    "main_content": ["LiDAR 점군 정합으로 배수로 경계를 분할하였다."],
    "results": ["시험 구간 12곳에서 판독 결과를 사람의 점검 결과와 견주었다."],
    "lead": "홍길동",
}


class CopyPlanLLM:
    """시험 대역 — 프롬프트의 과제 문서 구획("[연구계획서 · 칸] 글" 줄)의 문장을 **그대로 옮겨**
    보도자료를
    쓴다(시작 단계 문장 기준이 계획서의 목표·필요성을 남기는지 보려는 것). 제목은 고정 글, 부제는
    최종목표
    칸의 첫 문장. 기간 칸은 옮기지 않는다."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def complete(self, prompt, *, system=None, max_tokens=None, json_mode=False) -> str:
        import json
        import re

        self.calls.append(prompt)
        block = re.search(r'<doc basis="[a-z]+">\n(.*?)\n</doc>', prompt or "", re.S)
        body: list[str] = []
        subtitle = ""
        for line in (block.group(1) if block else "").splitlines():
            m = re.match(r"^\[[^·\]]*·\s*([^\]]*)\]\s*(.+)$", line.strip())
            if not m or m.group(1).startswith("연구기간"):
                continue
            parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", m.group(2)) if p.strip()]
            if m.group(1) == "최종목표" and parts and not subtitle:
                subtitle = parts[0].rstrip(".")
            body.extend(parts)
        return json.dumps(
            {"press": {"title": "연구과제 착수 소개", "subtitle": subtitle, "body": body}},
            ensure_ascii=False,
        )
