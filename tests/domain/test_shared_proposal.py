"""제안서 공유의 허용 목록과 상태 판정 (ADR 0128) — 순수 함수."""

from __future__ import annotations

import pytest

from rra.domain.models.form import FormSection, FormSpec
from rra.domain.models.review import DraftVersion
from rra.domain.models.selection import Confirmation
from rra.domain.models.shared_proposal import ProposalForm, StoredProposal
from rra.domain.rules import shared_proposal as rules
from tests.shared_proposal_samples import SECTION, marked_proposal

KEYS = ("title", "task_type", SECTION)
FORM = FormSpec.model_construct(
    sections=[FormSection.model_construct(key=k, title=f"제목 {k}", group="묶음") for k in KEYS]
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
    assert [i.key for i in rules.share_items(view())] == [*KEYS, "whole"]
