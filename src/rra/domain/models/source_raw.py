"""형식별 읽기가 내놓는 중간 모양 (ADR 0135) — `source_doc` 이 되기 전.

어댑터 넷(HWPX·HWP·PDF·DOCX)은 파일을 풀어 여기까지만 만든다: 글과 그 글에 붙은 사실(스타일이 말하는
단계·글자 크기·자동 번호·쪽). 제목인지 목차인지 표 제목인지는 정하지 않는다 — 판정은
`domain/rules/source_structure.assemble` 한 곳에서 네 형식이 같은 규칙을 쓴다.

파일이 말해 주지 않는 것은 None 이다. 격리 자식 안에서만 쓰므로 가벼운 dataclass 로 둔다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

StatedBasis = Literal["style", "outline", "bookmark"]


@dataclass(slots=True)
class RawPara:
    text: str
    page: int | None = None
    page_end: int | None = None
    level: int | None = None  # 파일이 말하는 제목 단계 (1부터)
    basis: StatedBasis | None = None
    size: float | None = None  # 글자 크기(pt) — 글자 수가 가장 많은 것
    bold: bool = False  # 글 전체가 굵다
    marker: str = ""  # 파일이 자동으로 매기는 번호·글머리표 (글에는 없다)
    toc: bool = False  # 파일이 목차라고 말한다 (목차 스타일·목차 필드)
    caption_of: int | None = None  # 이 글을 제목으로 가진 표·그림의 key
    leans: int = 0  # 바로 위(-1)·아래(1)의 표·그림에 더 가까이 붙어 있다. 0 이면 모른다


@dataclass(slots=True)
class RawFigure:
    key: int
    image: str | None = None  # 어댑터가 그림을 꺼내는 이름
    lost: str = ""  # 꺼낼 수 없는 까닭 (`source_doc.LostReason`)
    page: int | None = None
    drawn: bool = False


@dataclass(slots=True)
class RawCell:
    row: int
    col: int
    row_span: int = 1
    col_span: int = 1
    items: list[RawItem] = field(default_factory=list)


@dataclass(slots=True)
class RawTable:
    key: int
    cells: list[RawCell] = field(default_factory=list)
    page: int | None = None
    page_end: int | None = None
    rows: int = 0  # 파일이 말하는 행 수 (0 = 말하지 않는다)


type RawItem = RawPara | RawTable | RawFigure


@dataclass(slots=True)
class RawAside:
    kind: str  # `source_doc.AsideKind`
    text: str
    page: int | None = None
    near: int | None = None  # `RawSource.items` 의 자리 — 각주가 달린 조각


@dataclass(slots=True)
class PageStat:
    """쪽 하나의 글자 형편 — 스캔본 판정에 쓴다. 쪽이 없는 형식은 문서 전체를 한 줄로."""

    legible: int  # 읽을 수 있는 글자 수 (빈칸·투명한 글 제외)
    broken: int = 0  # 글자이지만 무슨 글자인지 알 수 없는 것
    picture: float = 0.0  # 그림이 쪽을 덮는 비율 (0~1, 조각을 모두 합쳐서)
    body: int | None = None  # legible 가운데 머리말·꼬리말 띠를 뺀 것. None 이면 legible 과 같다
    unread: float = 0.0  # 글자로 보이는 조각(작은 그림·윤곽선)이 덮은 자리에 들어갈 글자 수
    captioned: bool = False  # 그림 제목이 있는 쪽 — 그림뿐이어도 스캔본이 아니다


@dataclass(slots=True)
class RawSource:
    items: list[RawItem] = field(default_factory=list)
    asides: list[RawAside] = field(default_factory=list)
    page_count: int | None = None
    pages: list[PageStat] = field(default_factory=list)  # PDF 만
    equations: int = 0
    truncated: bool = False
    tables_skipped: list[int] = field(default_factory=list)
    loose_tables: list[int] = field(default_factory=list)  # 선 없는 표를 줄 차례로 읽은 쪽
    notes: dict[str, list[int]] = field(default_factory=dict)  # 알릴 것 → 그 쪽들 (0 = 모른다)

    def note(self, code: str, page: int | None = None, count: int = 1) -> None:
        """알릴 것 하나 (`source_doc.IssueCode`)."""
        self.notes.setdefault(code, []).extend([page or 0] * count)


class StructureSettings(BaseModel):
    """제목·목차 판정에서 바뀔 수 있는 것 — `config/source_reader.yaml structure`."""

    model_config = ConfigDict(extra="forbid")

    toc_titles: tuple[str, ...] = (
        "목차",
        "차례",
        "표목차",
        "표차례",
        "그림목차",
        "그림차례",
        "사진목차",
        "contents",
        "tableofcontents",
        "listoftables",
        "listoffigures",
    )
    # 번호 없이도 장으로 보는 이름 (빈칸을 뺀 글이 이것과 같을 때)
    heading_names: tuple[str, ...] = (
        "제출문",
        "요약문",
        "요약",
        "초록",
        "서론",
        "결론",
        "맺음말",
        "머리말",
        "참고문헌",
        "부록",
        "서지자료",
    )
    max_heading_chars: int = Field(default=80, ge=10)  # 이보다 길면 제목으로 보지 않는다
    max_caption_chars: int = Field(default=200, ge=20)
    max_stated_level: int = Field(default=4, ge=1)  # 이보다 깊은 개요 수준은 목록으로 본다
    font_gap: float = Field(default=1.5, gt=0)  # 본문보다 이만큼(pt) 크면 큰 글자
    # 스캔본 판정
    min_page_chars: int = Field(default=20, ge=1)  # 이보다 적으면 "글자가 거의 없는 쪽"
    min_picture_share: float = Field(default=0.5, gt=0, le=1)  # 그림이 쪽을 이만큼 덮어야 스캔본
    # 글자로 보이는 조각이 이만큼의 글자 자리를 덮으면 읽지 못한 글로 본다 (두 줄쯤)
    min_unread_chars: int = Field(default=80, ge=1)
    whole_scan_ratio: float = Field(default=0.7, gt=0, le=1)  # 이 비율 이상이면 파일 전체
