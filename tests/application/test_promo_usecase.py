"""성과 홍보문 유스케이스 (ADR 0106) — 가짜 저장소·가짜 AI 로 세 갈래 전 과정, AI 실패, 고를 수 없는
요약문을 id 로 직접 보내면 거절, 공용 계정 범위, 다시 만들기·사람 편집·한글 파일 값.
자료는 모두 지어낸 것이다."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date

import pytest

from rra.application.services.scoped_repository import PublicOnlyRepository
from rra.application.usecases.argon_first import ArgonFirst
from rra.application.usecases.promo import PromoAiFailed, PromoDesk
from rra.domain.models import Chunk, Document, Principal
from rra.domain.models.promo import PromoSettings
from rra.domain.rules import promo as rules
from tests.fakes import FakeFormRenderer, FakeLLM, InMemoryRepository

TODAY = date(2026, 12, 19)
OWNER = "staff-0123456789ab"
GUEST_OWNER = "guest-visitor"
STAFF = Principal(kind="staff", id="staff:0123456789ab")
GUEST = Principal(kind="guest", id="guest:visitor")
NOW = "2026-12-20T00:30:00+00:00"
BODY = (
    "[공개 요약] 기본과제 · 연구책임자 홍길동 · 연구기간 2023.01~2024.06\n"
    "■ 연구목표\n선로 배수로 막힘을 영상으로 자동 판독하는 방법을 개발하였다.\n"
    "■ 연구내용\n시험 구간 12곳에서 판독 결과를 사람의 점검 결과와 견주었다."
)


def _summary(doc_id: str, title: str, **kw) -> Document:
    raw = {"origin": "own_docs", "disclosed": True, **kw.pop("raw", {})}
    return Document(
        doc_id=doc_id,
        source="alio",
        doc_type="internal_report",
        title=title,
        body=kw.pop("body", BODY),
        department="기술연구처",
        project_period=kw.pop("project_period", (date(2023, 1, 1), date(2024, 6, 30))),
        text_basis="summary",
        raw=raw,
        **kw,
    )


DOCS = [
    _summary("alio:own-ok", "선로 배수 영상 판독 연구"),
    _summary(
        "alio:own-general", "선로 배수 일반 요약", visibility="internal", raw={"disclosed": False}
    ),
    _summary("alio:own-internal", "선로 배수 사내 전용", visibility="internal"),
    _summary(
        "alio:own-ongoing",
        "선로 배수 진행 과제",
        project_period=(date(2026, 1, 1), date(2027, 12, 31)),
    ),
    _summary("alio:catalog-x", "선로 배수 다른 기관 요약", raw={"origin": None}),
    Document(doc_id="openalex:W1", source="openalex", doc_type="paper", title="Drainage paper"),
]
CHUNKS = [
    Chunk(
        chunk_id=f"{d.doc_id}#0", doc_id=d.doc_id, ordinal=0, text=d.title, visibility=d.visibility
    )
    for d in DOCS
]


def answer(**kinds) -> str:
    return json.dumps(kinds, ensure_ascii=False)


GOOD = answer(
    press={
        "title": "선로 배수 영상 판독 연구",
        "subtitle": "정확도 99% 달성",  # 버린다(수치)
        "body": [
            "선로 배수로 막힘을 영상으로 자동 판독하는 방법을 개발하였다.",
            '홍길동 연구책임자는 "뿌듯하다"고 말했다.',  # 버린다(인용)
            "시험 구간 12곳에서 판독 결과를 사람의 점검 결과와 견주었다.",
        ],
    },
    news={
        "title": "판독 연구 마무리",
        "body": [
            "선로 배수로 막힘을 영상으로 자동 판독하는 방법을 개발하였다.",
            "가상공단과 함께 했다.",
        ],
    },
    video={
        "scenes": [
            {
                "scene": "현장",
                "caption": "배수로 판독",
                "narration": "선로 배수로 막힘을 판독하였다.",
            },
            {"scene": "끝", "caption": "다섯 배 빠름", "narration": "다섯 배 빨라졌다."},
        ]
    },
)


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


@dataclass
class Saved:
    doc: Doc
    saved: bool


class FakeProjects:
    def __init__(self):
        self.docs: dict[str, Doc] = {}

    def create_doc(self, user, *, kind, title="", project_id=None, content=None, meta=None, **_):
        doc = Doc(
            f"d-{len(self.docs):012d}",
            user,
            kind,
            title,
            project_id,
            dict(content or {}),
            dict(meta or {}),
        )
        self.docs[doc.id] = doc
        return doc

    def save_doc(self, user, doc_id, *, base_version, content, meta=None, **_):
        doc = self.docs[doc_id]
        assert base_version == doc.version
        doc.content, doc.version = dict(content), doc.version + 1
        if meta is not None:
            doc.meta = dict(meta)
        return Saved(doc, True)

    def list_docs(self, user, *, kind=None, project_id=None):
        return [
            d for d in self.docs.values() if d.user == user and (kind is None or d.kind == kind)
        ]


def make(llm=None, *, public_for_guest=True):
    repo = InMemoryRepository()
    repo.today = lambda: TODAY
    repo.seed(DOCS, CHUNKS)
    scoped: list[str] = []

    def repository(principal):
        scoped.append(principal.kind)
        if principal.kind == "guest" and public_for_guest:
            return PublicOnlyRepository(repo)
        return repo

    llm = llm or FakeLLM([GOOD])
    desk = PromoDesk(
        settings=PromoSettings(),
        projects=FakeProjects(),
        ask=ArgonFirst(None, llm),
        system_prompt="SYSTEM",
        repository=repository,
        renderer=FakeFormRenderer(),
        today=lambda: TODAY,
    )
    return desk, repo, llm, scoped


# ── 고르기 ───────────────────────────────────────────────
async def test_sources_list_only_completed_public_disclosure_summaries():
    desk, repo, _, scoped = make()
    found = await desk.sources(STAFF, "선로 배수")
    assert [d.doc_id for d in found] == ["alio:own-ok"]
    assert repo.calls[-1][1]["sources"] == ["alio"]  # 공시 요약문 자료원만
    assert scoped == ["staff"]
    assert await desk.sources(STAFF, "   ") == []  # 검색어가 비면 목록을 만들지 않는다


@pytest.mark.parametrize("public_for_guest", [True, False])
async def test_guest_sees_public_summaries_but_never_internal(public_for_guest):
    desk, *_ = make(public_for_guest=public_for_guest)
    found = await desk.sources(GUEST, "선로 배수")
    assert [d.doc_id for d in found] == [
        "alio:own-ok"
    ]  # 공개 자료는 보이고 internal 은 어떤 범위에서도 없다


# ── 세 갈래 전 과정 ──────────────────────────────────────
async def test_create_three_kinds_with_checked_sentences_only():
    desk, _, llm, _ = make()
    doc = await desk.create(OWNER, source_ref="alio:own-ok", kinds=["video", "news", "press"])
    content = rules.read_content(doc.content)
    assert content.kinds == ["press", "news", "video"]
    assert content.press.title == "선로 배수 영상 판독 연구" and content.press.subtitle == ""
    assert content.press.body == [
        "선로 배수로 막힘을 영상으로 자동 판독하는 방법을 개발하였다.",
        "시험 구간 12곳에서 판독 결과를 사람의 점검 결과와 견주었다.",
    ]
    assert content.press.contact == ""
    assert content.news.body == ["선로 배수로 막힘을 영상으로 자동 판독하는 방법을 개발하였다."]
    assert [s.scene for s in content.video.scenes] == ["현장"]
    assert content.dropped.by_reason == {"number": 1, "quote": 1, "org": 1, "korean_number": 2}
    assert content.ai.ok
    # AI 에게 간 글에는 사람 이름이 없다, 근거 요약문은 meta
    assert "홍길동" not in llm.calls[0]
    source = rules.read_source(doc.meta)
    assert source.doc_id == "alio:own-ok"
    assert set(doc.meta[rules.META_KEY]) == {"doc_id", "title", "year", "department"}
    assert "홍길동" not in json.dumps(
        doc.meta, ensure_ascii=False
    )  # 이름·허용 글은 저장하지 않는다
    assert doc.kind == "promo" and doc.title == "성과 홍보문 — 선로 배수 영상 판독 연구"


@pytest.mark.parametrize(
    "ref",
    [
        "alio:own-general",
        "alio:own-internal",
        "alio:own-ongoing",
        "alio:catalog-x",
        "openalex:W1",
        "alio:none",
        "",
    ],
)
async def test_ineligible_id_sent_directly_is_rejected_without_ai(ref):
    desk, _, llm, _ = make()
    with pytest.raises(rules.PromoInputError, match="공시 요약문만"):
        await desk.create(OWNER, source_ref=ref, kinds=["press"])
    assert llm.calls == []


async def test_guest_owner_scope_is_used_for_pick():
    desk, _, _, scoped = make()
    await desk.create(GUEST_OWNER, source_ref="alio:own-ok", kinds=["news"])
    assert scoped == ["guest"]  # 자료 범위는 문서 소유자 기준


async def test_ai_failure_saves_empty_draft_with_reason():
    desk, *_ = make(FakeLLM(fail_at={0, 1, 2}))
    doc = await desk.create(OWNER, source_ref="alio:own-ok", kinds=["press", "video"])
    content = rules.read_content(doc.content)
    assert not content.ai.ok and content.ai.reason == "error"
    assert content.press.body == [] and content.video.scenes == []
    assert "만들지 못했습니다" in rules.ai_notice(content.ai, has_drafts=False)


async def test_all_sentences_filtered_is_saved_as_ok_but_empty():
    bad = answer(press={"title": "x", "body": ["정확도가 99%다.", "특허를 냈다."]})
    desk, *_ = make(FakeLLM([bad, bad, bad]))
    doc = await desk.create(OWNER, source_ref="alio:own-ok", kinds=["press"])
    content = rules.read_content(doc.content)
    assert content.ai.ok and content.ai.reason == "filtered" and content.press.body == []
    assert content.dropped.total >= 2


async def test_unknown_kind_is_rejected():
    desk, *_ = make()
    with pytest.raises(rules.PromoInputError):
        await desk.create(OWNER, source_ref="alio:own-ok", kinds=["poster"])


# ── 다시 만들기·편집·한글 파일 ────────────────────────────
async def test_redraft_new_version_and_edit_rules():
    desk, *_ = make(FakeLLM([GOOD, GOOD]))
    doc = await desk.create(OWNER, source_ref="alio:own-ok", kinds=["press"])
    saved = await desk.redraft(OWNER, doc, base_version=1)
    assert saved.doc.version == 2
    edited = await desk.save_edit(
        OWNER,
        saved.doc,
        base_version=2,
        edits={"press": {"title": "고친 제목", "body": ["12곳에서 견주었다."]}},
    )
    assert rules.read_content(edited.doc.content).edited
    with pytest.raises(rules.PromoInputError, match="수치"):
        await desk.save_edit(
            OWNER, edited.doc, base_version=3, edits={"press": {"body": ["13곳에서 견주었다."]}}
        )
    with pytest.raises(rules.PromoInputError, match="사람 이름"):  # 요약문을 다시 읽어 찾은 이름
        await desk.save_edit(
            OWNER, edited.doc, base_version=3, edits={"press": {"body": ["홍길동 팀이 했다."]}}
        )
    out = json.loads(desk.render(edited.doc))
    assert out["mode"] == "outline" and out["values"]["press_title"] == "고친 제목"
    assert out["values"]["press_contact"] == "" and out["values"]["notice"][0] == rules.DRAFT_NOTICE


async def test_redraft_rejects_when_source_is_no_longer_eligible():
    desk, repo, *_ = make(FakeLLM([GOOD, GOOD]))
    doc = await desk.create(OWNER, source_ref="alio:own-ok", kinds=["press"])
    repo.docs["alio:own-ok"] = repo.docs["alio:own-ok"].model_copy(
        update={"visibility": "internal"}
    )
    with pytest.raises(rules.PromoInputError):
        await desk.redraft(OWNER, doc, base_version=1)


async def test_redraft_failure_keeps_the_current_text_unsaved():
    """다시 만들기에서 AI 가 실패하면(또는 남은 글이 없으면) 저장하지 않는다 — 고친 글이 남는다."""
    bad = answer(press={"title": "x", "body": ["정확도가 99%다."]})
    for llm in (FakeLLM([GOOD], fail_at={1, 2, 3}), FakeLLM([GOOD, bad, bad, bad])):
        desk, *_ = make(llm)
        doc = await desk.create(OWNER, source_ref="alio:own-ok", kinds=["press"])
        edited = await desk.save_edit(
            OWNER,
            doc,
            base_version=1,
            edits={"press": {"title": "고친 제목", "body": ["고친 글."]}},
        )
        with pytest.raises(PromoAiFailed):
            await desk.redraft(OWNER, edited.doc, base_version=2)
        kept = desk.projects.docs[doc.id]
        assert kept.version == 2 and rules.read_content(kept.content).press.title == "고친 제목"


async def test_edit_falls_back_to_the_draft_text_when_the_summary_is_closed():
    desk, repo, *_ = make()
    doc = await desk.create(OWNER, source_ref="alio:own-ok", kinds=["press"])
    repo.docs["alio:own-ok"] = repo.docs["alio:own-ok"].model_copy(
        update={"raw": {**repo.docs["alio:own-ok"].raw, "disclosure": {"status": "비공개"}}}
    )
    ok = await desk.save_edit(
        OWNER, doc, base_version=1, edits={"press": {"body": ["시험 구간 12곳에서 견주었다."]}}
    )
    assert ok.doc.version == 2
    with pytest.raises(rules.PromoInputError, match="수치"):
        await desk.save_edit(OWNER, ok.doc, base_version=2, edits={"press": {"body": ["13곳."]}})
