"""FormRendererPort 구현 — 등록 정보(FormSpec) + 항목 값 → HWPX (ADR 0090).

두 모드:
- **원본 모드**: 양식 원본(`<원본 폴더>/<spec.original>`, 미커밋)이 있으면 그 파일의 **칸만**
  채운다. 양식의 단락·글자 모양·표 구조는 건드리지 않는다(ADR 0077 과 같은 원칙) — 섹션 XML 에서
  바꿀 구간의 글자 위치만 찾아 그 구간만 갈아 끼운다(`hwpx_scan`). 칸 위치는 등록 정보의 `anchor`
  (머리글 글자가 기본, 표 주소가 보조).
  · `text`·`paragraphs`: 칸의 첫 단락에 글을 넣고(글자 모양 그대로), 문장이 더 있으면 그 단락을
    복제한다. `fill: same`·`before` 는 머리글과 같은 단락(뒤·앞)에, `after` 는 머리글 단락 뒤에.
  · `table`: 머리행 아래 행을 값 수만큼 채우고, 원본 행이 모자라면 마지막 자료 행을 복제한다
    (행 주소·행 수·표 높이·위에서 내려온 병합 칸을 함께 고친다).
  · `choice`: 선택지 글자 옆의 □ 를 ■ 로, 괄호 빈칸을 ( ○ ) 로, 또는 선택지 칸에 ○.
  · `blank`: 손대지 않는다.
  · 값을 적은 자리에 남는 예시·안내 글은 등록 정보가 적은 곳만 지운다(`sample_rows`·`clear_tail`).
  · 채운 글의 글자 모양은 그 칸의 것(기본). 빈칸·안내 글이 회색 기울임인 양식은 등록 정보에
    `fill_style: plain` 을 적는다 — 새로 넣은 값만 기울임 없는 검정 글자가 된다(ADR 0120).
    머리글과 같은 단락에 이어 적는 값(`same`·`before`)과 선택 표시는 그 단락의 모양 그대로다.
  값이 빈 항목은 원본 그대로 둔다(예시 글자가 든 칸은 `anchor.sample` 일 때만 지운다). 값이 있는데
  칸을 못 찾으면 `FormFillIncomplete` — 내용이 빠진 문서를 내보내지 않는다.
- **정리본 모드**: 원본이 없으면(또는 `renderer: outline`) 서식 번호·이름 제목 + 항목별 표로 된 단순
  HWPX 를 만든다. 첫 줄에 "양식 원본 없음 — 항목 정리본".

보안 F: 값은 sanitize(XML 금지 문자 제거) → XML escape 를 거쳐서만 들어가고, 결과의 모든 섹션 XML 을
defusedxml 로 다시 파싱한다. 이 모듈은 파일을 쓰지 않는다(bytes 반환). 아무것도 지어내지 않는다.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape  # nosec B406

from rra.adapters.rendering import hwpx_bold
from rra.adapters.rendering.hwpx import (
    RenderedXmlInvalid,
    sanitize,
    verify_hwpx,
)
from rra.adapters.rendering.hwpx_format import HEADER_PATH, Header
from rra.adapters.rendering.hwpx_scan import (
    LINESEG,
    RUN,
    SUBLIST,
    TBL,
    TC,
    TEXT_ELEMENTS,
    TR,
    Ch,
    Doc,
    Edit,
    EditConflict,
    Node,
    P,
    apply_edits,
    find_label,
    groups,
    holds_object,
    is_plain,
    squeeze,
)
from rra.application.ports.form_renderer import FormFillIncomplete
from rra.application.ports.renderer import RenderRejected
from rra.domain.models.form import FormAnchor, FormColumn, FormSection, FormSpec
from rra.domain.rules import forms as form_rules

NO_ORIGINAL_NOTICE = "양식 원본 없음 — 항목 정리본"
OUTLINE_NOTICE = "항목 정리본 (채워 넣는 양식이 아닌 서식)"
CELL_MARK = "○"  # 선택지 칸에 넣는 표시 (mark: cell)
PAREN_MARK = " ○ "  # 괄호 빈칸 안 (mark: paren) — 제안서 양식의 표시와 같다
BOXES: dict[str, str] = {"□": "■", "☐": "☑"}  # 빈 상자 → 채운 상자 (mark: box)
OUTLINE_CHECKED, OUTLINE_UNCHECKED = "■", "□"
MAX_ORIGINAL_BYTES = 50 * 1024 * 1024
_OPEN_PAREN, _CLOSE_PAREN = "(（", ")）"


class FormRendererMismatch(RenderRejected):
    """이 서식은 이 렌더러가 만들지 않는다 (제안서는 HwpxRenderer)."""


class FormRegistryConflict(RenderRejected):
    """등록 정보의 두 항목이 원본의 같은 칸을 가리킨다."""


class _NotFound(Exception):
    """등록 정보의 칸 위치를 원본에서 찾지 못했다 (또는 그 칸을 글만 바꿔 채울 수 없다)."""


_LINE_BREAKS = re.compile("\r\n?|[\u0085\u2028\u2029]")  # 줄 나눔 문자는 모두 줄바꿈 하나로


def _clean(value: object) -> str:
    """값 → 넣을 글: XML 금지 문자 제거 + 굵은 글씨 표식 문자 제거, 탭은 공백으로·줄 나눔 문자
    (CR·NEL·U+2028·U+2029)는 줄바꿈으로. 글 노드(<hp:t>)에 탭·줄 나눔 문자를 그대로 넣지 않는다 —
    줄바꿈은 넣는 쪽이 단락으로 나눈다. escape 는 넣는 자리에서."""
    text = hwpx_bold.strip_marks(sanitize(value))
    return _LINE_BREAKS.sub("\n", text).replace("\t", " ")


def _clean_lines(value: object) -> list[str]:
    return [ln.strip() for ln in _clean(value).split("\n") if ln.strip()]


def _clean_values(spec: FormSpec, values: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for s in spec.sections:
        v = values[s.key]
        if s.kind == "text":
            out[s.key] = " ".join(_clean(v).split())
        elif s.kind == "paragraphs":
            out[s.key] = [ln for x in v for ln in _clean_lines(x)]
        elif s.kind == "table":  # 칸 안의 줄바꿈은 칸을 채울 때 단락으로 나눈다
            out[s.key] = [{k: "\n".join(_clean_lines(t)) for k, t in row.items()} for row in v]
        else:
            out[s.key] = v  # choice 는 등록된 key, blank 는 빈칸
    return out


class FormFillRenderer:
    """서식 렌더러. originals_dir = 양식 원본 폴더(없거나 None 이면 늘 정리본)."""

    def __init__(self, originals_dir: Path | str | None = None):
        self.originals_dir = Path(originals_dir) if originals_dir else None

    def __repr__(self) -> str:
        return f"FormFillRenderer(originals_dir={str(self.originals_dir)!r})"

    # ── 포트 ──
    def has_original(self, spec: FormSpec) -> bool:
        path = self._original_path(spec)
        return path is not None and path.is_file()

    def mode(self, spec: FormSpec) -> str:
        """`original`(원본 칸 채우기) · `outline`(항목 정리본) · `proposal`(제안서 렌더러 몫)."""
        if spec.renderer == "proposal":
            return "proposal"
        if spec.renderer == "form_fill" and self.has_original(spec):
            return "original"
        return "outline"

    def unfilled(self, spec: FormSpec) -> list[str]:
        if self.mode(spec) != "original":
            return []
        docs = self._open(spec)[1]
        missing: list[str] = [k for keys in _shared_repeat_tables(docs, spec) for k in keys]
        edits: dict[int, list[Edit]] = {}
        for section in spec.sections:
            if section.kind == "blank" or section.key in missing:
                continue
            try:
                _plan(docs, section, _probe(section), edits, probe=True)
            except (_NotFound, FormRegistryConflict):
                missing.append(section.key)
        for i, (_path, doc) in enumerate(docs):
            try:
                apply_edits(doc.xml, edits.get(i, []))
            except EditConflict as exc:
                missing.extend(k for k in exc.owners if k and k not in missing)
        order = spec.keys()
        return sorted(missing, key=order.index)

    def render(self, spec: FormSpec, values: Mapping[str, Any]) -> bytes:
        mode = self.mode(spec)
        if mode == "proposal":
            raise FormRendererMismatch(f"{spec.id}: 이 서식은 제안서 렌더러가 만듭니다.")
        clean = _clean_values(spec, form_rules.normalize(spec, values))
        data = self._fill(spec, clean) if mode == "original" else _outline(spec, clean)
        verify_hwpx(data)  # 보안 F: 모든 섹션 XML 재파싱
        return data

    # ── 원본 모드 ──
    def _original_path(self, spec: FormSpec) -> Path | None:
        if self.originals_dir is None or not spec.original:
            return None
        return self.originals_dir / spec.original

    def _open(self, spec: FormSpec) -> tuple[Any, list[tuple[str, Doc]]]:
        from hwpx.package import HwpxPackage

        path = self._original_path(spec)
        if path is None:
            raise RenderRejected(f"{spec.id}: 양식 원본이 없습니다.")
        if path.stat().st_size > MAX_ORIGINAL_BYTES:
            raise RenderedXmlInvalid("양식 원본이 너무 큽니다.")
        template = path.read_bytes()
        verify_hwpx(template)  # 원본도 well-formed 여야 글자 위치로 읽을 수 있다
        try:
            pkg = HwpxPackage.open(template)
            docs = [(name, Doc(pkg.get_text(name))) for name in pkg.section_paths()]
        except Exception as exc:  # 라이브러리의 패키지 오류·스캐너가 읽지 못하는 XML 모두 거부
            raise RenderedXmlInvalid(
                f"{spec.id}: 양식 원본을 읽을 수 없습니다 ({type(exc).__name__})."
            ) from exc
        return pkg, docs

    @staticmethod
    def _plain_header(pkg: Any) -> Header | None:
        """`fill_style: plain` 이 쓰는 글자 모양 표 — 없는 파일이면 양식의 모양 그대로 채운다."""
        return Header(pkg.get_text(HEADER_PATH)) if HEADER_PATH in pkg.files() else None

    def _fill(self, spec: FormSpec, values: Mapping[str, Any]) -> bytes:
        pkg, docs = self._open(spec)
        before = sorted(pkg.files())
        clashes = _shared_repeat_tables(docs, spec)
        if clashes:
            raise FormRegistryConflict(
                f"{spec.id}: 한 표를 행 반복 항목 둘이 가리킵니다: {', '.join(clashes[0])}"
            )
        header = self._plain_header(pkg) if spec.fill_style == "plain" else None
        if header is not None:
            for _name, doc in docs:
                doc.restyle = header.plain
        edits: dict[int, list[Edit]] = {}
        missing: list[str] = []
        for section in spec.sections:
            if section.kind == "blank":
                continue  # 비워 두는 칸은 어떤 값이 와도 손대지 않는다
            value = values[section.key]
            empty = form_rules.is_empty(section, value)
            if empty and not _clears_sample(section):
                continue  # 값이 비면 원본 빈칸 그대로
            try:
                _plan(docs, section, value, edits)
            except _NotFound:
                if not empty:
                    missing.append(section.key)
        if missing:
            raise FormFillIncomplete(spec.id, missing)
        for i, (name, doc) in enumerate(docs):
            if not edits.get(i):
                continue
            try:
                pkg.set_part(name, apply_edits(doc.xml, edits[i]))
            except EditConflict as exc:
                raise FormRegistryConflict(
                    f"{spec.id}: 등록 정보의 칸이 겹칩니다: {', '.join(exc.owners)}"
                ) from exc
        if header is not None and header.added:
            pkg.set_part(HEADER_PATH, header.render())
        buf = io.BytesIO()
        try:
            pkg.save(buf)  # 라이브러리가 한/글이 열 수 있는 구성인지도 본다
        except Exception as exc:
            raise RenderedXmlInvalid(
                f"{spec.id}: 채운 양식을 저장할 수 없습니다 ({type(exc).__name__})."
            ) from exc
        data = buf.getvalue()
        after = sorted(zipfile.ZipFile(io.BytesIO(data)).namelist())
        if after != before:
            raise RenderedXmlInvalid("양식 원본의 구성이 바뀌었습니다 — 출력을 거부합니다.")
        return data


# ── 칸 찾기 ────────────────────────────────────────────────
Docs = Sequence[tuple[str, Doc]]


def _shared_repeat_tables(docs: Docs, spec: FormSpec) -> list[list[str]]:
    """한 표를 가리키는 행 반복 표 항목(정해진 행이 없는 것)이 둘 이상인 묶음 — 등록 정보의 오류.

    두 항목이 저마다 행을 복제하면 행 수·행 주소를 따로 고쳐 깨진 표가 된다. 한 표에 행 반복 항목은
    하나만 둔다(정해진 행(rows)이 있는 항목은 행을 늘리지 않으므로 같은 표에 함께 있어도 된다)."""
    owners: dict[tuple[int, int], list[str]] = {}
    for section in spec.sections:
        if section.kind != "table" or section.rows:
            continue
        try:
            i, _doc, tbl, _first = _table_rows(docs, section)
        except _NotFound:
            continue
        owners.setdefault((i, tbl.start), []).append(section.key)
    return [keys for keys in owners.values() if len(keys) > 1]


def _clears_sample(section: FormSection) -> bool:
    return bool(section.anchor and section.anchor.sample) and section.kind != "choice"


def _probe(section: FormSection) -> Any:
    """칸이 있는지만 보는 점검용 값 (출력에 쓰이지 않는다)."""
    if section.kind == "text":
        return "x"
    if section.kind == "paragraphs":
        return ["x"]
    if section.kind == "table":
        row = {c.key: "x" for c in section.columns}
        return [row] * max(1, len(section.rows))
    return [o.key for o in section.options]


def _label(docs: Docs, anchor: FormAnchor) -> tuple[int, Doc, Node]:
    """머리글이 든 단락 — 문서 순서로 `occurrence` 번째."""
    want = squeeze(anchor.label)
    seen = 0
    for i, (_name, doc) in enumerate(docs):
        for p in doc.paragraphs:
            if want and want in doc.compact(p):
                seen += 1
                if seen == anchor.occurrence:
                    return i, doc, p
    raise _NotFound(anchor.label)


def _cell_box(doc: Doc, tc: Node) -> tuple[int, int, int, int] | None:
    """칸의 (행 주소, 열 주소, 행 병합 수, 열 병합 수). 주소 요소가 없으면 None."""
    addr = tc.child("hp:cellAddr")
    if addr is None:
        return None
    span = tc.child("hp:cellSpan")
    return (
        doc.int_attr(addr, "rowAddr"),
        doc.int_attr(addr, "colAddr"),
        max(1, doc.int_attr(span, "rowSpan", 1)),
        max(1, doc.int_attr(span, "colSpan", 1)),
    )


def _cell_at(doc: Doc, tbl: Node, row: int, col: int) -> Node:
    """표의 (row, col) 을 덮는 칸. 주소 요소가 없는 표는 순서로 찾는다."""
    trs = tbl.kids(TR)
    addressed = False
    for tr in trs:
        for tc in tr.kids(TC):
            box = _cell_box(doc, tc)
            if box is None:
                continue
            addressed = True
            r, c, rs, cs = box
            if r <= row < r + rs and c <= col < c + cs:
                return tc
    if not addressed and row < len(trs):
        tcs = trs[row].kids(TC)
        if col < len(tcs):
            return tcs[col]
    raise _NotFound(f"({row},{col})")


def _table_at(docs: Docs, index: int) -> tuple[int, Doc, Node]:
    seen = 0
    for i, (_name, doc) in enumerate(docs):
        if index < seen + len(doc.tables):
            return i, doc, doc.tables[index - seen]
        seen += len(doc.tables)
    raise _NotFound(f"table {index}")


def _anchor_table(docs: Docs, anchor: FormAnchor) -> tuple[int, Doc, Node]:
    """주소 anchor 의 표 — `table` 순번, 또는 머리글(label)이 든 표."""
    if anchor.table is not None:
        return _table_at(docs, anchor.table)
    i, doc, p = _label(docs, anchor)
    tbl = p.up(TBL)
    if tbl is None:
        raise _NotFound(anchor.label)
    return i, doc, tbl


def _anchor_cell(docs: Docs, anchor: FormAnchor) -> tuple[int, Doc, Node]:
    """칸을 가리키는 anchor(right·below·주소) → 그 칸."""
    if anchor.by_address:
        i, doc, tbl = _anchor_table(docs, anchor)
        if anchor.col is None:
            raise _NotFound("col")
        return i, doc, _cell_at(doc, tbl, anchor.row or 0, anchor.col)
    i, doc, p = _label(docs, anchor)
    cell = p.up(TC)
    if cell is None or cell.parent is None or cell.parent.parent is None:
        raise _NotFound(anchor.label)
    tr = cell.parent
    if anchor.fill == "right":
        row = tr.kids(TC)
        k = next(n for n, tc in enumerate(row) if tc is cell)
        if k + 1 >= len(row):
            raise _NotFound(anchor.label)
        return i, doc, row[k + 1]
    if anchor.fill == "below":
        box = _cell_box(doc, cell)
        tbl = tr.parent
        if box is None:
            trs = tbl.kids(TR)
            r = next(n for n, x in enumerate(trs) if x is tr)
            c = next(n for n, tc in enumerate(tr.kids(TC)) if tc is cell)
            return i, doc, _cell_at(doc, tbl, r + 1, c)
        r, c, rs, _cs = box
        return i, doc, _cell_at(doc, tbl, r + rs, c)
    raise _NotFound(anchor.label)


def _cell_paragraphs(tc: Node) -> list[Node]:
    sub = tc.child(SUBLIST)
    paras = sub.kids(P) if sub is not None else []
    if not paras:
        raise _NotFound("빈 칸 구조")
    return paras


def _next_paragraphs(p: Node, count: int) -> list[Node]:
    """같은 자리(칸·본문)에서 p 바로 뒤의 단락 count 개까지."""
    if p.parent is None:
        return []
    siblings = p.parent.kids(P)
    k = next(n for n, x in enumerate(siblings) if x is p)
    return siblings[k + 1 : k + 1 + count]


# ── 글 넣기 ────────────────────────────────────────────────
def _drop_lineseg(doc: Doc, p: Node, owner: str, edits: list[Edit]) -> None:
    """글이 바뀐 단락의 줄 배치 캐시를 지운다 — 한/글이 다시 배치한다 (hwpx.py 와 같은 이유).
    양식에 저장된 줄 배치는 인쇄된 글자 기준이다. 그 단락이 표 안에 있으면 표를 품은 바깥 단락들의
    캐시도 지운다(칸이 커지면 표 높이가 달라진다 — 규정 양식은 쪽을 감싼 상자 표 안에 표가 있다)."""
    node: Node | None = p
    while node is not None:
        for cache in node.kids(LINESEG):
            edits.append(Edit(cache.start, cache.end, "", owner, shared=True))
        node = node.up(P)


def _set_text(doc: Doc, p: Node, text: str, owner: str, edits: list[Edit]) -> str:
    """단락의 글을 text 로 바꾼다(글자 모양·컨트롤은 그대로). 글이 들어간 run 의 글자 모양 id."""
    runs = p.kids(RUN)
    texts = doc.texts(p)
    if texts:
        for n, t in enumerate(texts):
            keep = "".join(doc.raw(c) for c in t.children if c.tag not in TEXT_ELEMENTS)
            new = (escape(text) if n == 0 else "") + keep
            if t.selfclosing:
                if new:
                    edits.append(Edit(t.start, t.end, f"<hp:t>{new}</hp:t>", owner))
            elif doc.xml[t.open_end : t.close_start] != new:
                edits.append(Edit(t.open_end, t.close_start, new, owner))
        host = texts[0].parent
        char_pr = (doc.attr(host, "charPrIDRef") if host is not None else None) or "0"
        return _restyle_run(doc, host, char_pr, owner, edits) if text else char_pr
    if not runs:
        raise _NotFound("글자 자리가 없는 단락")
    empty = next((r for r in runs if not r.children), None)
    target = empty or runs[-1]
    char_pr = doc.attr(target, "charPrIDRef") or "0"
    if not text:
        return char_pr
    body = f"<hp:t>{escape(text)}</hp:t>"
    if empty is None:  # 컨트롤만 든 run 뒤에 글 run 을 하나 더한다
        char_pr = doc.restyle(char_pr)
        edits.append(
            Edit(target.end, target.end, f'<hp:run charPrIDRef="{char_pr}">{body}</hp:run>', owner)
        )
    elif empty.selfclosing:
        was, char_pr = char_pr, doc.restyle(char_pr)
        head = doc.open_tag(empty).rstrip()[:-2].rstrip()
        head = head.replace(f'charPrIDRef="{was}"', f'charPrIDRef="{char_pr}"', 1)
        edits.append(Edit(empty.start, empty.end, f"{head}>{body}</hp:run>", owner))
    else:
        char_pr = _restyle_run(doc, empty, char_pr, owner, edits)
        edits.append(Edit(empty.open_end, empty.open_end, body, owner))
    return char_pr


def _restyle_run(doc: Doc, run: Node | None, char_pr: str, owner: str, edits: list[Edit]) -> str:
    """값이 들어간 run 의 글자 모양을 등록 정보(`fill_style`)대로 바꾼다 — 그 run 의 새 모양 id.
    기본(`form`)은 양식의 모양 그대로라 아무것도 바꾸지 않는다."""
    new = doc.restyle(char_pr)
    edit = doc.attr_edit(run, "charPrIDRef", new, owner) if new != char_pr else None
    if edit is None:
        return char_pr
    edits.append(edit)
    return new


_BREAKS = re.compile(r'\s(pageBreak|columnBreak)="1"')


def _clone(doc: Doc, p: Node, char_pr: str, text: str) -> str:
    """p 와 같은 단락 모양의 새 글 단락 (쪽·단 나눔은 옮기지 않는다)."""
    head = _BREAKS.sub(lambda m: f' {m.group(1)}="0"', doc.open_tag(p))
    return f'{head}<hp:run charPrIDRef="{char_pr}"><hp:t>{escape(text)}</hp:t></hp:run></hp:p>'


def _fill_paragraphs(
    doc: Doc, paras: list[Node], lines: list[str], owner: str, edits: list[Edit]
) -> None:
    """칸(단락 묶음)의 내용을 lines 로 바꾼다 — 첫 단락에 첫 줄, 나머지 줄은 첫 단락을 복제,
    원래 있던 나머지 단락(예시·빈 줄)은 지운다. 표·그림을 품은 칸은 채우지 않는다."""
    first, rest = paras[0], paras[1:]
    if holds_object(first) or not all(is_plain(p) for p in rest):
        raise _NotFound("표·그림이 든 칸")
    char_pr = _set_text(doc, first, lines[0] if lines else "", owner, edits)
    _drop_lineseg(doc, first, owner, edits)
    clones = "".join(_clone(doc, first, char_pr, ln) for ln in lines[1:])
    end = rest[-1].end if rest else first.end
    if clones or rest:
        edits.append(Edit(first.end, end, clones, owner))


def _insert_after(doc: Doc, p: Node, lines: list[str], owner: str, edits: list[Edit]) -> None:
    """머리글 단락 뒤에 새 단락을 끼워 넣는다 (머리글 단락의 모양을 복제)."""
    if not lines:
        return
    texts = doc.texts(p)
    host = texts[0].parent if texts else None
    char_pr = doc.restyle((doc.attr(host, "charPrIDRef") if host is not None else None) or "0")
    clones = "".join(_clone(doc, p, char_pr, ln) for ln in lines)
    edits.append(Edit(p.end, p.end, clones, owner))
    outer = p.up(P)
    if outer is not None:  # 칸 안에 단락이 늘었다 — 그 표를 품은 바깥 단락의 줄 배치 캐시
        _drop_lineseg(doc, outer, owner, edits)


def _fill_inline(
    doc: Doc, p: Node, anchor: FormAnchor, text: str, owner: str, edits: list[Edit]
) -> None:
    """머리글과 같은 단락: 머리글 글자 뒤(`until` 글자 앞까지)를 값으로 바꾼다. `fill: before` 는
    머리글 글자 바로 앞의 빈칸을 값으로 바꾼다."""
    chars = doc.chars(p)
    span = find_label(chars, anchor.label)
    if span is None:
        raise _NotFound(anchor.label)
    if anchor.fill == "before":
        if not text:
            return  # 앞쪽 빈칸은 양식의 것 — 값이 없으면 그대로
        start = span[0]
        while start > 0 and chars[start - 1].ch.isspace():
            start -= 1
        lead = f"{' ' if start else ''}{text} "
        blanks = groups(chars[start : span[0]])
        for n, (a, b) in enumerate(blanks):
            edits.append(Edit(a, b, escape(lead) if n == 0 else "", owner))
        if not blanks:
            at = chars[span[0]].a
            edits.append(Edit(at, at, escape(lead), owner))
        _drop_lineseg(doc, p, owner, edits)
        return
    stop = len(chars)
    if anchor.until:
        until = find_label(chars, anchor.until, span[1])
        if until is None:
            raise _NotFound(anchor.until)
        stop = until[0]
    region = chars[span[1] : stop]
    new = f" {text}" if text else ""
    if anchor.until:
        new += " "
    parts = groups(region)
    if parts:
        for n, (a, b) in enumerate(parts):
            edits.append(Edit(a, b, escape(new) if n == 0 else "", owner))
    elif new:
        at = chars[span[1] - 1].b
        edits.append(Edit(at, at, escape(new), owner))
    _drop_lineseg(doc, p, owner, edits)


def _clear_tail(doc: Doc, p: Node, label: str, owner: str, edits: list[Edit]) -> None:
    """머리글 단락에서 머리글 뒤에 이어 인쇄된 안내 글을 지운다(머리글은 그대로)."""
    chars = doc.chars(p)
    span = find_label(chars, label)
    if span is None:
        raise _NotFound(label)
    for a, b in groups(chars[span[1] :]):
        edits.append(Edit(a, b, "", owner))
    _drop_lineseg(doc, p, owner, edits)


def _lines(section: FormSection, value: Any) -> list[str]:
    if section.kind == "paragraphs":
        return [section.bullet + ln for ln in value]
    return [value] if value else []


def _plan_text(docs: Docs, section: FormSection, value: Any, edits: dict[int, list[Edit]]) -> None:
    anchor = section.anchor
    if anchor is None:
        raise _NotFound("anchor 없음")
    lines = _lines(section, value)
    owner = section.key
    if anchor.by_address or anchor.fill in ("right", "below"):
        i, doc, cell = _anchor_cell(docs, anchor)
        _fill_paragraphs(doc, _cell_paragraphs(cell), lines, owner, edits.setdefault(i, []))
        return
    i, doc, p = _label(docs, anchor)
    out = edits.setdefault(i, [])
    if anchor.fill in ("same", "before"):
        _fill_inline(doc, p, anchor, lines[0] if lines else "", owner, out)
        return
    if anchor.clear_tail and lines:
        _clear_tail(doc, p, anchor.label, owner, out)
    slot = _next_paragraphs(p, anchor.take)  # fill: after
    if slot:
        _fill_paragraphs(doc, slot, lines, owner, out)
    elif anchor.take:
        raise _NotFound("채움용 단락 없음")
    else:
        _insert_after(doc, p, lines, owner, out)


# ── 선택 표시 ──────────────────────────────────────────────
def _mark_edit(chars: list[Ch], label: str, style: str, owner: str) -> Edit | None:
    """글자 목록에서 선택지 글자 옆의 표시 자리 → 표시를 넣는 Edit (없으면 None)."""
    start = 0
    while (span := find_label(chars, label, start)) is not None:
        i, j = span
        start = j
        if style == "box":
            k = i - 1
            while k >= 0 and chars[k].ch.isspace():
                k -= 1
            if k < 0 or chars[k].ch not in BOXES:
                k = j
                while k < len(chars) and chars[k].ch.isspace():
                    k += 1
            if 0 <= k < len(chars) and chars[k].ch in BOXES:
                return Edit(chars[k].a, chars[k].b, BOXES[chars[k].ch], owner)
            continue
        k = j  # paren: 선택지 글자 뒤의 빈 괄호
        while k < len(chars) and chars[k].ch.isspace():
            k += 1
        if k >= len(chars) or chars[k].ch not in _OPEN_PAREN:
            continue
        close = k + 1
        while close < len(chars) and chars[close].ch.isspace():
            close += 1
        if close >= len(chars) or chars[close].ch not in _CLOSE_PAREN:
            continue
        inner = groups(chars[k + 1 : close])
        if not inner:
            return Edit(chars[k].b, chars[k].b, escape(CELL_MARK), owner)
        if len(inner) == 1:
            return Edit(inner[0][0], inner[0][1], escape(PAREN_MARK), owner)
    return None


def _choice_scope(docs: Docs, section: FormSection) -> list[tuple[int, Doc, Node]]:
    """선택 표시를 찾을 단락들 — anchor 가 없으면 문서 전체."""
    anchor = section.anchor
    if anchor is None:
        return [(i, doc, p) for i, (_n, doc) in enumerate(docs) for p in doc.paragraphs]
    if anchor.by_address or anchor.fill in ("right", "below"):
        i, doc, cell = _anchor_cell(docs, anchor)
        return [(i, doc, p) for p in cell.walk() if p.tag == P]
    i, doc, p = _label(docs, anchor)
    if anchor.fill in ("same", "before"):
        return [(i, doc, p)]
    out = []
    for nxt in _next_paragraphs(p, max(1, anchor.take)):
        out.append((i, doc, nxt))
        out.extend((i, doc, q) for q in nxt.walk() if q.tag == P)
    return out


def _plan_choice(
    docs: Docs, section: FormSection, value: Any, edits: dict[int, list[Edit]]
) -> None:
    owner = section.key
    picked = [o for o in section.options if o.key in value]
    if section.mark == "cell":
        for option in picked:
            if option.anchor is None:
                raise _NotFound(option.key)
            i, doc, cell = _anchor_cell(docs, option.anchor)
            _fill_paragraphs(
                doc, _cell_paragraphs(cell), [CELL_MARK], owner, edits.setdefault(i, [])
            )
        return
    scope = _choice_scope(docs, section) if picked else []
    for option in picked:
        for i, doc, p in scope:
            if squeeze(option.label) not in doc.compact(p):
                continue
            edit = _mark_edit(doc.chars(p), option.label, section.mark, owner)
            if edit is not None:
                out = edits.setdefault(i, [])
                out.append(edit)
                _drop_lineseg(doc, p, owner, out)
                break
        else:
            raise _NotFound(option.key)


# ── 표 ─────────────────────────────────────────────────────
def _table_rows(docs: Docs, section: FormSection) -> tuple[int, Doc, Node, int]:
    """표 항목의 (문서, 표, 첫 자료 행 순번)."""
    anchor = section.anchor
    if anchor is None:
        raise _NotFound("anchor 없음")
    if anchor.by_address:
        i, doc, tbl = _anchor_table(docs, anchor)
        return i, doc, tbl, anchor.row or 0
    i, doc, p = _label(docs, anchor)
    cell = p.up(TC)
    if cell is None or cell.parent is None or cell.parent.parent is None:
        raise _NotFound(anchor.label)
    tr = cell.parent
    tbl = tr.parent
    trs = tbl.kids(TR)
    index = next(n for n, x in enumerate(trs) if x is tr)
    bottoms = [index + 1]
    for tc in tr.kids(TC):  # 머리행이 두 줄로 병합돼 있으면 그 아래부터 자료 행
        box = _cell_box(doc, tc)
        if box is not None:
            bottoms.append(box[0] + box[2])
    return i, doc, tbl, max(bottoms)


def _row_cell(doc: Doc, tr: Node, section: FormSection, column: FormColumn) -> Node:
    tcs = tr.kids(TC)
    if column.col is None:
        k = section.columns.index(column)
        if k >= len(tcs):
            raise _NotFound(column.key)
        return tcs[k]
    for n, tc in enumerate(tcs):
        box = _cell_box(doc, tc)
        if box is None:
            if n == column.col:
                return tc
        elif box[1] <= column.col < box[1] + box[3]:
            return tc
    raise _NotFound(column.key)


def _fill_row(
    doc: Doc,
    tr: Node,
    section: FormSection,
    row: Mapping[str, str],
    owner: str,
    edits: list[Edit],
    *,
    clear: bool,
) -> None:
    for column in section.columns:
        text = row.get(column.key, "")
        if not text and not clear:
            continue  # 빈 값은 원본 칸 그대로
        cell = _row_cell(doc, tr, section, column)
        lines = [ln for ln in text.split("\n") if ln.strip()]
        _fill_paragraphs(doc, _cell_paragraphs(cell), lines, owner, edits)


def _plan_table(
    docs: Docs, section: FormSection, value: Any, edits: dict[int, list[Edit]], *, probe: bool
) -> None:
    i, doc, tbl, first = _table_rows(docs, section)
    out = edits.setdefault(i, [])
    owner = section.key
    anchor = section.anchor
    trs = tbl.kids(TR)
    last = len(trs) - 1 - (anchor.footer_rows if anchor else 0)
    available = last - first + 1
    if available < 1 or (section.rows and len(section.rows) > available):
        raise _NotFound("자료 행 없음")
    clear = bool(anchor and anchor.sample)
    rows: list[Mapping[str, str]] = list(value)
    # 값을 적은 줄의 비운 칸 — 예시를 남기면 적은 값으로 읽힌다. 안 적은 줄·빈 표는 원본 그대로
    clear_row = clear or bool(anchor and anchor.sample_rows and not probe)
    # 예시를 지우는 범위: 정해진 행이 있으면 등록한 행까지만 — 그 아래 행의 인쇄 글자는 양식의 것
    owned = len(section.rows) if section.rows else available
    for n in range(available):
        if n < len(rows):
            _fill_row(doc, trs[first + n], section, rows[n], owner, out, clear=clear_row)
        elif clear and not probe and n < owned:
            _fill_row(doc, trs[first + n], section, {}, owner, out, clear=True)
    extra = rows[available:]
    if extra:
        _clone_rows(doc, tbl, trs, last, section, extra, owner, out)


def _clone_rows(
    doc: Doc,
    tbl: Node,
    trs: list[Node],
    source_index: int,
    section: FormSection,
    extra: Sequence[Mapping[str, str]],
    owner: str,
    edits: list[Edit],
) -> None:
    """원본 행이 모자랄 때 마지막 자료 행을 복제해 값을 넣는다. 행 주소·표의 행 수와 높이·위에서
    내려온 병합 칸을 함께 고친다. 병합된 칸이 낀 행은 복제하지 않는다(구조를 추측하지 않는다)."""
    source = trs[source_index]
    cells = source.kids(TC)
    boxes = [_cell_box(doc, tc) for tc in cells]
    if not cells or any(box is not None and box[2] != 1 for box in boxes):
        raise _NotFound("병합된 행은 늘릴 수 없음")
    row_addr = next((box[0] for box in boxes if box is not None), source_index)
    height = max((doc.int_attr(tc.child("hp:cellSz"), "height") for tc in cells), default=0)
    row_xml = doc.raw(source)
    made: list[str] = []
    for k, row in enumerate(extra, start=1):
        sub = Doc(row_xml)
        sub.restyle = doc.restyle
        tr = sub.root.children[0]
        sub_edits: list[Edit] = []
        _fill_row(sub, tr, section, row, owner, sub_edits, clear=True)
        for tc in tr.kids(TC):
            edit = sub.attr_edit(tc.child("hp:cellAddr"), "rowAddr", str(row_addr + k), owner)
            if edit is not None:
                sub_edits.append(edit)
        try:
            made.append(apply_edits(row_xml, sub_edits))
        except EditConflict as exc:  # 두 열이 같은(병합된) 칸을 가리킨다
            raise FormRegistryConflict(f"{owner}: 표의 두 열이 같은 칸을 가리킵니다.") from exc
    count = len(extra)
    edits.append(Edit(source.end, source.end, "".join(made), owner))

    def bump(node: Node | None, name: str, by: int) -> None:
        if node is None or not by:
            return
        edit = doc.attr_edit(node, name, str(doc.int_attr(node, name) + by), owner)
        if edit is not None:
            edits.append(edit)

    for tr in trs[source_index + 1 :]:  # 아래 행(합계 등)은 행 주소를 민다
        for tc in tr.kids(TC):
            bump(tc.child("hp:cellAddr"), "rowAddr", count)
    for tr in trs[:source_index]:  # 위에서 이 행까지 내려온 병합 칸은 함께 늘린다
        for tc in tr.kids(TC):
            box = _cell_box(doc, tc)
            if box is not None and box[0] + box[2] - 1 >= row_addr:
                bump(tc.child("hp:cellSpan"), "rowSpan", count)
                bump(tc.child("hp:cellSz"), "height", count * height)
    bump(tbl, "rowCnt", count)
    bump(tbl.child("hp:sz"), "height", count * height)
    host = tbl.up(P)
    if host is not None:  # 표가 커졌다 — 표를 품은 단락들의 줄 배치 캐시를 버린다
        _drop_lineseg(doc, host, owner, edits)


def _plan(
    docs: Docs,
    section: FormSection,
    value: Any,
    edits: dict[int, list[Edit]],
    *,
    probe: bool = False,
) -> None:
    """항목 하나의 교체 목록을 edits 에 더한다. 칸을 못 찾으면 _NotFound(이 항목 교체는 버림)."""
    mine: dict[int, list[Edit]] = {}
    if section.kind == "table":
        _plan_table(docs, section, value, mine, probe=probe)
    elif section.kind == "choice":
        _plan_choice(docs, section, value, mine)
    else:
        _plan_text(docs, section, value, mine)
    for i, items in mine.items():
        edits.setdefault(i, []).extend(items)


# ── 정리본 모드 ────────────────────────────────────────────
def _choice_line(section: FormSection, picked: Sequence[str]) -> str:
    return "   ".join(
        f"{OUTLINE_CHECKED if o.key in picked else OUTLINE_UNCHECKED} {o.label}"
        for o in section.options
    )


def _outline_value(section: FormSection, value: Any) -> str:
    if section.kind == "paragraphs":
        return "\n".join(section.bullet + ln for ln in value)
    if section.kind == "choice":
        return _choice_line(section, value)
    if section.kind == "blank":
        return ""  # 비워 두는 칸
    return value


def _outline(spec: FormSpec, values: Mapping[str, Any]) -> bytes:
    """원본 없이 만드는 항목 정리본 — 제목 + 항목별 표. 글은 python-hwpx 가 노드로 넣는다."""
    from hwpx.document import HwpxDocument

    doc = HwpxDocument.new()
    doc.add_paragraph(OUTLINE_NOTICE if spec.renderer == "outline" else NO_ORIGINAL_NOTICE)
    doc.add_heading(f"{spec.number} {spec.name}", level=1)
    meta = [
        spec.regulation,
        f"근거 {spec.basis}" if spec.basis else "",
        f"개정 {spec.revised}" if spec.revised else "",
    ]
    if any(meta):
        doc.add_paragraph(" · ".join(m for m in meta if m))

    pending: list[FormSection] = []

    def flush() -> None:
        if not pending:
            return
        group = pending[0].group
        offset = 1 if group else 0
        table = doc.add_table(len(pending) + offset, 2)
        if group:
            table.merge_cells(0, 0, 0, 1)
            table.set_cell_text(0, 0, group)
        for n, section in enumerate(pending, start=offset):
            table.set_cell_text(n, 0, section.title)
            table.set_cell_text(n, 1, _outline_value(section, values[section.key]))
        table.set_column_widths([1, 3])
        doc.add_paragraph("")
        pending.clear()

    for section in spec.sections:
        if section.kind != "table":
            if pending and pending[0].group != section.group:
                flush()
            pending.append(section)
            continue
        flush()
        _outline_table(doc, section, values[section.key])
    flush()
    return doc.to_bytes()


def _outline_table(doc: Any, section: FormSection, rows: Sequence[Mapping[str, str]]) -> None:
    head = (f"{section.group} — " if section.group else "") + section.title
    doc.add_paragraph(head)
    fixed = list(section.rows)
    count = len(fixed) if fixed else max(1, len(rows))
    lead = 1 if fixed else 0
    table = doc.add_table(count + 1, len(section.columns) + lead)
    for c, column in enumerate(section.columns, start=lead):
        table.set_cell_text(0, c, column.title)
    for r in range(count):
        if fixed:
            table.set_cell_text(r + 1, 0, fixed[r].title)
        row = rows[r] if r < len(rows) else {}
        for c, column in enumerate(section.columns, start=lead):
            table.set_cell_text(r + 1, c, row.get(column.key, ""))
    doc.add_paragraph("")
