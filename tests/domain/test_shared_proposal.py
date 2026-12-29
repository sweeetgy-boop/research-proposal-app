"""제안서 공유의 허용 목록과 상태 판정 (ADR 0128) — 순수 함수."""

from __future__ import annotations

import pytest

from rra.domain.models.figure import Figure
from rra.domain.models.figure_job import FigureJob
from rra.domain.models.form import FormSection, FormSpec
from rra.domain.models.marks import VersionMarks
from rra.domain.models.review import DraftVersion
from rra.domain.models.selection import Confirmation
from rra.domain.models.shared_proposal import ProposalForm, StoredProposal
from rra.domain.rules import shared_proposal as rules
from tests.shared_proposal_samples import SECTION, marked_proposal, sha

KEYS = ("title", "task_type", SECTION)
FORM = FormSpec.model_construct(
    sections=[
        FormSection.model_construct(
            key=k,
            title=f"제목 {k}",
            group="묶음",
            kind="choice" if k == "task_type" else "paragraphs",
        )
        for k in KEYS
    ]
)
CURRENT = ProposalForm("t", KEYS, {"task_type": {"applied": "응용연구", "basic": "기초연구"}})
RUN = "20260101000000-00000001"


def stored(**over) -> StoredProposal:
    content = marked_proposal().content
    base = {
        "status": "drafted",
        "draft_version": 3,
        "template": "t",
        "section_keys": KEYS,
        "version": DraftVersion.model_validate(content["version"]),
        "confirmation": Confirmation.model_validate(content["confirmation"]),
    }
    return StoredProposal(**{**base, **over})


def view(**over):
    return rules.view_of(run_id=RUN, owner="o", stored=stored(**over), current=CURRENT, form=FORM)


@pytest.mark.parametrize(
    ("status", "why"),
    [
        ("queued", rules.GENERATING),
        ("running", rules.GENERATING),
        ("failed", rules.NO_DRAFT),
        ("invalid", rules.NO_DRAFT),
        ("모르는 상태", rules.NO_DRAFT),
        ("drafted", ""),
        ("editing", ""),
        ("finalized", ""),
        ("done", ""),
    ],
)
def test_the_state_decides(status, why):
    assert rules.not_ready(status, 1, legacy=False) == why


def test_an_old_form_or_a_missing_version_shows_only_the_notice():
    for over, why in (
        ({"template": "old"}, rules.LEGACY),
        ({"section_keys": KEYS[:2]}, rules.LEGACY),
        ({"draft_version": 0}, rules.LEGACY),
        ({"version": None}, rules.UNREADABLE),
    ):
        got = view(**over)
        assert (got.blocked, got.items, dict(got.images), got.title) == (why, (), {}, "")


def test_sections_outside_the_form_and_unknown_choices_are_left_out():
    got = view(confirmation=Confirmation(choices={"task_type": ["applied", "모르는 값"]}))
    items = {i["key"]: i for i in got.items}
    assert set(items) == set(KEYS)
    assert items["task_type"]["choices"] == ["응용연구"]
    assert view(confirmation=None).items[1]["choices"] == []


def test_image_keys_change_with_the_picture_and_the_proposal():
    keys = {
        rules.image_key(RUN, "figure", "a"),
        rules.image_key(RUN, "figure", "b"),
        rules.image_key(RUN, "photo", "a"),
        rules.image_key(RUN[:-1] + "2", "figure", "a"),
    }
    assert len(keys) == 4 and all(len(k) == 24 for k in keys)


def test_comments_attach_to_the_items_and_the_whole():
    assert [i.key for i in rules.shared_body(view()).items] == [*KEYS, "whole"]


@pytest.mark.parametrize(
    ("chosen", "names"), [([], []), (["basic"], ["기초연구"]), (["applied"], ["응용연구"])]
)
def test_the_reason_for_a_choice_is_never_shown(chosen, names):
    """과제유형의 문장은 AI 가 유형을 권한 설명 — 확정 전에도, 다른 유형으로 확정해도 없다."""
    got = view(confirmation=Confirmation(choices={"task_type": chosen}))
    item = next(i for i in got.items if i["key"] == "task_type")
    assert (item["sentences"], item["choices"]) == ([], names)
    assert all(i["sentences"] for i in got.items if i["key"] != "task_type")


def captions(**over) -> list[str]:
    return [f["caption"] for i in view(**over).items for f in i["figures"]]


def mark_of(figure: Figure, **mark) -> VersionMarks:
    row = {"image_sha": figure.image_sha, **mark}
    return VersionMarks.model_validate({"version": 3, "figures": {figure.id: row}})


def test_marks_decide_which_figures_are_in_the_body():
    """확인함·필요 없음은 버전이 아니라 표시 파일에 있다 — 표시를 빠뜨리면 뺀 그림이 다시 보인다."""
    figures = {f.image_sha: f for f in stored().version.figures}
    shown, waiting = figures[sha("shown")], figures[sha("unconfirmed")]
    assert len(captions()) == 1
    assert captions(marks=mark_of(shown, included=False)) == []  # [필요 없음]
    assert captions(marks=mark_of(shown, confirmed=False)) == []
    assert len(captions(marks=mark_of(waiting, confirmed=True))) == 2  # [확인함]


def test_a_figure_not_yet_written_to_the_version_counts():
    """그리는 중에 먼저 끝난 그림 — 버전에는 아직 없지만 확인하면 본문이다."""
    job = FigureJob.model_validate({**marked_proposal().content["job"], "status": "drawing"})
    (new,) = job.figures
    marks = mark_of(new, confirmed=True)
    assert len(captions(figure_job=job)) == 1  # 확인 전
    assert len(captions(figure_job=job, marks=marks)) == 2
    done = job.model_copy(update={"applied": True})
    assert len(captions(figure_job=done, marks=marks)) == 1


@pytest.mark.parametrize(("after", "want"), [(0, 0), (2, 2), (3, None), (200, None), (None, None)])
def test_a_photo_after_the_last_sentence_goes_to_the_end(after, want):
    version = stored().version
    group = version.photos[0].model_copy(update={"after": after})
    got = view(version=version.model_copy(update={"photos": [group]}))
    assert [p["after"] for i in got.items for p in i["photos"]] == [want]
