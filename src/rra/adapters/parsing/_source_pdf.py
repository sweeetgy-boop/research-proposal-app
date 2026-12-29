"""PDF 쪽의 자리 계산 (ADR 0135) — 글 방향, 줄 모으기, 단 나누기, 선·그림 뭉치. 파일을 모른다.

자리는 모두 **읽는 틀**로 옮겨 다룬다: 세워 쓴 글(옆으로 눕혀 넣은 표)은 그 글이 가로로 읽히는
좌표로 돌린 뒤 가로쓰기와 똑같이 읽는다. 돌린 각도(`turn`)는 PDF 좌표에서 글이 나아가는 쪽이다 —
0 오른쪽 · 90 위 · 180 왼쪽 · 270 아래.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from rra.domain.models.source_raw import RawFigure, RawTable
from rra.domain.rules import source_script

type Box = tuple[float, float, float, float]

NEAR = 24  # 이만큼(pt) 안에 있는 선·도형은 한 그림으로 본다 (막대 사이의 틈)
CELL = 4.0  # 뭉치를 찾는 눈금(pt)
SCRIPT_GAP = 0.2  # 첨자가 앞 글에서 떨어질 수 있는 만큼 (글자 크기의)
FEW, MANY = 4, 10  # 두 단으로 볼 수 있는 / 줄이 짧아도 두 단으로 보는 줄 수
SAME_SPOT = 0.15  # 같은 글자가 이만큼(글자 크기의) 안에 또 있으면 겹쳐 찍은 것이다
TOUCH = 0.15  # 이보다 좁은 틈은 이어 쓴 글이다


@dataclass(slots=True, frozen=True)
class Mark:
    """위첨자 하나 — 적힌 글과 줄 안의 자리."""

    raw: str
    start: int
    end: int

    def moved(self, by: int) -> Mark:
        return Mark(self.raw, self.start + by, self.end + by)


@dataclass(slots=True, eq=False)
class Line:
    text: str  # 끝의 빈칸을 그대로 둔다 — 낱말 가운데서 줄이 바뀌었는지 알려 준다
    box: Box  # 이 글의 읽는 틀에서
    size: float
    bold: bool
    base: float = 0.0  # 글자 밑줄의 세로 자리
    gap: bool = False  # 사이가 크게 벌어져 있다 (목차의 쪽번호)
    turn: int = 0
    place: Box = (0, 0, 0, 0)  # 쪽의 읽는 틀에서 (그림·표와 견줄 때)
    lane: int = 0  # 몇 번째로 읽는 덩어리인가 (단)
    marks: tuple[Mark, ...] = ()  # 위첨자로 적힌 것 (각주 번호일 수 있다)
    lead: source_script.Script = ""  # 맨 앞의 작은 글이 앞 조각에 붙는 첨자인가
    head: tuple[float, float] = (0.0, 0.0)  # 맨 앞 글의 (크기, 밑줄 자리)
    tail: tuple[float, float] = (0.0, 0.0)  # 첨자를 뺀 마지막 글의 것 — 뒤에 붙는 첨자를 견준다
    doubts: int = 0  # 한 수인지 두 수인지 확실하지 않은 이음

    @property
    def middle(self) -> float:
        return (self.box[1] + self.box[3]) / 2


@dataclass(slots=True)
class Placed:
    """자리가 있는 표·그림."""

    box: Box
    item: RawTable | RawFigure
    lane: int = 0
    marks: tuple[float, ...] = ()  # 표의 세로줄 자리


@dataclass(slots=True)
class Page:
    """쪽 하나를 한 방향으로 읽은 것. 가로 글과 세워 쓴 글이 섞인 쪽은 둘이 된다."""

    number: int
    turn: int
    width: float
    height: float
    lines: list[Line] = field(default_factory=list)
    objects: list[Placed] = field(default_factory=list)
    # 덩어리마다 0 왼쪽 단 · 1 오른쪽 단 · 2 쪽 전체 너비
    sides: list[int] = field(default_factory=lambda: [2])
    notes: list[Line] = field(default_factory=list)
    rules: list[Box] = field(default_factory=list)  # 짧은 가로줄 (각주를 가르는 줄)
    loose: bool = False  # 선 없는 표로 보이는 것을 줄 차례로 읽었다

    @property
    def lanes(self) -> int:
        return len(self.sides)


# ── 상자 ───────────────────────────────────────────────────
def inside(box: Box, x: float, y: float, slack: float = 1.0) -> bool:
    return box[0] - slack <= x <= box[2] + slack and box[1] - slack <= y <= box[3] + slack


def area(box: Box) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def union(a: Box, b: Box) -> Box:
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def center(box: Any) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def touch(a: Box, b: Box, slack: float = 1.5) -> bool:
    return (
        a[0] <= b[2] + slack
        and b[0] <= a[2] + slack
        and a[1] <= b[3] + slack
        and b[1] <= a[3] + slack
    )


def turned(box: Any, turn: int, wide: float, high: float) -> Box:
    """PDF 좌표의 상자 → 읽는 틀. wide·high 는 돌리기 전 쪽의 크기."""
    x0, y0, x1, y1 = box
    if turn == 90:
        return high - y1, x0, high - y0, x1
    if turn == 180:
        return wide - x1, high - y1, wide - x0, high - y0
    if turn == 270:
        return y0, wide - x1, y1, wide - x0
    return x0, y0, x1, y1


def unturned(box: Box, turn: int, wide: float, high: float) -> Box:
    if turn == 90:
        return box[1], high - box[2], box[3], high - box[0]
    if turn == 270:
        return wide - box[3], box[0], wide - box[1], box[2]
    return turned(box, turn, wide, high)


def direction(way: Sequence[float]) -> int | None:
    """글이 나아가는 쪽. 비스듬하면 None."""
    if abs(way[0]) >= 0.99:
        return 0 if way[0] > 0 else 180
    if abs(way[1]) >= 0.99:
        return 90 if way[1] < 0 else 270
    return None


def upright(matrix: Sequence[float], turn: int) -> bool:
    """그림이 읽는 쪽에서 보아 바로 놓였는가 (돌리거나 뒤집지 않았는가)."""
    a, b, c, d = matrix[:4]
    wide, high = (a * a + b * b) ** 0.5, (c * c + d * d) ** 0.5
    if not wide or not high:
        return True
    across = {0: a, 90: -b, 180: -a, 270: b}[turn] / wide
    down = {0: d, 90: c, 180: -d, 270: -c}[turn] / high
    return across > 0.99 and down > 0.99


def clusters(boxes: Sequence[Box], near: float = NEAR) -> list[tuple[Box, list[int]]]:
    """가까이 있는 상자를 한 덩어리로 — (덩어리, 든 상자의 번호). 눈금에 칠해 이어진 곳을 찾으므로
    상자가 몇만 개여도 느려지지 않는다."""
    if not boxes:
        return []
    left, top = min(b[0] for b in boxes), min(b[1] for b in boxes)
    unit = max(
        CELL, (max(b[2] for b in boxes) - left) / 400, (max(b[3] for b in boxes) - top) / 400
    )
    grow = near / 2
    rows: dict[int, int] = {}
    spans = []
    for box in boxes:
        a, b = int((box[0] - left - grow) / unit) + 9, int((box[2] - left + grow) / unit) + 9
        c, d = int((box[1] - top - grow) / unit) + 9, int((box[3] - top + grow) / unit) + 9
        spans.append((a, c))
        mask = ((1 << (b - a + 1)) - 1) << a
        for r in range(c, d + 1):
            rows[r] = rows.get(r, 0) | mask
    label = _components(rows)
    groups: dict[int, list[int]] = {}
    for n, spot in enumerate(spans):
        groups.setdefault(label(spot[1], spot[0]), []).append(n)
    out = []
    for members in groups.values():
        box = boxes[members[0]]
        for n in members[1:]:
            box = union(box, boxes[n])
        out.append((box, members))
    return _merge(out, near)


def gather(boxes: Sequence[Box], near: float) -> list[tuple[Box, list[int]]]:
    """맞닿은 상자를 한 덩어리로. 수가 많으면 눈금으로 먼저 모은다."""
    if len(boxes) > 400:
        return clusters(boxes, near)
    return _merge([(box, [n]) for n, box in enumerate(boxes)], near)


def _components(rows: dict[int, int]) -> Any:
    """칠한 눈금의 이어진 덩어리 — 줄마다의 토막을 위아래로 잇는다."""
    parent: list[int] = []

    def find(n: int) -> int:
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    runs: dict[int, list[tuple[int, int, int]]] = {}
    for r in sorted(rows):
        bits, at, made = rows[r], 0, []
        while bits:
            skip = (bits & -bits).bit_length() - 1
            bits >>= skip
            at += skip
            long = (~bits & (bits + 1)).bit_length() - 1
            parent.append(len(parent))
            made.append((at, at + long - 1, len(parent) - 1))
            bits >>= long
            at += long
        for a, b, n in made:
            for c, d, m in runs.get(r - 1, ()):
                if a <= d and c <= b:
                    parent[find(n)] = find(m)
        runs[r] = made

    def label(row: int, col: int) -> int:
        return next(find(n) for a, b, n in runs[row] if a <= col <= b)

    return label


def _merge(groups: list[tuple[Box, list[int]]], near: float) -> list[tuple[Box, list[int]]]:
    """둘러싼 상자끼리 다시 가까우면 합친다."""
    while len(groups) <= 2000:
        merged: list[tuple[Box, list[int]]] = []
        for box, members in groups:
            rest = []
            for other, others in merged:
                if touch(box, other, near):
                    box, members = union(box, other), [*others, *members]
                else:
                    rest.append((other, others))
            merged = [*rest, (box, members)]
        if len(merged) == len(groups):
            break
        groups = merged
    return groups


# ── 줄 ─────────────────────────────────────────────────────
def _look(spans: Iterable[dict[str, Any]]) -> tuple[float, float]:
    """줄의 본디 글자 크기와 밑줄 자리 — 글자 수가 가장 많은 크기(같으면 큰 쪽)."""
    sizes: Counter[float] = Counter()
    bases: dict[float, float] = {}
    for span in spans:
        n = sum(not c.isspace() for c in span["text"])
        size = round(span["size"], 1)
        if n:
            sizes[size] += n
            bases.setdefault(size, span["base"])
    size = max(sizes, key=lambda s: (sizes[s], s), default=0.0)
    big = max(sizes, default=0.0)  # "10⁻³" 처럼 첨자가 더 긴 줄
    if big and source_script.by_place(size, bases[size], big, bases[big]):
        size = big
    return size, bases.get(size, 0.0)


def read_line(line: dict[str, Any], turn: int, wide: float, high: float) -> Line | None:
    """글자 정보의 줄 하나 → 줄 조각. 첨자는 유니코드로."""
    spans = []
    for span in line["spans"]:
        text = "".join(c["c"] for c in span["chars"]) if "chars" in span else span["text"]
        # 빈칸은 옆 글자의 자리를 따라가기도 한다 — 글자의 밑줄 자리를 본다
        letters = [c for c in span.get("chars", ()) if not c["c"].isspace()]
        x, y = letters[0]["origin"] if letters else span["origin"]
        base = turned((x, y, x, y), turn, wide, high)[1]
        spans.append({**span, "text": text.replace("\xa0", " "), "base": base})
    size, base = _look(spans)
    if not size:
        return None
    out, marks, chars, bold, doubts = "", [], 0, 0, 0
    last: dict[str, Any] | None = None
    lead: source_script.Script = ""
    box: Box | None = None
    for span in spans:
        text = span["text"]
        n = sum(not c.isspace() for c in text)
        # 바로 앞의 글에 견준다 — 큰 글 옆의 작은 글은 줄의 다른 글보다 작아도 첨자가 아니다
        main = (last["size"], last["base"]) if last is not None else (size, base)
        script = source_script.by_place(span["size"], span["base"], *main) if n else ""
        script = script if source_script.plausible(text) else ""
        if script and not out.strip():
            lead = script
        if n and not script and last is not None and _parted(out, text, last, span):
            out += " "  # "87%" 옆의 작은 "2024" — 첨자가 아닌 다른 글이다
            doubts += 1
        written = source_script.write(text, script, bool(out.strip()))
        if script == "super" and out.strip():
            marks.append(_mark(text, written, len(out)))
        out += written
        last = span if n and not script else last
        chars += n
        bold += n if span["flags"] & 16 or "bold" in span["font"].lower() else 0
        if n:
            box = tuple(span["bbox"]) if box is None else union(box, tuple(span["bbox"]))
    if box is None or not chars:
        return None
    own = turned(box, turn, wide, high)
    line = Line(out, own, size, bold == chars, base, turn=turn, marks=tuple(marks), lead=lead)
    first = next(s for s in spans if s["text"].strip())
    line.head, line.doubts = (first["size"], first["base"]), doubts
    line.tail = (last["size"], last["base"]) if last is not None else line.head
    return line


def _mark(raw: str, written: str, at: int) -> Mark:
    lead = len(written) - len(written.lstrip())
    return Mark(raw.strip(), at + lead, at + len(written.rstrip()))


def _parted(out: str, text: str, a: dict[str, Any], b: dict[str, Any]) -> bool:
    """크기나 높이가 다른 두 글이 수끼리 맞닿았는가."""
    if not (out[-1:].isdigit() or out[-1:] in tuple("%.,")) or not text[:1].isdigit():
        return False
    return _differ((a["size"], a["base"]), (b["size"], b["base"]))


def _differ(a: tuple[float, float], b: tuple[float, float]) -> bool:
    """(크기, 밑줄 자리) 가 다른 글인가."""
    size = max(a[0], b[0])
    return abs(a[0] - b[0]) > 0.1 * size or abs(a[1] - b[1]) > 0.1 * size


def _joined(left: Line, right: Line) -> tuple[str, tuple[Mark, ...]] | None:
    """오른쪽 조각이 첨자로 시작하면 그 글을 첨자로 바꾼 것."""
    m = re.match(r"\s*([^\s가-힣]+)", right.text)
    if not right.lead or m is None or right.box[0] - left.box[2] > SCRIPT_GAP * left.size:
        return None
    if source_script.by_place(*right.head, *left.tail) != right.lead:
        return None
    if not source_script.plausible(m[1]):
        return None
    made = source_script.write(m[1], right.lead)
    moved = [k.moved(len(made) - m.end()) for k in right.marks]
    if right.lead == "super":
        moved.insert(0, _mark(m[1], made, 0))
    return made + right.text[m.end() :], tuple(moved)


def attach_scripts(pieces: list[Line]) -> list[Line]:
    """따로 놓인 작은 글자(첨자)를 바로 왼쪽 글에 붙인다. 떨어져 있으면 첨자가 아니다."""
    out = sorted(pieces, key=lambda p: p.box[0])
    for small in list(out):
        for main in out:
            if main is small or small.size > source_script.SMALLER * main.size:
                continue
            space = small.box[0] - main.box[2]
            if not -0.3 * small.size <= space <= SCRIPT_GAP * main.size:
                continue
            if small.box[3] < main.box[1] or small.box[1] > main.box[3]:
                continue
            script = source_script.by_place(small.size, small.base, *main.tail)
            if (
                not script
                or not source_script.plausible(small.text)
                or len(small.text.strip()) > 12
            ):
                continue
            main.text = main.text.rstrip()
            made = source_script.write(small.text, script)
            if script == "super":
                main.marks = (*main.marks, _mark(small.text, made, len(main.text)))
            main.text += made
            main.box = (main.box[0], main.box[1], small.box[2], main.box[3])
            out.remove(small)
            break
    return out


def rows(pieces: list[Line], lane: int = 0) -> list[Line]:
    """같은 높이의 조각을 왼쪽부터 한 줄로 잇는다."""
    found: list[list[Line]] = []
    for piece in sorted(attach_scripts(pieces), key=lambda p: (p.middle, p.box[0])):
        last = found[-1][-1] if found else None
        if last is not None and abs(last.middle - piece.middle) < 0.4 * min(last.size, piece.size):
            found[-1].append(piece)
        else:
            found.append([piece])
    out = []
    for row in found:
        row.sort(key=lambda p: p.box[0])
        line = row[0]
        for piece in row[1:]:
            line = _beside(line, piece)
        line.lane = lane
        out.append(line)
    return out


def _beside(left: Line, right: Line) -> Line:
    """한 줄의 두 조각을 잇는다."""
    space = right.box[0] - left.box[2]
    touching = -0.3 * left.size <= space < TOUCH * left.size
    spaced = left.text[-1:].isspace() or right.text[:1].isspace()
    glue = "" if touching or spaced else " "
    near = not spaced and space < 0.35 * left.size
    doubt = near and left.text[-1:].isdigit() and right.text[:1].isdigit()
    after, marks = right.text, right.marks
    if scripted := _joined(left, right):
        glue, doubt, (after, marks) = "", False, scripted
    elif doubt and _differ(left.tail, right.head):
        glue = " "  # 크기나 높이가 다르면 이어 쓴 수가 아니다
    big = left if len(left.text) >= len(right.text) else right
    at = len(left.text) + len(glue)
    return Line(
        left.text + glue + after,
        union(left.box, right.box),
        big.size,
        left.bold and right.bold,
        big.base,
        left.gap or right.gap or space > 3 * left.size,
        big.turn,
        union(left.place, right.place),
        left.lane,
        (*left.marks, *(k.moved(at) for k in marks)),
        left.lead,
        left.head,
        right.tail,
        left.doubts + right.doubts + doubt,
    )


# ── 글자 ───────────────────────────────────────────────────
def letters(raw: dict[str, Any]) -> Iterable[tuple[dict[str, Any], dict[str, Any]]]:
    """(줄, 토막) 하나씩."""
    for block in raw["blocks"]:
        for line in block.get("lines", ()):
            for span in line["spans"]:
                yield line, span


def overprinted(raw: dict[str, Any]) -> bool:
    """같은 자리에 겹친 글이 있는가 — 있으면 글자마다 보아야 한다."""
    boxes = sorted((s["bbox"] for _, s in letters(raw) if s["text"].strip()), key=lambda b: b[1])
    for n, a in enumerate(boxes):
        for b in boxes[n + 1 :]:
            if b[1] >= a[3]:
                break
            wide, high = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
            if wide > 0 and high > 0 and wide * high > 0.4 * min(area(a), area(b)):
                return True
    return False


def drop_overprint(raw: dict[str, Any]) -> None:
    """겹쳐 찍은 글자(굵게 보이게 하거나 그림자를 넣은 것)를 하나만 남긴다. 같은 글자가 같은 자리에
    있는 것만 — 옆 칸이나 옆자리의 같은 수는 되풀이된 진짜 글이다."""
    seen: dict[tuple[str, int, int], list[tuple[float, float]]] = {}
    for _, span in letters(raw):
        reach = SAME_SPOT * span["size"]
        kept = []
        for char in span["chars"]:
            x, y = char["origin"]
            if not char["c"].isspace():
                at = int(x // 4), int(y // 4)
                near = (
                    spot
                    for i in (-1, 0, 1)
                    for j in (-1, 0, 1)
                    for spot in seen.get((char["c"], at[0] + i, at[1] + j), ())
                )
                if any(abs(x - u) <= reach and abs(y - v) <= reach for u, v in near):
                    continue
                seen.setdefault((char["c"], *at), []).append((x, y))
            kept.append(char)
        span["chars"] = kept


def apart(a: Any, b: Any, size: float) -> bool:
    """이어 쓴 두 글자가 아니다 — 사이가 벌어졌거나 뒤로 돌아갔다."""
    space = max(b[0] - a[2], a[0] - b[2], b[1] - a[3], a[1] - b[3])
    return not -0.3 * size <= space < 0.1 * size


# ── 단 ─────────────────────────────────────────────────────
def arrange(page: Page, pieces: list[Line]) -> None:
    """줄과 표·그림을 읽는 순서의 덩어리로 나눈다. 두 단으로 짠 쪽은 왼쪽 단 다음에 오른쪽 단이고,
    두 단에 걸친 것(가로지르는 제목·넓은 표)은 쪽을 위아래로 가른다."""
    middle = page.width / 2
    left = [p for p in pieces if p.box[2] <= middle + 4]
    right = [p for p in pieces if p.box[0] >= middle - 4]
    across = [p for p in pieces if p.box[2] > middle + 4 and p.box[0] < middle - 4]
    weight = [sum(len(p.text.strip()) for p in side) for side in (left, right)]
    many = min(len(left), len(right)) >= MANY
    if (
        min(len(left), len(right)) < FEW
        or len(across) > 0.15 * len(pieces)
        or min(weight) < 0.4 * max(weight)
    ):
        page.loose = many and _paired(left, right) and not _page_numbers(right)
        page.lines = rows(pieces)
        return
    if not _filled(left, right, middle) and (not many or _paired(left, right)):
        # 두 단이 아니라 선 없는 표다. 확실하지 않아도 표로 본다 — 줄 차례로 읽으면 이름과 값의 짝이
        # 남는다
        page.lines, page.loose = rows(pieces), many
        return

    def side(box: Box) -> int:  # 0 왼쪽 · 1 오른쪽 · 2 걸침
        if box[0] < middle - 10 and box[2] > middle + 10:
            return 2
        return int(center(box)[0] >= middle)

    walls: list[Line | Placed] = [*across, *(o for o in page.objects if side(o.box) == 2)]
    walls.sort(key=lambda w: center(w.box)[1])
    rest: list[Line | Placed] = [*left, *right, *(o for o in page.objects if side(o.box) != 2)]
    lines: list[Line] = []
    sides: list[int] = []

    def put(found: list[Line | Placed], where: int) -> None:
        if found:
            lines.extend(rows([x for x in found if isinstance(x, Line)], len(sides)))
            for thing in found:
                thing.lane = len(sides)
            sides.append(where)

    def columns(limit: float) -> None:
        nonlocal rest
        band = [x for x in rest if center(x.box)[1] < limit]
        rest = [x for x in rest if center(x.box)[1] >= limit]
        put([x for x in band if side(x.box) == 0], 0)
        put([x for x in band if side(x.box) == 1], 1)

    wall: list[Line | Placed] = []
    for thing in walls:
        at = center(thing.box)[1]
        if any(center(x.box)[1] < at for x in rest):
            put(wall, 2)
            wall = []
            columns(at)
        wall.append(thing)
    put(wall, 2)
    columns(float("inf"))
    page.lines, page.sides = lines, sides or [2]


def _paired(left: list[Line], right: list[Line]) -> bool:
    """양쪽 줄의 높이가 맞물리는가."""
    spots = sorted(p.middle for p in left)
    paired = 0
    for piece in right:
        n = bisect_left(spots, piece.middle)
        near = min((abs(s - piece.middle) for s in spots[max(0, n - 1) : n + 1]), default=99.0)
        paired += near < 0.25 * piece.size
    return paired >= 0.6 * min(len(left), len(right))


def _page_numbers(right: list[Line]) -> bool:
    """오른쪽이 목차의 쪽번호인가 — 아래로 갈수록 커지는 수뿐이다."""
    found = [p.text.strip() for p in sorted(right, key=lambda p: p.middle)]
    numbers = [int(x) for x in found if x.isdecimal() and len(x) <= 4]
    return len(numbers) >= 0.8 * len(found) and numbers == sorted(numbers)


def _filled(left: list[Line], right: list[Line], middle: float) -> bool:
    """양쪽 모두 단의 너비를 채운 줄이 많은가 — 표의 칸이면 짧고 들쭉날쭉하다."""
    room = middle - min(p.box[0] for p in left)
    for side in (left, right):
        start, end = min(p.box[0] for p in side), max(p.box[2] for p in side)
        wide = sum(p.box[2] >= end - 2.5 * p.size for p in side)
        if wide < 0.5 * len(side) or end - start < 0.6 * room:
            return False
    return True


# ── 표 ─────────────────────────────────────────────────────
def marks(values: list[float]) -> list[float]:
    out: list[float] = []
    for value in sorted(values):
        if not out or value - out[-1] > 2.5:
            out.append(value)
    return out


def _slot(found: list[float], value: float) -> int:
    return min(range(len(found)), key=lambda n: abs(found[n] - value))


def grid(cells: list[Box]) -> list[tuple[int, int, int, int, Box]]:
    """칸 상자 → (행, 열, 행 병합, 열 병합, 상자)."""
    xs = marks([v for c in cells for v in (c[0], c[2])])
    ys = marks([v for c in cells for v in (c[1], c[3])])
    out = []
    for cell in cells:
        row, col = _slot(ys, cell[1]), _slot(xs, cell[0])
        down, over = _slot(ys, cell[3]) - row, _slot(xs, cell[2]) - col
        if down > 0 and over > 0:
            out.append((row, col, down, over, cell))
    return out
