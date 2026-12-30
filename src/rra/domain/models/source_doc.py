"""올린 보고서 파일을 읽은 결과 — 파일 형식과 무관한 한 가지 모양 (ADR 0135).

HWPX·HWP·글자가 든 PDF·DOCX 를 읽으면 모두 `SourceDoc` 이 된다. 뒤 단계(목차 분석·출처 잇기·숫자
비교·인용 확인·표와 그림 옮기기)는 이것만 안다.

- `blocks` 는 본문의 조각을 문서 순서로 늘어놓은 것이다. 번호(`id`)는 `b0001` 부터 순서대로 붙는다 —
  **같은 파일을 같은 판(`reader_version`)으로 읽으면 늘 같은 번호**다. 출처는 이 번호로 잇는다. 읽는
  규칙이 바뀌면 번호도 바뀔 수 있으므로 읽은 결과를 저장해 두고, 다시 읽은 것과 섞지 않는다.
- 목차 쪽·머리말·꼬리말·쪽번호·각주는 본문이 아니다 — `asides` 에 따로 담는다.
- 쪽(`page`)은 파일의 몇 번째 쪽인가(1부터)다. 인쇄된 쪽번호가 아니다. 확실하지 않으면 None —
  어림한 쪽을 적지 않는다. 쪽을 모르면 제목 길(`path`)로 자리를 말한다.
- 그림 바이트는 여기에 없다. `SourceRead.images` 에 그림 번호로 따로 담긴다.
- 옮기지 못한 표·그림은 `lost` 에 이름·자리·까닭과 함께 적는다. 말없이 빠뜨리지 않는다.
- 글은 모두 올린 파일에서 온 비신뢰 텍스트다.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SourceFormat = Literal["hwpx", "hwp", "pdf", "docx"]
BlockKind = Literal["heading", "paragraph", "list_item", "table", "figure", "caption"]
AsideKind = Literal["toc", "header", "footer", "page_number", "footnote", "endnote"]
ObjectKind = Literal["table", "figure"]
# 제목이라고 본 까닭. 앞의 셋은 파일에 적힌 것이고 나머지는 모양으로 짐작한 것이다.
#   style 스타일(제목 1·개요 1) · outline 문단의 개요 수준 · bookmark PDF 책갈피
#   toc 인쇄된 목차에 있는 글 · numbering 번호 꼴 · font 큰 글자·굵은 글자
#   name 정해진 이름(참고문헌 …)
HeadingBasis = Literal["style", "outline", "bookmark", "toc", "numbering", "font", "name"]
STATED_BASES: tuple[HeadingBasis, ...] = ("style", "outline", "bookmark")

# 표·그림을 못 옮긴 까닭
LostReason = Literal[
    "vector_format",  # WMF·EMF 같은 벡터 그림
    "damaged",  # 그림 자료가 깨졌다
    "too_large",  # 그림 하나가 상한을 넘는다
    "over_budget",  # 그림이 너무 많거나 다시 담을 시간이 모자란다
    "linked",  # 파일 안에 없고 바깥을 가리킨다
    "chart",  # 문서 프로그램 안에서 그린 차트
    "drawing",  # 문서 프로그램의 도형으로 그린 그림
    "embedded_object",  # 다른 프로그램의 개체
    "not_found",  # 제목(캡션)은 있는데 표·그림을 찾지 못했다
]
# 파일은 읽었지만 알려야 할 것
IssueCode = Literal[
    "scanned_pages",  # 글자를 읽을 수 없는 쪽이 있다
    "no_body",  # 본문의 글자를 하나도 찾지 못했다 (그림뿐인 파일)
    "truncated",  # 글이 너무 많아 뒤를 버렸다
    "tables_skipped",  # 시간이 모자라 표를 찾지 않은 쪽이 있다
    "nested_table",  # 칸 안의 표를 글로 폈다
    "equation",  # 수식을 글로 옮기지 못했다
    "hidden_text",  # 보이지 않게 한 글을 뺐다 (숨김·투명)
    "tracked_changes",  # 변경 추적이 남아 지운 글이 섞였을 수 있다
    "damaged_part",  # 본문의 일부가 깨져 읽지 못했다
    "embedded_part",  # 끼워 넣은 다른 문서의 글을 읽지 못했다
    "tilted_text",  # 비스듬히 쓴 글을 읽지 않았다
    "split_number",  # 줄이 바뀌며 갈라진 수 — 이음이 확실하지 않다
    "unknown_symbol",  # 무슨 글자인지 모르는 기호가 있다
    "small_pictures",  # 작은 조각 그림을 무늬로 보고 뺐다
    "table_shape",  # 칸의 자리가 겹치거나 맞지 않는 표
    "cell_overflow",  # 칸을 넘겨 쓴 글 — 어느 칸의 것인지 확실하지 않다
    "loose_shapes",  # 그림에 겹쳐 그린 도형을 옮기지 못했다
    "cropped_picture",  # 잘라 넣은 그림을 자르지 않은 채 옮겼다
]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CaptionLabel(_Model):
    """표·그림 제목을 나눈 것 — "<표 3-1> 연도별 건수" → table · "3-1" · "연도별 건수"."""

    kind: ObjectKind
    number: str = ""  # 적힌 그대로 ("3-1"·"2.1"·"1"). 번호가 없으면 빈칸
    title: str = ""


class TableCell(_Model):
    row: int = Field(ge=0)
    col: int = Field(ge=0)
    row_span: int = Field(default=1, ge=1)
    col_span: int = Field(default=1, ge=1)
    text: str = ""  # 칸 안의 줄은 "\n" 으로 나눈다


class SourceTable(_Model):
    rows: int = Field(ge=0)
    cols: int = Field(ge=0)
    cells: list[TableCell] = Field(default_factory=list)  # 행·열 순서. 합쳐진 칸은 왼쪽 위에 하나만


class SourceFigure(_Model):
    image: str | None = None  # 그림 번호(`SourceRead.images` 의 열쇠). 못 옮겼으면 None
    media_type: str = ""  # image/png · image/jpeg
    width: int = 0  # 다시 담은 그림의 픽셀
    height: int = 0
    drawn: bool = False  # PDF 의 선·글자로 된 그림을 화면 그대로 찍은 것


class SourceBlock(_Model):
    id: str
    kind: BlockKind
    text: str = ""  # 표·그림은 빈칸. 목록은 머리 기호를 뺀 글, 제목은 번호까지 든 글
    level: int | None = None  # 제목의 단계(1부터)
    basis: list[HeadingBasis] = Field(default_factory=list)  # 제목이라고 본 까닭
    marker: str = ""  # 목록의 머리 기호·번호 ("○"·"1)")
    page: int | None = None  # 시작하는 쪽
    page_end: int | None = None  # 끝나는 쪽 (한 쪽 안이면 page 와 같다)
    path: list[str] = Field(default_factory=list)  # 이 조각이 든 장·절 제목 (제목은 자기 위까지)
    table: SourceTable | None = None
    figure: SourceFigure | None = None
    label: CaptionLabel | None = None  # caption 에만
    caption: str | None = None  # 표·그림 → 그 제목 조각의 번호
    targets: list[str] = Field(default_factory=list)  # 제목 조각 → 표·그림 조각의 번호


class Aside(_Model):
    """본문이 아닌 글."""

    kind: AsideKind
    text: str
    page: int | None = None
    near: str | None = None  # 각주·미주가 달린 조각 번호 (알 때만)


class LostObject(_Model):
    """옮기지 못한 표·그림."""

    kind: ObjectKind
    reason: LostReason
    name: str = ""  # 제목 글 ("그림 2.1 …"). 없으면 빈칸
    block: str | None = None  # 그 그림(또는 제목) 조각의 번호
    page: int | None = None
    path: list[str] = Field(default_factory=list)


class ReadIssue(_Model):
    code: IssueCode
    message: str  # 화면에 그대로 보일 한국어 문구 (`domain/rules/source_messages`)
    pages: list[int] = Field(default_factory=list)
    count: int = 0


class SourceDoc(_Model):
    format: SourceFormat
    reader_version: int = 1
    title: str = ""  # 표지에서 가장 큰 글. 모르면 빈칸 (파일 이름은 부르는 쪽이 안다)
    page_count: int | None = None  # 확실할 때만
    blocks: list[SourceBlock] = Field(default_factory=list)
    asides: list[Aside] = Field(default_factory=list)
    lost: list[LostObject] = Field(default_factory=list)
    issues: list[ReadIssue] = Field(default_factory=list)

    def block(self, block_id: str) -> SourceBlock | None:
        return next((b for b in self.blocks if b.id == block_id), None)


class SourceImage(_Model):
    """다시 담은 그림 하나 — 픽셀만 옮긴 새 파일이라 촬영 정보·주석이 없다."""

    media_type: Literal["image/png", "image/jpeg"]
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    data: bytes = Field(repr=False)


class SourceRead(_Model):
    doc: SourceDoc
    images: dict[str, SourceImage] = Field(default_factory=dict)


class SourceFile(_Model):
    """읽을 파일 하나. 이름은 확장자를 보는 데만 쓴다."""

    name: str
    data: bytes = Field(repr=False)


class SourceResult(_Model):
    """여러 파일을 읽을 때 파일 하나의 결과 — 읽은 것이거나, 못 읽은 까닭이거나."""

    name: str
    read: SourceRead | None = None
    code: str = ""  # 못 읽은 까닭 (`application/ports/source_reader.READ_CODES`)
    message: str = ""
