"""현황 사진 묶음 → HWPX 표 (ADR 0086, 계약 docs/contracts/site-photos.md 8절).

유형·장수별로 HWPX 를 실제로 만들어 XML 을 열어 본다 — 표 행·열, 칸 폭, 묶음 높이, 쪽 나눔 속성,
"다음 단락과 함께", 테두리 없음, 이름표 글, 설명 줄, BinData 수, 자르기 범위(무늬 그림). 시험 사진은
코드로 만든 무늬 그림뿐이다(tests/tools/make_pattern_photo.py).

한/글로 직접 열어 본 것이 아니다(서버에 한/글 없음) — 구조와 숫자만 본다.
"""

from __future__ import annotations

import io
import os
import re
import zipfile
from pathlib import Path

import pytest
import yaml

from rra.adapters.rendering import HwpxRenderer, SlotMap, hwpx_photos, photo_crop
from rra.adapters.rendering import hwpx_layout as layout
from rra.adapters.rendering.hwpx import verify_hwpx
from rra.adapters.rendering.hwpx_format import inspect_hwpx, is_photo_table_id
from rra.application.ports.renderer import PhotoGroupFiles, RenderRejected
from rra.domain.models import Confirmation, Draft, ProposalRequest, Section, Sentence
from rra.domain.models.figure import Figure, parse_spec
from rra.domain.models.photo import Photo, PhotoGroup
from rra.domain.rules import photos as rules
from rra.domain.rules.photo_intake import PhotoHwpxSettings
from tests.tools.make_pattern_photo import pattern_bytes

ROOT = Path(__file__).parents[2]
FORM_LIKE = ROOT / "tests/fixtures/hwpx/proposal_form_like.hwpx"
SLOTS = ROOT / "config/templates/proposal_korail.slots.yaml"
CONF = Confirmation(choices={"task_type": ["applied"], "utilization": ["software"]})
FILL = {
    "enabled": True,
    "max_height_share": 0.45,
    "min_width_share": 0.8,
    "floor_width_share": 0.6,
    "min_text_pt": 6.0,
    "tolerance_share": 0.03,
}
TABLE_ID = str(1_886_086_000 + 1)
# 시험이 만든 HWPX 를 남길 곳 (리드 확인용). 없으면 tmp 에만
KEEP_DIR = os.environ.get("RRA_PHOTO_HWPX_OUT")
pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


def slots() -> SlotMap:
    return SlotMap.from_config(yaml.safe_load(SLOTS.read_text(encoding="utf-8")))


def make_draft(n_tech: int = 3) -> Draft:
    req = ProposalRequest(current_state="현황", root_cause="원인", limitation="한계", goal="목표")
    secs = [
        Section(key="title", sentences=[Sentence(text="궤도 보수 우선순위 산정")]),
        Section(
            key="tech_importance",
            sentences=[Sentence(text=f"기술 문장 {i}입니다.") for i in range(n_tech)],
        ),
        Section(key="method", sentences=[Sentence(text="방법 문장입니다.")]),
        Section(key="task_type", sentences=[], choices=["applied"]),
        Section(key="utilization", sentences=[], choices=["software"]),
    ]
    return Draft(run_id="r", request=req, sections=secs)


def photo(i: int, *, label: str = "", note: str = "", w=1600, h=1200, fx=0.5, fy=0.5) -> Photo:
    return Photo(id=f"{i:032x}", label=label, note=note, width=w, height=h, focus_x=fx, focus_y=fy)


def group(
    kind: str,
    n: int,
    *,
    gid: str = "pgabcd",
    caption: str = "선로 현황",
    section: str = "tech_importance",
    after: int | None = 1,
    labels: bool = True,
    w: int = 1600,
    h: int = 1200,
) -> PhotoGroup:
    photos = [
        photo(
            i,
            label=f"이름{i}" if labels else "",
            note="2명" if kind == "sequence" and labels else "",
            w=w,
            h=h,
        )
        for i in range(1, n + 1)
    ]
    return PhotoGroup(
        id=gid, kind=kind, caption=caption, section=section, after=after, photos=photos
    )


def files(g: PhotoGroup, number: int = 1, kind: str = "stripes") -> PhotoGroupFiles:
    images = [(pattern_bytes(kind, p.width, p.height), "image/jpeg") for p in g.photos]
    return PhotoGroupFiles(group=g, number=number, images=images)


def renderer(mode: str, **kw) -> HwpxRenderer:
    if mode == "template":
        kw.setdefault("page_fill", FILL)
        return HwpxRenderer(slots(), template_path=FORM_LIKE, **kw)
    return HwpxRenderer(slots(), **kw)


def parts(data: bytes) -> tuple[str, str, list[str]]:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return (
            zf.read("Contents/section0.xml").decode("utf-8"),
            zf.read("Contents/header.xml").decode("utf-8"),
            zf.namelist(),
        )


def table_xml(section: str, table_id: str = TABLE_ID) -> str:
    start = section.find(f'<hp:tbl id="{table_id}"')
    assert start >= 0, "사진 표가 없다"
    return section[start : section.find("</hp:tbl>", start) + len("</hp:tbl>")]


def para_pr(header: str, pid: str) -> str:
    m = re.search(rf'<hh:paraPr id="{pid}".*?</hh:paraPr>', header, re.S)
    assert m is not None
    return m.group(0)


def char_height(header: str, cid: str) -> int:
    m = re.search(rf'<hh:charPr id="{cid}"[^>]*?height="(\d+)"', header)
    assert m is not None
    return int(m.group(1))


def outer_para_head(section: str, table_id: str = TABLE_ID) -> str:
    start = section.find(f'<hp:tbl id="{table_id}"')
    p = section.rfind("<hp:p ", 0, start)
    return section[p : section.find(">", p) + 1]


def texts_in(xml: str) -> list[str]:
    return re.findall(r"<hp:t>([^<]*)</hp:t>", xml)


def keep(data: bytes, name: str) -> None:
    if KEEP_DIR:
        Path(KEEP_DIR).mkdir(parents=True, exist_ok=True)
        (Path(KEEP_DIR) / name).write_bytes(data)


# 유형·장수 → (표 줄 수, 표 칸 수) — 격자 줄마다 사진 줄 + 이름표 줄
CASES = [
    ("side", 1, 2, 1),
    ("side", 2, 2, 3),
    ("side", 3, 2, 5),
    ("side", 4, 4, 3),
    ("sequence", 3, 2, 5),
    ("sequence", 5, 4, 6),
    ("sequence", 6, 4, 6),
]


@pytest.mark.parametrize("mode", ["template", "generate"])
@pytest.mark.parametrize(("kind", "n", "rows", "cols"), CASES)
def test_group_becomes_borderless_table_with_caption(mode, kind, n, rows, cols):
    g = group(kind, n)
    r = renderer(mode)
    data, figs, placed = r.render_with_figures(make_draft(), confirmation=CONF, photos=[files(g)])
    keep(data, f"{mode}_{kind}{n}.hwpx")
    verify_hwpx(data)
    assert figs == []
    section, header, names = parts(data)
    tbl = table_xml(section)
    # 표 구조
    assert f'rowCnt="{rows}"' in tbl and f'colCnt="{cols}"' in tbl
    assert 'pageBreak="NONE"' in tbl  # 쪽이 나뉘어도 표를 가르지 않는다
    assert '<hp:inMargin left="0" right="0" top="0" bottom="0"/>' in tbl
    margins = re.findall(r"<hp:cellMargin [^>]*/>", tbl)
    assert len(margins) == rows * cols
    assert all(m == '<hp:cellMargin left="0" right="0" top="0" bottom="0"/>' for m in margins)
    # 테두리 없음: 표·칸이 가리키는 테두리 모양의 모든 변이 NONE
    for bid in set(re.findall(r'borderFillIDRef="(\d+)"', tbl)):
        fill = re.search(rf'<hh:borderFill id="{bid}".*?</hh:borderFill>', header, re.S).group(0)
        sides = re.findall(r"<hh:(?:left|right|top|bottom)Border type=\"(\w+)\"", fill)
        assert sides == ["NONE"] * 4
    # 칸 폭 = 격자 비율 × 본문 폭, 사진 칸 높이는 모두 같다
    grid = rules.layout(kind, n)
    sizes = [
        (int(w), int(h)) for w, h in re.findall(r'<hp:cellSz width="(\d+)" height="(\d+)"', tbl)
    ]
    first_row = [w for w, _h in sizes[:cols]]
    total = sum(first_row)
    for (what, share), width in zip(grid.columns, first_row, strict=True):
        assert width / total == pytest.approx(share / grid.block_share, abs=0.002), what
    pics = [(int(w), int(h)) for w, h in re.findall(r'<hp:curSz width="(\d+)" height="(\d+)"', tbl)]
    assert len(pics) == n and len({h for _w, h in pics}) == 1
    assert pics[0][0] == first_row[0]
    # 이름표 글 (머리 기호는 순서에서)
    labels = [rules.label_text(g, i) for i in range(n)]
    assert [t for t in texts_in(tbl) if t != rules.ARROW] == labels
    arrows = sum(1 for kind_, _i in (c for row in grid.cells for c in row) if kind_ == "arrow")
    assert texts_in(tbl).count(rules.ARROW) == arrows
    # 이름표 글자 크기 9pt, 화살표 10pt
    label_chars = re.findall(r'<hp:run charPrIDRef="(\d+)"><hp:t>(?!→)', tbl)
    assert label_chars and {char_height(header, c) for c in label_chars} == {900}
    if arrows:
        arrow_chars = re.findall(r'<hp:run charPrIDRef="(\d+)"><hp:t>→', tbl)
        assert {char_height(header, c) for c in arrow_chars} == {1000}
    # 표 단락: 가운데·왼쪽 여백 0·다음 단락과 함께. 바로 뒤 설명 줄도 다음 단락과 함께
    head = outer_para_head(section)
    pr = para_pr(header, re.search(r'paraPrIDRef="(\d+)"', head).group(1))
    assert 'horizontal="CENTER"' in pr and 'keepWithNext="1"' in pr
    assert re.search(r'<hc:left value="0"', pr) and re.search(r'<hc:intent value="0"', pr)
    end = section.find("</hp:p>", section.find(tbl) + len(tbl)) + len("</hp:p>")
    cap = re.match(r"<hp:p\s[^>]*>.*?</hp:p>", section[end:], re.S).group(0)
    assert texts_in(cap) == ["사진 1. 선로 현황"]
    cap_pr = para_pr(header, re.search(r'paraPrIDRef="(\d+)"', cap).group(1))
    assert 'horizontal="CENTER"' in cap_pr and 'keepWithNext="1"' in cap_pr
    # BinData = 사진 수, 기록
    assert len([x for x in names if x.startswith("BinData/")]) == n
    (p,) = placed
    assert (p.number, p.kind, p.photos, p.placement) == (1, kind, n, "inline")
    assert p.width_mm == pytest.approx(total / hwpx_photos.HWPUNIT_PER_MM, abs=0.1)
    table_h = sum(h for _w, h in sizes[::cols])
    assert p.height_mm == pytest.approx(table_h / hwpx_photos.HWPUNIT_PER_MM, abs=0.2)
    # 표 안 단락은 서식 점검이 건드리지 않고, 남은 불일치가 없다
    assert sum((r.last_format or {}).get("remaining", {}).values()) == 0


@pytest.mark.parametrize("mode", ["template", "generate"])
def test_table_sits_after_the_chosen_sentence(mode):
    g = group("side", 2, after=1)
    data, _f, _p = renderer(mode).render_with_figures(
        make_draft(3), confirmation=CONF, photos=[files(g)]
    )
    section, _h, _n = parts(data)
    at = section.find(f'<hp:tbl id="{TABLE_ID}"')
    before, after = section.rfind("기술 문장 0"), section.find("기술 문장 1")
    assert 0 < before < at < after
    assert "[photo:" not in section  # 표식은 남지 않는다


def test_one_unlabelled_photo_is_seventy_percent_without_label_row():
    g = group("side", 1, labels=False)
    r = renderer("generate")
    data, _f, (p,) = r.render_with_figures(make_draft(), confirmation=CONF, photos=[files(g)])
    tbl = table_xml(parts(data)[0])
    assert 'rowCnt="1"' in tbl and 'colCnt="1"' in tbl
    assert texts_in(tbl) == [""] or texts_in(tbl) == []
    whole = r.render(make_draft(), confirmation=CONF)
    del whole  # 폭 비율은 격자 규칙(0.70)
    assert rules.layout("side", 1).block_share == pytest.approx(0.70)
    assert p.scale == 1.0


def test_photo_marker_comes_before_figure_marker_at_the_same_spot():
    boxes = [{"label": x} for x in ("현황", "문제", "해결 방안", "기대효과")]
    spec = parse_spec("concept", {"boxes": boxes})
    fig = Figure(
        id="f:tech_importance:1",
        kind="concept",
        section="tech_importance",
        caption="개념도",
        spec=spec,
    )
    png = pattern_bytes("checker", 320, 180, fmt="PNG")
    g = group("side", 2, after=None)
    data, figs, photos = renderer("template").render_with_figures(
        make_draft(), confirmation=CONF, figures=[(fig, png, "image/png")], photos=[files(g)]
    )
    section, _h, names = parts(data)
    assert section.find(f'<hp:tbl id="{TABLE_ID}"') < section.find("그림 1. 개념도")
    assert section.find("사진 1. 선로 현황") < section.find("그림 1. 개념도")
    assert figs[0].placement == "inline" and photos[0].placement == "inline"
    assert len([x for x in names if x.startswith("BinData/")]) == 3


def test_appendix_when_placement_is_appendix_or_marker_missing():
    g = group("sequence", 3)
    other = group("side", 2, gid="pgzzzz", section="expected_standing")  # 초안에 없는 항목
    data, _f, placed = renderer("template", figure_placement="appendix").render_with_figures(
        make_draft(), confirmation=CONF, photos=[files(g, 1), files(other, 2)]
    )
    section, _h, _n = parts(data)
    assert "(별첨 사진 1 참조)" in section
    assert section.find("별첨 사진") < section.find(f'<hp:tbl id="{TABLE_ID}"')
    assert [p.placement for p in placed] == ["appendix", "appendix"]
    assert "사진 2. 선로 현황" in section


def test_caption_and_labels_are_escaped_and_bold_marks_dropped():
    g = PhotoGroup(
        id="pgesc1",
        kind="side",
        caption="A<B & C>",
        section="tech_importance",
        photos=[photo(1, label="x<y"), photo(2, label="z&w")],
    )
    data, _f, _p = renderer("template").render_with_figures(
        make_draft(), confirmation=CONF, photos=[files(g)]
    )
    verify_hwpx(data)
    section, _h, _n = parts(data)
    assert "사진 1. A&lt;B &amp; C&gt;" in section
    assert "(가) x&lt;y" in section and "(나) z&amp;w" in section


def test_wrong_number_of_files_or_type_is_rejected():
    g = group("side", 2)
    with pytest.raises(RenderRejected):
        renderer("generate").render_with_figures(
            make_draft(),
            confirmation=CONF,
            photos=[PhotoGroupFiles(group=g, number=1, images=[(b"x", "image/jpeg")])],
        )
    bad = PhotoGroupFiles(group=g, number=1, images=[(b"GIF89a", "image/gif")] * 2)
    with pytest.raises(RenderRejected):
        renderer("generate").render_with_figures(make_draft(), confirmation=CONF, photos=[bad])


def test_no_photos_no_figures_is_plain_render():
    r = renderer("template")
    data, figs, photos = r.render_with_figures(make_draft(), confirmation=CONF, photos=[])
    assert figs == [] and photos == [] and data == r.render(make_draft(), confirmation=CONF)


# ── 쪽 채우기·높이 상한 ───────────────────────────────────
def test_page_fill_plans_the_group_as_one_block():
    g = group("side", 4)
    r = renderer("template")
    data, _f, (p,) = r.render_with_figures(make_draft(40), confirmation=CONF, photos=[files(g)])
    report = r.last_layout
    assert report is not None
    (plan,) = [x for x in report.plans if "[photo:" in x.marker]
    full = hwpx_photos.group_box(g, 42520, PhotoHwpxSettings())
    assert plan.reason in ("full", "shrunk", "next_page")
    assert p.scale == pytest.approx(min(1.0, plan.width / full.size.width), abs=0.01)
    assert p.moved == plan.moved
    if plan.reason == "shrunk":
        assert p.scale >= PhotoHwpxSettings().min_scale - 0.005
    # 쪽 배치 어림에서 사진 표는 쪼개지지 않는 한 덩어리 (줄 하나)
    section, header, _n = parts(data)
    box = layout.page_box(section)
    found = layout.blocks(section, layout.Styles(header), box)
    tables = [b for b in found if b.kind == "table" and b.table_height and len(b.lines) == 1]
    assert tables, "사진 표가 한 덩어리가 아니다"


def test_shrink_and_next_page_decisions_follow_the_space_left():
    """본문 길이를 바꿔 묶음 앞까지 남은 높이를 바꾸면, 줄이거나(0.7 이상) 다음 쪽으로 넘긴다."""
    g = group("side", 4, after=None)  # 항목 끝 — 본문이 길어질수록 남은 높이가 줄어든다
    seen = set()
    for n in range(20, 46, 2):
        r = renderer("template")
        data, _f, (p,) = r.render_with_figures(make_draft(n), confirmation=CONF, photos=[files(g)])
        (plan,) = [x for x in r.last_layout.plans if "[photo:" in x.marker]
        seen.add(plan.reason)
        assert p.scale >= 0.7 - 0.005
        assert p.height_mm <= plan.height / hwpx_photos.HWPUNIT_PER_MM + 0.2  # 표 = 계획 높이
        if plan.reason == "next_page":
            assert p.moved and p.scale == 1.0
            assert 'pageBreak="1"' not in outer_para_head(parts(data)[0])  # 쪽 나눔은 적지 않는다
        if plan.reason == "shrunk":
            assert p.scale < 1.0 and not p.moved
    assert seen == {"full", "shrunk", "next_page"}


def test_height_cap_shrinks_tall_portrait_grid_in_generate_mode():
    g = group("side", 4, w=900, h=1600)  # 세로 사진 2×2 (칸 비율 3:4)
    r = renderer("generate", photo_hwpx=PhotoHwpxSettings(max_height_share=0.4))
    data, _f, (p,) = r.render_with_figures(make_draft(), confirmation=CONF, photos=[files(g)])
    body = layout.page_box(parts(data)[0]).body_height
    assert p.height_mm <= body * 0.4 / hwpx_photos.HWPUNIT_PER_MM + 0.2
    assert p.scale < 1.0


# ── 서식 점검·쪽 어림과의 관계 ─────────────────────────────
def test_inspect_marks_photo_caption_and_skips_table_paragraphs():
    g = group("sequence", 3)
    data, _f, _p = renderer("template").render_with_figures(
        make_draft(), confirmation=CONF, photos=[files(g)]
    )
    rows = inspect_hwpx(data, keep_form=True)
    assert any(r.get("marker") == "사진 n." for r in rows)
    assert is_photo_table_id(TABLE_ID) and not is_photo_table_id("123")


def test_marker_lines_positions():
    a = group("side", 1, gid="pgaaaa", after=0)
    b = group("side", 1, gid="pgbbbb", after=2)
    c = group("side", 1, gid="pgcccc", after=None)
    d = group("side", 1, gid="pgdddd", after=9)
    out = hwpx_photos.marker_lines("s0\ns1\ns2", [(2, b), (1, a), (3, c), (4, d)]).split("\n")
    m = hwpx_photos.photo_marker
    assert out == [m("pgaaaa"), "s0", "s1", m("pgbbbb"), "s2", m("pgcccc"), m("pgdddd")]
    assert hwpx_photos.marker_lines("", [(1, a)]) == m("pgaaaa")


# ── 자르기 (무늬 그림) ────────────────────────────────────
def _mean_color(jpg: bytes, x: float, y: float) -> tuple[int, int, int]:
    from PIL import Image

    with Image.open(io.BytesIO(jpg)) as img:
        rgb = img.convert("RGB")
        return rgb.getpixel((min(rgb.width - 1, round(x * rgb.width)), round(y * rgb.height)))


def _close(a, b, tol=40) -> bool:
    return all(abs(x - y) <= tol for x, y in zip(a, b, strict=True))


def test_crop_follows_focus_like_object_position():
    from tests.tools.make_pattern_photo import COLORS

    wide = pattern_bytes("stripes", 1600, 900)  # 16:9 → 4:3 칸: 가로가 잘린다
    left, box_l, _ = photo_crop.derive(
        wide, aspect=4 / 3, focus_x=0.0, width_hu=20000, height_hu=15000, dpi=200
    )
    right, box_r, _ = photo_crop.derive(
        wide, aspect=4 / 3, focus_x=1.0, width_hu=20000, height_hu=15000, dpi=200
    )
    assert box_l == (0, 0, 1200, 900) and box_r == (400, 0, 1200, 900)
    assert _close(_mean_color(left, 0.02, 0.5), COLORS[0])  # 왼쪽 끝 줄무늬가 남는다
    assert _close(_mean_color(right, 0.98, 0.5), COLORS[-1])  # 오른쪽 끝 줄무늬가 남는다
    tall = pattern_bytes("bands", 900, 1600)  # 세로로 긴 사진 → 위아래가 잘린다
    top, box_t, _ = photo_crop.derive(
        tall, aspect=4 / 3, focus_y=0.0, width_hu=20000, height_hu=15000, dpi=200
    )
    assert box_t == rules.crop_box(900, 1600, 4 / 3, 0.5, 0.0)
    assert _close(_mean_color(top, 0.5, 0.02), COLORS[0])


def test_crop_never_upscales_and_drops_metadata():
    small = pattern_bytes("checker", 200, 150)
    jpg, _box, size = photo_crop.derive(
        small, aspect=4 / 3, width_hu=40000, height_hu=30000, dpi=300
    )
    assert size == (200, 150)
    assert b"Exif" not in jpg[:200]
    big = pattern_bytes("checker", 1600, 1200)
    _jpg, _box, size = photo_crop.derive(big, aspect=4 / 3, width_hu=7200, height_hu=5400, dpi=200)
    assert size == (200, 150)  # 1인치 × 200dpi


def test_crop_rejects_non_image():
    with pytest.raises(photo_crop.PhotoUnreadable):
        photo_crop.derive(b"not an image", aspect=1.0, width_hu=100, height_hu=100)
