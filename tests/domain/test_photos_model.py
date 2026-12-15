"""현황 사진 모델 (ADR 0086) — 묶음·사진의 상한과 식별자, 요청·버전에 실리는 방식."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from rra.domain.models import Photo, PhotoGroup, ProposalRequest, Section, Sentence
from rra.domain.models.photo import (
    MAX_CAPTION,
    MAX_LABEL,
    MAX_NOTE,
    MAX_PER_KIND,
    MAX_PHOTOS_TOTAL,
    check_groups,
    is_photo_id,
)
from rra.domain.models.recommendation import ProjectRecommendation
from rra.domain.models.request import FORM_ONLY_FIELDS
from rra.domain.models.review import DraftVersion
from rra.domain.rules.recommendation import card_request

BASE = {
    "title_hint": "교량 받침 점검 자동화",
    "current_state": "교량 받침 균열을 사람이 눈으로 점검함",
    "root_cause": "점검 주기가 길고 접근이 어려움",
    "limitation": "야간 작업에 의존함",
    "goal": "받침 상태를 자동으로 판별함",
}


def pid(n: int) -> str:
    return f"{n:032x}"


def photo(n: int, **kw) -> Photo:
    return Photo(id=pid(n), **kw)


def group(gid: str, count: int = 1, *, start: int = 0, **kw) -> PhotoGroup:
    return PhotoGroup(id=gid, photos=[photo(start + i) for i in range(count)], **kw)


def test_photo_id_is_a_server_made_name_and_never_a_path():
    assert is_photo_id(pid(7))
    for bad in ("../etc/passwd", "a" * 31, "A" * 32, "g" * 32, pid(1) + ".jpg", "", None):
        assert not is_photo_id(bad)
    with pytest.raises(ValidationError, match="사진 식별자"):
        Photo(id="../../secret")


def test_labels_are_one_short_line():
    p = photo(1, label="  작업 전\n상태 ", note="2명\t30분")
    assert p.label == "작업 전 상태" and p.note == "2명 30분"
    assert photo(1, label="가나​다").label == "가 나 다"  # 표식 문자·영폭 문자는 못 들어온다
    with pytest.raises(ValidationError, match=f"{MAX_LABEL}자"):
        photo(1, label="가" * (MAX_LABEL + 1))
    with pytest.raises(ValidationError, match=f"{MAX_NOTE}자"):
        photo(1, note="가" * (MAX_NOTE + 1))


def test_focus_stays_inside_the_photo_and_defaults_to_the_centre():
    p = photo(1)
    assert (p.focus_x, p.focus_y) == (0.5, 0.5) and p.aspect is None
    assert photo(1, width=2000, height=1500).aspect == pytest.approx(4 / 3)
    with pytest.raises(ValidationError):
        photo(1, focus_x=1.2)
    with pytest.raises(ValidationError):
        photo(1, focus_y=-0.1)


def test_group_defaults_to_side_by_side_and_caps_photos_by_kind():
    assert MAX_PER_KIND == {"side": 4, "sequence": 6}
    g = group("pgtest01", 4)
    assert g.kind == "side" and g.section is None and g.after is None and g.caption == ""
    with pytest.raises(ValidationError, match="'나란히' 묶음은 사진 4장까지"):
        group("pgtest01", 5)
    assert len(group("pgtest01", 6, kind="sequence").photos) == 6
    with pytest.raises(ValidationError):
        group("pgtest01", 7, kind="sequence")
    with pytest.raises(ValidationError):
        PhotoGroup(id="pgtest01", photos=[])


def test_group_rejects_bad_ids_duplicate_photos_and_long_captions():
    with pytest.raises(ValidationError, match="묶음 식별자"):
        group("group-1")
    with pytest.raises(ValidationError, match="같은 사진이 두 번"):
        PhotoGroup(id="pgtest01", photos=[photo(1), photo(1)])
    with pytest.raises(ValidationError, match=f"{MAX_CAPTION}자"):
        group("pgtest01", caption="가" * (MAX_CAPTION + 1))
    with pytest.raises(ValidationError, match="항목 이름"):
        group("pgtest01", section="../x")
    assert group("pgtest01", caption=" 받침부\n균열 ", section="").caption == "받침부 균열"
    assert group("pgtest01", section="").section is None


def test_a_proposal_holds_at_most_eight_photos_across_groups():
    assert MAX_PHOTOS_TOTAL == 8
    ok = [group("pgtest01", 4), group("pgtest02", 4, start=4)]
    assert check_groups(ok) == ok
    with pytest.raises(ValueError, match="8장까지"):
        check_groups([*ok, group("pgtest03", 1, start=8)])
    with pytest.raises(ValueError, match="묶음 식별자가 겹칩니다"):
        check_groups([group("pgtest01"), group("pgtest01", start=1)])
    with pytest.raises(ValueError, match="두 묶음"):
        check_groups([group("pgtest01"), group("pgtest02")])


def test_request_carries_photos_as_form_only_input():
    assert "photos" in FORM_ONLY_FIELDS
    plain = ProposalRequest(**BASE)
    assert plain.photos == []  # 사진 없이도 지금처럼
    req = ProposalRequest(**BASE, photos=[group("pgtest01", 2, caption="받침부 균열")])
    assert "photos" not in req.prompt_view()  # 프롬프트 본문 입력·캐시 키에 들어가지 않는다
    assert req.prompt_view() == plain.prompt_view()
    assert req.search_text() == plain.search_text()
    assert req.retrieval_text() == plain.retrieval_text()
    with pytest.raises(ValidationError, match="8장까지"):
        ProposalRequest(
            **BASE, photos=[group("pgtest01", 6, kind="sequence"), group("pgtest02", 3, start=6)]
        )


def test_photos_survive_picking_a_recommended_plan():
    """② 에서 과제안을 골라 입력이 바뀌어도 사진은 그대로다."""
    req = ProposalRequest(**BASE, photos=[group("pgtest01", 2, caption="받침부 균열")])
    rec = ProjectRecommendation(
        title="받침 상태 영상 판별", summary="요약", differentiation="차별점", goal="새 목표"
    )
    picked = card_request(req, rec)
    assert picked.title_hint == "받침 상태 영상 판별" and picked.goal == "새 목표"
    assert picked.photos == req.photos


def test_request_round_trips_through_json():
    req = ProposalRequest(
        **BASE,
        photos=[
            PhotoGroup(
                id="pgtest01",
                kind="sequence",
                caption="점검 절차",
                section="method",
                after=2,
                photos=[photo(1, label="진입", note="2명", focus_y=0.2, width=1500, height=2000)],
            )
        ],
    )
    again = ProposalRequest.model_validate_json(req.model_dump_json())
    assert again == req


def test_version_keeps_photos_apart_from_figures_and_reads_old_files():
    section = Section(key="objective", sentences=[Sentence(text="목적임.")])
    old = DraftVersion.model_validate({"version": 1, "sections": [section.model_dump()]})
    assert old.photos == [] and old.figures == []  # 사진이 없던 때의 버전 파일
    v = DraftVersion(version=2, sections=[section], photos=[group("pgtest01")])
    assert v.figures == [] and v.photos[0].id == "pgtest01"
    assert DraftVersion.model_validate_json(v.model_dump_json()) == v
