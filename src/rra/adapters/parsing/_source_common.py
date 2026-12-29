"""보고서 읽기(ADR 0135)의 형식별 어댑터가 함께 쓰는 것 — 격리 자식 안에서만 import 한다.

- `Rejected(code)`: 파일을 읽지 않는 까닭. 코드는 `application/ports/source_reader.READ_CODES`.
- `Context`: 상한(글자 수·표 칸 수·겹침 깊이)과 시간. 상한을 넘으면 뒤를 버리고 `truncated`.
- `Package`: zip 문서(HWPX·DOCX). 열기 전에 항목 수·경로·크기를 보고, XML 은 defusedxml(DTD 금지).
"""

from __future__ import annotations

import io
import re
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from rra.adapters.sources.alio.extract.hwpx import check_archive
from rra.domain.models.source_raw import RawSource

MAX_DEPTH = 6  # 표 안의 표·글상자 안의 글상자
MAX_CELLS = 60_000
MAX_XML_RATIO = 300  # XML 은 잘 줄지만 이만큼은 아니다 (그림은 흰 바탕이면 1000 배도 준다)
# 그림 하나를 꺼내는 함수 — 이름 → 바이트. 못 꺼내면 `Lost`
Loader = Callable[[str], Any]


class Rejected(Exception):
    """이 파일은 읽지 않는다."""

    def __init__(self, code: str, actual: str = ""):
        super().__init__(code)
        self.code, self.actual = code, actual


class Lost(Exception):
    """그림 하나를 옮기지 못한다 (`source_doc.LostReason`)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class Opened:
    """형식별 읽기의 결과 — 중간 모양과, 나중에 그림을 꺼낼 함수."""

    raw: RawSource
    load: Loader


class Context:
    def __init__(self, limits: dict[str, Any]):
        extra = limits.get("extra") or {}
        self.chars = int(limits["max_text_chars"])
        self.cells = MAX_CELLS
        self.max_pages = int(limits["max_pdf_pages"])
        self.max_entries = int(limits["max_zip_entries"])
        self.max_unpacked = int(float(extra.get("max_unpacked_mb") or 400) * 1024 * 1024)
        self.max_xml = int(float(extra.get("max_xml_mb") or 60) * 1024 * 1024)
        self.max_image = int(float(extra.get("max_image_mb") or 40) * 1024 * 1024)
        # 표 찾기·그림 다시 담기는 시간이 모자라면 거기서 멈추고 못 한 것을 알린다 — 전체를 잃지
        # 않는다. 자식의 시간 상한(timeout_sec)보다 먼저 온다
        started, total = time.monotonic(), float(limits["timeout_sec"])
        self.table_deadline = started + total * 0.5
        self.image_deadline = started + total * 0.8
        self.truncated = False
        self._key = 0

    def key(self) -> int:
        self._key += 1
        return self._key

    def take(self, text: str) -> str:
        """글을 상한 안에서만 받는다."""
        if len(text) > self.chars:
            self.truncated = True
            text = text[: self.chars]
        self.chars -= len(text)
        return text

    def cell(self) -> bool:
        self.cells -= 1
        if self.cells < 0:
            self.truncated = True
        return self.cells >= 0


@dataclass(frozen=True)
class View:
    """문서가 그림을 보이는 모습 — 자른 자리(0~1)와 시계 방향으로 돌린 각도."""

    left: float = 0.0
    top: float = 0.0
    right: float = 1.0
    bottom: float = 1.0
    turn: int = 0

    def name(self, path: str) -> str:
        """그림 이름에 붙여 둔다 — 같은 그림이라도 모습이 다르면 다른 그림이다."""
        sides = (self.left, self.top, self.right, self.bottom)
        if not (0 <= self.left < self.right <= 1 and 0 <= self.top < self.bottom <= 1):
            sides = (0.0, 0.0, 1.0, 1.0)
        if sides == (0.0, 0.0, 1.0, 1.0) and not self.turn % 360:
            return path
        return f"{path}\x1f{','.join(f'{v:.5f}' for v in sides)},{self.turn % 360}"


def split_view(name: str) -> tuple[str, View]:
    path, _, view = name.partition("\x1f")
    if not view:
        return path, View()
    *sides, turn = view.split(",")
    return path, View(*map(float, sides), int(turn))


def local(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def attr(node: Any, name: str, default: str = "") -> str:
    """이름공간을 떼고 속성을 찾는다."""
    if node is None:
        return default
    found = node.get(name)
    if found is not None:
        return found
    return next((v for k, v in node.items() if local(k) == name), default)


def integer(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class Package:
    def __init__(self, data: bytes, ctx: Context):
        self.ctx = ctx
        self.zf = zipfile.ZipFile(io.BytesIO(data))
        check_archive(self.zf, cap=ctx.max_unpacked, ratio=5000, max_entries=ctx.max_entries)
        self.names = set(self.zf.namelist())
        if len(self.names) != len(self.zf.infolist()):
            raise Rejected("unsafe")  # 같은 이름이 둘 — 프로그램마다 다른 것을 읽는다
        for info in self.zf.infolist():
            if info.flag_bits & 0x1:
                raise Rejected("encrypted")

    def read(self, name: str, cap: int) -> bytes:
        with self.zf.open(name) as stream:
            data = stream.read(cap + 1)
        if len(data) > cap:
            raise Rejected("too_large")
        return data

    def xml(self, name: str) -> Any:
        """XML 항목 하나 — 없으면 None."""
        if name not in self.names:
            return None
        from defusedxml.ElementTree import fromstring

        info = self.zf.getinfo(name)
        big = info.file_size > 1024 * 1024
        if big and info.file_size / max(info.compress_size, 1) > MAX_XML_RATIO:
            raise Rejected("too_large")
        return fromstring(self.read(name, self.ctx.max_xml), forbid_dtd=True)

    def image(self, name: str) -> bytes:
        if name not in self.names:
            raise Lost("linked")
        if self.zf.getinfo(name).file_size > self.ctx.max_image:
            raise Lost("too_large")
        try:
            return self.read(name, self.ctx.max_image)
        except Rejected:
            raise Lost("too_large") from None
        except (zipfile.BadZipFile, OSError):
            raise Lost("damaged") from None


# 스타일 이름이 말하는 것
_HEADING_STYLE = re.compile(r"^(?:개요|제목|outline|heading|headline)\s*(\d)$", re.I)
_TOC_STYLE = re.compile(r"^(?:차례|목차|toc|table of (?:contents|figures|tables))(?:\s|\d|$)", re.I)


def style_level(*names: str) -> int | None:
    for name in names:
        if m := _HEADING_STYLE.match(name.strip()):
            return int(m.group(1)) or None
    return None


def style_is_toc(*names: str) -> bool:
    return any(_TOC_STYLE.match(name.strip()) for name in names)


class Weights:
    """한 문단의 글자 크기(글자 수가 가장 많은 것)와 전체가 굵은지."""

    def __init__(self) -> None:
        self.sizes: dict[float, int] = {}
        self.chars = self.bold = 0

    def add(self, text: str, size: float | None, bold: bool) -> None:
        n = sum(not ch.isspace() for ch in text)
        self.chars += n
        self.bold += n if bold else 0
        if size:
            self.sizes[size] = self.sizes.get(size, 0) + n

    @property
    def size(self) -> float | None:
        return max(self.sizes, key=lambda s: self.sizes[s]) if self.sizes else None

    @property
    def all_bold(self) -> bool:
        return bool(self.chars) and self.bold == self.chars
