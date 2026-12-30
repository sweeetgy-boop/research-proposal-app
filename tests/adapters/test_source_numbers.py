"""넣은 수 = 읽은 수, 아니면 알림 (ADR 0135) — 모양을 섞어 무작위로 만든 파일로 스스로 찾는다.

두 성질을 본다. ① 파일에 넣은 수의 목록과 읽은 수의 목록이 같거나, 그 파일에 수가 확실하지 않다는
알림이 있다. 달라진 수는 알린 건수를 넘지 않고, 새로 읽힌 수는 넣은 수의 조각이다. ② 넣은 낱말은
본문·칸·따로 둔 글 어딘가에 있거나, 뺐다는 알림이 있다. 씨앗은 고정이다.
알림을 아무 데나 달면 ①이 뜻을 잃으므로, 확실한 모양만 넣은 짝수 씨앗은 알림 없이 맞아야 한다.
"""

from __future__ import annotations

import io
import json
import random
import re
import struct
from collections import Counter
from dataclasses import dataclass, field
from typing import ClassVar

import pytest
from PIL import Image

from rra.adapters.parsing import _source_worker
from rra.adapters.parsing.source_reader import SandboxSourceReader
from rra.domain.models.source_doc import SourceDoc
from tests.adapters.test_source_formats import EMPTY
from tests.tools.sample_reports import docx, hwp, hwpx
from tests.tools.sample_reports.pdf import FONT_FILE

SEEDS = 240
PARTS = 6  # 나누어 돌린다 (병렬)
NUMBERS_TOLD = {"split_number", "cell_overflow", "hidden_text"}
UNSURE = {"deleted", "hidden", "note", "raised", "nested"}  # 앞뒤가 한 수인지 알 수 없는 자리
_UP = "⁰¹²³⁴⁵⁶⁷⁸⁹⁻"
_NUMBER = re.compile(rf"(?:(?<![\d가-힣A-Za-z])[-−])?\d+(?:,\d{{3}})*(?:\.\d+)?|[{_UP}]+")
_WORD = re.compile(r"[가-힣]{3}")


@dataclass
class Made:
    """만든 파일과 거기 넣은 것."""

    data: bytes = b""
    numbers: list[str] = field(default_factory=list)
    words: list[str] = field(default_factory=list)
    marks: set[str] = field(default_factory=set)  # 각주 번호 — 짝을 못 찾으면 본문에 첨자로 남는다
    calm: bool = False


class Maker:
    """글을 지어내며 무엇을 넣었는지 적어 둔다."""

    def __init__(self, seed: int):
        self.rng = random.Random(seed)
        self.calm = seed % 2 == 0  # 확실하지 않은 이음이 없는 파일 — 알림도 없어야 한다
        self.made = Made(calm=self.calm)

    def number(self) -> str:
        r = self.rng
        kind = r.randrange(7)
        text = [
            str(r.randint(1, 99)),
            f"{r.randint(1, 999):,},{r.randint(0, 999):03d}",
            f"{r.randint(1, 9)},{r.randint(0, 999):03d},{r.randint(0, 999):03d}",
            f"{r.randint(0, 99)}.{r.randint(1, 99)}",
            f"-{r.randint(1, 99)}.{r.randint(1, 9)}",
            str(r.randint(1990, 2031)),
            str(r.randint(100, 999)),
        ][kind]
        self.made.numbers.append(text)
        return text

    def word(self) -> str:
        text = "".join(chr(0xAC00 + self.rng.randrange(11172)) for _ in range(3))
        self.made.words.append(text)
        return text

    def power(self) -> str:
        text = str(self.rng.choice([2, 3, 6, 12, -2, -12]))
        self.made.numbers.append(text.translate(str.maketrans("0123456789-", _UP)))
        return text

    def pick(self, *names: str) -> str:
        return self.rng.choice([n for n in names if not (self.calm and n in UNSURE)])


def look(fmt: str, data: bytes) -> SourceDoc:
    limits = json.loads(SandboxSourceReader().limits.to_json())
    found = _source_worker.extract(data, limits)
    assert "doc" in found, found
    return SourceDoc.model_validate(found["doc"])


def everything(doc: SourceDoc) -> list[str]:
    out = []
    for block in doc.blocks:
        out.append(f"{block.marker} {block.text}")
        out.extend(c.text for c in block.table.cells) if block.table else None
    return [*out, *(a.text for a in doc.asides)]


def _piece(number: str, lost: Counter[str]) -> bool:
    """읽은 새 수가 넣은 수의 조각인가."""
    return any(number.strip("-") in put for put in lost)


def check(fmt: str, make, part: int, clean_share: float = 1.0) -> None:
    wrong, missing, untold, invented, clean = [], [], [], [], 0
    seeds = range(part * SEEDS // PARTS, (part + 1) * SEEDS // PARTS)
    for seed in seeds:
        made: Made = make(seed)
        doc = look(fmt, made.data)
        texts, told = everything(doc), {i.code: i.count for i in doc.issues}
        want = Counter(made.numbers)
        got = Counter(n.replace("−", "-") for t in texts for n in _NUMBER.findall(t))
        same = want == got
        clean += made.calm and same and not told.keys() & NUMBERS_TOLD
        if not same and not told.keys() & NUMBERS_TOLD:
            wrong.append((seed, dict(want - got), dict(got - want), texts))
        lost, new = want - got, got - want
        times = sum(told.get(code, 0) for code in NUMBERS_TOLD)
        if times and lost.total() > times:
            untold.append((seed, times, dict(lost), dict(new)))
        if strange := [n for n in new if n not in made.marks and not _piece(n, lost)]:
            invented.append((seed, strange, dict(lost)))
        whole = "".join("".join(texts).split())
        if (gone := [w for w in made.words if w not in whole]) and "hidden_text" not in told:
            missing.append((seed, gone, texts))
    assert not wrong, f"알림 없이 수가 바뀐 파일 {len(wrong)}: {wrong[:3]}"
    assert not untold, f"알린 것보다 많이 바뀐 파일 {len(untold)}: {untold[:3]}"
    assert not invented, f"넣은 적 없는 수 {len(invented)}: {invented[:3]}"
    assert not missing, f"말없이 빠진 글 {len(missing)}: {missing[:3]}"
    calm = sum(seed % 2 == 0 for seed in seeds)
    assert clean >= clean_share * calm, f"알림 없이 맞은 파일이 {clean}/{calm} 뿐이다"


def dot() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 30, 30)).save(out, "PNG")
    return out.getvalue()


# ── 워드 ───────────────────────────────────────────────────
BREAKS = ("page", "column", "textWrapping")


def _run(text: str, props: str = "") -> str:
    return f'<w:r><w:rPr>{props}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r>'


def _shot(wide: int) -> str:
    return (
        f'<w:r><w:drawing><wp:inline><wp:extent cx="{wide}" cy="{wide}"/><a:graphic>'
        '<a:graphicData><pic:pic><pic:blipFill><a:blip r:embed="p1"/></pic:blipFill></pic:pic>'
        "</a:graphicData></a:graphic></wp:inline></w:drawing></w:r>"
    )


def _up(text: str, how: str) -> str:
    if how == "raised":
        return _run(text, '<w:position w:val="8"/><w:sz w:val="14"/>')
    return _run(text, '<w:vertAlign w:val="superscript"/>')


class Word(Maker):
    def __init__(self, seed: int):
        super().__init__(seed)
        self.notes: list[str] = []

    def inline(self, depth: int = 0) -> str:
        out = []
        for _ in range(self.rng.randint(1, 5)):
            kind = self.pick(
                "plain", "split", "power", "picture", "break", "tab", "minus", "deleted",
                "hidden", "both", "wrapped", "note", "box",
            )  # fmt: skip
            if kind == "plain":
                out.append(_run(f"{self.word()} {self.number()}{self.word()} "))
            elif kind == "split":  # 수 하나가 두 run 에
                text = self.number()
                at = self.rng.randint(1, len(text))
                out.append(_run(f"{self.word()} {text[:at]}") + _run(f"{text[at:]} "))
            elif kind == "power":
                base = f"{self.word()} 10"
                self.made.numbers.append("10")
                how = self.rng.choice(["raised", "script"])
                out.append(_run(base) + _up(self.power(), how) + _run(f" {self.word()} "))
            elif kind == "minus":
                text = self.number().lstrip("-")
                self.made.numbers[-1] = f"-{text}"
                out.append(_run(" ") + "<w:r><w:noBreakHyphen/></w:r>" + _run(f"{text} "))
            elif kind == "both":
                text = _run(f" {self.number()} ")
                out.append(
                    f'<mc:AlternateContent><mc:Choice Requires="x">{text}</mc:Choice>'
                    f"<mc:Fallback>{text}</mc:Fallback></mc:AlternateContent>"
                )
            elif kind == "wrapped":
                tag = self.pick("w:ins", "w:hyperlink", "w:smartTag", "w:bdo")
                out.append(f"<{tag}>{_run(f' {self.word()} {self.number()} ')}</{tag}>")
            elif kind == "box" and depth == 0:
                inner = f"<w:p>{self.inline(1)}</w:p>"
                out.append(
                    _run(self.number())
                    + "<w:r><w:pict><w:txbxContent>"
                    + inner
                    + "</w:txbxContent></w:pict></w:r>"
                    + _run(f"{self.number().lstrip('-')} ")
                )
                self.made.numbers[-1] = self.made.numbers[-1].lstrip("-")
            else:
                out.append(self.between(kind, depth))
        return "".join(out)

    def between(self, kind: str, depth: int) -> str:
        """두 수 사이에 무엇이 있다."""
        if kind == "note" and depth == 0:
            self.notes.append(f"<w:p>{self.inline(1)}</w:p>")
            middle = f'<w:r><w:footnoteReference w:id="{len(self.notes) + 1}"/></w:r>'
        else:
            middle = {
                "picture": _shot(self.rng.choice([90_000, 1_700_000])),
                "break": f'<w:r><w:br w:type="{self.pick(*BREAKS)}"/></w:r>',
                "tab": "<w:r><w:tab/></w:r>",
                "deleted": "<w:del><w:r><w:delText>7</w:delText></w:r></w:del>",
                "hidden": _run("9", "<w:vanish/>"),
            }.get(kind, _run(" "))
        first = self.number()
        second = self.number().lstrip("-")
        self.made.numbers[-1] = second
        return _run(first) + middle + _run(f"{second} ")

    def write(self) -> Made:
        body = ""
        for _ in range(self.rng.randint(2, 5)):
            if self.rng.random() < 0.25:
                rows = "".join(
                    "<w:tr>"
                    + "".join(f"<w:tc><w:p>{self.inline(1)}</w:p></w:tc>" for _ in range(2))
                    + "</w:tr>"
                    for _ in range(2)
                )
                body += f"<w:tbl>{rows}</w:tbl>"
            else:
                body += f"<w:p>{self.inline()}</w:p>"
        space = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
        notes = "".join(
            f'<w:footnote w:id="{n}">{x}</w:footnote>' for n, x in enumerate(self.notes, 2)
        )
        files = {
            "word/document.xml": f"{docx.XML}<w:document {docx._NS} {space}><w:body>"
            f"{_run_para(FILL)}{body}</w:body></w:document>",
            "word/footnotes.xml": f"<w:footnotes {docx._NS} {space}>{notes}</w:footnotes>",
            "word/_rels/document.xml.rels": "<Relationships><Relationship Id='p1' "
            "Type='x/image' Target='media/p1.png'/></Relationships>",
        }
        parts = {k: v.encode() for k, v in files.items()} | {"word/media/p1.png": dot()}
        self.made.data = docx.write(EMPTY, parts=parts)
        return self.made


# 그림이 많고 글이 적으면 스캔본으로 보므로 늘 함께 넣는 글
FILL = "점검 기록을 모아 막힘이 잦은 자리를 가려내고 그 까닭을 하나씩 따져 보았다. " * 8


def _run_para(text: str) -> str:
    return f"<w:p>{_run(text)}</w:p>"


@pytest.mark.parametrize("part", range(PARTS))
def test_docx_numbers(part):
    check("docx", lambda seed: Word(seed).write(), part)


# ── 한글(HWPX) ─────────────────────────────────────────────
class Hangul(Maker):
    def inline(self, depth: int = 0) -> str:
        out = []
        for _ in range(self.rng.randint(1, 5)):
            kind = self.pick(
                "plain", "split", "power", "picture", "break", "tab", "minus", "deleted",
                "nested", "note", "box", "marked", "raised",
            )  # fmt: skip
            if kind == "plain":
                out.append(_t(f"{self.word()} {self.number()}{self.word()} "))
            elif kind == "split":
                text = self.number()
                at = self.rng.randint(1, len(text))
                out.append(_t(f"{self.word()} {text[:at]}") + _t(f"{text[at:]} "))
            elif kind == "power":
                out.append(_t(f"{self.word()} 10"))
                self.made.numbers.append("10")
                out.append(_t(self.power(), 1) + _t(f" {self.word()} "))
            elif kind == "minus":
                text = self.number().lstrip("-")
                self.made.numbers[-1] = f"-{text}"
                out.append(_t(f" <hp:hyphen/>{text} "))
            elif kind == "marked":
                text = self.number()
                out.append(_t(f" {text[:1]}<hp:markpenBegin/>{text[1:]}<hp:markpenEnd/> "))
            elif kind == "nested":
                out.append(
                    _t(
                        f'{self.word()}<hp:deleteBegin TcId="1"/>1<hp:deleteBegin TcId="2"/>2'
                        f'<hp:deleteEnd TcId="2"/>3<hp:deleteEnd TcId="1"/>{self.word()} '
                    )
                )
            else:
                out.append(self.between(kind, depth))
        return "".join(out)

    def between(self, kind: str, depth: int) -> str:
        first = self.number()
        inner = ""
        if kind in ("note", "box") and depth == 0:
            sub = f"<hp:subList>{_p(self.inline(1))}</hp:subList>"
            inner = {
                "note": f"<hp:ctrl><hp:footNote>{sub}</hp:footNote></hp:ctrl>",
                "box": f"<hp:rect><hp:drawText>{sub}</hp:drawText></hp:rect>",
            }[kind]
        side = self.rng.choice([1000, 9000])
        second = self.number().lstrip("-")
        self.made.numbers[-1] = second
        if kind == "raised":  # 첨자라고 적지 않고 글자의 자리만 올렸다
            return _t(first) + _t(second, 2) + _t(" ")
        marks = {
            "break": "<hp:lineBreak/>",
            "tab": '<hp:tab width="1"/>',
            "deleted": '<hp:deleteBegin TcId="9"/>7<hp:deleteEnd TcId="9"/>',
        }
        if kind in marks:
            return _t(f"{first}{marks[kind]}{second} ")
        inner = inner or (
            f'<hp:pic><hp:sz width="{side}" height="{side}"/><hp:pos treatAsChar="1"/>'
            '<hc:img binaryItemIDRef="i1"/></hp:pic>'
        )
        middle = f'<hp:run charPrIDRef="0">{inner}</hp:run>'
        return _t(first) + middle + _t(f"{second} ")

    def write(self) -> Made:
        body = _p(_t(FILL))
        for _ in range(self.rng.randint(2, 5)):
            if self.rng.random() < 0.25:
                rows = "".join(
                    "<hp:tr>"
                    + "".join(
                        f"<hp:tc><hp:subList>{_p(self.inline(1))}</hp:subList>"
                        f'<hp:cellAddr colAddr="{c}" rowAddr="{r}"/></hp:tc>'
                        for c in range(2)
                    )
                    + "</hp:tr>"
                    for r in range(2)
                )
                body += _p(f'<hp:run charPrIDRef="0"><hp:tbl>{rows}</hp:tbl></hp:run>')
            else:
                body += _p(self.inline())
        head = (
            f'<hh:head {hwpx._NS}><hh:charPr id="0" height="1100"/><hh:charPr id="1" '
            'height="1100"><hh:supscript/></hh:charPr><hh:charPr id="2" height="600">'
            '<hh:offset latin="-30"/></hh:charPr></hh:head>'
        )
        parts = {
            "Contents/section0.xml": f"<hs:sec {hwpx._NS}>{body}</hs:sec>".encode(),
            "Contents/header.xml": head.encode(),
            "BinData/i1.png": dot(),
        }
        self.made.data = hwpx.write(EMPTY, parts=parts)
        return self.made


def _t(text: str, shape: int = 0) -> str:
    return f'<hp:run charPrIDRef="{shape}"><hp:t>{text}</hp:t></hp:run>'


def _p(runs: str) -> str:
    return f'<hp:p paraPrIDRef="0" styleIDRef="0">{runs}</hp:p>'


@pytest.mark.parametrize("part", range(PARTS))
def test_hwpx_numbers(part):
    check("hwpx", lambda seed: Hangul(seed).write(), part)


# ── 한글(HWP) ──────────────────────────────────────────────
def _char_shape(flags: int = 0, up: int = 0) -> bytes:
    head = b"\0" * 36 + struct.pack("<b", up) + b"\0" * 5
    return hwp.record("char", 1, head + struct.pack("<iI", 1100, flags))


class OldHangul(Maker):
    """글과 컨트롤을 레코드로."""

    BASE = len(hwp._LOOKS)

    def para(self, level: int, depth: int = 0) -> bytes:
        text, controls = b"", b""
        shapes: list[tuple[int, int]] = [(0, 0)]

        def put(more: str, shape: int = 0) -> None:
            nonlocal text
            if shape != shapes[-1][1]:
                shapes.append((len(text) // 2, shape))
            text += more.encode("utf-16-le")

        for _ in range(self.rng.randint(1, 5)):
            kind = self.pick("plain", "split", "power", "picture", "shape", "break", "minus",
                             "note", "box", "raised", "table")  # fmt: skip
            if kind == "plain":
                put(f"{self.word()} {self.number()}{self.word()} ")
                continue
            if kind == "split":
                number = self.number()
                at = self.rng.randint(1, len(number))
                put(f"{self.word()} {number[:at]}")
                put(number[at:], 1)  # 글자 모양만 다르다
                put(" ")
                continue
            if kind == "power":
                put(f"{self.word()} 10")
                self.made.numbers.append("10")
                put(self.power(), self.BASE)
                put(f" {self.word()} ")
                continue
            if kind == "minus":
                number = self.number().lstrip("-")
                self.made.numbers[-1] = f"-{number}"
                put(f" \x18{number} ")
                continue
            put(self.number())
            second = self.number().lstrip("-")
            self.made.numbers[-1] = second
            if kind == "raised":
                put(second, self.BASE + 1)
                put(" ")
                continue
            if kind == "break":
                put("\n")
            elif kind in ("note", "box", "table") and depth == 0:
                inner = self.para(level + (3 if kind == "box" else 2), 1)
                name = {"note": "fn  ", "box": "gso ", "table": "tbl "}[kind]
                listed = hwp.record("list", level + 2, struct.pack("<HHI", 1, 0, 0) + b"\0" * 26)
                if kind == "note":
                    controls += hwp.record("ctrl", level + 1, hwp._ctrl(name) + b"\0" * 8)
                    controls += listed + inner
                else:
                    controls += hwp.record("ctrl", level + 1, hwp._object(name, 9000, 9000))
                    if kind == "table":
                        size = struct.pack("<IHH", 0, 1, 1) + b"\0" * 16
                        controls += hwp.record("table", level + 2, size) + listed + inner
                    else:
                        shape = hwp._ctrl("$rec") * 2 + b"\0" * 40
                        controls += hwp.record("component", level + 2, shape)
                        listed = hwp.record("list", level + 3, struct.pack("<HHI", 1, 0, 0))
                        controls += listed + inner
                text += hwp._inline(17 if kind == "note" else 11, name)
            else:
                side = self.rng.choice([1000, 9000])
                controls += hwp.record("ctrl", level + 1, hwp._object("gso ", side, side))
                if kind == "picture":
                    controls += hwp.record(
                        "component", level + 2, hwp._ctrl("$pic") * 2 + b"\0" * 40
                    )
                    shot = b"\0" * 71 + struct.pack("<H", 1) + b"\0" * 8
                    controls += hwp.record("picture", level + 3, shot)
                text += hwp._inline(11, "gso ")
            put(f"{second} ")
        body = text + struct.pack("<H", 13)
        head = struct.pack("<IIHBBHHHI", len(body) // 2, 0, 0, 0, 0, len(shapes), 0, 0, 0)
        return (
            hwp.record("para", level, head)
            + hwp.record("text", level + 1, body)
            + hwp.record("chars", level + 1, b"".join(struct.pack("<II", *s) for s in shapes))
            + controls
        )

    def write(self) -> Made:
        body = hwp._para(0, hwp._utf(FILL))
        body += b"".join(self.para(0) for _ in range(self.rng.randint(2, 5)))
        info = _char_shape(1 << 15) + _char_shape(up=-30)
        info += hwp.record("bin", 1, struct.pack("<HH", 2, 1) + hwp._word("png"))
        self.made.data = hwp.write(EMPTY, body=body, info=info)
        return self.made


@pytest.mark.parametrize("part", range(PARTS))
def test_hwp_numbers(part):
    check("hwp", lambda seed: OldHangul(seed).write(), part)


# ── PDF ────────────────────────────────────────────────────
@pytest.fixture(scope="module")
def mupdf():
    return pytest.importorskip("pymupdf")


class Printed(Maker):
    """자리만 있는 글 — 줄바꿈·칸·첨자·겹친 글을 손으로 놓는다."""

    WIDE = 450
    widths: ClassVar[dict[str, float]] = {}

    def __init__(self, seed: int, mupdf):
        super().__init__(seed)
        self.mu = mupdf
        self.doc = mupdf.open()
        self.face = mupdf.Font(fontfile=str(FONT_FILE))
        self.keeps = self.rng.random() < 0.5  # 줄 끝의 빈칸을 남기는가
        self.new()

    def new(self) -> None:
        self.page = self.doc.new_page()
        self.y = 120.0

    def text(self, x: float, y: float, text: str, size: float = 11) -> float:
        writer = self.mu.TextWriter(self.page.rect)
        writer.append((x, y), text, font=self.face, fontsize=size)
        writer.write_text(self.page)
        return x + self.face.text_length(text, size)

    def glyph(self, ch: str) -> float:
        if ch not in self.widths:
            self.widths[ch] = self.face.text_length(ch, 11)
        return self.widths[ch]

    def room(self, high: float) -> None:
        if self.y + high > 660:
            self.new()

    def said(self, least: int = 1, most: int = 14) -> str:
        return " ".join(
            f"{self.word()}{self.pick('', ' ')}{self.word()} "
            f"{self.number()}{self.pick('건', '%', '', '.')}"
            for _ in range(self.rng.randint(least, most))
        )

    def paragraph(self) -> None:
        """글자 단위로 줄을 바꾼 문단 — 수 가운데서도 바뀐다."""
        self.wrap(71, self.said(), self.WIDE - self.rng.randint(0, 60))
        self.y += self.pick_gap()

    def wrap(self, x: float, text: str, wide: float) -> None:
        while text:
            n, used = 0, 0.0
            while n < len(text) and used + self.glyph(text[n]) <= wide:
                used += self.glyph(text[n])
                n += 1
            self.room(20)
            line, text = text[:n], text[n:]
            if not self.keeps:
                line, text = line.rstrip(), text.lstrip()
            self.text(x, self.y, line)
            self.y += 18

    def columns(self) -> None:
        """두 단으로 짠 쪽 — 단마다 문단 하나."""
        self.new()
        low = self.y
        for x in (60, 310):
            self.y = 120.0
            self.wrap(x, self.said(22, 26), 225)
            low = max(low, self.y)
        self.new()

    def tops(self) -> None:
        """머리말이 되풀이되고 그 아래 본문의 첫 줄에 수가 있는 쪽들."""
        first = len(self.doc)
        for n in range(4):
            self.new()
            self.text(220, 50, "지어낸 보고서의 머리말", 9)
            self.text(290, 800, str(first + n + 1), 9)
            self.made.numbers.append(str(first + n + 1))
            self.text(71, 92, f"{self.word()} {self.number()}")
            self.paragraph()
        self.new()

    def pick_gap(self) -> float:
        return self.rng.choice([0, 0, 12])  # 문단 사이가 벌어지지 않은 글도 많다

    def table(self) -> None:
        rows, cols = self.rng.randint(2, 4), self.rng.randint(2, 4)
        wide, ruled = self.rng.choice([44, 60, 100]), self.rng.random() < 0.7
        self.room(rows * 34 + 10)
        self.y += 8
        for r in range(rows):
            for c in range(cols):
                x, y = 71 + c * wide, self.y + r * 34
                if ruled:
                    self.page.draw_rect(self.mu.Rect(x, y, x + wide, y + 34), width=0.6)
                texts = [self.number() for _ in range(self.rng.randint(1, 2))]
                for n, text in enumerate(texts):
                    long = self.face.text_length(text, 9)
                    if not ruled and long > wide - 6:
                        self.made.numbers.pop(self._last(text))
                        continue
                    at = x + (wide - long) / 2 if self.rng.random() < 0.5 else x + 4
                    self.text(at, y + 13 + 13 * n, text, 9)
        self.y += rows * 34 + 30

    def _last(self, text: str) -> int:
        return len(self.made.numbers) - 1 - self.made.numbers[::-1].index(text)

    def scripts(self) -> None:
        self.room(30)
        x = self.text(71, self.y, f"{self.word()} 10")
        self.made.numbers.append("10")
        x = self.text(x, self.y - 4.5, self.power(), 6.5)
        x = self.text(x, self.y, f" {self.word()} {self.number()} ")
        if self.rng.random() < 0.4:  # 큰 글 옆의 작은 글
            x = self.text(x, self.y, self.number().lstrip("-"), 20)
            self.made.numbers[-1] = self.made.numbers[-1].lstrip("-")
            self.text(x + 2, self.y - 8, self.number().lstrip("-"), 8)
            self.made.numbers[-1] = self.made.numbers[-1].lstrip("-")
        self.y += 40

    def twice(self) -> None:
        self.room(30)
        text = f"{self.word()} {self.number()} {self.word()}"
        for n in range(self.rng.randint(2, 3)):
            self.text(71 + 0.3 * n, self.y, text)
        self.y += 30

    def picture(self) -> None:
        self.room(30)
        x = self.text(71, self.y, f"{self.word()} {self.number()}")
        self.page.insert_image(self.mu.Rect(x + 1, self.y - 9, x + 10, self.y), stream=dot())
        self.text(x + 11, self.y, f"{self.number().lstrip('-')} {self.word()}")
        self.made.numbers[-1] = self.made.numbers[-1].lstrip("-")
        self.y += 30

    def pairs(self) -> None:
        """선 없는 두 줄기의 표 — 두 단으로 보기 쉽다."""
        self.new()
        for _ in range(self.rng.randint(8, 16)):
            self.text(90, self.y, f"{self.word()} {self.number()}")
            self.text(380, self.y, f"{self.number()} {self.word()}")
            self.y += 18
        self.y += 20

    def notes(self) -> None:
        self.new()
        self.paragraph()
        x = self.text(71, self.y, f"{self.word()} {self.word()}")
        self.text(x, self.y - 4.5, "1", 6.5)
        self.made.marks.add("¹")
        for n in (1, 2):
            text = f"{n} {self.word()} {self.number()} {self.word()} {self.number()}"
            self.made.numbers.append(str(n))
            self.text(71, 715 + 12 * n, text, 8.5)
        self.page.draw_line((71, 712), (200, 712))
        self.new()

    def write(self) -> Made:
        self.paragraph()
        for _ in range(self.rng.randint(2, 5)):
            getattr(self, self.pick("paragraph", "paragraph", "table", "scripts", "twice",
                                    "picture", "pairs", "notes", "columns", "tops"))()  # fmt: skip
        self.made.data = self.doc.tobytes()
        return self.made


@pytest.mark.parametrize("part", range(PARTS))
def test_pdf_numbers(mupdf, part):
    """자리만 있는 글이라 줄 끝의 수마다 알리게 된다 — 알림 없이 맞는 파일은 일부다."""
    check("pdf", lambda seed: Printed(seed, mupdf).write(), part, clean_share=0.2)
