"""올린 보고서 한글 파일 → 세칙 별지 제6호서식 항목 값 (ADR 0110) — 순수 함수.

서식 렌더러(`adapters/rendering/form_fill`)가 값을 넣는 자리를 **같은 등록 정보(anchor)로 거꾸로**
읽는다 — 앱이 내려 준 파일을 한/글에서 고쳐 다시 올리는 길이 이 기능의 핵심이다.

    layout = layout_from(짜임)                 # 단락·표·칸 주소
    raw = raw_read(spec, layout, baseline)     # 칸에서 읽은 그대로
    read = finish(spec, raw, baseline)         # 빈칸·안내 글을 거르고 값 모양으로
    read = checked(spec, 자식이 돌려준 JSON)   # 부모가 결과를 다시 맞춘다

**칸 찾기(`raw_read`·`finish`)는 격리 자식 프로세스 안에서 돈다**(`adapters/parsing/_report_worker`
가 이 모듈을 import 한다 — 순수 함수라 자식이 쓸 수 있다). 올린 파일이 만드는 계산은 모두 자식의
시간·메모리 상한 아래에 있고, 부모(API 프로세스)는 결과를 `checked` 로 다시 맞추기만 한다. 규칙은
줄 길이·칸 수에 비례하게 돈다: 줄은 한 번만 정규화하고(`_Line`), 선택 표시는 2,000자 넘는 줄에서
찾지 않는다.

두 가지 짜임을 읽는다:
- **양식 원본을 채운 파일**(`form`): 머리글 칸의 오른쪽(`right`)·아래(`below`) 칸, 머리글과 같은
  단락(`same`), 머리글 단락 뒤(`after` — 다음 머리글 앞까지), 표 주소(`row`·`col`), 머리행 아래
  자료 행.
- **앱의 항목 정리본**(`outline` — 양식 원본이 없는 서버가 내려 준 파일): 왼쪽 칸 = 항목 이름,
  오른쪽 칸 = 값.

지키는 것:
- 머리글은 **같음 > 앞머리 > 들어 있음** 순으로 맞춘다 — 값 안에 머리글 낱말이 들어 있어도 칸을
  잘못 잡지 않게(렌더러는 빈 양식만 보므로 '들어 있음'으로 충분하지만 읽는 쪽은 채워진 파일을 본다).
- 양식에 인쇄된 안내 글은 값이 아니다. 안내 글 문장을 저장소에 옮겨 적지 않으려고 **빈 양식을 같은
  규칙으로 읽은 것**(`baseline`)과 견줘 거른다 — 서버에 양식 원본이 있을 때만 된다(없으면 정리본만
  내려 주므로 안내 글이 든 파일이 생기지 않는다).
- 모르는 값은 빈칸. 선택 표시를 알아볼 수 없으면 그 칸만 비우고 `unclear`, 칸을 못 찾으면
  `not_found`, 칸 하나가 5,000자를 넘으면 자르지 않고 비우고 `too_long`. 비워 두는 칸(blank)은 읽지
  않는다.
- 중간·완료는 사용자가 고른다. 파일의 서식 이름 줄이 "완료 보고서"·"중간 보고서" 한쪽으로만 고쳐져
  있을 때만 `file_phase` 로 알린다(값은 바꾸지 않는다).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from rra.domain.models.form import FormAnchor, FormSection, FormSpec
from rra.domain.models.report_upload import (
    Cell,
    Layout,
    Para,
    RawRead,
    ReportRead,
    Table,
)
from rra.domain.rules import forms as form_rules
from rra.domain.rules import proposal_values as pv
from rra.domain.rules import report_phase as phase_rules

REPORT_FORM = "bylaw_annex06"
ORIGINAL_FILE = "original.hwpx"
META_KEY = "report_upload"  # 작업 문서 meta 의 칸 — 올린 파일을 읽은 결과(항목 key 만, 글 없음)

MAX_DEPTH = 8  # 표 안의 표
MAX_NODES = 80_000  # 단락 + 칸
OUTLINE_MARK = "항목정리본"  # 앱이 만든 정리본 첫 줄의 표식 (공백 없이)
OUTLINE_SHARE = 0.6  # 글·선택 항목 가운데 이만큼이 '이름 | 값' 칸이면 정리본으로 본다
RECOGNIZED_SHARE = 0.6  # 필수 항목 가운데 이만큼의 칸을 찾아야 이 서식으로 본다

MAX_MARK_LINE = 2000  # 선택 표시를 찾는 줄의 길이 상한 — 넘는 줄은 보지 않고 그 칸을 '확인 필요'로

NOT_FOUND_REASON = "칸을 찾지 못했습니다"
TOO_LONG_REASON = "5,000자를 넘어 비웠습니다. 줄여서 붙여 넣어 주십시오"
UNCLEAR_LONG_LINE = "long_line"  # 선택 칸에 너무 긴 줄이 있어 표시를 읽지 않았다
UNCLEAR_TEXT_IN_MARK = "text_in_mark"  # 표시 괄호 안에 표시가 아닌 글이 있다
# 그 칸만 비운 사유 (코드 → 화면 문구)
UNCLEAR_LABELS: dict[str, str] = {
    **pv.UNCLEAR_LABELS,
    UNCLEAR_LONG_LINE: "줄이 너무 길어 표시를 읽지 못해 비웠습니다",
    UNCLEAR_TEXT_IN_MARK: "괄호 안에 표시가 아닌 글이 있어 비웠습니다",
}
# 값은 넣었지만 확인이 필요한 사유 (코드 → 화면 문구) — 값을 지우지 않는다
CAUTION_MIXED = "mixed_text"
CAUTION_LABEL_LIKE = "label_like_line"
CAUTION_TEXT_IN_MARK = "text_in_mark"  # 괄호 안에 글만 있는 선택지는 표시 안 됨으로 읽었다
CAUTION_LABELS: dict[str, str] = {
    CAUTION_TEXT_IN_MARK: "괄호 안에 표시가 아닌 글이 있는 선택지는 표시하지 않았습니다",
    CAUTION_MIXED: "다음 항목의 머리글을 찾지 못해 글이 섞였을 수 있습니다",
    CAUTION_LABEL_LIKE: "머리글과 같은 글로 시작하는 줄이 있어 글이 섞였을 수 있습니다",
}
GUIDE_NOTICE = "양식 안내 글이 값에 섞였을 수 있습니다 — 확인해 주십시오"

_SPACE = re.compile(r"\s+")
_DOTS = str.maketrans({c: "·" for c in "・ㆍ⋅∙•‧"})
_BULLET = re.compile(r"^\s*[\-–—·•○●◦▪▶□■*]+\s*")
# 기호뿐인 글 — 빈칸. 숫자 0·"없음" 은 값이다(금액 0, 장애요인 없음)
_BLANK = re.compile(r"^[\s\-–—·•○●◦□■※*_.,:;()（）\[\]∼~]*$")
_COLON = ":："
_OPEN, _CLOSE = "(（", ")）"
CHECKED_BOX = "■☑☒▣◼◾●✔✓√Vv"
EMPTY_BOX = "□☐◻"
_BOXES = CHECKED_BOX + EMPTY_BOX
# 괄호 안이 표시뿐인가 — 글자 V·O 는 혼자 있을 때만 표시다. X 는 표시가 아니다(O/X 로 적은 파일의
# `( X )` 는 '아님'이다 — 별지 제2호 읽기와 같다)
_ONLY_MARKS = re.compile(r"[\s○●◎◯✓✔√☑■VvOo]+")
_SYMBOL_MARK = re.compile(r"[○●◎◯✓✔√☑■]")  # 글과 함께 있어도 표시로 보는 기호
_HANGUL = re.compile(r"[가-힣]+")


def squeeze(text: str) -> str:
    """공백을 모두 빼고 가운뎃점 변종을 하나로 — 렌더러의 머리글 견주기와 같다."""
    return _SPACE.sub("", text or "").translate(_DOTS)


def is_blank(text: object) -> bool:
    return text is None or bool(_BLANK.match(str(text)))


# ── 짜임 옮기기 ────────────────────────────────────────────
def _printable(text: str) -> str:
    """제어 문자를 뺀 글(줄바꿈·탭은 둔다) — 올린 글이 저장·응답에 그대로 실리지 않게."""
    return "".join(ch for ch in text if ch >= " " or ch in "\n\t")


def layout_from(raw: object) -> Layout:
    """자식 파서의 JSON → Layout. 꼴이 다른 조각은 버린다(예외 없음), 깊이·개수에 상한."""
    if not isinstance(raw, Mapping):
        return Layout()
    left = [MAX_NODES]

    def paras(items: object, depth: int) -> tuple[Para, ...]:
        out: list[Para] = []
        for item in items if isinstance(items, list) else ():
            if not isinstance(item, Mapping) or left[0] <= 0:
                continue
            left[0] -= 1
            text = item.get("t")
            tables = item.get("b")
            out.append(
                Para(
                    text=_printable(text) if isinstance(text, str) else "",
                    tables=tuple(
                        table(t, depth + 1)
                        for t in (tables if isinstance(tables, list) else ())
                        if isinstance(t, Mapping) and depth < MAX_DEPTH
                    ),
                )
            )
        return tuple(out)

    def number(value: object, default: int) -> int:
        return value if isinstance(value, int) and 0 <= value < 10_000 else default

    def table(item: Mapping[str, Any], depth: int) -> Table:
        cells: list[Cell] = []
        found = item.get("c")
        for cell in found if isinstance(found, list) else ():
            if not isinstance(cell, Mapping) or left[0] <= 0:
                continue
            left[0] -= 1
            cells.append(
                Cell(
                    row=number(cell.get("r"), 0),
                    col=number(cell.get("c"), 0),
                    row_span=max(1, number(cell.get("rs"), 1)),
                    col_span=max(1, number(cell.get("cs"), 1)),
                    paras=paras(cell.get("p"), depth),
                )
            )
        return Table(cells=tuple(cells))

    return Layout(paras=paras(raw.get("paras"), 0), truncated=bool(raw.get("truncated")))


# ── 짜임 찾아보기 ──────────────────────────────────────────
@dataclass(frozen=True)
class _Ref:
    """단락 하나의 자리 — 문서 순서(pos), 같은 자리의 단락들(siblings), 든 칸·표."""

    pos: int
    para: Para
    siblings: tuple[Para, ...]
    index: int
    cell: Cell | None
    table: Table | None


def _refs(layout: Layout) -> tuple[list[_Ref], list[Table]]:
    refs: list[_Ref] = []
    tables: list[Table] = []

    def walk(paras: tuple[Para, ...], cell: Cell | None, table: Table | None) -> None:
        for i, para in enumerate(paras):
            refs.append(_Ref(len(refs), para, paras, i, cell, table))
            for inner in para.tables:
                tables.append(inner)
                for c in inner.cells:
                    walk(c.paras, c, inner)

    walk(layout.paras, None, None)
    return refs, tables


def _cell_at(table: Table, row: int, col: int) -> Cell | None:
    for c in table.cells:
        if c.row <= row < c.row + c.row_span and c.col <= col < c.col + c.col_span:
            return c
    return None


def _width(table: Table) -> int:
    return max((c.col + c.col_span for c in table.cells), default=0)


def _para_lines(para: Para, split: bool) -> list[str]:
    """단락의 글줄 — 단락 안의 줄 나눔(`\\n`)은 정리본에서는 문단(split), 양식에서는 같은 문단 안의
    줄바꿈이라 한 줄로 잇는다."""
    return para.text.split("\n") if split else [para.text.replace("\n", " ")]


def _cell_lines(cell: Cell, split: bool, depth: int = 0) -> list[str]:
    """칸의 글줄 — 칸 안에 든 표는 행마다 한 줄(칸은 ' | ' 로 잇는다)."""
    out: list[str] = []
    for para in cell.paras:
        out.extend(_para_lines(para, split))
        for inner in para.tables if depth < MAX_DEPTH else ():
            rows: dict[int, list[Cell]] = {}
            for c in inner.cells:
                rows.setdefault(c.row, []).append(c)
            for row in sorted(rows):
                cells = sorted(rows[row], key=lambda c: c.col)
                parts = [
                    " ".join(" ".join(_cell_lines(c, split, depth + 1)).split()) for c in cells
                ]
                out.append(" | ".join(p for p in parts if p))
    return out


class _Line:
    """글 한 줄을 한 번만 정규화한 것 — `flat`(공백을 뺀 글)과 그 글자들의 원래 자리(`idx`).
    선택지 글자를 여러 번 찾아도 줄을 다시 훑지 않는다(줄 길이에 비례하는 일만 한다)."""

    __slots__ = ("flat", "idx", "text")

    def __init__(self, text: str):
        self.text = text
        self.idx = [k for k, ch in enumerate(text) if not ch.isspace()]
        self.flat = "".join(text[k] for k in self.idx).translate(_DOTS)

    def span(self, want: str, start: int = 0) -> tuple[int, int] | None:
        """정규화한 머리글 want 의 원래 글에서의 [i, j) — 없으면 None."""
        pos = self.flat.find(want, start) if want else -1
        if pos < 0:
            return None
        return self.idx[pos], self.idx[pos + len(want) - 1] + 1


def _tier_of(have: str, bare: str, want: str) -> int:
    if not have or not want:
        return 0
    if want in (have, bare):
        return 3
    if have.startswith(want) or bare.startswith(want):
        return 2
    return 1 if want in have else 0


def _tier(text: str, want: str) -> int:
    """머리글 맞춤 정도 — 3 같음 · 2 앞머리 · 1 들어 있음 · 0 없음 (글머리표는 떼고도 본다)."""
    return _tier_of(squeeze(text), squeeze(_BULLET.sub("", text)), want)


class _Finder:
    """등록 순서대로 머리글을 찾는다 — 같은 정도면 앞에서 찾은 머리글 뒤의 첫 것, 뒤에 없으면 바로
    앞의 것(값 안에 머리글과 같은 줄이 있어도 서식의 차례에 가까운 쪽을 잡는다). 같은 정도의 후보가
    둘 이상이었으면 `many` 에 남긴다(어느 쪽이 머리글인지 확실하지 않다)."""

    def __init__(self, refs: list[_Ref]):
        self.refs = refs
        self.cursor = -1
        # 단락마다 견줄 글(공백 뺀 것, 글머리표까지 뗀 것)을 한 번만 만든다
        self.keys = [(squeeze(r.para.text), squeeze(_BULLET.sub("", r.para.text))) for r in refs]
        self.many = False

    def find(self, anchor: FormAnchor, *, in_cell: bool, printed: str = "") -> _Ref | None:
        """`printed` 는 빈 양식에서 그 머리글 단락의 글(공백 뺀 것) — 같은 정도의 후보가 여럿이면
        인쇄된 글과 똑같은 단락을 머리글로 본다."""
        want = squeeze(anchor.label)
        best = 0
        hits: list[_Ref] = []
        self.many = False
        for ref, (have, bare) in zip(self.refs, self.keys, strict=True):
            if in_cell and (ref.cell is None or ref.table is None):
                continue
            tier = _tier_of(have, bare, want)
            if tier > best:
                best, hits = tier, [ref]
            elif tier and tier == best:
                hits.append(ref)
        if not hits:
            return None
        if printed and len(hits) > 1:
            exact = [h for h in hits if self.keys[h.pos][0] == printed]
            hits = exact or hits
        if anchor.occurrence > 1:
            return hits[anchor.occurrence - 1] if anchor.occurrence <= len(hits) else None
        self.many = len(hits) > 1
        # 뒤에 없으면 바로 앞의 것 — 등록 순서와 문서 순서가 어긋난 머리글(표를 품은 단락)
        found = next((h for h in hits if h.pos >= self.cursor), hits[-1])
        self.cursor = max(self.cursor, found.pos)
        return found


# ── 선택 표시 ──────────────────────────────────────────────
def _option_state(line: _Line, want: str) -> str | None:
    """글 한 줄에서 선택지(정규화한 글자 want)의 표시 — "on"·"off"·"text"(괄호 안에 표시가 아닌
    글)·"unknown"(글자는 있는데 표시를 모름)·None(없음). 선택지 글자 바로 뒤의 괄호(안에 ○·✓ 같은
    표시)를 먼저 보고, 없으면 옆의 □·■ 를 본다. 선택지 글자가 나올 때마다 정해진 만큼만 본다 —
    같은 글자가 표시 없이 수만 번 되풀이돼도 줄 길이에 비례한다."""
    flat, idx, text = line.flat, line.idx, line.text
    state: str | None = None
    pos = flat.find(want) if want else -1
    while pos >= 0:
        after = pos + len(want)
        nxt = flat[after] if after < len(flat) else ""
        handled = False
        if nxt and nxt in _OPEN:
            start = idx[after]
            close = next(
                (n for n in range(start + 1, min(len(text), start + 26)) if text[n] in _CLOSE), -1
            )
            if close > 0:
                inner = text[start + 1 : close]
                if not inner.strip():
                    return "off"
                if _ONLY_MARKS.fullmatch(inner) or _SYMBOL_MARK.search(inner):
                    return "on"  # 기호 표시는 글과 함께 있어도 표시다 ( "○ 설명회" )
                state, handled = "text", True  # 글만 있다 — 표시가 아니다
        if not handled:
            prev = flat[pos - 1] if pos > 0 else ""
            side = prev if prev and prev in _BOXES else (nxt if nxt and nxt in _BOXES else "")
            if side:
                return "on" if side in CHECKED_BOX else "off"
            state = state or "unknown"
        pos = flat.find(want, after)
    return state


def _read_choice(
    section: FormSection, lines: Sequence[str]
) -> tuple[list[str], str | None, str | None, bool]:
    """선택 칸 글줄 → (표시된 선택지 key, 비운 사유 코드, 확인할 사유 코드, 선택지 글자를 봤나).

    - 너무 긴 줄(`MAX_MARK_LINE` 초과)은 보지 않고 그 칸을 비운다.
    - 괄호 안에 표시가 아닌 글만 있는 선택지는 **그 선택지만** 표시 안 됨으로 읽는다. 다른 선택지의
      분명한 표시는 그대로 값이 되고 그 칸을 '확인할 칸'으로 알린다. 분명한 표시가 하나도 없으면
      비우고 알린다."""
    long = any(len(text) > MAX_MARK_LINE for text in lines)
    marked = [_Line(text) for text in lines if len(text) <= MAX_MARK_LINE]
    states: dict[str, str] = {}
    for option in section.options:
        want = squeeze(option.label)
        for line in marked:
            if want not in line.flat:
                continue
            state = _option_state(line, want)
            if state in ("on", "off"):
                states[option.key] = state
                break
            if state is not None and states.get(option.key) != "text":
                states[option.key] = state
    if long:
        return [], UNCLEAR_LONG_LINE, None, True
    worded = any(s == "text" for s in states.values())
    picked = [o.key for o in section.options if states.get(o.key) == "on"]
    if not picked and not worded:
        whole = "".join(line.flat for line in marked)
        bare = [o.key for o in section.options if whole and whole == squeeze(o.label)]
        picked = bare[:1]
    if len(picked) > 1 and not section.multiple:
        return [], pv.UNCLEAR_MULTIPLE, None, True
    if picked:
        return picked, None, CAUTION_TEXT_IN_MARK if worded else None, True
    if worded:
        return [], UNCLEAR_TEXT_IN_MARK, None, True
    if any(s == "unknown" for s in states.values()):
        return [], pv.UNCLEAR_NO_MARK, None, True
    if not states and any(not is_blank(text) for text in lines):
        return [], pv.UNCLEAR_NO_MARK, None, False
    return [], None, None, bool(states)


def _option_container(section: FormSection, finder: _Finder) -> tuple[Para, ...]:
    """칸 위치가 없는 선택 항목 — 선택지 글자가 가장 많이 모인 자리(같은 칸의 단락들). 문서 전체를
    보지 않는다: 본문의 다른 글에 선택지와 같은 낱말이 있어도 표시로 읽지 않는다."""
    wants = [squeeze(o.label) for o in section.options]
    seen: dict[int, set[int]] = {}
    holder: dict[int, tuple[Para, ...]] = {}
    for ref, (have, _bare) in zip(finder.refs, finder.keys, strict=True):
        if not have:
            continue
        for n, want in enumerate(wants):
            if want and want in have:
                seen.setdefault(id(ref.siblings), set()).add(n)
                holder[id(ref.siblings)] = ref.siblings
    if not seen:
        return ()
    return holder[max(seen, key=lambda k: len(seen[k]))]


# ── 칸에서 읽은 그대로 ─────────────────────────────────────
def _inline(text: str, anchor: FormAnchor, *, need_colon: bool) -> str:
    """머리글과 같은 단락에서 머리글 뒤의 글 — `need_colon` 이면 '머리글 : 값' 꼴일 때만."""
    span = _Line(text).span(squeeze(anchor.label))
    if span is None:
        return ""
    rest = text[span[1] :]
    if anchor.until and (until := _Line(rest).span(squeeze(anchor.until))) is not None:
        rest = rest[: until[0]]
    colon = rest.lstrip()[:1] in tuple(_COLON) or squeeze(anchor.label)[-1:] in tuple(_COLON)
    if need_colon and not colon:
        return ""
    # 공백을 먼저 하나로 줄인다 — 안내 글 정규식은 긴 공백 덩어리에서 제곱 시간이 된다
    flat = " ".join(rest.lstrip().lstrip(_COLON).split())
    value = pv.scrub_guidance(flat)
    if not value and not is_blank(flat) and pv.is_blank_text(flat):
        return flat  # "없음"·"0" 은 안내 글이 아니라 값이다(다른 칸의 규칙과 같게)
    return value


def _own_lines(paras: Iterable[Para], *, split: bool = True) -> list[str]:
    out: list[str] = []
    for para in paras:
        out.extend(_para_lines(para, split))
    return out


def _walk_lines(paras: Iterable[Para], depth: int = 0) -> list[str]:
    """단락과 그 안의 표까지 — 선택 표시를 찾을 글줄."""
    out: list[str] = []
    for para in paras:
        out.extend(_para_lines(para, True))
        for inner in para.tables if depth < MAX_DEPTH else ():
            for cell in inner.cells:
                out.extend(_walk_lines(cell.paras, depth + 1))
    return out


def _table_of(anchor: FormAnchor, ref: _Ref | None, tables: list[Table]) -> Table | None:
    if anchor.table is not None:
        return tables[anchor.table] if anchor.table < len(tables) else None
    return ref.table if ref is not None else None


def _address_cell(
    anchor: FormAnchor, ref: _Ref | None, tables: list[Table], printed: Sequence[int] | None
) -> Cell | None:
    """주소 anchor(`row`·`col`) → 값 칸. 빈 양식에서 머리글 칸이 있던 자리(`printed` = 행·열·
    행 병합·열 병합)를 알면 **머리글 칸 기준 상대 위치**로 읽는다 — 표에 행이 끼거나 빠져도 같은
    칸을 잡는다. 머리글 칸의 병합이 달라졌으면 읽지 않는다(짜임이 바뀐 표에서 칸을 추측하지
    않는다)."""
    table = _table_of(anchor, ref, tables)
    if table is None or anchor.col is None:
        return None
    row, col = anchor.row or 0, anchor.col
    here = ref.cell if ref is not None else None
    if here is not None and printed is not None and len(printed) == 4:
        if (here.row_span, here.col_span) != (printed[2], printed[3]):
            return None
        row += here.row - printed[0]
        col += here.col - printed[1]
    return _cell_at(table, row, col) if row >= 0 and col >= 0 else None


def _beside_cell(anchor: FormAnchor, ref: _Ref | None, labels: frozenset[str]) -> Cell | None:
    """머리글 칸의 오른쪽·아래 칸."""
    if ref is None or ref.cell is None or ref.table is None:
        return None
    here = ref.cell
    if anchor.fill == "right":
        cell = _cell_at(ref.table, here.row, here.col + here.col_span)
    else:
        cell = _cell_at(ref.table, here.row + here.row_span, here.col)
    if cell is None or cell is here or _holds_label(cell, labels):
        return None  # 값 자리에 다른 항목의 머리글이 있다 — 짜임이 다른 파일
    return cell


def _holds_label(cell: Cell, labels: frozenset[str]) -> bool:
    """칸의 글 전체가 어떤 항목의 머리글·이름과 같은가 (값 안의 한 줄이 같은 것은 보지 않는다)."""
    return squeeze("\n".join(_cell_lines(cell, True))) in labels


def _table_rows(
    section: FormSection, ref: _Ref | None, tables: list[Table], *, split: bool
) -> list[dict[str, str]] | None:
    """표 항목 → 자료 행(머리행 아래). 머리행을 못 찾으면 None. 정해진 행이 있는 표는 읽지
    않는다."""
    anchor = section.anchor
    if anchor is None or section.rows:
        return None
    if anchor.by_address:
        table = _table_of(anchor, ref, tables)
        first = anchor.row or 0
    else:
        if ref is None or ref.cell is None or ref.table is None:
            return None
        if _tier(ref.para.text, squeeze(anchor.label)) < 2:
            return None  # 머리행 칸이 아니라 글 속의 낱말
        table = ref.table
        head = ref.cell.row
        first = max(
            [head + 1] + [c.row + c.row_span for c in table.cells if c.row == head],
        )
    if table is None:
        return None
    by_row: dict[int, list[Cell]] = {}
    for cell in table.cells:
        by_row.setdefault(cell.row, []).append(cell)
    order = sorted(r for r in by_row if r >= first)
    if anchor.footer_rows:
        order = order[: -anchor.footer_rows]
    rows: list[dict[str, str]] = []
    for r in order:  # 행이 너무 많으면 값 맞추기에서 그 표만 비우고 알린다(자르지 않는다)
        cells = sorted(by_row[r], key=lambda c: c.col)
        row: dict[str, str] = {}
        for k, column in enumerate(section.columns):
            if column.col is None:
                cell = cells[k] if k < len(cells) else None
            else:
                cell = next((c for c in cells if c.col <= column.col < c.col + c.col_span), None)
            if cell is not None:
                row[column.key] = "\n".join(
                    t for t in (" ".join(ln.split()) for ln in _cell_lines(cell, split)) if t
                )
        rows.append(row)
    return rows


def _is_outline(spec: FormSpec, layout: Layout, cells: Mapping[str, Cell]) -> bool:
    if any(OUTLINE_MARK in squeeze(p.text) for p in layout.paras[:5]):
        return True
    plain = [s for s in spec.sections if s.kind in ("text", "paragraphs", "choice")]
    return bool(plain) and len(cells) >= OUTLINE_SHARE * len(plain)


def _outline_cells(spec: FormSpec, refs: list[_Ref]) -> dict[str, Cell]:
    """정리본의 '이름 | 값' 행 — {항목 key: 값 칸}. 두 칸짜리 표의 왼쪽 칸이 항목 이름과 같을 때."""
    by_title = {
        squeeze(s.title): s.key for s in spec.sections if s.kind in ("text", "paragraphs", "choice")
    }
    out: dict[str, Cell] = {}
    seen: dict[
        int, dict[int, Cell] | None
    ] = {}  # 표 → {행: 오른쪽(1열) 칸}, 두 칸짜리가 아니면 None
    for ref in refs:
        cell, table = ref.cell, ref.table
        if cell is None or table is None or ref.index or cell.col or cell.col_span != 1:
            continue
        if id(table) not in seen:
            two = _width(table) == 2
            seen[id(table)] = {c.row: c for c in table.cells if c.col == 1} if two else None
        right = seen[id(table)]
        value = right.get(cell.row) if right is not None else None
        if value is None:
            continue
        key = by_title.get(squeeze("\n".join(_cell_lines(cell, True))))
        if key is not None and key not in out:
            out[key] = value
    return out


def _title_line(layout: Layout) -> str:
    for para in layout.paras[:12]:
        if "보고서" in squeeze(para.text) and len(squeeze(para.text)) <= 40:
            return para.text
    return ""


_PARA_FILLS = ("after", "same")  # 머리글이 칸이 아니라 단락인 항목


def raw_read(spec: FormSpec, layout: Layout, baseline: RawRead | None = None) -> RawRead:
    """짜임 → 칸에서 읽은 그대로. 예외 없음 — 못 찾은 항목은 `found` 에 없다. `baseline`(빈 양식을
    읽은 것)이 있으면 주소 anchor 를 머리글 칸 기준 상대 위치로 읽는다."""
    refs, tables = _refs(layout)
    finder = _Finder(refs)
    pos_of = {id(r.para): r.pos for r in refs}
    outline_cells = _outline_cells(spec, refs)
    outline = _is_outline(spec, layout, outline_cells)
    split = outline  # 정리본은 칸 안의 줄 나눔이 문단, 양식은 같은 문단 안의 줄바꿈
    known = baseline if baseline is not None and baseline.layout == "form" else RawRead()
    printed, printed_labels = known.anchors, known.label_texts
    labels = frozenset(
        {squeeze(s.anchor.label) for s in spec.sections if s.anchor and s.anchor.label}
        | {squeeze(s.title) for s in spec.sections}
    )
    stops = [
        squeeze(s.anchor.label)
        for s in spec.sections
        if s.anchor is not None and s.anchor.label and s.anchor.fill in _PARA_FILLS
    ]
    found: set[str] = set()
    texts: dict[str, list[str]] = {}
    rows: dict[str, list[dict[str, str]]] = {}
    choices: dict[str, list[str]] = {}
    unclear: dict[str, str] = {}
    caution: dict[str, str] = {}
    anchors: dict[str, list[int]] = {}
    containers: dict[str, int] = {}
    label_texts: dict[str, str] = {}

    # 1) 머리글 찾기 — 등록 순서대로 한 번(단락 머리글의 자리를 먼저 모두 알아야 글의 끝을 안다)
    label_ref: dict[str, _Ref] = {}
    unsure: set[str] = set()
    for section in spec.sections:
        anchor = section.anchor
        if section.kind == "blank" or anchor is None or not anchor.label:
            continue
        if outline and section.kind != "table":
            continue
        in_cell = section.kind == "table" or anchor.by_address or anchor.fill in ("right", "below")
        ref = finder.find(anchor, in_cell=in_cell, printed=printed_labels.get(section.key, ""))
        if ref is not None:
            label_ref[section.key] = ref
            label_texts[section.key] = finder.keys[ref.pos][0]
            if finder.many and anchor.fill in _PARA_FILLS and not in_cell:
                unsure.add(section.key)
    para_labels = {
        label_ref[s.key].pos
        for s in spec.sections
        if s.key in label_ref and s.anchor is not None and s.anchor.fill in _PARA_FILLS
    }

    def following(key: str, ref: _Ref) -> list[Para]:
        """머리글 단락 뒤 — 같은 자리에서 다음 머리글 단락 앞까지. 머리글 글자로 시작하지만 머리글로
        잡히지 않은 줄은 값으로 두고 그 칸을 '확인할 칸'으로 알린다."""
        out: list[Para] = []
        for para in ref.siblings[ref.index + 1 :]:
            pos = pos_of.get(id(para), -1)
            if pos in para_labels:
                break
            have, bare = finder.keys[pos] if pos >= 0 else ("", "")
            if any(_tier_of(have, bare, stop) >= 2 for stop in stops):
                caution[key] = CAUTION_LABEL_LIKE
            out.append(para)
        return out

    def choice(section: FormSection, lines: Sequence[str], located: bool) -> None:
        picked, code, check, seen = _read_choice(section, lines)
        if not (located or seen):
            return
        found.add(section.key)
        choices[section.key] = picked
        if code is not None:
            unclear[section.key] = code
        if check is not None:
            caution[section.key] = check

    # 2) 값 읽기
    value_cells: dict[str, Cell] = {}
    addressed: list[str] = []
    for section in spec.sections:
        key, anchor = section.key, section.anchor
        if section.kind == "blank":
            continue  # 서명·확정 칸은 읽지 않는다
        ref = label_ref.get(key)
        if section.kind == "table":
            got = _table_rows(section, ref, tables, split=split)
            if got is not None:
                found.add(key)
                rows[key] = got
            continue
        if outline:
            cell = outline_cells.get(key)
            if cell is None:
                continue
            if section.kind == "choice":
                choice(section, _cell_lines(cell, True), True)
            else:
                found.add(key)
                texts[key] = _cell_lines(cell, True)
            continue
        if anchor is None:
            if section.kind == "choice":
                choice(section, _own_lines(_option_container(section, finder)), False)
            continue
        if anchor.by_address or anchor.fill in ("right", "below"):
            if anchor.by_address:
                cell = _address_cell(anchor, ref, tables, printed.get(key))
                if ref is not None and ref.cell is not None:
                    here = ref.cell
                    anchors[key] = [here.row, here.col, here.row_span, here.col_span]
                addressed.append(key)
            else:
                cell = _beside_cell(anchor, ref, labels)
            if cell is None:
                continue
            value_cells[key] = cell
            if section.kind == "choice":
                choice(section, _walk_lines(cell.paras), True)
            else:
                found.add(key)
                texts[key] = _cell_lines(cell, split)
            continue
        if ref is None or anchor.fill == "before":
            continue
        containers[key] = pos_of.get(id(ref.siblings[0]), -1)
        if key in unsure:
            caution[key] = CAUTION_LABEL_LIKE
        if section.kind == "choice":
            if anchor.fill == "same":
                choice(section, _para_lines(ref.para, True), True)
            else:
                choice(section, _walk_lines(following(key, ref)), True)
            continue
        found.add(key)
        if anchor.fill == "same":
            texts[key] = [_inline(ref.para.text, anchor, need_colon=False)]
            continue
        texts[key] = [_inline(ref.para.text, anchor, need_colon=True)] + _own_lines(
            following(key, ref), split=split
        )
    # 3) 주소로 찾은 칸이 다른 항목의 값 칸·머리글 칸이면 그 칸이 아니다(표의 행·열이 달라졌다)
    label_cells = {id(r.cell) for r in label_ref.values() if r.cell is not None}
    for key in addressed:
        cell = value_cells.get(key)
        if cell is None:
            continue
        taken = any(other is cell for k, other in value_cells.items() if k != key)
        if taken or id(cell) in label_cells or _holds_label(cell, labels):
            found.discard(key)
            texts.pop(key, None)
            choices.pop(key, None)
            unclear.pop(key, None)
    return RawRead(
        layout="outline" if outline else "form",
        found=frozenset(found),
        texts=texts,
        tables=rows,
        choices=choices,
        unclear=unclear,
        caution={k: v for k, v in caution.items() if k in found},
        anchors=anchors,
        containers=containers,
        label_texts=label_texts,
        title_line=_title_line(layout),
        truncated=layout.truncated,
    )


# ── 값으로 ─────────────────────────────────────────────────
def _unbullet(section: FormSection, text: str) -> str:
    mark = section.bullet.strip()
    if mark and text.startswith(mark):
        return text[len(mark) :].lstrip()
    return text


def _guide_tail(base: str) -> str:
    """빈 양식 칸 글의 끝에 붙은 한글 낱말들(둘 이상) — 칸에 값을 적고도 남는 안내 글."""
    tail: list[str] = []
    for token in reversed(base.split()):
        if not _HANGUL.fullmatch(token):
            break
        tail.append(token)
    return " ".join(reversed(tail)) if len(tail) >= 2 else ""


def _lines(section: FormSection, lines: Sequence[str], base: Sequence[str]) -> list[str]:
    known = {squeeze(b) for b in base if not is_blank(b)}
    out: list[str] = []
    for raw in lines:
        text = _unbullet(section, " ".join(str(raw).split()))
        if is_blank(text) or squeeze(str(raw)) in known or squeeze(text) in known:
            continue
        out.append(text)
    if section.kind == "text" and out:
        tail = _guide_tail(" ".join(" ".join(b.split()) for b in base))
        joined = " ".join(out)
        if tail and joined.endswith(" " + tail):
            joined = joined[: -len(tail)].rstrip()
        out = [joined] if not is_blank(joined) else []
    return out


def _rows(
    rows: Sequence[Mapping[str, str]], base: Sequence[Mapping[str, str]]
) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for n, row in enumerate(rows):
        printed = base[n] if n < len(base) else {}
        kept = {
            k: v
            for k, v in row.items()
            if not is_blank(v) and squeeze(v) != squeeze(printed.get(k, ""))
        }
        out.append(kept)
    return [row for row in out if row]


def file_phase(title_line: str) -> str | None:
    """서식 이름 줄이 한쪽으로만 고쳐져 있으면 그 값 — "…완료 보고서" → final, "…중간 보고서" →
    interim. 인쇄된 그대로(둘 다 있음)거나 다른 글이면 None(추측하지 않는다)."""
    flat = squeeze(title_line)
    for mark in _OPEN + _CLOSE:
        flat = flat.replace(mark, "")
    if "서식" in flat:
        flat = flat.rsplit("서식", 1)[1]
    if flat in ("연구완료보고서", "완료보고서"):
        return "final"
    if flat in ("연구중간보고서", "중간보고서"):
        return "interim"
    return None


def _recognized(spec: FormSpec, found: frozenset[str]) -> bool:
    need = [s.key for s in spec.sections if s.required] or [
        s.key for s in spec.sections if s.kind != "blank"
    ]
    return bool(need) and sum(k in found for k in need) >= RECOGNIZED_SHARE * len(need)


def _mixed(spec: FormSpec, raw: RawRead, base: RawRead) -> dict[str, str]:
    """단락 머리글을 못 찾은 항목이 있으면, 그 앞 항목(같은 칸에서 글이 이어지는 항목)의 글에 그
    항목의 글이 섞였을 수 있다 — 앞 항목을 '확인할 칸'으로. 빈 양식에서 두 머리글이 다른 칸이면
    섞이지 않는다."""
    if raw.layout != "form":
        return {}
    order = [
        s
        for s in spec.sections
        if s.kind != "blank" and s.anchor is not None and s.anchor.fill in _PARA_FILLS
    ]
    out: dict[str, str] = {}
    for n, missing in enumerate(order):
        if missing.key in raw.found:
            continue
        before = next(
            (
                s
                for s in reversed(order[:n])
                if s.anchor is not None and s.anchor.fill == "after" and s.key in raw.texts
            ),
            None,
        )
        if before is None:
            continue
        here, there = base.containers.get(before.key), base.containers.get(missing.key)
        if here is not None and there is not None and here != there:
            continue
        out[before.key] = CAUTION_MIXED
    return out


def finish(spec: FormSpec, raw: RawRead, baseline: RawRead | None = None) -> ReportRead:
    """읽은 그대로 → 서식 값. `baseline` 은 빈 양식을 같은 규칙으로 읽은 것(없으면 거르지
    않는다)."""
    same = baseline is not None and baseline.layout == raw.layout
    base = baseline if baseline is not None and same else RawRead()
    picked: dict[str, Any] = {}
    too_long: list[str] = []
    for section in spec.sections:
        key = section.key
        if section.kind == "blank" or key not in raw.found:
            continue
        if section.kind == "table":
            picked[key] = _rows(raw.tables.get(key, []), base.tables.get(key, []))
        elif section.kind == "choice":
            picked[key] = [] if key in raw.unclear else list(raw.choices.get(key, []))
        else:
            lines = _lines(section, raw.texts.get(key, []), base.texts.get(key, []))
            value: Any = " ".join(lines) if section.kind == "text" else lines
            if phase_rules.field_chars(value) > phase_rules.MAX_FIELD_CHARS:
                too_long.append(key)  # 자르지 않는다 — 사용자가 줄여 붙여 넣는다
                continue
            picked[key] = value
    values, bad = pv.normalize_lenient(spec, picked)
    unclear = {**raw.unclear, **bad}
    for key in unclear:
        section = spec.section(key)
        if section is not None:
            values[key] = form_rules.empty_value(section)
    read = [
        s.key
        for s in spec.sections
        if s.kind != "blank" and not form_rules.is_empty(s, values[s.key])
    ]
    caution = {**raw.caution, **_mixed(spec, raw, base)}
    title = values.get("project_title")
    return ReportRead(
        values=values,
        read=read,
        not_found=[s.key for s in spec.sections if s.kind != "blank" and s.key not in raw.found],
        unclear=unclear,
        caution={k: v for k, v in caution.items() if k in read},  # 값이 남은 칸만 알린다
        too_long=too_long,
        layout=raw.layout,
        recognized=_recognized(spec, raw.found),
        file_phase=file_phase(raw.title_line),  # type: ignore[arg-type]
        truncated=raw.truncated,
        guides_unfiltered=raw.layout == "form" and not same,
        title=title if isinstance(title, str) else "",
    )


# ── 격리 자식 ↔ 부모 ───────────────────────────────────────
def _printable_value(value: Any, depth: int = 0) -> Any:
    """값 속 글자에서 제어 문자를 뺀다(목록·행 안쪽까지) — 자식 출력이 그대로 저장되지 않게."""
    if isinstance(value, str):
        return _printable(value)
    if depth < 4 and isinstance(value, list):
        return [_printable_value(v, depth + 1) for v in value]
    if depth < 4 and isinstance(value, Mapping):
        return {_printable(str(k)): _printable_value(v, depth + 1) for k, v in value.items()}
    return value


def raw_dump(raw: RawRead) -> dict[str, Any]:
    """`RawRead` → JSON 으로 옮길 모양 (빈 양식을 읽은 것을 자식에 다시 넘길 때)."""
    return {
        "layout": raw.layout,
        "found": sorted(raw.found),
        "texts": raw.texts,
        "tables": raw.tables,
        "choices": raw.choices,
        "unclear": raw.unclear,
        "caution": raw.caution,
        "anchors": raw.anchors,
        "containers": raw.containers,
        "label_texts": raw.label_texts,
        "title_line": raw.title_line,
        "truncated": raw.truncated,
    }


def raw_load(data: object) -> RawRead | None:
    """`raw_dump` 모양 → `RawRead`. 꼴이 다르면 None(바탕 없이 읽는다)."""
    if not isinstance(data, Mapping) or data.get("layout") not in ("form", "outline"):
        return None

    def table(name: str) -> dict[str, Any]:
        found = data.get(name)
        return {str(k): v for k, v in found.items()} if isinstance(found, Mapping) else {}

    def strings(items: object) -> list[str]:
        return [v for v in items if isinstance(v, str)] if isinstance(items, list) else []

    rows = {
        k: [{str(c): str(t) for c, t in row.items()} for row in v if isinstance(row, Mapping)]
        for k, v in table("tables").items()
        if isinstance(v, list)
    }
    return RawRead(
        layout=data["layout"],
        found=frozenset(strings(data.get("found"))),
        texts={k: strings(v) for k, v in table("texts").items()},
        tables=rows,
        choices={k: strings(v) for k, v in table("choices").items()},
        unclear={k: str(v) for k, v in table("unclear").items()},
        caution={k: str(v) for k, v in table("caution").items()},
        anchors={
            k: list(v)
            for k, v in table("anchors").items()
            if isinstance(v, list) and len(v) == 4 and all(isinstance(n, int) for n in v)
        },
        containers={k: v for k, v in table("containers").items() if isinstance(v, int)},
        label_texts={k: v for k, v in table("label_texts").items() if isinstance(v, str)},
        title_line=str(data.get("title_line") or ""),
        truncated=bool(data.get("truncated")),
    )


def checked(spec: FormSpec, data: object) -> ReportRead:
    """격리 자식이 돌려준 결과(`ReportRead` 모양의 JSON)를 부모가 다시 맞춘다 — 자식은 올린 파일을
    다루므로 그 출력을 그대로 믿지 않는다. 값은 서식 모양으로 다시 맞추고(맞지 않는 칸은 빈칸),
    5,000자 상한·항목 key·사유 코드를 다시 본다. 줄 수에 비례하는 일만 한다."""
    data = data if isinstance(data, Mapping) else {}
    given = data.get("values")
    known = {s.key: s for s in spec.sections if s.kind != "blank"}
    raw_values = (
        {k: _printable_value(v) for k, v in given.items() if k in known}
        if isinstance(given, Mapping)
        else {}
    )
    values, bad = pv.normalize_lenient(spec, raw_values)

    def keys(name: str) -> list[str]:
        found = data.get(name)
        return [k for k in found if k in known] if isinstance(found, list) else []

    def codes(name: str, table: Mapping[str, str]) -> dict[str, str]:
        found = data.get(name)
        if not isinstance(found, Mapping):
            return {}
        return {k: v for k, v in found.items() if k in known and v in table}

    too_long = keys("too_long")
    for key, section in known.items():
        if section.kind in ("text", "paragraphs") and (
            phase_rules.field_chars(values[key]) > phase_rules.MAX_FIELD_CHARS
        ):
            too_long.append(key)
    unclear = {**codes("unclear", UNCLEAR_LABELS), **bad}
    for key in [*unclear, *too_long]:
        values[key] = form_rules.empty_value(known[key])
    read = [k for k, s in known.items() if not form_rules.is_empty(s, values[k])]
    title = values.get("project_title")
    phase = data.get("file_phase")
    return ReportRead(
        values=values,
        read=read,
        not_found=keys("not_found"),
        unclear=unclear,
        caution={k: v for k, v in codes("caution", CAUTION_LABELS).items() if k in read},
        too_long=sorted(set(too_long), key=spec.keys().index),
        layout="outline" if data.get("layout") == "outline" else "form",
        recognized=data.get("recognized") is True,
        file_phase=phase if phase in phase_rules.PHASES else None,
        truncated=bool(data.get("truncated")),
        guides_unfiltered=bool(data.get("guides_unfiltered")),
        title=title if isinstance(title, str) else "",
    )


# ── 결과 알림 ──────────────────────────────────────────────
def value_mark(value: object) -> str:
    """값의 지문(글이 아니다) — '올린 뒤 고친 칸'인지 견줄 때만 쓴다."""
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def summary(read: ReportRead) -> dict[str, Any]:
    """작업 문서 meta 에 남길 읽은 결과 — 항목 key 와 사유 코드만(글 없음). 확인할 칸은 올린 값의
    지문을 함께 둔다(그 칸을 고쳐 저장하면 알림을 거둔다)."""
    return {
        "file": ORIGINAL_FILE,
        "layout": read.layout,
        "read": list(read.read),
        "not_found": list(read.not_found),
        "unclear": dict(read.unclear),
        "caution": dict(read.caution),
        "caution_marks": {k: value_mark(read.values.get(k)) for k in read.caution},
        "too_long": list(read.too_long),
        "file_phase": read.file_phase,
        "truncated": read.truncated,
        "guides_unfiltered": read.guides_unfiltered,
    }


def phase_notice(chosen: str, in_file: str | None) -> str | None:
    """고른 값과 파일의 표시가 다를 때의 알림 한 줄 (값은 고른 대로 둔다)."""
    if in_file is None or in_file == chosen or in_file not in phase_rules.LABELS:
        return None
    return (
        f"파일에는 {phase_rules.LABELS[in_file]}로 표시돼 있습니다. "
        f"고른 대로 {phase_rules.LABELS.get(chosen, '')}로 두었습니다."
    )


def upload_view(
    spec: FormSpec,
    found: Mapping[str, Any],
    chosen: str = "",
    values: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """화면에 보일 읽은 결과 — 읽은 칸·못 읽은 칸(사유)·길어서 비운 칸·확인할 칸. `found` 는
    `summary` 모양(meta 에서 읽은 것도 받는다 — 모르는 key·꼴은 버린다). `values`(문서의 지금 값)를
    주면 올린 뒤 **고친 칸**은 확인할 칸에서 뺀다(사용자가 이미 보고 고쳤다)."""

    def items(keys: object) -> list[dict[str, str]]:
        out = []
        for key in keys if isinstance(keys, list | tuple) else ():
            section = spec.section(key) if isinstance(key, str) else None
            if section is not None and section.kind != "blank":
                out.append({"key": section.key, "title": section.title})
        return out

    def coded(name: str, labels: Mapping[str, str], fallback: str) -> list[dict[str, str]]:
        table = found.get(name)
        table = table if isinstance(table, Mapping) else {}
        return [
            {**it, "reason": labels.get(str(table[it["key"]]), fallback)}
            for it in items(list(table))
        ]

    order = spec.keys()
    not_read = coded("unclear", UNCLEAR_LABELS, UNCLEAR_LABELS[pv.UNCLEAR_VALUE]) + [
        {**it, "reason": NOT_FOUND_REASON} for it in items(found.get("not_found"))
    ]
    not_read.sort(key=lambda it: order.index(it["key"]))
    check = coded("caution", CAUTION_LABELS, CAUTION_LABELS[CAUTION_MIXED])
    marks = found.get("caution_marks")
    if values is not None and isinstance(marks, Mapping):
        check = [it for it in check if marks.get(it["key"]) == value_mark(values.get(it["key"]))]
    check.sort(key=lambda it: order.index(it["key"]))
    read, too_long = items(found.get("read")), items(found.get("too_long"))
    in_file = found.get("file_phase")
    return {
        "read": read,
        "not_read": not_read,
        "too_long": [{**it, "reason": TOO_LONG_REASON} for it in too_long],
        # 값은 넣었지만 확인할 칸(글이 섞였을 수 있다)
        "check": check,
        "counts": {
            "read": len(read),
            "not_read": len(not_read),
            "too_long": len(too_long),
            "check": len(check),
        },
        "phase_notice": phase_notice(chosen, in_file if isinstance(in_file, str) else None),
        # 서버에 양식 원본이 없어 인쇄된 안내 글을 거르지 못했다
        "guide_notice": GUIDE_NOTICE if found.get("guides_unfiltered") is True else None,
        "truncated": bool(found.get("truncated")),
    }
