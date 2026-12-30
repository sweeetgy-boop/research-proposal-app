"""자료마다 다른 숫자 찾기 (ADR 0137) — 순수 함수. **좁게** 찾는다.

같은 항목이라고 볼 수 있는 자리만 견준다. 잘못 짚은 알림이 많으면 아무도 읽지 않는다.
- 글: "<항목>은/는 <수><단위>" 꼴의 문장만. 항목의 말과 붙은 말(연도 등)이 모두 같고, 자리(장·절
  이름)까지 같거나 항목이 세 낱말 이상이면 "다르다". 붙은 말이 한쪽에만 있거나 자리가 일부만 같으면
  "같은 항목인지 확인"(`sure=False`) — 알리기만 하고 문장을 막지 않는다.
- 표: 제목·줄 이름·칸 이름이 모두 같은 칸만.
- 단위를 바꾸어 같은 값, "약 1,200" 과 "1,234" 처럼 어림으로 맞는 값은 다른 숫자가 아니다.
앱은 어느 것이 맞는지 고르지 않는다.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from rra.domain.models.final_report import Ref
from rra.domain.models.final_report_work import NumberConflict, NumberSide
from rra.domain.models.source_doc import SourceBlock, SourceDoc
from rra.domain.rules import numbers as num
from rra.domain.rules.invented_claims import stem
from rra.domain.rules.source_refs import bare_title, one_line, ref_of

_SENTENCE = re.compile(r"(?<=[^\d\s][.!?])\s+")
_ABOUT = re.compile(r"(?:약|대략|거의)\s*$|^\s*(?:여\s|가량|정도|내외)")
# "<항목>은 (약·총·모두) 52건…" — 수 앞에 다른 말이 끼면 무엇의 수인지 확실하지 않다
_STATED = re.compile(
    r"(?P<item>[^,;:]{2,60}?[가-힣A-Za-z)])(?:은|는|이|가)\s+(?P<about>(?:약|대략|거의|총|모두|각각)\s*)?"
    r"(?=\d)"
)
_YEAR = re.compile(r"(?:19|20)\d{2}(?=\s*년|\b)")
_PLAIN = re.compile(r"[-−]?\d{1,3}(?:,\d{3})+(?:\.\d+)?|[-−]?\d+(?:\.\d+)?")
_SMALL = frozenset("그 이 저 및 와 과 의 등 총 전체 모든 각 또 또한 그리고 따라서".split())


@dataclass(frozen=True)
class Stated:
    """한 자료가 말한 숫자 하나."""

    source: str
    words: frozenset[str]  # 항목의 말
    marks: frozenset[str]  # 붙은 말 — 연도
    place: tuple[str, ...]  # 장·절 이름
    item: str
    shown: str
    kind: str
    value: Decimal
    about: bool
    ref: Ref
    table: bool = False


def _tight(text: str) -> str:
    return "".join(text.split())


def _words(text: str) -> frozenset[str]:
    found = (stem(w) for w in re.findall(r"[가-힣A-Za-z0-9]+", _YEAR.sub(" ", text)))
    return frozenset(w for w in found if w and w not in _SMALL and w != "년")


def stated(source: str, doc: SourceDoc) -> list[Stated]:
    out: list[Stated] = []
    captions = {b.id: b for b in doc.blocks if b.kind == "caption"}
    for block in doc.blocks:
        if block.kind in ("paragraph", "list_item"):
            out.extend(_in_text(source, block))
        elif block.table is not None:
            caption = captions.get(block.caption or "")
            title = caption.label.title if caption and caption.label else ""
            if title:
                out.extend(_in_table(source, block, title))
    return out


def _in_text(source: str, block: SourceBlock) -> Iterable[Stated]:
    place = tuple(_tight(bare_title(p)) for p in block.path)
    for sentence in _SENTENCE.split(one_line(block.text)):
        for m in _STATED.finditer(sentence):
            rest = sentence[m.end() :]
            found = num.numbers(rest[:40])
            if not found or not rest.startswith(found[0][0][:1]):
                continue
            shown, (kind, value) = found[0]
            item = one_line(m["item"])
            words = _words(item)
            if kind == "year" or not words:
                continue
            after = rest[len(shown) :]
            yield Stated(
                source, words, frozenset(_YEAR.findall(sentence)), place,
                f"{bare_title(block.path[0])} — {item}" if block.path else item, shown, kind,
                value, bool(_ABOUT.search(m["about"] or "") or _ABOUT.search(after)),
                ref_of(source, block),
            )  # fmt: skip


def _in_table(source: str, block: SourceBlock, title: str) -> Iterable[Stated]:
    table = block.table
    if table is None:
        return
    cells = {(c.row, c.col): c for c in table.cells}
    heads = [_simple(cells.get((0, c))) for c in range(table.cols)]
    names = [_simple(cells.get((r, 0))) for r in range(table.rows)]
    place = tuple(_tight(bare_title(p)) for p in block.path)
    for (r, c), cell in cells.items():
        if not r or not c or cell.row_span > 1 or cell.col_span > 1:
            continue
        row, col, text = names[r], heads[c], one_line(cell.text)
        if not row or not col or names.count(row) > 1 or heads.count(col) > 1:
            continue
        if _PLAIN.fullmatch(text) is None:
            found = num.numbers(text)
            if len(found) != 1 or _tight(found[0][0]) != _tight(text):
                continue
            kind, value = found[0][1]
        else:
            kind, value = "", Decimal(text.replace(",", "").replace("−", "-"))
        yield Stated(
            source, frozenset(map(_tight, (title, row, col))), frozenset(), place,
            f"{title} — {row}, {col}", text, kind, value, False, ref_of(source, block), True,
        )  # fmt: skip


def _simple(cell) -> str:
    if cell is None or cell.row_span > 1 or cell.col_span > 1:
        return ""
    return one_line(cell.text)


def _close(a: Stated, b: Stated) -> bool:
    """같은 값이거나, 어림한 쪽의 자리에서 맞는 값."""
    if a.value == b.value:
        return True
    for rough, exact in ((a, b), (b, a)):
        if rough.about:
            digits = rough.value.normalize().as_tuple()
            step = Decimal(10) ** int(digits.exponent)
            if abs(rough.value - exact.value) < step:
                return True
    return False


def _same_item(a: Stated, b: Stated, alone: bool) -> bool | None:
    """True 같은 항목 · None 확실하지 않음 · False 다른 항목.
    alone: 두 자료가 저마다 이 항목을 한 번씩만 말한다 — 장 이름이 달라도 같은 항목일 수 있다."""
    if a.table != b.table or a.words != b.words or a.kind != b.kind:
        return False
    if a.table:
        return True
    if a.marks != b.marks:
        return None if (a.marks <= b.marks or b.marks <= a.marks) and _share(a, b) else False
    if a.place[-1:] == b.place[-1:] and a.place[:1] == b.place[:1]:
        return True
    if not alone:  # 장마다 되풀이되는 "셋째 해의 건수" — 다른 장의 것은 다른 항목이다
        return False
    if len(a.words) >= 3:
        return True
    return None if _share(a, b) else False


def _share(a: Stated, b: Stated) -> bool:
    return bool(set(a.place) & set(b.place))


@dataclass
class _Group:
    first: Stated
    sure: bool
    sides: list[Stated] = field(default_factory=list)


def find(docs: Mapping[str, SourceDoc], limit: int = 200) -> list[NumberConflict]:
    """올린 자료끼리 견준 결과. 자료 하나 안의 다른 숫자는 보지 않는다."""
    by_words: dict[tuple[bool, frozenset[str]], list[Stated]] = {}
    for sid, doc in docs.items():
        for s in stated(sid, doc):
            by_words.setdefault((s.table, s.words), []).append(s)
    groups: list[_Group] = []
    for found in by_words.values():
        taken: set[int] = set()
        alone = max(Counter(s.source for s in found).values()) == 1
        for i, a in enumerate(found):
            if i in taken:
                continue
            group = _Group(a, True, [a])
            for j in range(i + 1, len(found)):
                b = found[j]
                same = _same_item(a, b, alone) if a.source != b.source else False
                if same is False or j in taken:
                    continue
                group.sides.append(b)
                group.sure = group.sure and same is True
                taken.add(j)
            if any(not _close(a, b) for b in group.sides):
                groups.append(group)
    groups.sort(key=lambda g: (not g.sure, g.first.ref.source, g.first.ref.block))
    out: list[NumberConflict] = []
    seen: dict[tuple, NumberConflict] = {}
    for group in groups:
        sides = _sides(group.sides)
        # 표의 칸과 그것을 말하는 문장은 한 번에 고른다
        key = (group.first.place[:1], tuple(sorted((s.source, s.value) for s in group.sides)))
        if (old := seen.get(key)) is not None and old.sure == group.sure:
            for side, more in zip(old.sides, sides, strict=False):
                side.refs.extend(r for r in more.refs if r not in side.refs)
            continue
        if len(out) >= limit:
            break
        made = NumberConflict(
            id=_id(group.first, {c.id for c in out}),
            item=group.first.item[:120],
            sides=sides,
            sure=group.sure,
        )
        seen[key] = made
        out.append(made)
    return out


def _id(first: Stated, taken: set[str]) -> str:
    """항목에서 정해지는 번호 — 자료를 더하거나 빼도 같은 항목이면 같다. 차례로 매기면 문단에
    적어 둔 번호가 다른 항목을 가리키게 된다."""
    parts = (
        "표" if first.table else "글",
        *sorted(first.words),
        first.kind,
        *sorted(first.marks),
        *first.place[:1],
        *first.place[-1:],
    )
    base = "n" + hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:10]
    name, n = base, 1
    while name in taken:
        n += 1
        name = f"{base}-{n}"
    return name


def _sides(found: Sequence[Stated]) -> list[NumberSide]:
    sides: dict[Decimal, NumberSide] = {}
    for s in found:
        side = sides.setdefault(s.value, NumberSide(value=s.shown))
        if s.ref not in side.refs:
            side.refs.append(s.ref)
    return list(sides.values())


def keep_choices(new: list[NumberConflict], old: Sequence[NumberConflict]) -> list[NumberConflict]:
    """파일을 더 올려 다시 찾았을 때 이미 고른 것을 잇는다 (항목과 값이 그대로일 때만)."""

    def key(c: NumberConflict) -> tuple:
        return c.item, tuple(sorted(s.value for s in c.sides))

    chosen = {key(c): c for c in old if c.chosen is not None}
    return [
        c.model_copy(update={"chosen": chosen[key(c)].chosen}) if key(c) in chosen else c
        for c in new
    ]


# ── 문장과 견주기 ──────────────────────────────────────────
def _has(text: str, value: str) -> bool:
    """글에 그 값이 있는가 — 표의 "52" 를 "52건" 으로 쓴 것도."""
    want = {v for _, (_, v) in num.numbers(value)} or {
        Decimal(m.replace(",", "").replace("−", "-")) for m in _PLAIN.findall(value)
    }
    have = {v for _, (_, v) in num.numbers(text)}
    have |= {Decimal(m.replace(",", "").replace("−", "-")) for m in _PLAIN.findall(text)}
    return bool(want & have)


def involved(
    text: str, blocks: Iterable[tuple[str, str]], conflicts: Iterable[NumberConflict]
) -> tuple[list[str], list[str]]:
    """그 문장에 걸린 것 — (아직 고르지 않은 항목의 id, 고르지 않은 쪽 값을 쓴 항목의 id).
    blocks: 문장이 근거로 삼은 (파일, 조각)."""
    mine = set(blocks)
    waiting: list[str] = []
    wrong: list[str] = []
    for c in conflicts:
        near = any((r.source, r.block) in mine for s in c.sides for r in s.refs)
        if not c.sure or not near:
            continue
        used = [s.value for s in c.sides if _has(text, s.value)]
        if not used:
            continue
        if c.chosen is None:
            waiting.append(c.id)
        elif c.chosen not in used:
            wrong.append(c.id)
    return waiting, wrong
