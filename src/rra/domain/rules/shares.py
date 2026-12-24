"""공유와 의견 규칙 (ADR 0103) — 누가 무엇을 할 수 있는가·받는 사람 확인·글 정리·이름표·본문 항목.
순수 함수.

권한 표(`allows(role, action, kind=)`) 한 곳이 판정한다. 역할(`role_of`):

| 역할 | 누구 |
|---|---|
| owner | 문서 주인(소유자 키가 같다) |
| commenter | `comment` 권한으로 공유받은 사번 계정 |
| viewer | `view` 권한으로 공유받은 사번 계정 |
| admin | 관리자 토큰 — 공유·의견은 읽기만 |
| none | 그 밖(남·공유받지 않은 사람·공용 계정) |

| 할 일 | owner | commenter | viewer | admin | none |
|---|---|---|---|---|---|
| read(본문·의견 읽기) | ○ | ○ | ○ | ○ | × |
| comment(의견 쓰기) | ○ | ○ | × | × | × |
| edit_own_comment(자기 의견 고치기·지우기) | ○ | ○ | × | × | × |
| edit_others_comment(남의 의견 고치기) | × | × | × | × | × |
| delete_others_comment(남의 의견 지우기) | ○ | × | × | × | × |
| resolve(해결·다시 열기) | ○ | × | × | × | × |
| edit_body(본문 고치기) | ○ | × | × | ○(틀 규칙) | × |
| manage(공유 만들기·권한 바꾸기·거두기) | ○ | × | × | × | × |

공용 계정은 공유하는 사람도 받는 사람도 아니다 — 공용 계정이 주인인 문서는 본문 읽기·고치기(틀의
소유자 규칙)만 남고 공유·의견 일은 모두 거절이다. 관리자의 본문 고치기는 과제 폴더 틀의
규칙(관리자는 소유자와 같다, `project_docs.allows`)을 그대로 적은 것이다 — 공유 화면에는 본문
고치기 단추가 없다.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, Literal

from rra.domain.models.form import FormSection, FormSpec
from rra.domain.models.shares import (
    LEVEL_LABELS,
    LEVELS,
    WHOLE_KEY,
    WHOLE_TITLE,
    Share,
    ShareComment,
    ShareItem,
    ShareLevel,
)
from rra.domain.rules.auth_policy import STAFF_PREFIX

Role = Literal["owner", "commenter", "viewer", "admin", "none"]
Action = Literal[
    "read",
    "comment",
    "edit_own_comment",
    "edit_others_comment",
    "delete_others_comment",
    "resolve",
    "edit_body",
    "manage",
]
ROLES: tuple[Role, ...] = ("owner", "commenter", "viewer", "admin", "none")
ACTIONS: tuple[Action, ...] = (
    "read",
    "comment",
    "edit_own_comment",
    "edit_others_comment",
    "delete_others_comment",
    "resolve",
    "edit_body",
    "manage",
)
_TABLE: dict[str, frozenset[str]] = {
    "owner": frozenset(
        {
            "read",
            "comment",
            "edit_own_comment",
            "delete_others_comment",
            "resolve",
            "edit_body",
            "manage",
        }
    ),
    "commenter": frozenset({"read", "comment", "edit_own_comment"}),
    "viewer": frozenset({"read"}),
    "admin": frozenset({"read", "edit_body"}),
    "none": frozenset(),
}
# 공유·의견 일 — 사번 계정만 한다(공용 계정이 주인인 문서에서도 거절)
SHARE_ACTIONS: frozenset[str] = frozenset(
    {
        "comment",
        "edit_own_comment",
        "edit_others_comment",
        "delete_others_comment",
        "resolve",
        "manage",
    }
)
ROLE_LABELS: dict[str, str] = {
    "owner": "내 문서",
    "commenter": "공유받은 문서 · 의견 쓰기",
    "viewer": "공유받은 문서 · 보기만",
    "admin": "관리자 보기",
    "none": "",
}
STAFF_OWNER_PREFIX = STAFF_PREFIX.replace(":", "-", 1)  # 사번 계정의 소유자 키 앞머리 "staff-"
SHARED_BY_LABEL = "직원"  # 받은 사람에게 보이는 공유한 사람 — 이름·사번 없이
OWNER_LABEL = "문서 작성자"
ME_LABEL = "나"

# 화면 문구 (사번을 되돌려 쓰지 않는다)
UNKNOWN_STAFF = "등록된 사번 계정을 찾지 못했습니다. 사번을 확인해 주십시오."
SELF_SHARE = "자기 자신에게는 공유할 수 없습니다."
STAFF_ONLY_TARGET = "사번 계정 사용자에게만 공유할 수 있습니다."
STAFF_ONLY_SHARER = "사번 계정으로 로그인하면 공유할 수 있습니다."
BAD_LEVEL = "권한은 '보기만' 또는 '의견 쓰기'입니다."
EMPTY_COMMENT = "의견을 적어 주십시오."
MEMO_TOO_LONG = "메모 이름은 {n}자 이하로 적어 주십시오."
COMMENT_TOO_LONG = "의견은 {n}자 이하로 적어 주십시오."
UNKNOWN_ITEM = "이 문서에 없는 항목입니다."

_ID = re.compile(r"[sc]-[0-9a-f]{12}")
_ITEM_KEY = re.compile(r"[a-z][a-z0-9_]{0,63}")
_CONTROL = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]"
)
_BLANK_RUN = re.compile(r"\n{3,}")
MAX_ITEMS = 200  # 공유 보기 화면의 본문 항목 수 상한
MAX_ITEM_TEXT = 20_000  # 항목 하나의 글자 수 상한(서식 렌더러와 같다)
MAX_WHOLE_LINES = 400
CUT_LINE = "이하 줄임"


class ShareRejected(ValueError):
    """공유·의견을 그렇게 할 수 없다 — 메시지는 화면 문구다(사번·내부 이름 없음)."""


# ── 역할·권한 ───────────────────────────────────────────────
def role_of(*, doc_owner: str, viewer: str, kind: str, level: ShareLevel | None) -> Role:
    """그 사람이 이 문서에 갖는 역할. `level` 은 그 사람에게 걸린 공유의 권한(없으면 None)."""
    if kind == "admin":
        return "admin"
    if viewer and viewer == doc_owner:
        return "owner"
    if kind != "staff" or level is None:
        return "none"
    return "commenter" if level == "comment" else "viewer"


def allows(role: Role, action: Action, *, kind: str = "staff") -> bool:
    """그 역할로 `action` 을 할 수 있는가. `kind` 는 그 사람의 계정 종류(공용 계정은 공유·의견 일을
    하지 못한다)."""
    if action in SHARE_ACTIONS and kind != "staff":
        return False
    return action in _TABLE.get(role, frozenset())


def can_change_comment(role: Role, comment: ShareComment, *, viewer: str, kind: str) -> bool:
    """의견 고치기 — 자기 의견만, 해결 표시가 붙은 의견은 다시 연 뒤에. 남의 의견은 아무도 고치지
    못한다(문서 주인도)."""
    if comment.resolved:
        return False
    action: Action = "edit_own_comment" if comment.author == viewer else "edit_others_comment"
    return allows(role, action, kind=kind)


def can_delete_comment(role: Role, comment: ShareComment, *, viewer: str, kind: str) -> bool:
    """의견 지우기 — 자기 의견은 고치기와 같은 조건(해결 전), 남의 의견은 문서 주인만(부적절한 글을
    내리는 자리 — 해결 표시와 관계없이)."""
    if comment.author == viewer:
        return can_change_comment(role, comment, viewer=viewer, kind=kind)
    return allows(role, "delete_others_comment", kind=kind)


# ── 받는 사람 ───────────────────────────────────────────────
def check_target(*, sharer: str, sharer_kind: str, target: str | None) -> str:
    """공유받을 사람의 소유자 키를 확인한다. target 은 등록된 사번이면 그 소유자 키, 아니면 None.
    등록되지 않은 사번·자기 자신·사번 계정이 아닌 사람이면 ShareRejected(사번을 되돌려 쓰지
    않는다)."""
    if sharer_kind != "staff":
        raise ShareRejected(STAFF_ONLY_SHARER)
    if not target:
        raise ShareRejected(UNKNOWN_STAFF)
    if target == sharer:
        raise ShareRejected(SELF_SHARE)
    if not target.startswith(STAFF_OWNER_PREFIX):
        raise ShareRejected(STAFF_ONLY_TARGET)
    return target


def check_level(value: object) -> ShareLevel:
    if value not in LEVELS:
        raise ShareRejected(BAD_LEVEL)
    return value  # type: ignore[return-value]


def level_label(level: str) -> str:
    return LEVEL_LABELS.get(level, "")


def too_many_failures(times: Iterable[float], now: float, limit: int, window: float = 3600) -> bool:
    """등록되지 않은 사번을 넣은 시각들 — 최근 `window` 초 안에 `limit` 번 이상이면 잠시 막는다."""
    return sum(1 for t in times if now - t < window) >= limit


# ── 번호·꼴 ────────────────────────────────────────────────
def is_share_id(value: object) -> bool:
    return isinstance(value, str) and value.startswith("s-") and _ID.fullmatch(value) is not None


def is_comment_id(value: object) -> bool:
    return isinstance(value, str) and value.startswith("c-") and _ID.fullmatch(value) is not None


def is_item_key(value: object) -> bool:
    return isinstance(value, str) and _ITEM_KEY.fullmatch(value) is not None


# ── 글 정리 ────────────────────────────────────────────────
def _strip_controls(text: str) -> str:
    text = unicodedata.normalize("NFC", str(text or "")).replace("\r\n", "\n").replace("\r", "\n")
    return _CONTROL.sub("", text.replace("\t", " "))


def clean_comment(text: object, max_chars: int) -> str:
    """의견 글 — 제어 문자 제거·줄바꿈 맞춤·빈 줄 셋 이상은 둘로. 비었거나 길면 ShareRejected."""
    lines = [ln.rstrip() for ln in _strip_controls(str(text or "")).split("\n")]
    body = _BLANK_RUN.sub("\n\n", "\n".join(lines)).strip()
    if not body:
        raise ShareRejected(EMPTY_COMMENT)
    if len(body) > max_chars:
        raise ShareRejected(COMMENT_TOO_LONG.format(n=max_chars))
    return body


def clean_memo(text: object, max_chars: int) -> str:
    """메모 이름 — 한 줄, 공백 하나로. 길면 ShareRejected."""
    memo = " ".join(_strip_controls(str(text or "")).split())
    if len(memo) > max_chars:
        raise ShareRejected(MEMO_TOO_LONG.format(n=max_chars))
    return memo


# ── 순번·이름표 ─────────────────────────────────────────────
def seq_for(recipient: str, shares: Iterable[Share], comments: Iterable[ShareComment]) -> int:
    """받는 사람의 순번("직원 n"). 그 사람이 전에 의견을 남겼으면 그때의 순번을 다시 쓰고(공유를
    거뒀다가 다시 줘도 이름표가 같다), 아니면 지금 걸린 공유와 남아 있는 의견에 쓰인 가장 큰
    순번 + 1. 그래서 의견이 남은 순번은 남에게 다시 주지 않지만, 의견 없이 거둔(또는 의견을 다 지운)
    사람의 순번은 다시 쓰일 수 있다 — 그 번호로 화면에 남은 글이 없어 이름표가 섞이지 않는다."""
    shares, comments = list(shares), list(comments)
    for c in comments:
        if c.author == recipient and c.author_seq > 0:
            return c.author_seq
    used = [s.seq for s in shares] + [c.author_seq for c in comments]
    return max(used, default=0) + 1


def recipient_label(seq: int, memo: str = "") -> str:
    base = f"직원 {int(seq)}"
    return f"{base} ({memo})" if memo else base


def author_label(
    comment: ShareComment, *, viewer: str, memos: Mapping[int, str] | None = None
) -> str:
    """의견을 쓴 사람의 이름표 — 보는 사람 자신이면 "나", 문서 주인이면 "문서 작성자", 받은 사람은
    "직원 n"(문서 주인에게는 메모 이름을 덧붙인다 — `memos` 는 주인에게만 준다)."""
    if comment.author == viewer:
        return ME_LABEL
    if comment.author_seq == 0:
        return OWNER_LABEL
    return recipient_label(comment.author_seq, (memos or {}).get(comment.author_seq, ""))


def open_count(comments: Iterable[ShareComment]) -> int:
    return sum(1 for c in comments if not c.resolved)


# ── 알림 ───────────────────────────────────────────────────
NOTICE_SHARED = "문서를 공유받았습니다"
NOTICE_COMMENT = "공유한 문서에 새 의견이 있습니다"
NOTICE_RESOLVED = "남긴 의견이 해결 표시되었습니다"
NOTICE_TITLE_MAX = 80  # 알림 제목에 넣는 문서 제목의 글자 수 상한
DOC_LINK = "/shares/docs/{doc_id}"


def notice_title(head: str, doc_title: str) -> str:
    """알림함 한 줄 — "머리말 — 문서 제목"(제목은 한 줄로 줄여서). 메일에는 실리지 않는다
    (알림 포트의 사용자 메일은 고정 문구)."""
    title = " ".join(_strip_controls(doc_title).split())
    if len(title) > NOTICE_TITLE_MAX:
        title = title[: NOTICE_TITLE_MAX - 1].rstrip() + "…"
    return f"{head} — {title}" if title else head


def doc_link(doc_id: str) -> str:
    return DOC_LINK.format(doc_id=doc_id)


# ── 본문 항목 (읽기 전용) ───────────────────────────────────
def _clip(text: str) -> str:
    return text[:MAX_ITEM_TEXT]


def _clip_lines(text: str) -> str:
    """상한을 넘으면 줄 단위로 자르고 끝에 "이하 줄임" — 금액이 중간에서 잘려
    다른 수로 읽히지 않게."""
    if len(text) <= MAX_ITEM_TEXT:
        return text
    room = MAX_ITEM_TEXT - len(CUT_LINE) - 1
    head = text[: room + 1].rpartition("\n")[0]
    return f"{head}\n{CUT_LINE}" if head else CUT_LINE


def _plain(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, str | int | float):
        return str(value).strip()
    return ""


def section_text(section: FormSection, value: Any) -> str:
    """서식 항목 값 → 읽을 글. 모양이 어긋난 값은 읽을 수 있는 만큼만(저장된 값을 믿지 않는다)."""
    if section.kind == "blank":
        return ""
    if section.kind == "text":
        if isinstance(value, list | tuple):
            return " ".join(_plain(v) for v in value if _plain(v))
        return _plain(value)
    if section.kind == "paragraphs":
        items = value if isinstance(value, list | tuple) else [value]
        return "\n".join(p for p in (_plain(v) for v in items) if p)
    if section.kind == "choice":
        items = value if isinstance(value, list | tuple) else [value]
        labels = [o.label for key in items if (o := section.option(str(key))) is not None]
        return ", ".join(labels)
    # table — {행 key: {열: 글}} 또는 [{열: 글}]
    rows = value
    if section.rows and isinstance(value, Mapping):
        rows = [
            {"_row": r.title, **(value.get(r.key) or {})}
            for r in section.rows
            if isinstance(value.get(r.key), Mapping)
        ]
    if not isinstance(rows, list | tuple):
        return ""
    lines: list[str] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        cells = [
            f"{c.title}: {_plain(row.get(c.key))}"
            for c in section.columns
            if _plain(row.get(c.key))
        ]
        if cells:
            head = f"{row['_row']} — " if row.get("_row") else ""
            lines.append(head + " · ".join(cells))
    return "\n".join(lines)


def _form_items(form: FormSpec, values: Mapping[str, Any]) -> list[ShareItem]:
    return [
        ShareItem(
            key=s.key,
            title=s.title,
            text=_clip(section_text(s, values.get(s.key))),
            group=s.group,
        )
        for s in form.sections
        if s.kind != "blank" and s.key != WHOLE_KEY
    ]


_TEXT_LEAVES = frozenset({"text", "title", "summary", "body", "description", "name"})


def _leaves(value: Any, out: list[str], depth: int = 0) -> None:
    if depth > 12 or len(out) >= MAX_WHOLE_LINES:
        return
    if isinstance(value, Mapping):
        for key, sub in value.items():
            if key in _TEXT_LEAVES and isinstance(sub, str):
                text = " ".join(sub.split())
                if text and text not in out:
                    out.append(text)
            elif isinstance(sub, Mapping | list | tuple):
                _leaves(sub, out, depth + 1)
    elif isinstance(value, list | tuple):
        for sub in value:
            _leaves(sub, out, depth + 1)


def body_items(
    *,
    kind: str,
    content: Mapping[str, Any] | None,
    form: FormSpec | None,
    proposal_form: FormSpec | None = None,
    section_titles: Mapping[str, str] | None = None,
    own_items: Sequence[ShareItem] | None = None,
) -> list[ShareItem]:
    """공유 보기 화면에 그릴 본문 항목 — 맨 끝은 늘 '문서 전체'(문서 전체에 다는 의견의 자리).

    - 부르는 쪽이 그 종류의 항목을 넘기면(`own_items` — 산출내역) 그것만(본문을 따로 읽지 않는다).
    - 서식이 있는 문서(`content.values`): 서식 항목마다(서명·확정 칸 같은 빈칸 항목은 뺀다).
    - 문서 다듬기(`refined_proposal`): 최종 글(`content.final`)을 제안서 서식 항목으로.
    - 구획이 있는 문서(`content.sections` — 연구동향보고서): 구획 key 마다 문장을 이어서
      (`section_titles` 가 구획 이름).
    - 그 밖: '문서 전체' 하나에 본문의 글 칸(text·title·summary …)을 모아서.
    """
    content = content if isinstance(content, Mapping) else {}
    items: list[ShareItem] = []
    values = content.get("values")
    final = content.get("final")
    sections = content.get("sections")
    if own_items is not None:
        items = [
            i.model_copy(update={"text": _clip_lines(i.text)})
            for i in own_items
            if i.key != WHOLE_KEY
        ]
    elif form is not None and isinstance(values, Mapping):
        items = _form_items(form, values)
    elif kind == "refined_proposal" and proposal_form is not None and isinstance(final, Mapping):
        items = _form_items(proposal_form, final)
    elif isinstance(sections, list):
        titles = section_titles or {}
        for raw in sections:
            if not isinstance(raw, Mapping):
                continue
            key = raw.get("key")
            if not is_item_key(key) or key == WHOLE_KEY or any(i.key == key for i in items):
                continue
            sentences = raw.get("sentences")
            lines = (
                [_plain(s.get("text")) for s in sentences if isinstance(s, Mapping)]
                if isinstance(sentences, list)
                else [_plain(raw.get("text"))]
            )
            title = titles.get(key) or _plain(raw.get("title")) or "구획"
            items.append(
                ShareItem(key=key, title=title, text=_clip("\n".join(x for x in lines if x)))
            )
    whole = ""
    if not items and own_items is None:
        found: list[str] = []
        _leaves(content, found)
        whole = _clip("\n".join(found))
    return [*items[:MAX_ITEMS], ShareItem(key=WHOLE_KEY, title=WHOLE_TITLE, text=whole)]


def item_title(items: Iterable[ShareItem], key: str) -> str:
    for item in items:
        if item.key == key:
            return item.title
    return WHOLE_TITLE


def check_item(items: Iterable[ShareItem], key: object) -> str:
    """의견을 달 항목 key — 지금 본문에 있는 항목만(문서 전체 포함)."""
    if not is_item_key(key) or all(i.key != key for i in items):
        raise ShareRejected(UNKNOWN_ITEM)
    return str(key)
