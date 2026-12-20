"""공유와 의견 규칙 (ADR 0103) — 권한 표 전체·받는 사람 확인·글 정리·이름표·본문 항목.
자료는 지어낸 것."""

from __future__ import annotations

import pytest

from rra.domain.models.form import FormSpec
from rra.domain.models.shares import WHOLE_KEY, Share, ShareComment
from rra.domain.rules import shares as rules
from rra.domain.rules.shares import ShareRejected

OWNER, A, B = "staff-aaaaaaaaaaaa", "staff-bbbbbbbbbbbb", "staff-cccccccccccc"
DOC = "d-aaaaaaaaaaaa"

# 사람 → (역할, 계정 종류) — 브리핑의 여섯 사람
PEOPLE = {
    "owner": (rules.role_of(doc_owner=OWNER, viewer=OWNER, kind="staff", level=None), "staff"),
    "viewer": (rules.role_of(doc_owner=OWNER, viewer=A, kind="staff", level="view"), "staff"),
    "commenter": (rules.role_of(doc_owner=OWNER, viewer=B, kind="staff", level="comment"), "staff"),
    "admin": (rules.role_of(doc_owner=OWNER, viewer="local", kind="admin", level=None), "admin"),
    "guest": (
        rules.role_of(doc_owner=OWNER, viewer="guest-e2e", kind="guest", level="comment"),
        "guest",
    ),
    "stranger": (rules.role_of(doc_owner=OWNER, viewer=A, kind="staff", level=None), "staff"),
}
# 할 일마다 허락되는 사람 — 나머지는 모두 거절
EXPECTED = {
    "read": {"owner", "viewer", "commenter", "admin"},
    "comment": {"owner", "commenter"},
    "edit_own_comment": {"owner", "commenter"},
    "edit_others_comment": set(),
    "delete_others_comment": {"owner"},  # 부적절한 글을 내리는 자리 — 고치기는 여전히 아무도
    "resolve": {"owner"},
    "edit_body": {"owner", "admin"},  # 관리자는 과제 폴더 틀의 규칙(소유자와 같다) 그대로
    "manage": {"owner"},
}


def test_roles_of_the_six_people():
    assert {k: v[0] for k, v in PEOPLE.items()} == {
        "owner": "owner",
        "viewer": "viewer",
        "commenter": "commenter",
        "admin": "admin",
        "guest": "none",  # 공용 계정은 공유가 걸려 있어도 받는 사람이 아니다
        "stranger": "none",
    }


@pytest.mark.parametrize("action", rules.ACTIONS)
@pytest.mark.parametrize("person", sorted(PEOPLE))
def test_the_whole_permission_table(person, action):
    role, kind = PEOPLE[person]
    assert rules.allows(role, action, kind=kind) is (person in EXPECTED[action]), (person, action)


def test_table_covers_every_action():
    assert set(EXPECTED) == set(rules.ACTIONS)


def test_guest_owner_keeps_only_body_rights():
    """공용 계정이 주인인 문서 — 본문 읽기·고치기(틀 규칙)만, 공유·의견 일은 모두 거절."""
    role = rules.role_of(doc_owner="guest-e2e", viewer="guest-e2e", kind="guest", level=None)
    assert role == "owner"
    allowed = {a for a in rules.ACTIONS if rules.allows(role, a, kind="guest")}
    assert allowed == {"read", "edit_body"}


def _comment(author: str, seq: int = 1, **kw) -> ShareComment:
    return ShareComment(
        doc_id=DOC, item_key="whole", author=author, author_seq=seq, body="의견", **kw
    )


@pytest.mark.parametrize(
    ("person", "author", "resolved", "ok"),
    [
        ("commenter", B, False, True),  # 자기 의견
        ("commenter", A, False, False),  # 남 의견
        ("commenter", B, True, False),  # 해결 표시가 붙은 자기 의견 — 다시 연 뒤에
        ("owner", OWNER, False, True),
        ("owner", B, False, False),  # 주인도 남의 의견은 고치지 못한다(해결 표시만)
        ("viewer", A, False, False),  # 보기만 — 자기 의견이라도(권한이 내려간 뒤) 못 고친다
        ("admin", B, False, False),
        ("stranger", A, False, False),
    ],
)
def test_changing_a_comment(person, author, resolved, ok):
    role, kind = PEOPLE[person]
    viewer = {"commenter": B, "owner": OWNER, "viewer": A, "admin": "local", "stranger": A}[person]
    c = _comment(author, resolved_at="2026-12-21T00:00:00Z" if resolved else None)
    assert rules.can_change_comment(role, c, viewer=viewer, kind=kind) is ok


@pytest.mark.parametrize(
    ("person", "author", "resolved", "ok"),
    [
        ("commenter", B, False, True),  # 자기 의견
        ("commenter", B, True, False),  # 해결 표시가 붙은 자기 의견 — 다시 연 뒤에
        ("commenter", OWNER, False, False),  # 주인의 의견
        ("commenter", A, False, False),  # 다른 받은 사람의 의견
        ("owner", B, False, True),  # 주인은 남의 의견을 지울 수 있다
        ("owner", B, True, True),  # 해결 표시와 관계없이
        ("owner", OWNER, True, False),  # 자기 의견은 해결 전에만(고치기와 같은 조건)
        ("viewer", B, False, False),
        ("admin", B, False, False),
        ("stranger", B, False, False),
    ],
)
def test_deleting_a_comment(person, author, resolved, ok):
    role, kind = PEOPLE[person]
    viewer = {"commenter": B, "owner": OWNER, "viewer": A, "admin": "local", "stranger": A}[person]
    c = _comment(author, resolved_at="2026-12-21T00:00:00Z" if resolved else None)
    assert rules.can_delete_comment(role, c, viewer=viewer, kind=kind) is ok
    assert not (author != viewer and rules.can_change_comment(role, c, viewer=viewer, kind=kind))


def test_guest_owner_cannot_delete_others_comments():
    role = rules.role_of(doc_owner="guest-e2e", viewer="guest-e2e", kind="guest", level=None)
    assert not rules.can_delete_comment(role, _comment(B), viewer="guest-e2e", kind="guest")


# ── 받는 사람 ───────────────────────────────────────────────
def test_target_must_be_a_registered_other_staff_account():
    assert rules.check_target(sharer=OWNER, sharer_kind="staff", target=A) == A
    with pytest.raises(ShareRejected, match="자기 자신"):
        rules.check_target(sharer=OWNER, sharer_kind="staff", target=OWNER)
    with pytest.raises(ShareRejected, match="등록된 사번 계정을 찾지 못했습니다"):
        rules.check_target(sharer=OWNER, sharer_kind="staff", target=None)
    with pytest.raises(ShareRejected, match="사번 계정 사용자에게만"):
        rules.check_target(sharer=OWNER, sharer_kind="staff", target="guest-e2e")
    for kind in ("guest", "admin"):  # 공용 계정·관리자는 공유하는 사람이 아니다
        with pytest.raises(ShareRejected, match="사번 계정으로 로그인"):
            rules.check_target(sharer="guest-e2e", sharer_kind=kind, target=A)


def test_level_must_be_view_or_comment():
    assert rules.check_level("view") == "view" and rules.check_level("comment") == "comment"
    for bad in ("edit", "", None, "VIEW"):
        with pytest.raises(ShareRejected):
            rules.check_level(bad)
    assert rules.level_label("view") == "보기만" and rules.level_label("comment") == "의견 쓰기"


def test_failures_are_counted_in_the_window():
    assert not rules.too_many_failures([0, 1, 2], 10, 4)
    assert rules.too_many_failures([0, 1, 2, 3], 10, 4)
    assert not rules.too_many_failures([0, 1, 2, 3], 3700, 4)  # 한 시간이 지난 것은 세지 않는다


# ── 글 정리 ────────────────────────────────────────────────
def test_comment_is_cleaned_and_bounded():
    assert rules.clean_comment("  첫 줄\r\n\x07둘째\u200b 줄\n\n\n\n셋째\t끝 ", 100) == (
        "첫 줄\n둘째 줄\n\n셋째 끝"
    )
    with pytest.raises(ShareRejected, match="적어 주십시오"):
        rules.clean_comment(" \n\x00 ", 100)
    assert rules.clean_comment("가" * 10, 10) == "가" * 10
    with pytest.raises(ShareRejected, match="10자 이하"):
        rules.clean_comment("가" * 11, 10)


def test_memo_is_one_line_and_bounded():
    assert rules.clean_memo("  기획\n 담당\x07 ", 20) == "기획 담당"
    assert rules.clean_memo("", 20) == ""
    with pytest.raises(ShareRejected, match="3자 이하"):
        rules.clean_memo("가나다라", 3)


def test_ids_and_item_keys():
    assert rules.is_share_id("s-0123456789ab") and not rules.is_share_id("c-0123456789ab")
    assert rules.is_comment_id("c-0123456789ab") and not rules.is_comment_id("c-../../etc")
    assert rules.is_item_key("purpose") and rules.is_item_key(WHOLE_KEY)
    assert not rules.is_item_key("Purpose") and not rules.is_item_key("a/b")


# ── 순번·이름표 ─────────────────────────────────────────────
def _share(recipient: str, seq: int) -> Share:
    return Share(doc_id=DOC, owner=OWNER, recipient=recipient, seq=seq)


def test_seq_never_reuses_a_revoked_number_and_keeps_a_returning_commenter():
    assert rules.seq_for(A, [], []) == 1
    assert rules.seq_for(B, [_share(A, 1)], []) == 2
    # A(1번)를 거두고 B 를 공유 — 1번 의견이 남아 있으면 B 는 2번
    assert rules.seq_for(B, [], [_comment(A, 1)]) == 2
    # A 를 다시 공유 — 전에 남긴 의견의 순번(1)을 그대로
    assert rules.seq_for(A, [_share(B, 2)], [_comment(A, 1)]) == 1


def test_author_labels_depend_on_who_is_looking():
    mine = _comment(B, 2)
    assert rules.author_label(mine, viewer=B) == "나"
    assert rules.author_label(mine, viewer=OWNER) == "직원 2"
    assert rules.author_label(mine, viewer=OWNER, memos={2: "기획"}) == "직원 2 (기획)"
    assert rules.author_label(_comment(OWNER, 0), viewer=B) == "문서 작성자"
    assert rules.recipient_label(3) == "직원 3"


def test_notice_title_keeps_one_short_line():
    assert rules.notice_title(rules.NOTICE_SHARED, "") == "문서를 공유받았습니다"
    title = rules.notice_title(rules.NOTICE_SHARED, "배수\n개선 " + "가" * 200)
    assert title.startswith("문서를 공유받았습니다 — 배수 개선 가") and title.endswith("…")
    assert len(title) <= 200 and "\n" not in title
    assert rules.doc_link(DOC) == f"/shares/docs/{DOC}"


# ── 본문 항목 ───────────────────────────────────────────────
FORM = FormSpec.model_validate(
    {
        "id": "test_form",
        "number": "시험 서식",
        "name": "시험 문서",
        "sections": [
            {"key": "title", "title": "과제명", "kind": "text", "group": "일반"},
            {"key": "purpose", "title": "목적", "kind": "paragraphs"},
            {
                "key": "plan",
                "title": "일정",
                "kind": "table",
                "columns": [{"key": "step", "title": "단계"}, {"key": "when", "title": "시기"}],
            },
            {
                "key": "type",
                "title": "구분",
                "kind": "choice",
                "options": [{"key": "a", "label": "기본"}, {"key": "b", "label": "수시"}],
            },
            {"key": "sign", "title": "서명", "kind": "blank"},
        ],
    }
)


def test_body_items_of_a_form_doc_skip_blank_items_and_end_with_whole():
    values = {
        "title": "선로 배수 개선",
        "purpose": ["배수를 고친다", "침하를 줄인다"],
        "plan": [{"step": "조사", "when": "1분기"}, {"step": "", "when": ""}],
        "type": ["b"],
        "sign": "적으면 안 되는 칸",
    }
    items = rules.body_items(kind="report", content={"values": values}, form=FORM)
    assert [i.key for i in items] == ["title", "purpose", "plan", "type", WHOLE_KEY]
    text = {i.key: i.text for i in items}
    assert text["purpose"] == "배수를 고친다\n침하를 줄인다"
    assert text["plan"] == "단계: 조사 · 시기: 1분기"
    assert text["type"] == "수시"
    assert items[0].group == "일반" and items[-1].title == "문서 전체" and items[-1].text == ""
    assert "적으면 안 되는 칸" not in str(items)


def test_body_items_tolerate_odd_stored_values():
    values = {"title": ["가", "나"], "purpose": "한 줄", "plan": "표가 아님", "type": "zz"}
    text = {
        i.key: i.text for i in rules.body_items(kind="x", content={"values": values}, form=FORM)
    }
    assert text == {"title": "가 나", "purpose": "한 줄", "plan": "", "type": "", WHOLE_KEY: ""}


def test_body_items_of_sections_and_of_other_docs():
    content = {
        "sections": [
            {"key": "summary", "sentences": [{"text": "요약 하나"}, {"text": "요약 둘"}]},
            {"key": "Bad Key", "sentences": [{"text": "버린다"}]},
            {"key": "domestic", "sentences": []},
        ]
    }
    items = rules.body_items(
        kind="trend_report", content=content, form=None, section_titles={"summary": "요약"}
    )
    assert [(i.key, i.title, i.text) for i in items] == [
        ("summary", "요약", "요약 하나\n요약 둘"),
        ("domestic", "구획", ""),
        (WHOLE_KEY, "문서 전체", ""),
    ]
    other = rules.body_items(
        kind="expected_outcomes",
        content={"candidates": [{"title": "특허 후보", "note": "버린다"}, {"text": "논문 후보"}]},
        form=None,
    )
    assert [(i.key, i.text) for i in other] == [(WHOLE_KEY, "특허 후보\n논문 후보")]
    refined = rules.body_items(
        kind="refined_proposal",
        content={"final": {"title": "다듬은 과제명"}, "original": {"title": "옛 과제명"}},
        form=None,
        proposal_form=FORM,
    )
    assert refined[0].text == "다듬은 과제명"


def test_check_item_accepts_only_items_of_the_doc():
    items = rules.body_items(kind="report", content={"values": {}}, form=FORM)
    assert rules.check_item(items, "purpose") == "purpose"
    assert rules.check_item(items, WHOLE_KEY) == WHOLE_KEY
    for bad in ("sign", "nope", "", None, "../x"):
        with pytest.raises(ShareRejected, match="없는 항목"):
            rules.check_item(items, bad)
    assert rules.item_title(items, "purpose") == "목적"
    assert rules.item_title(items, "gone") == "문서 전체"
