"""현황 사진 묶음 → HWPX 표 (ADR 0086, 계약 docs/contracts/site-photos.md 8절).

묶음 하나 = "사진 n" 하나 = **테두리 없는 표 + "사진 n. 설명" 줄** 한 덩어리.

- 표식: 항목 문장 줄 사이(묶음의 `after` 위치)에 `​[photo:<묶음 id>]` 줄을 끼운다(`marker_lines`).
  템플릿 모드는 `expand_paragraphs` 가 "○ " 본문 단락으로 복제하고, 생성 모드는 칸 안의 단락이 된다.
- 표로 바꾸기(`insert_group`): 표식 단락의 글을 지우고 그 단락에 표를 넣는다(글자처럼 취급).
  가로 칸 = `rules/photos.layout` 의 칸(사진·빈칸·화살표), 세로 = 격자 줄마다 사진 줄 + 이름표 줄.
  사진 칸은 저장본을 `crop_box` 로 잘라 칸 크기 × dpi 로 줄인 JPG(`photo_crop`), 화살표 칸은 글자 →.
  표 id 는 `PHOTO_TABLE_ID_BASE + 사진 번호` — 서식 점검·쪽 배치 어림이 이 표를 알아본다.
  표 쪽 나눔 "나누지 않음"(pageBreak="NONE"), 표·칸 여백 0, 테두리 없음(선 없음 테두리 모양).
- 설명 줄: 표식 단락을 복제해 바로 뒤에 "사진 n. 설명" 단락.
- 모양(`finish`, 서식 점검 뒤): 표 단락 = 가운데 정렬·왼쪽 여백·들여쓰기 0·다음 단락과 함께,
  설명 줄 = 가운데 + 다음 단락과 함께, 표 안 단락 = 가운데·줄 간격 100%·이름표 글자 크기
  (`photos.yaml hwpx.label_pt`), 화살표 10pt.

보안 F: 설명·이름표는 sanitize 뒤 라이브러리가 XML 노드로 넣는다(escape). 렌더러가 끝에
defusedxml 로 다시 파싱한다(`verify_hwpx`). 사진 파일은 저장본에서 새로 만든 JPG 만
들어간다(메타데이터 없음).
"""

from __future__ import annotations

import copy
import io
import re
import secrets
import zipfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from rra.adapters.rendering import hwpx_bold, photo_crop
from rra.adapters.rendering.hwpx_format import (
    HEADER_PATH,
    PHOTO_TABLE_ID_BASE,
    Header,
    _read,
    _write,
    photo_table_spans,
)
from rra.application.ports.renderer import PhotoGroupFiles, RenderRejected
from rra.domain.models.photo import PhotoGroup
from rra.domain.rules import photos as photo_rules
from rra.domain.rules.photo_intake import PhotoHwpxSettings

PHOTO_MARKER_PREFIX = "​[photo:"
ARROW_HEIGHT = 1000  # 화살표 글자 10pt (계약 11절 — 7.7mm 칸에 들어간다)
LABEL_ROW_PAD = 400  # 이름표 줄 높이 = 글자 크기 + 이 여유 (9pt → 1300 = 4.6mm)
CELL_LINE_SPACING = 100  # 표 안 단락 줄 간격(%) — 사진 줄 높이에 줄 간격이 더해지지 않게
HWPUNIT_PER_MM = 7200 / 25.4
_SECTION = re.compile(r"Contents/section\d+\.xml")
_FORBIDDEN = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff￾￿]")
_P_HEAD = re.compile(r"<hp:p\s[^>]*>")


def photo_marker(group_id: str) -> str:
    """묶음 자리 표식 — 치환 뒤 표로 바꾼다 (영폭 공백으로 본문과 구분)."""
    safe = re.sub(r"[^a-z0-9]", "", group_id)
    return f"{PHOTO_MARKER_PREFIX}{safe}]"


def clean(text: object, limit: int = 200) -> str:
    """표에 넣을 글 — XML 금지 문자·굵은 글씨 표식 제거, 한 줄."""
    value = _FORBIDDEN.sub("", "" if text is None else str(text))
    value = hwpx_bold.strip_marks(value).replace("\n", " ").replace("\r", " ")
    return value[:limit]


def caption_text(number: int, group: PhotoGroup) -> str:
    return clean(photo_rules.caption_line(number, group))


# ── 표식 줄 ───────────────────────────────────────────────
def marker_lines(value: str, groups: Sequence[tuple[int, PhotoGroup]], *, sep: str = "\n") -> str:
    """항목 값(문장 줄들)에 묶음 표식 줄을 끼운다. groups = (사진 번호, 묶음) — 같은 자리는 번호 순.
    after=k 면 k 번째 문장 뒤(0 = 맨 앞), None 이거나 문장 수 이상이면 끝."""
    lines = [ln for ln in value.split(sep)] if value else []
    by_pos: dict[int, list[str]] = {}
    for _n, g in sorted(groups, key=lambda x: x[0]):
        pos = len(lines) if g.after is None else min(g.after, len(lines))
        by_pos.setdefault(pos, []).append(photo_marker(g.id))
    out: list[str] = []
    for i in range(len(lines) + 1):
        out.extend(by_pos.get(i, []))
        if i < len(lines):
            out.append(lines[i])
    return sep.join(out)


# ── 크기 ─────────────────────────────────────────────────
@dataclass(frozen=True)
class GroupBox:
    """묶음의 배치 — 격자·칸 비율·크기(HWPUNIT)."""

    grid: photo_rules.GroupLayout
    aspect: float
    size: photo_rules.GroupSize
    label_height: int  # 이름표 줄 높이 (없으면 0)

    @property
    def rows(self) -> int:
        return len(self.grid.rows)

    @property
    def fixed_height(self) -> int:
        return self.rows * self.label_height


def label_row_height(settings: PhotoHwpxSettings) -> int:
    return round(settings.label_pt * 100) + LABEL_ROW_PAD


def group_box(
    group: PhotoGroup, body_width: int, settings: PhotoHwpxSettings, *, scale: float = 1.0
) -> GroupBox:
    grid = photo_rules.layout_for(group)
    aspect = photo_rules.cell_aspect(group.photos)
    label = label_row_height(settings) if photo_rules.has_labels(group) else 0
    size = photo_rules.measure(grid, aspect, body_width, scale=scale, label_height=label)
    return GroupBox(grid, aspect, size, label)


def cap_scale(box: GroupBox, body_width: int, max_height: int) -> float:
    """묶음 높이가 상한을 넘으면 상한에 맞춘 배율 — 최소 배율 아래로라도 (쪽을 넘는 표는 만들지
    않는다, 계약 8.3)."""
    if box.size.height <= max_height:
        return 1.0
    scale = photo_rules.fit_scale(
        box.grid,
        box.aspect,
        body_width,
        max_height,
        label_height=box.label_height,
        min_scale=0.05,
    )
    return scale if scale is not None else 0.05


# ── 표 만들기 ─────────────────────────────────────────────
def _no_border_fill(doc: Any) -> str:
    """선 없음 테두리 모양 id (모든 변 NONE)."""
    styles = getattr(doc, "styles", None)
    if styles is not None and hasattr(styles, "ensure_border_fill"):
        return str(styles.ensure_border_fill(active_borders=[]))
    return str(doc.ensure_border_fill(active_borders=[]))


def _zero(el: Any) -> None:
    for side in ("left", "right", "top", "bottom"):
        el.set(side, "0")


def _local(el: Any) -> str:
    tag = el.tag
    return tag.split("}", 1)[1] if "}" in tag else tag


def _child(el: Any, name: str) -> Any:
    return next((c for c in el if _local(c) == name), None)


def build_table(
    doc: Any,
    para: Any,
    group: PhotoGroup,
    number: int,
    box: GroupBox,
    item_ids: Sequence[str],
) -> Any:
    """para 에 테두리 없는 표를 넣는다. item_ids = group.photos 순서의 BinData id."""
    grid, size = box.grid, box.size
    cells = grid.cells
    labels = [clean(photo_rules.label_text(group, i), 60) for i in range(len(group.photos))]
    rows_spec: list[tuple[str, int]] = []  # (photo|label, 격자 줄 번호)
    for r in range(len(cells)):
        rows_spec.append(("photo", r))
        if box.label_height:
            rows_spec.append(("label", r))
    heights = [size.photo_height if kind == "photo" else box.label_height for kind, _ in rows_spec]
    cols = len(grid.columns)
    border = _no_border_fill(doc)
    table = para.add_table(
        len(rows_spec), cols, width=size.width, height=sum(heights), border_fill_id_ref=border
    )
    el = table.element
    el.set("id", str(PHOTO_TABLE_ID_BASE + number))
    el.set("pageBreak", "NONE")
    el.set("repeatHeader", "0")
    el.set("noAdjust", "1")
    for name in ("outMargin", "inMargin"):
        node = _child(el, name)
        if node is not None:
            _zero(node)
    sz = _child(el, "sz")
    if sz is not None:
        sz.set("width", str(size.width))
        sz.set("height", str(sum(heights)))
    for ri, (kind, gr) in enumerate(rows_spec):
        for ci in range(cols):
            cell = table.cell(ri, ci)
            tc = cell.element
            tc.set("hasMargin", "1")
            tc.set("borderFillIDRef", border)
            cm = _child(tc, "cellMargin")
            if cm is not None:
                _zero(cm)
            csz = _child(tc, "cellSz")
            if csz is not None:
                csz.set("width", str(size.column_widths[ci]))
                csz.set("height", str(heights[ri]))
            sub = _child(tc, "subList")
            if sub is not None:
                sub.set("vertAlign", "CENTER" if kind == "label" else "CENTER")
            what, index = cells[gr][ci]
            first = cell.paragraphs[0]
            if kind == "photo":
                if what == "photo" and index is not None:
                    first.add_picture(
                        item_ids[index], width=size.photo_width, height=size.photo_height
                    )
                elif what == "arrow":
                    first.text = photo_rules.ARROW
            elif what == "photo" and index is not None and labels[index]:
                first.text = labels[index]
    return table


def add_caption_after(para: Any, text: str) -> None:
    """표식 단락을 복제해 바로 뒤에 설명 줄 하나 (같은 단락 모양 — 서식 점검이 가운데로 맞춘다)."""
    el = para.element
    clone = copy.deepcopy(el)
    for child in list(clone):
        name = _local(child)
        if name == "linesegarray":
            clone.remove(child)
    runs = [c for c in clone if _local(c) == "run"]
    for run in runs[1:]:
        clone.remove(run)
    if runs:
        run = runs[0]
        for child in list(run):
            run.remove(child)
        t = run.makeelement(_qname(el, "t"), {})
        t.text = text
        run.append(t)
    clone.set("id", str(secrets.randbelow(2_000_000_000) + 1))
    el.addnext(clone)
    para.section.mark_dirty()


def _qname(el: Any, local: str) -> str:
    tag = el.tag
    return tag.split("}", 1)[0] + "}" + local if "}" in tag else local


# ── 모양 마무리 (서식 점검 뒤) ─────────────────────────────
def finish(data: bytes, *, settings: PhotoHwpxSettings) -> bytes:
    """사진 표 단락·표 안 단락·설명 줄의 단락·글자 모양을 정한다. 사진 표가 없으면 그대로."""
    infos, parts = _read(data)
    names = [i.filename for i in infos if _SECTION.fullmatch(i.filename)]
    texts = {n: parts[n].decode("utf-8") for n in names}
    if not any(photo_table_spans(x) for x in texts.values()) or HEADER_PATH not in parts:
        return data
    header = Header(parts[HEADER_PATH].decode("utf-8"))
    for name in names:
        xml = texts[name]
        for start, end in sorted(photo_table_spans(xml), reverse=True):
            xml = _finish_one(xml, start, end, header, settings)
        if xml != texts[name]:
            parts[name] = xml.encode("utf-8")
    if header.added:
        parts[HEADER_PATH] = header.render().encode("utf-8")
    return _write(infos, parts)


def _pid(head: str) -> str:
    m = re.search(r'paraPrIDRef="(\d+)"', head)
    return m.group(1) if m else "0"


def _set_pid(head: str, pid: str) -> str:
    return re.sub(r'paraPrIDRef="\d+"', f'paraPrIDRef="{pid}"', head, count=1)


def _finish_one(xml: str, start: int, end: int, header: Header, settings: PhotoHwpxSettings) -> str:
    p_start = xml.rfind("<hp:p ", 0, start)
    p_end = xml.find("</hp:p>", end)
    if p_start < 0 or p_end < 0:
        return xml
    p_end += len("</hp:p>")
    outer = xml[p_start:p_end]
    head_end = outer.find(">") + 1
    base = _pid(outer[:head_end])
    run = re.search(r'<hp:run charPrIDRef="(\d+)"', outer)
    base_char = run.group(1) if run else "0"
    table_pid = header.para(base, left=0, intent=0, align="CENTER", spacing=None, keep_next=True)
    cell_pid = header.para(
        base, left=0, intent=0, align="CENTER", spacing=CELL_LINE_SPACING, keep_next=False
    )
    label_char = header.char(base_char, height=round(settings.label_pt * 100), bold=False)
    arrow_char = header.char(base_char, height=ARROW_HEIGHT, bold=False)
    # 표 안 단락
    a, b = start - p_start, end - p_start
    inner = outer[a:b]

    def inner_para(m: re.Match[str]) -> str:
        para = m.group(0)
        head = _P_HEAD.match(para)
        if head is None:
            return para
        text = "".join(re.findall(r"<hp:t>([^<]*)</hp:t>", para))
        char = arrow_char if text.strip() == photo_rules.ARROW else label_char
        para = _set_pid(head.group(0), cell_pid) + para[head.end() :]
        para = re.sub(r'<hp:run charPrIDRef="\d+"', f'<hp:run charPrIDRef="{char}"', para)
        return re.sub(r"<hp:linesegarray>.*?</hp:linesegarray>", "", para, flags=re.S)

    inner = re.sub(r"<hp:p\s[^>]*>.*?</hp:p>", inner_para, inner, flags=re.S)
    outer = _set_pid(outer[:head_end], table_pid) + outer[head_end:a] + inner + outer[b:]
    outer = re.sub(r"<hp:linesegarray>.*?</hp:linesegarray>", "", outer, flags=re.S)
    xml = xml[:p_start] + outer + xml[p_end:]
    # 바로 다음 단락 = 설명 줄 → 다음 단락과 함께
    after = p_start + len(outer)
    nxt = _P_HEAD.search(xml, after)
    if nxt is not None and xml[after : nxt.start()].strip() == "":
        head = nxt.group(0)
        pid = header.para(
            _pid(head), left=0, intent=0, align="CENTER", spacing=None, keep_next=True
        )
        xml = xml[: nxt.start()] + _set_pid(head, pid) + xml[nxt.end() :]
    return xml


# ── 렌더러가 부르는 한 묶음 처리 ──────────────────────────
@dataclass
class PreparedGroup:
    files: PhotoGroupFiles
    box: GroupBox
    item_ids: list[str]
    scale: float
    moved: bool


def prepare(
    doc: Any,
    files: PhotoGroupFiles,
    box: GroupBox,
    *,
    settings: PhotoHwpxSettings,
    add_image: Callable[[Any, bytes, str], Any],
    moved: bool = False,
) -> PreparedGroup:
    """사진마다 파생 그림을 만들어 BinData 로 넣는다."""
    group = files.group
    if len(files.images) != len(group.photos):
        raise RenderRejected("사진 파일 수가 묶음과 맞지 않습니다.")
    ids: list[str] = []
    for photo, (data, mime) in zip(group.photos, files.images, strict=True):
        if mime not in ("image/jpeg", "image/png") or not data:
            raise RenderRejected("사진 형식은 JPG·PNG 만 받습니다.")
        try:
            jpg, _box, _px = photo_crop.derive(
                data,
                aspect=box.aspect,
                focus_x=photo.focus_x,
                focus_y=photo.focus_y,
                width_hu=box.size.photo_width,
                height_hu=box.size.photo_height,
                dpi=settings.dpi,
            )
        except photo_crop.PhotoUnreadable as exc:
            raise RenderRejected("사진 파일을 읽을 수 없습니다.") from exc
        ids.append(str(add_image(doc, jpg, "jpg")))
    return PreparedGroup(files, box, ids, box.size.scale, moved)


def mm(value: int) -> float:
    return round(value / HWPUNIT_PER_MM, 1)


def read_section(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return zf.read("Contents/section0.xml").decode("utf-8")
