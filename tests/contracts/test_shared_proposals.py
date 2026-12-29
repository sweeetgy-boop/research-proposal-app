"""SharedProposalPort 계약 (ADR 0128) — 제안서 폴더를 읽는 진짜 어댑터와 가짜가 같은 시험을
지난다.

계약:
- 저장된 지금 버전과 상태·표시·확정·그림 작업을 그대로 준다
- 없음(Missing)·소유자 자리째 안 보임(OwnerUnseen)·못 읽음(Unreadable)을 나눈다
- owner_of 는 못 읽는 제안서도 있는 것으로 본다
- picture 는 있는 것만, 없으면 None(예외 없음)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from rra.adapters.fake.photos import InMemoryPhotoStore
from rra.adapters.fake.shared_proposals import MemoryProposals
from rra.adapters.runs import FileRunStore
from rra.adapters.runs.shared_proposals import RunFolderProposals
from rra.application.ports import StoredPhoto
from rra.application.ports.shared_proposals import (
    ProposalMissing,
    ProposalOwnerUnseen,
    ProposalUnreadable,
    SharedProposalPort,
)
from rra.domain.models.request import ProposalRequest
from rra.domain.models.review import DraftVersion
from rra.domain.models.run import RunState
from rra.domain.models.shared_proposal import SharedImage, StoredProposal
from tests.shared_proposal_samples import FIGURES, PHOTOS, jpeg, marked_proposal, photo_id, sha

OWNER, STRANGER = "staff-aaaaaaaaaaaa", "staff-bbbbbbbbbbbb"
RUN, BROKEN, GONE = (f"20260101000000-0000000{n}" for n in (1, 2, 3))
PNG = b"\x89PNG\r\n\x1a\nfigure"


@dataclass
class Case:
    port: Any
    run: str
    broken: str  # 있지만 깨진 제안서


def _state(run_id: str) -> RunState:
    raw = {**marked_proposal().content["state"], "run_id": run_id, "user": OWNER}
    return RunState.model_validate(raw)


def _version() -> DraftVersion:
    return DraftVersion.model_validate(marked_proposal().content["version"])


def _real(tmp_path) -> Case:
    store = FileRunStore(tmp_path / "runs")
    request = ProposalRequest.model_validate(marked_proposal().content["request"])
    run, broken = (
        store.create(OWNER, request, [], "2026-12-29T00:00:00+00:00").run_id for _ in range(2)
    )
    store.save_state(_state(run))
    store.save_version(OWNER, run, _version())
    store.save_figure_image(OWNER, run, sha("shown"), PNG, "image/png")
    (path,) = (p for p in (tmp_path / "runs").rglob("state.json") if broken in str(p))
    path.write_text("{", "utf-8")
    photos = InMemoryPhotoStore()
    pid = photo_id(next(iter(PHOTOS)))
    meta = StoredPhoto(
        id=pid,
        width=800,
        height=600,
        bytes=1,
        format="jpeg",
        source_format="jpeg",
        uploaded_at=None,
        sha256="0" * 64,
    )
    photos.runs[(OWNER, run)] = {pid: (jpeg("red"), meta)}
    return Case(RunFolderProposals(store, photos), run, broken)


def _fake(_tmp_path) -> Case:
    port, state = MemoryProposals(), _state(RUN)
    stored = StoredProposal(
        status=state.status,
        draft_version=state.draft_version,
        template=state.template,
        section_keys=tuple(state.section_keys),
        version=_version(),
    )
    port.owners[OWNER] = {RUN: stored, BROKEN: None}
    port.pictures[(OWNER, RUN, sha("shown"))] = (PNG, "image/png")
    port.pictures[(OWNER, RUN, photo_id(next(iter(PHOTOS))))] = (jpeg("red"), "image/jpeg")
    return Case(port, RUN, BROKEN)


@pytest.fixture(params=[_real, _fake], ids=["run_folder", "memory"])
def case(request, tmp_path) -> Case:
    return request.param(tmp_path)


def test_it_reads_the_current_version(case):
    assert isinstance(case.port, SharedProposalPort)
    found, state = case.port.read(OWNER, case.run), _state(case.run)
    assert found.version == _version()
    assert (found.status, found.draft_version) == (state.status, state.draft_version)
    assert (found.template, found.section_keys) == (state.template, tuple(state.section_keys))


def test_missing_unseen_and_unreadable_differ(case):
    for owner, rid, error in (
        (OWNER, GONE, ProposalMissing),
        (STRANGER, case.run, ProposalOwnerUnseen),
        (OWNER, case.broken, ProposalUnreadable),
    ):
        with pytest.raises(error) as got:
            case.port.read(owner, rid)
        assert OWNER not in str(got.value)


def test_an_unreadable_proposal_still_has_an_owner(case):
    assert [case.port.owner_of(r) for r in (case.run, case.broken, GONE)] == [OWNER, OWNER, None]


def test_pictures(case):
    assert FIGURES
    figure = SharedImage("figure", sha("shown"))
    assert case.port.picture(OWNER, case.run, figure) == (PNG, "image/png")
    photo = SharedImage("photo", photo_id(next(iter(PHOTOS))), aspect=4 / 3)
    data, media = case.port.picture(OWNER, case.run, photo)
    assert media == "image/jpeg" and data.startswith(b"\xff\xd8")
    for owner, rid, image in (
        (OWNER, case.run, SharedImage("figure", sha("nope"))),
        (OWNER, case.run, SharedImage("photo", photo_id("nope"), aspect=1.0)),
        (STRANGER, case.run, figure),
        (OWNER, GONE, figure),
    ):
        assert case.port.picture(owner, rid, image) is None
