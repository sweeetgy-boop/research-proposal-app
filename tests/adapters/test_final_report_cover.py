"""연구보고서의 겉표지·속표지·책등 (ADR 0138) — 견본의 자리·크기·정렬·색을 한 표로 고정한다."""

import gc
import time
from collections import Counter

import pytest

from rra.adapters.rendering import _report_cover
from rra.domain.models.final_report import FinalReport, Front
from tests.final_report_file import HC, HP, File, render, words
from tests.final_report_sample import layout

FRONT = Front(title="제목 글", year="2030. 12.", department="예시처", registration_no="12-34",
              classification_no="K-1")  # fmt: skip
WHITE, BLACK = "#FFFFFF", "#000000"


@pytest.fixture(scope="module")
def cfg():
    return layout()


@pytest.fixture(scope="module")
def drawn(cfg):
    return render(cfg, FinalReport(field="management", front=FRONT))


def mm(value: str) -> float:
    return round(int(value) * 25.4 / 7200, 1)


def shapes(file: File, holder) -> list[dict]:
    """도형마다 자리(mm)·바탕·선·글의 모양."""
    out = []
    for e in holder.iter():
        if e.tag not in (f"{HP}rect", f"{HP}ellipse"):
            continue
        pos, size, line = (e.find(f"{HP}{t}") for t in ("pos", "sz", "lineShape"))
        fill = e.find(f"{HC}fillBrush/{HC}winBrush")
        made = {
            "box": (mm(pos.get("horzOffset")), mm(pos.get("vertOffset")), mm(size.get("width")),
                    mm(size.get("height"))),
            "fill": fill.get("faceColor") if fill is not None else "",
            "line": line.get("color") if line.get("style") != "NONE" else "",
            "dotted": line.get("style") == "DOT",
            "text": words(e),
        }  # fmt: skip
        p = e.find(f".//{HP}p")
        if p is not None and made["text"]:
            char, sub = file.char(p), e.find(f".//{HP}subList")
            para = file.paras[p.get("paraPrIDRef")]
            made |= {
                "size": int(char.get("height")) / 100,
                "color": char.get("textColor"),
                "font": file.font(char),
                "align": para.find("{*}align").get("horizontal"),
                "down": sub.get("textDirection") == "VERTICAL",
                "middle": sub.get("vertAlign"),
                "pad": mm(e.find(f".//{HP}textMargin").get("left")),
            }
        out.append(made)
    return out


GOTHIC, ROUND, HEAD = "휴먼고딕", "휴먼둥근헤드라인", "HY헤드라인M"
# 글 → 자리(왼쪽·위·폭·높이 mm), 크기, 정렬, 글꼴, 겉표지의 글자색, 테두리
TEXTS = {
    "발간등록번호": ((15, 10, 62, 5), 10, "CENTER", GOTHIC, WHITE, False),
    "등록번호 12-34": ((15, 15, 62, 5), 10, "CENTER", GOTHIC, WHITE, True),
    "분류번호 K-1": ((15, 20, 62, 5), 10, "CENTER", GOTHIC, WHITE, True),
    "Final Report": ((15, 25, 62, 5), 10, "CENTER", GOTHIC, WHITE, False),
    "Management": ((25, 46, 24, 135), 50, "LEFT", GOTHIC, WHITE, False),
    "2030. 12.": ((15, 180.8, 190, 11.2), 24, "RIGHT", GOTHIC, WHITE, False),
    "예시처": ((15, 207, 190, 11.2), 24, "RIGHT", GOTHIC, BLACK, False),
    "제목 글": ((15, 218.2, 190, 58.8), 32, "RIGHT", ROUND, BLACK, False),
}


@pytest.mark.parametrize("text", TEXTS)
def test_every_text_of_both_covers_is_where_the_sample_puts_it(drawn, text):
    file, _ = drawn
    box, size, align, font, color, boxed = TEXTS[text]
    for section, ink in ((file.sections[0], color), (file.sections[1], BLACK)):
        found = next(s for s in shapes(file, section) if s["text"] == text)
        assert found["box"] == box
        assert (found["size"], found["align"], found["font"]) == (size, align, font)
        assert found["color"] == ink
        assert found["line"] == (ink if boxed else "")
        assert found["down"] == (text == "Management") and found["middle"] == "CENTER"
        # 띠의 아래끝에서 생산년도까지 5 mm, 오른쪽 끝에서 5 mm
    assert box[0] + box[2] == 205 if align == "RIGHT" else True


@pytest.mark.parametrize(
    ("field", "color", "label"),
    [("management", "#2F5DA8", "경영연구"), ("technology", "#E58FB0", "기술연구")],
)
def test_band_label_circles_and_logo(cfg, field, color, label):
    file, told = render(cfg, FinalReport(field=field, front=FRONT))
    outer = shapes(file, file.sections[0].findall(f"{HP}p")[0])
    inner = shapes(file, file.sections[1])
    band, tag = outer[:2]
    assert (band["box"], band["fill"], band["line"]) == ((0, 0, 210, 197), color, "")
    assert (tag["text"], tag["box"], tag["fill"]) == (label, (3, 3, 37, 7), BLACK)
    assert (tag["size"], tag["align"], tag["color"], tag["pad"]) == (17, "LEFT", WHITE, 2)
    assert label not in [s["text"] for s in inner]
    for drawn_shapes, line in ((outer, WHITE), (inner, BLACK)):
        round_ = [s for s in drawn_shapes if s["box"][2:] == (50, 50)]
        assert [s["box"][:2] for s in round_] == [(70, 107), (125, 107), (97.5, 59.4)]
        assert {(s["fill"], s["line"]) for s in round_} == {(WHITE, line)}
        logo = [s for s in drawn_shapes if s["dotted"]]
        assert [s["box"] for s in logo] == [(135, 277, 70, 10)] and not logo[0]["text"]
    assert {s["fill"] for s in inner} == {"", WHITE}  # 속표지는 무색
    assert "logo" in told and "cover_overflow" not in told


def test_spine_is_drawn_on_the_next_page(cfg, drawn):
    file, told = drawn
    front, spine = file.sections[0].findall(f"{HP}p")
    assert spine.get("pageBreak") == "1" and "spine" in told
    strip, number, title, logo = shapes(file, spine)
    assert strip["box"] == (97.5, 0, 15, 297) and strip["line"] == BLACK
    assert (number["text"], number["size"], number["align"]) == ("12-34", 10, "CENTER")
    assert (title["text"], title["size"], title["align"]) == ("제목 글", 14, "LEFT")
    assert number["down"] and title["down"] and {number["font"], title["font"]} == {HEAD}
    assert number["box"][1] < title["box"][1] < logo["box"][1] and logo["dotted"]
    assert len(file.sections[1].findall(f"{HP}p")) == 1  # 속표지에는 없다


def test_spine_can_be_turned_off(cfg):
    cover = cfg.cover.model_copy(
        update={"spine": cfg.cover.spine.model_copy(update={"enabled": False})}
    )
    file, told = render(cfg.model_copy(update={"cover": cover}), FinalReport(front=FRONT))
    assert len(file.sections[0].findall(f"{HP}p")) == 1 and "spine" not in told
    assert HEAD not in told["font_name"].names


def test_cover_fonts_fall_back(cfg):
    cover = cfg.cover.model_copy(update={"font": "", "title_font": ""})
    file, _ = render(cfg.model_copy(update={"cover": cover}), FinalReport(front=FRONT))
    fonts = {s["text"]: s["font"] for s in shapes(file, file.sections[1]) if s["text"]}
    assert set(fonts.values()) == {"휴먼명조"}


def test_shapes_stay_on_the_paper(drawn):
    file, _ = drawn
    for s in file.sections[:2]:
        for shape in shapes(file, s):
            x, y, width, height = shape["box"]
            assert min(x, y) >= 0 and x + width <= 210 and y + height <= 297
        for pos in s.iter(f"{HP}pos"):
            assert (pos.get("vertRelTo"), pos.get("horzRelTo")) == ("PAPER", "PAPER")


def test_circles_make_a_pyramid(cfg):
    spots = _report_cover.circles(cfg.cover)
    middle = [(x + 25, y + 25) for x, y in spots]
    gaps = {round(((a - c) ** 2 + (b - d) ** 2) ** 0.5 - 50, 6)
            for i, (a, b) in enumerate(middle) for c, d in middle[:i]}  # fmt: skip
    assert gaps == {5}  # 어느 두 원 사이나 5 mm
    six = _report_cover.circles(cfg.cover.model_copy(update={"circles": 6}))
    assert list(Counter(y for _, y in six).values()) == [3, 2, 1]
    for n in (0, 1, 2, 4, 10):
        assert len(_report_cover.circles(cfg.cover.model_copy(update={"circles": n}))) == n


# ── 넘치는 글 ─────────────────────────────────────────────
def test_long_title_shrinks_and_is_told(cfg):
    file, told = render(cfg, FinalReport(front=Front(title="아주 긴 연구 제목 " * 14)))
    title = next(s for s in shapes(file, file.sections[1]) if s["text"].startswith("아주 긴"))
    assert 14 < title["size"] < 32
    assert "cover_title_small" in told and "제목" not in told["cover_overflow"].names


def test_title_size_is_the_largest_that_fits(cfg):
    width, height = 53858, 16000
    for n in (1, 5, 9, 14, 20):
        text = "아주 긴 연구 제목 " * n
        size = _report_cover.fitted_title(text, cfg.cover, width, height)

        def fits(size_pt, text=text):
            spacing = cfg.cover.line_spacing_percent
            used = _report_cover.text_height(text, size_pt, spacing, width)
            return used * cfg.cover.text_room <= height

        assert fits(size) or size == 14
        assert size == 32 or not fits(size + 1)


def test_text_longer_than_its_place_is_told_by_name(cfg):
    front = Front(title="긴제목 " * 300, department="아주 긴 부서 이름 " * 10,
                  registration_no="9" * 90, classification_no="K-1", year="2030. 12.")  # fmt: skip
    _, told = render(cfg, FinalReport(front=front))
    assert set(told["cover_overflow"].names) == {
        "등록번호", "부서명", "제목", "책등의 등록번호", "책등의 제목",
    }  # fmt: skip


def test_a_very_long_title_takes_time_in_proportion(cfg):
    def took(n: int) -> float:
        text = "긴 제목 " * n
        best = []
        for _ in range(3):
            start = time.perf_counter()
            _report_cover.fitted_title(text, cfg.cover, 53858, 16000)
            best.append(time.perf_counter() - start)
        return min(best)

    gc.disable()
    try:
        assert took(40_000) < 30 * took(5_000)  # 8 배 길면 8 배쯤 — 제곱이면 64 배
    finally:
        gc.enable()


def test_empty_number_boxes_are_told_and_stay_empty(cfg):
    front = FRONT.model_copy(update={"registration_no": "", "classification_no": " "})
    file, told = render(cfg, FinalReport(front=front))
    names = told["blank_fields"].names
    assert {cfg.cover.registration_label, cfg.cover.classification_label} <= set(names)
    boxes = [s for s in shapes(file, file.sections[1]) if s["line"] and s["box"][2:] == (62, 5)]
    assert [s["text"] for s in boxes] == ["등록번호", "분류번호"]


def test_every_note_line_of_the_cover_is_written(cfg):
    parts = [
        p.model_copy(update={"notes": ("첫째 줄", "둘째 줄")}) if p.body == "cover" else p
        for p in cfg.components
    ]
    file, _ = render(cfg.model_copy(update={"components": tuple(parts)}), FinalReport(front=FRONT))
    text = words(file.sections[0])
    assert "첫째 줄" in text and "둘째 줄" in text
