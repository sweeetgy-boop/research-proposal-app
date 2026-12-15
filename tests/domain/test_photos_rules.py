"""현황 사진 규칙 (ADR 0086) — 이름표·번호, 본문 표시 "(사진 n)" 검증·정리·재번호, 배치 격자,
자르기."""

from __future__ import annotations

import pytest

from rra.domain.models import Photo, PhotoGroup, Section, Sentence
from rra.domain.rules import photos as rules
from rra.domain.rules.llm_output import clean_sentence
from rra.domain.rules.numbers import unsupported_numbers
from rra.domain.rules.versions import split_sentences

ORDER = ["title", "tech_importance", "objective", "method", "expected_management"]


def pid(n: int) -> str:
    return f"{n:032x}"


def group(gid: str, count: int = 1, *, start: int = 0, labels=(), notes=(), **kw) -> PhotoGroup:
    photos = [
        Photo(
            id=pid(start + i),
            label=labels[i] if i < len(labels) else "",
            note=notes[i] if i < len(notes) else "",
        )
        for i in range(count)
    ]
    return PhotoGroup(id=gid, photos=photos, **kw)


def sec(key: str, *texts: str, origin: str = "llm") -> Section:
    return Section(key=key, sentences=[Sentence(text=t, origin=origin) for t in texts])


def texts(section: Section) -> list[str]:
    return [s.text for s in section.sentences]


# ── 이름표 ────────────────────────────────────────────────
def test_side_labels_use_korean_letters_and_sequence_labels_use_circled_numbers():
    side = group("pgtest01", 4, labels=["상행", "하행"])
    assert [rules.label_text(side, i) for i in range(4)] == [
        "(가) 상행",
        "(나) 하행",
        "(다)",
        "(라)",
    ]
    seq = group("pgtest02", 6, kind="sequence", labels=["진입", "확인"], notes=["2명", ""])
    assert [rules.label_text(seq, i) for i in range(6)] == [
        "① 진입 · 2명",
        "② 확인",
        "③",
        "④",
        "⑤",
        "⑥",
    ]


def test_a_single_unnamed_side_photo_has_no_label_line():
    assert rules.label_text(group("pgtest01"), 0) == ""
    assert not rules.has_labels(group("pgtest01"))
    assert rules.label_text(group("pgtest01", labels=["전경"]), 0) == "(가) 전경"
    assert rules.has_labels(group("pgtest01", 2))
    assert rules.label_text(group("pgtest01", kind="sequence"), 0) == "①"


def test_switching_kind_keeps_photos_and_label_text():
    seq = group("pgtest01", 3, kind="sequence", labels=["전", "중", "후"], notes=["10분"])
    side = rules.switch_kind(seq, "side")
    assert side.kind == "side" and side.photos == seq.photos  # 이름표 글·덧붙임은 남는다
    assert rules.label_text(side, 0) == "(가) 전"  # 덧붙임은 순서형에서만 보인다
    assert rules.switch_kind(side, "sequence") == seq
    with pytest.raises(ValueError, match="4장 이하로 줄인 뒤"):
        rules.switch_kind(group("pgtest01", 5, kind="sequence"), "side")
    with pytest.raises(ValueError):
        rules.switch_kind(seq, "grid")


def test_reordering_photos_renumbers_labels_by_position():
    seq = group("pgtest01", 3, kind="sequence", labels=["전", "중", "후"])
    moved = seq.model_copy(update={"photos": [seq.photos[2], seq.photos[0], seq.photos[1]]})
    assert [rules.label_text(moved, i) for i in range(3)] == ["① 후", "② 전", "③ 중"]


# ── 넣을 항목·번호 ────────────────────────────────────────
def test_empty_or_unusable_section_falls_back_to_the_default():
    groups = [
        group("pgtest01"),
        group("pgtest02", start=1, section="method", after=1),
        group("pgtest03", start=2, section="title", after=0),  # 사진을 넣을 수 없는 항목
    ]
    out = rules.resolve(groups)
    assert [g.section for g in out] == ["tech_importance", "method", "tech_importance"]
    assert [g.after for g in out] == [None, 1, None]
    assert rules.resolve(groups, allowed=["objective", "method"], default="objective")[
        0
    ].section == ("objective")


def test_numbers_follow_document_order():
    groups = [
        group("pgtest01", section="method"),
        group("pgtest02", start=1, section="tech_importance"),  # 항목 끝
        group("pgtest03", start=2, section="tech_importance", after=1),
        group("pgtest04", start=3, section="tech_importance", after=0),
        group("pgtest05", start=4, section="tech_importance"),  # 항목 끝 — 넣은 순서
    ]
    assert [g.id for g in rules.ordered(groups, ORDER)] == [
        "pgtest04",
        "pgtest03",
        "pgtest02",
        "pgtest05",
        "pgtest01",
    ]
    assert rules.numbering(groups, ORDER) == {
        "pgtest04": 1,
        "pgtest03": 2,
        "pgtest02": 3,
        "pgtest05": 4,
        "pgtest01": 5,
    }
    assert rules.caption_line(3, group("pgtest02", caption="받침부 균열")) == "사진 3. 받침부 균열"


def test_groups_without_a_caption_are_reported_by_number():
    groups = [
        group("pgtest01", section="method", caption="절차"),
        group("pgtest02", start=1, section="tech_importance"),
    ]
    assert rules.missing_captions(groups, ORDER) == [1]


def test_changed_groups_are_counted_for_the_stale_notice():
    a = group("pgtest01", caption="가", section="method")
    b = group("pgtest02", start=1, caption="나", section="method")
    assert rules.count_changed([a, b], [a, b]) == 0
    assert rules.count_changed([a, b], [a]) == 1  # 삭제
    assert rules.count_changed([a], [a, b]) == 1  # 추가
    assert rules.count_changed([a, b], [a.model_copy(update={"caption": "다"}), b]) == 1
    assert rules.count_changed([a, b], [b, a]) == 1  # 순서만 — 번호가 바뀐다


# ── 본문 표시 ─────────────────────────────────────────────
@pytest.mark.parametrize(
    ("raw", "fixed", "found"),
    [
        ("균열이 발생함 (사진1).", "균열이 발생함 (사진 1).", [1]),
        ("균열 [사진 2] 발생", "균열 (사진 2) 발생", [2]),
        ("〈사진 2〉", "(사진 2)", [2]),
        ("현황은 (사진 1 참조).", "현황은 (사진 1).", [1]),
        ("절차는 (사진 1, 2)와 같음.", "절차는 (사진 1) (사진 2)와 같음.", [1, 2]),
        ("(사진 1~3)", "(사진 1) (사진 2) (사진 3)", [1, 2, 3]),
        ("(사진 1 및 사진 3)", "(사진 1) (사진 3)", [1, 3]),
        ("사진 없음", "사진 없음", []),
        ("(그림 1) 과 다름", "(그림 1) 과 다름", []),  # AI 그림 번호는 건드리지 않는다
    ],
)
def test_refs_are_normalised_to_one_form(raw, fixed, found):
    assert rules.normalize_refs(raw) == fixed
    assert rules.find_refs(raw) == found


def test_photo_used_as_a_sentence_part_is_told_apart_from_a_count():
    assert rules.bare_refs("사진 1에서 보듯 균열이 큼.") == [1]
    assert rules.bare_refs("사진1은 받침부를 보여 줌") == [1]
    assert rules.bare_refs("현장 사진 3장을 찍음.") == []
    assert rules.bare_refs("균열이 발생함 (사진 1).") == []


def test_append_strip_and_renumber_keep_the_sentence_readable():
    assert rules.append_ref("균열이 반복 발생함.", 1) == "균열이 반복 발생함 (사진 1)."
    assert rules.append_ref("균열 발생", 2) == "균열 발생 (사진 2)"
    assert rules.append_ref("이미 있음 (사진 1).", 1) == "이미 있음 (사진 1)."
    assert rules.strip_refs("균열이 발생함 (사진 1).") == "균열이 발생함."
    assert rules.strip_refs("가 (사진 1) (사진 2).", [2]) == "가 (사진 1)."
    swapped = rules.renumber_refs("가 (사진 1). 나 (사진 2) 다 (사진 3).", {1: 2, 2: 1, 3: None})
    assert swapped == "가 (사진 2). 나 (사진 1) 다."
    assert rules.renumber_refs("가 (사진 4).", {1: 2}) == "가 (사진 4)."


def test_other_sentence_rules_leave_the_mark_alone():
    line = "균열이 발생함 (사진 1)."
    assert clean_sentence(line) == line
    assert split_sentences(f"{line} 다음 문장임.") == [line, "다음 문장임."]
    # 수치 검사는 표시를 뗀 글로 한다 — 표시의 번호가 "근거 없는 수치" 로 잡히지 않게
    assert unsupported_numbers(line, ["균열이 발생함"]) == ["1"]
    assert unsupported_numbers(rules.strip_refs(line), ["균열이 발생함"]) == []


# ── 설명에 없는 사실 ──────────────────────────────────────
def test_place_names_are_found_and_common_nouns_are_not():
    assert rules.place_terms("서울역 승강장에서 균열이 발생함.") == ["서울역"]
    assert rules.place_terms("경부선의 취약지역에서 열차탈선 우려가 있음.") == ["경부선"]
    assert rules.place_terms("대전차량기지에서는 수도권본부와 협의함") == [
        "대전차량기지",
        "수도권본부",
    ]
    assert rules.place_terms("철도터널과 전차선 점검을 우선 개선함.") == []
    assert rules.place_terms("무역과 방역, 연구용역, 운행구간, 차량기지") == []


def test_numbers_and_places_must_come_from_caption_input_or_evidence():
    caption = ["교량 받침부 균열 3개소", "(가) 상행"]
    assert rules.unsupported_claims("받침부 균열이 3개소 발생함 (사진 1).", caption) == []
    assert rules.unsupported_claims("받침부 균열이 12개소 발생함 (사진 1).", caption) == ["12개소"]
    assert rules.unsupported_claims("서울역 받침부에 균열이 있음 (사진 1).", caption) == ["서울역"]
    assert rules.unsupported_claims("서울역 받침부 (사진 1).", [*caption, "서울역 구내 교량"]) == []
    assert (
        rules.unsupported_claims("균열이 있음 (사진 2).", caption) == []
    )  # 표시의 번호는 수치가 아니다


# ── 표시 정리 ─────────────────────────────────────────────
def test_unknown_numbers_are_removed_from_generated_sentences():
    groups = [group("pgtest01", caption="받침부 균열", section="tech_importance")]
    sections = [sec("tech_importance", "균열이 늘고 있음 (사진 1).", "부식도 보임 (사진 3).")]
    out, _groups, report = rules.settle(sections, groups, ORDER)
    assert texts(out[0]) == ["균열이 늘고 있음 (사진 1).", "부식도 보임."]
    assert report.unknown == 1 and report.attached == [] and report.unreferenced == []


def test_generated_sentence_using_the_photo_as_a_word_is_dropped_and_positions_follow():
    groups = [
        group("pgtest01", caption="받침부 균열", section="tech_importance", after=2),
        group("pgtest02", start=1, caption="전경", section="tech_importance", after=1),
    ]
    sections = [
        sec(
            "tech_importance",
            "사진 1에서 보듯 균열이 큼.",
            "점검은 눈으로 함 (사진 1).",
            "받침부에 균열이 있음 (사진 2).",
        )
    ]
    out, moved, report = rules.settle(sections, groups, ORDER)
    assert report.dropped == ["사진 1에서 보듯 균열이 큼."]
    assert texts(out[0]) == ["점검은 눈으로 함 (사진 1).", "받침부에 균열이 있음 (사진 2)."]
    assert {g.id: g.after for g in moved} == {"pgtest01": 1, "pgtest02": 0}


def test_unsupported_number_loses_the_mark_and_the_app_marks_a_clean_sentence():
    groups = [group("pgtest01", caption="교량 받침부 균열", section="tech_importance")]
    sections = [
        sec(
            "tech_importance",
            "받침부 균열을 사람이 눈으로 확인함.",
            "균열이 12개소 발생함 (사진 1).",
        )
    ]
    out, _groups, report = rules.settle(
        sections, groups, ORDER, input_texts=["교량 받침 균열을 사람이 눈으로 점검함"]
    )
    # 지어낸 수량이 든 문장에서는 표시를 떼고(문장은 남아 보통 문장으로 검사받는다), 걸리지 않는
    # 가까운 문장에 앱이 표시를 붙인다
    assert texts(out[0]) == [
        "받침부 균열을 사람이 눈으로 확인함 (사진 1).",
        "균열이 12개소 발생함.",
    ]
    assert report.unsupported == 1 and report.attached == [1] and report.unreferenced == []


def test_numbers_in_the_caption_input_or_cited_evidence_keep_the_mark():
    groups = [group("pgtest01", caption="받침부 균열 3개소", section="tech_importance")]
    cited = Sentence(text="전국 교량은 3,000개임 (사진 1).", evidence=["doc:1#0"], origin="llm")
    sections = [
        Section(
            key="tech_importance",
            sentences=[Sentence(text="균열이 3개소에서 보임 (사진 1).", origin="llm"), cited],
        )
    ]
    out, _g, report = rules.settle(
        sections,
        groups,
        ORDER,
        evidence_texts=lambda s: ["전국 철도 교량 3,000개"] if s.evidence else [],
    )
    assert texts(out[0]) == [s.text for s in sections[0].sentences]
    assert report.unsupported == 0


def test_proposer_sentences_are_never_changed_only_flagged():
    groups = [group("pgtest01", caption="받침부 균열", section="tech_importance")]
    sections = [
        sec(
            "tech_importance",
            "사진 1에서 보듯 균열이 큼.",
            "균열이 12개소 발생함 (사진 1).",
            "다른 사진도 있음 (사진 5).",
            origin="proposer_edit",
        )
    ]
    out, _g, report = rules.settle(sections, groups, ORDER)
    assert texts(out[0]) == texts(sections[0])
    assert report.flagged == ["s:tech_importance:0", "s:tech_importance:1", "s:tech_importance:2"]
    assert report.dropped == [] and report.unknown == 0 and report.unsupported == 0


def test_unreferenced_group_gets_a_mark_next_to_its_position():
    groups = [
        group("pgtest01", caption="전경", section="tech_importance", after=0),
        group("pgtest02", start=1, caption="받침부", section="tech_importance", after=2),
        group("pgtest03", start=2, caption="절차", section="method"),
    ]
    sections = [
        sec("tech_importance", "첫 문장임.", "둘째 문장임.", "셋째 문장임."),
        sec("method", "방법 하나임.", "방법 둘임."),
    ]
    out, _g, report = rules.settle(sections, groups, ORDER)
    assert texts(out[0]) == ["첫 문장임 (사진 1).", "둘째 문장임 (사진 2).", "셋째 문장임."]
    assert texts(out[1]) == ["방법 하나임.", "방법 둘임 (사진 3)."]  # 항목 끝 묶음 → 마지막 문장
    assert report.attached == [1, 2, 3]


def test_without_attach_or_without_a_usable_sentence_the_group_is_reported():
    groups = [
        group("pgtest01", caption="전경", section="tech_importance"),
        group("pgtest02", start=1, caption="절차", section="method"),
    ]
    sections = [sec("tech_importance", "서울역에서 12건 발생함."), sec("objective", "목적임.")]
    _out, _g, report = rules.settle(sections, groups, ORDER)
    assert report.attached == [] and report.unreferenced == [1, 2]  # 걸리는 문장뿐 / 항목이 없음
    out, _g, report = rules.settle(
        [sec("tech_importance", "현황임.")], groups[:1], ORDER, attach=False
    )
    assert texts(out[0]) == ["현황임."] and report.unreferenced == [1]


def test_bold_phrases_follow_the_sentence_when_a_mark_is_added():
    groups = [group("pgtest01", caption="전경", section="tech_importance")]
    sentence = Sentence(text="균열이 반복 발생함.", origin="llm", bold=["반복 발생"])
    out, _g, _r = rules.settle(
        [Section(key="tech_importance", sentences=[sentence])], groups, ORDER
    )
    assert out[0].sentences[0].text == "균열이 반복 발생함 (사진 1)."
    assert out[0].sentences[0].bold == ["반복 발생"]


# ── 삭제·이동 뒤 재번호 ───────────────────────────────────
def test_deleting_a_group_clears_its_marks_and_renumbers_the_rest():
    groups = [
        group("pgtest01", caption="전경", section="tech_importance"),
        group("pgtest02", start=1, caption="받침부", section="objective"),
        group("pgtest03", start=2, caption="절차", section="method"),
    ]
    sections = [
        sec("tech_importance", "현황임 (사진 1)."),
        sec("objective", "받침부를 봄 (사진 2).", "전경과 견줌 (사진 1) (사진 2)."),
        sec("method", "절차는 다음과 같음 (사진 3)."),
    ]
    out, rest = rules.remove_group(sections, groups, "pgtest02", ORDER)
    assert [g.id for g in rest] == ["pgtest01", "pgtest03"]
    assert texts(out[0]) == ["현황임 (사진 1)."]
    assert texts(out[1]) == ["받침부를 봄.", "전경과 견줌 (사진 1)."]
    assert texts(out[2]) == ["절차는 다음과 같음 (사진 2)."]
    assert out[0] is not sections[0] and out[0].sentences[0] is sections[0].sentences[0]
    with pytest.raises(ValueError, match="그런 사진 묶음이 없습니다"):
        rules.remove_group(sections, groups, "pgnone01", ORDER)


def test_moving_or_adding_a_group_swaps_numbers_in_the_text():
    a = group("pgtest01", caption="전경", section="tech_importance")
    b = group("pgtest02", start=1, caption="절차", section="method")
    sections = [sec("tech_importance", "현황임 (사진 1)."), sec("method", "절차임 (사진 2).")]
    moved = [a.model_copy(update={"section": "expected_management"}), b]
    out = rules.renumber_sections(sections, [a, b], moved, ORDER)
    assert texts(out[0]) == ["현황임 (사진 2)."] and texts(out[1]) == ["절차임 (사진 1)."]
    new = group("pgtest03", start=2, caption="새 사진", section="objective")
    out = rules.renumber_sections(sections, [a, b], [a, b, new], ORDER)
    assert texts(out[1]) == ["절차임 (사진 3)."]
    assert rules.renumber_sections(sections, [a, b], [a, b], ORDER) == sections


def test_group_position_follows_its_paragraph_through_edits():
    before = sec("method", "하나임.", "둘임 (사진 1).", "셋임.")
    assert rules.reanchor(before, sec("method", "새 문장임.", "하나임.", "둘임.", "셋임."), 2) == 3
    assert rules.reanchor(before, sec("method", "하나임.", "셋임."), 2) == 1  # 앞 문단이 지워짐
    assert rules.reanchor(before, sec("method", "전혀 다른 글임."), 2) == 0
    assert rules.reanchor(before, sec("method", "셋임."), None) is None
    assert rules.reanchor(before, sec("method", "셋임."), 0) == 0
    assert rules.reanchor(before, sec("method", "하나임.", "둘임.", "셋임."), 9) == 3


# ── 프롬프트 구획 ─────────────────────────────────────────
def test_prompt_block_carries_only_words_never_file_names():
    groups = [
        group(
            "pgtest01",
            2,
            caption="교량 받침부 균열",
            section="tech_importance",
            labels=["상행", "하행"],
        ),
        group("pgtest02", 3, start=2, kind="sequence", caption="수동 점검 절차", section="method"),
        group("pgtest03", start=5, section="method"),  # 설명이 없다 — 넣지 않는다
    ]
    block = rules.prompt_block(groups, ORDER)
    assert block.splitlines()[0] == "[현황 사진 설명]"
    assert "사진 1 (나란히 2장): 교량 받침부 균열 — (가) 상행, (나) 하행" in block
    assert "사진 2 (순서 3장): 수동 점검 절차" in block and "사진 3" not in block
    assert "괄호 표시" not in block  # 진단·과제안 추천에는 인용 규칙을 주지 않는다
    for g in groups:
        assert g.id not in block
        assert all(p.id not in block for p in g.photos)


def test_compose_block_is_limited_to_the_section_and_states_the_rules():
    groups = [
        group("pgtest01", caption="교량 받침부 균열", section="tech_importance"),
        group("pgtest02", start=1, caption="수동 점검 절차", section="method"),
    ]
    block = rules.prompt_block(groups, ORDER, section="method", cite=True)
    assert "사진 2 (나란히 1장): 수동 점검 절차" in block and "받침부" not in block
    assert "(사진 2)" in block and "목록에 없는 사진 번호" in block and "수량·장소" in block
    assert rules.prompt_block(groups, ORDER, section="objective", cite=True) == ""
    assert rules.prompt_block([], ORDER) == ""


# ── 배치 격자 ─────────────────────────────────────────────
@pytest.mark.parametrize(
    ("kind", "count", "rows", "photo_share"),
    [
        ("side", 1, ((0,),), 0.70),
        ("side", 2, ((0, 1),), 0.49),
        ("side", 3, ((0, 1, 2),), 0.32),
        ("side", 4, ((0, 1), (2, 3)), 0.49),
        ("sequence", 1, ((0,),), 0.70),
        ("sequence", 2, ((0, 1),), 0.475),
        ("sequence", 3, ((0, 1, 2),), 0.30),
        ("sequence", 4, ((0, 1), (2, 3)), 0.45),
        ("sequence", 5, ((0, 1, 2), (3, 4)), 0.85 / 3),
        ("sequence", 6, ((0, 1, 2), (3, 4, 5)), 0.85 / 3),
    ],
)
def test_grid_by_kind_and_count(kind, count, rows, photo_share):
    grid = rules.layout(kind, count)
    assert grid.rows == rows
    assert grid.photo_share == pytest.approx(photo_share)
    assert max(len(r) for r in grid.rows) <= 3  # 한 줄 최대 3장
    assert sum(share for _k, share in grid.columns) == pytest.approx(grid.block_share)
    assert grid.block_share == (0.70 if count == 1 else 1.0)
    shown = [i for row in grid.cells for name, i in row if name == "photo"]
    assert shown == list(range(count))  # 모든 사진이 읽는 순서대로 한 번씩


def test_sequence_puts_arrows_between_photos_and_at_the_end_of_a_continued_row():
    def marks(kind, count):
        return ["".join(name[0] for name, _i in row) for row in rules.layout(kind, count).cells]

    assert marks("sequence", 3) == ["papap"]
    assert marks("sequence", 4) == ["papa", "pape"]  # 윗줄 끝의 화살표 = 다음 줄로 이어짐
    assert marks("sequence", 5) == ["papapa", "papeee"]
    assert marks("sequence", 6) == ["papapa", "papape"]
    assert marks("side", 3) == ["pgpgp"] and marks("side", 4) == ["pgp", "pgp"]
    assert rules.ARROW == "→"


def test_grid_rejects_counts_outside_the_kind_limit():
    for kind, count in (("side", 0), ("side", 5), ("sequence", 7), ("grid", 2)):
        with pytest.raises(ValueError):
            rules.layout(kind, count)
    assert rules.layout_for(group("pgtest01", 3)).per_row == 3


# ── 자르기·크기 ───────────────────────────────────────────
def sized(*sizes: tuple[int, int]) -> list[Photo]:
    return [Photo(id=pid(i), width=w, height=h) for i, (w, h) in enumerate(sizes)]


def test_cell_aspect_keeps_one_photo_whole_and_balances_many():
    assert rules.cell_aspect(sized((2000, 1500))) == pytest.approx(4 / 3)  # 1장: 제 비율
    assert rules.cell_aspect(sized((1500, 2000))) == pytest.approx(3 / 4)
    assert rules.cell_aspect(sized((2000, 500))) == pytest.approx(16 / 9)  # 너무 길면 끝값
    assert rules.cell_aspect(sized((2000, 1500), (2000, 1500))) == pytest.approx(4 / 3)
    assert rules.cell_aspect(sized((2000, 1500), (1500, 2000))) == pytest.approx(1.0)  # 가로+세로
    assert rules.cell_aspect(sized((2000, 1500), (2000, 1125))) == pytest.approx(3 / 2)
    assert rules.cell_aspect([Photo(id=pid(1)), Photo(id=pid(2))]) == pytest.approx(4 / 3)


def test_crop_cuts_only_the_overflowing_side_and_follows_the_focus():
    assert rules.crop_box(2000, 1500, 4 / 3) == (0, 0, 2000, 1500)  # 비율이 같으면 그대로
    assert rules.crop_box(2000, 1500, 16 / 9) == (0, 188, 2000, 1125)  # 가운데 기준
    assert rules.crop_box(1500, 2000, 4 / 3, 0.5, 0.0) == (0, 0, 1500, 1125)  # 위로 붙임
    assert rules.crop_box(1500, 2000, 4 / 3, 0.5, 1.0) == (0, 875, 1500, 1125)  # 아래로 붙임
    assert rules.crop_box(2000, 500, 1.0, 0.0, 0.5) == (0, 0, 500, 500)
    assert rules.crop_box(2000, 500, 1.0, 1.0, 0.5) == (1500, 0, 500, 500)
    with pytest.raises(ValueError):
        rules.crop_box(0, 0, 4 / 3)


def test_crop_box_always_stays_inside_the_photo():
    for w, h in ((2000, 1500), (1500, 2000), (2000, 500), (37, 2000), (1, 1)):
        for aspect in rules.ASPECTS:
            for fx, fy in ((0, 0), (0.5, 0.5), (1, 1), (0.33, 0.9)):
                left, top, cw, ch = rules.crop_box(w, h, aspect, fx, fy)
                assert left >= 0 and top >= 0 and cw >= 1 and ch >= 1
                assert left + cw <= w and top + ch <= h


def test_photos_in_a_group_share_one_height():
    body = 43606  # 본문 폭 153.8mm
    grid = rules.layout("sequence", 5)
    size = rules.measure(grid, 4 / 3, body, label_height=1600, row_gap=400)
    assert size.width <= body and size.photo_width == round(body * 0.85 / 3)
    assert size.photo_height == round(size.photo_width / (4 / 3))
    assert size.height == 2 * (size.photo_height + 1600) + 400
    single = rules.measure(rules.layout("side", 1), 4 / 3, body)
    assert single.width == round(body * 0.7) and single.height == single.photo_height


def test_group_shrinks_to_the_space_left_or_moves_to_the_next_page():
    body = 43606
    grid = rules.layout("sequence", 5)
    kw = {"label_height": 1600, "row_gap": 400}
    full = rules.measure(grid, 4 / 3, body, **kw)
    assert rules.fit_scale(grid, 4 / 3, body, full.height, **kw) == 1.0
    scale = rules.fit_scale(grid, 4 / 3, body, 20000, **kw)
    assert scale is not None and 0.7 <= scale < 1.0
    assert rules.measure(grid, 4 / 3, body, scale=scale, **kw).height <= 20000
    assert rules.fit_scale(grid, 4 / 3, body, 10000, **kw) is None  # 너무 작아진다 — 다음 쪽으로
    assert rules.fit_scale(grid, 4 / 3, body, 3000, **kw) is None
