"""HWPX 섹션 XML 을 **글자 위치로** 읽는 가벼운 스캐너 (ADR 0090).

양식 원본의 칸만 채우려면(ADR 0077 원칙: 양식의 단락·글자 모양·표 구조는 건드리지 않는다) XML 을
파서로 읽어 다시 쓰는 대신, 바꿀 자리의 글자 위치만 알아내 그 구간만 갈아 끼운다. 이 모듈은 태그의
시작·끝 위치로 나무(Node)를 만들고, 단락의 글자(Ch — 글자마다 원문 구간)를 돌려주고, 구간 교체 목록
(Edit)을 한 번에 적용한다. 바꾸지 않은 구간은 원본과 글자 하나까지 같다.

원본 XML 은 호출하는 쪽이 defusedxml 로 well-formed 임을 먼저 확인한다(`hwpx.verify_hwpx`). 주석·
CDATA·처리 명령이 든 섹션은 읽지 않고 거부한다 — 한/글이 만든 양식에는 없다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from xml.sax.saxutils import escape  # nosec B406

P, RUN, T, TBL, TR, TC = "hp:p", "hp:run", "hp:t", "hp:tbl", "hp:tr", "hp:tc"
SUBLIST, LINESEG = "hp:subList", "hp:linesegarray"
# <hp:t> 안에서 글자 노릇을 하는 요소 → 견줄 때의 글자
TEXT_ELEMENTS: dict[str, str] = {
    "hp:tab": "\t",
    "hp:lineBreak": "\n",
    "hp:nbSpace": "\u00a0",
    "hp:fwSpace": "\u3000",
    "hp:hyphen": "-",
}
# 글만 든 단락에 나올 수 있는 요소 (이것만 있으면 통째로 지워도 양식 구조를 잃지 않는다)
PLAIN_TAGS = frozenset(
    {RUN, T, LINESEG, "hp:lineseg", "hp:markpenBegin", "hp:markpenEnd", *TEXT_ELEMENTS}
)
# 이것이 든 단락은 글만 바꾸는 방식으로 채우지 않는다 (표·그림·글상자)
OBJECT_TAGS = frozenset({TBL, SUBLIST, "hp:pic", "hp:container", "hp:equation", "hp:ole"})

_TOKEN = re.compile(
    r"<(/?)([A-Za-z_][\w.\-]*(?::[\w.\-]+)?)"
    r"((?:\s+[\w:.\-]+\s*=\s*(?:\"[^\"]*\"|'[^']*'))*)\s*(/?)>"
)
_UNSUPPORTED = ("<!--", "<![CDATA[")
_ENTITY = re.compile(r"&(#[xX][0-9A-Fa-f]+|#[0-9]+|[A-Za-z]+);|[^&]", re.S)
_NAMED = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'"}
_SPACE = re.compile(r"\s+")
_DOTS = str.maketrans({c: "·" for c in "・ㆍ⋅∙•‧"})


def _same_style(char_pr: str) -> str:
    return char_pr


class ScanError(ValueError):
    """섹션 XML 을 이 스캐너로 읽을 수 없다 (주석·CDATA·짝이 맞지 않는 태그)."""


class EditConflict(ValueError):
    """두 교체가 같은 자리를 건드린다 — 등록 정보의 칸이 겹쳤다."""

    def __init__(self, owners: Iterable[str]):
        self.owners = tuple(sorted(set(owners)))
        super().__init__("같은 칸을 두 항목이 채우려 합니다: " + ", ".join(self.owners))


@dataclass(slots=True, eq=False)
class Node:
    """요소 하나. start = 여는 태그의 '<', open_end = 여는 태그 '>' 다음, close_start = 닫는 태그의
    '<', end = 닫는 태그 '>' 다음. 빈 요소(<a/>)는 open_end == close_start == end."""

    tag: str
    start: int
    open_end: int
    close_start: int = -1
    end: int = -1
    parent: Node | None = None
    children: list[Node] = field(default_factory=list)
    selfclosing: bool = False

    def kids(self, tag: str) -> list[Node]:
        return [c for c in self.children if c.tag == tag]

    def child(self, tag: str) -> Node | None:
        return next((c for c in self.children if c.tag == tag), None)

    def walk(self) -> Iterator[Node]:
        """자신을 뺀 모든 후손 (문서 순서)."""
        stack = list(reversed(self.children))
        while stack:
            node = stack.pop()
            yield node
            stack.extend(reversed(node.children))

    def up(self, tag: str) -> Node | None:
        """가장 가까운 조상 가운데 tag 인 것."""
        node = self.parent
        while node is not None and node.tag != tag:
            node = node.parent
        return node


@dataclass(frozen=True, slots=True)
class Ch:
    """단락의 글자 하나와 그 원문 구간 [a, b). 엔티티(&amp;)·글자 요소(<hp:tab/>)도 한 글자다."""

    ch: str
    a: int
    b: int


@dataclass(frozen=True, slots=True)
class Edit:
    """원문 [start, end) 을 text 로 바꾼다 (text 는 escape 를 거쳐 XML 로 쓸 수 있는 글).
    shared = 여러 항목이 함께 내도 되는 교체(줄 배치 캐시 지우기) — 그 밖의 같은 교체는 겹침이다."""

    start: int
    end: int
    text: str
    owner: str = ""
    shared: bool = False


class Doc:
    """섹션 XML 한 장(또는 그 조각)의 나무. `root` 아래로 읽고, 바꿀 구간은 Edit 로 모은다."""

    def __init__(self, xml: str):
        if any(mark in xml for mark in _UNSUPPORTED) or xml.find("<?", 1) > 0:
            raise ScanError("주석·CDATA·처리 명령이 든 섹션은 채우지 않습니다.")
        self.xml = xml
        self.root = Node(tag="", start=0, open_end=0, close_start=len(xml), end=len(xml))
        self.paragraphs: list[Node] = []
        self.tables: list[Node] = []
        self._compact: dict[int, str] = {}
        # 값을 넣을 때 쓰는 글자 모양 바꾸기 (id → id). 기본은 양식의 모양 그대로
        self.restyle: Callable[[str], str] = _same_style
        stack = [self.root]
        for m in _TOKEN.finditer(xml):
            closing, tag, _attrs, selfclosing = m.groups()
            if closing:
                node = stack.pop() if len(stack) > 1 else None
                if node is None or node.tag != tag:
                    raise ScanError("태그의 짝이 맞지 않습니다.")
                node.close_start, node.end = m.start(), m.end()
                continue
            node = Node(tag=tag, start=m.start(), open_end=m.end(), parent=stack[-1])
            stack[-1].children.append(node)
            if tag == P:
                self.paragraphs.append(node)
            elif tag == TBL:
                self.tables.append(node)
            if selfclosing:
                node.close_start = node.end = m.end()
                node.selfclosing = True
            else:
                stack.append(node)
        if len(stack) != 1:
            raise ScanError("닫히지 않은 태그가 있습니다.")

    # ── 읽기 ──
    def raw(self, node: Node) -> str:
        return self.xml[node.start : node.end]

    def open_tag(self, node: Node) -> str:
        return self.xml[node.start : node.open_end]

    def attr(self, node: Node, name: str) -> str | None:
        m = re.search(rf'\s{re.escape(name)}\s*=\s*"([^"]*)"', self.open_tag(node))
        return m.group(1) if m else None

    def int_attr(self, node: Node | None, name: str, default: int = 0) -> int:
        value = self.attr(node, name) if node is not None else None
        try:
            return int(value) if value is not None else default
        except ValueError:
            return default

    def attr_edit(self, node: Node | None, name: str, value: str, owner: str = "") -> Edit | None:
        """여는 태그의 속성 값만 바꾸는 Edit (속성이 없으면 None)."""
        if node is None:
            return None
        m = re.search(rf'\s{re.escape(name)}\s*=\s*"([^"]*)"', self.open_tag(node))
        if not m:
            return None
        return Edit(node.start + m.start(1), node.start + m.end(1), escape(value), owner)

    def texts(self, p: Node) -> list[Node]:
        """단락 자신의 글 노드(<hp:t>) — 단락 → run → t. 단락이 품은 표 안의 글은 들지 않는다."""
        return [t for run in p.kids(RUN) for t in run.kids(T)]

    def chars(self, p: Node) -> list[Ch]:
        """단락 자신의 글자들 (원문 구간과 함께)."""
        out: list[Ch] = []
        for t in self.texts(p):
            cursor = t.open_end
            for child in t.children:
                self._decode(cursor, child.start, out)
                if child.tag in TEXT_ELEMENTS:
                    out.append(Ch(TEXT_ELEMENTS[child.tag], child.start, child.end))
                cursor = child.end
            self._decode(cursor, t.close_start, out)
        return out

    def _decode(self, a: int, b: int, out: list[Ch]) -> None:
        for m in _ENTITY.finditer(self.xml, a, b):
            name = m.group(1)
            if name is None:
                ch = m.group(0)
            elif name[0] == "#":
                try:
                    ch = chr(int(name[2:], 16) if name[1] in "xX" else int(name[1:]))
                except (ValueError, OverflowError):
                    ch = "\ufffd"
            else:
                ch = _NAMED.get(name, "\ufffd")
            out.append(Ch(ch, m.start(), m.end()))

    def text(self, p: Node) -> str:
        return "".join(c.ch for c in self.chars(p))

    def compact(self, p: Node) -> str:
        """견주기용 단락 글 — 공백을 모두 뺀 것 (양식의 벌려 쓴 머리글을 견딘다)."""
        key = id(p)
        if key not in self._compact:
            self._compact[key] = squeeze(self.text(p))
        return self._compact[key]


def squeeze(text: str) -> str:
    """공백을 모두 빼고 가운뎃점 변종을 하나로 — 머리글 견주기용."""
    return _SPACE.sub("", text).translate(_DOTS)


def find_label(chars: list[Ch], label: str, start: int = 0) -> tuple[int, int] | None:
    """글자 목록에서 label(공백 무시)의 [i, j) — start 번째 글자부터 찾는다."""
    want = squeeze(label)
    if not want:
        return None
    index = [k for k in range(start, len(chars)) if squeeze(chars[k].ch)]
    have = "".join(squeeze(chars[k].ch) for k in index)
    pos = have.find(want)
    if pos < 0:
        return None
    # squeeze 는 글자 하나를 글자 하나(또는 없음)로 바꾸므로 위치가 그대로 대응한다
    return index[pos], index[pos + len(want) - 1] + 1


def is_plain(p: Node) -> bool:
    """글만 든 단락인가 — 통째로 지우거나 갈아도 양식 구조를 잃지 않는다."""
    return all(node.tag in PLAIN_TAGS for node in p.walk())


def holds_object(p: Node) -> bool:
    """표·그림·글상자를 품은 단락인가."""
    return any(node.tag in OBJECT_TAGS for node in p.walk())


def groups(chars: list[Ch]) -> list[tuple[int, int]]:
    """글자들을 원문에서 붙어 있는 구간끼리 묶는다 → [(a, b), …]."""
    out: list[tuple[int, int]] = []
    for c in chars:
        if out and out[-1][1] == c.a:
            out[-1] = (out[-1][0], c.b)
        else:
            out.append((c.a, c.b))
    return out


def apply_edits(xml: str, edits: Iterable[Edit]) -> str:
    """교체 목록을 한 번에 적용. 겹치면 EditConflict — 글자까지 같은 교체가 둘이어도 겹침이다
    (두 항목이 한 칸을 가리키거나, 한 표를 두 항목이 늘리는 경우를 조용히 합치지 않는다).
    함께 써도 되는 교체(shared — 줄 배치 캐시 지우기)만 한 번으로 친다."""
    unique: dict[tuple[int, int, str], Edit] = {}
    for e in edits:
        seen = unique.setdefault((e.start, e.end, e.text), e)
        if seen is not e and not (seen.shared and e.shared):
            raise EditConflict([seen.owner, e.owner])
    ordered = sorted(unique.values(), key=lambda e: (e.start, e.end))
    out: list[str] = []
    pos = 0
    prev: Edit | None = None
    for e in ordered:
        if prev is not None and (
            e.start < prev.end or (e.start == prev.start and e.end == prev.end)
        ):
            raise EditConflict([prev.owner, e.owner])
        out.append(xml[pos : e.start])
        out.append(e.text)
        pos = e.end
        prev = e
    out.append(xml[pos:])
    return "".join(out)
