"""별첨 — 제안서 한글 파일 끝에 붙는 표·글의 중립 꼴 (ADR 0116).

기능(예: 연구개발비 산출내역)은 자기 자료를 `Appendix` 로 바꿔 내놓고, 렌더러(어댑터)는 이 꼴만
알고 그린다. 이 모델은 **무엇에 관한 표인지 모른다** — 제목·머리글·주석·표뿐이다.

    Appendix(
        title="시험 산출내역(안)",                       # 문서에는 "별첨  시험 산출내역(안)"
        blocks=[
            Heading(text="가. 총괄표"),                    # level 1(기본)·2
            Table(
                caption="(단위 : 천원)",                   # 표 바로 위 오른쪽 작은 글 (없어도 된다)
                columns=[
                    Column(title="비목", width_mm=30),     # 고정 폭(mm) 또는 weight(비율, 기본 1)
                    Column(title="금액", align="right"),   # 숫자 열은 오른쪽 정렬
                    Column(title="비고"),
                ],
                rows=[["인건비", "1,200", ""], ["합계", "1,200", ""]],
            ),
            Note(text="※ 금액은 추정액입니다."),            # 작은 글
        ],
    )

표의 격자: **0 번 행은 열 제목(`columns[].title`)**, 그 아래가 `rows`. `header_rows`(1|2)는 위에서
몇 행이 머리 행인지 — 2 면 `rows[0]` 도 머리 행이다(두 줄 머리). 머리 행은 가운데 정렬·옅은 음영
이고 표가 쪽을 넘으면 되풀이된다. `merges` 는 격자 좌표 `(r0, c0, r1, c1)`(끝 포함) — 덮이는 칸은
빈 글이어야 한다. 칸 글은 문자열(빈칸 가능, 줄바꿈으로 여러 줄).

- 글은 모두 `rules/appendix.clean_text` 를 지난다(제어 문자·표식 문자·`**` 제거). 정리를 거치지
  않은 글을 가진 `Appendix` 는 만들 수 없다. 글을 자르지 않는다 — 상한을 넘으면 `ValueError`.
- 머리글·표 설명·열 제목은 올린 제안서 읽기(`proposal_values.read_lines`)가 본문 항목 제목으로
  읽는 글("소요예산"·"연구목적:" 등)일 수 없다(`rules/appendix.body_heading_key`).
- 상한(표 수·행 수·열 수·칸 글자 수·칸 전체 수)은 이 모델이 검사한다.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from rra.domain.rules import appendix as rules

MAX_APPENDICES = 5  # 제안서 하나에 붙는 별첨 수
MAX_BLOCKS = 80  # 별첨 하나의 구획(머리글·주석·표) 수
MAX_TABLES = 20  # 별첨 하나의 표 수
MAX_ROWS = 200  # 표 하나의 행 수 (열 제목 행 제외)
MAX_COLUMNS = 12
MAX_CELLS = 6000  # 별첨 하나의 칸 수 합계
MAX_CELL_CHARS = 500
MAX_CELL_LINES = 10
MAX_TITLE_CHARS = 80
MAX_HEADING_CHARS = 120
MAX_NOTE_CHARS = 400
MAX_CAPTION_CHARS = 120
MAX_COLUMN_TITLE_CHARS = 60

Align = Literal["left", "center", "right"]


def _not_body_heading(text: str, what: str) -> str:
    for line in text.split("\n"):
        key = rules.body_heading_key(line)
        if key is not None:
            raise ValueError(
                f"{what}에 제안서 본문 항목 제목으로 읽히는 글을 쓸 수 없습니다 ({key})."
            )
    return text


class Column(BaseModel):
    """표의 열 — 제목(0 번 행의 글)·폭·정렬. `width_mm` 가 있으면 그 폭, 없으면 `weight` 비율."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str = ""
    width_mm: float | None = Field(default=None, gt=0, le=400)
    weight: float = Field(default=1.0, gt=0, le=100)
    align: Align = "left"

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, v: object) -> str:
        text = rules.clean_text(
            v, limit=MAX_COLUMN_TITLE_CHARS, multiline=True, max_lines=MAX_CELL_LINES
        )
        return _not_body_heading(text, "열 제목")


class Heading(BaseModel):
    """머리글 한 줄 — level 1("가. 총괄표") 또는 2("(1) 내부인건비")."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["heading"] = "heading"
    text: str
    level: Literal[1, 2] = 1

    @field_validator("text", mode="before")
    @classmethod
    def _text(cls, v: object) -> str:
        text = rules.clean_text(v, limit=MAX_HEADING_CHARS)
        if not text:
            raise ValueError("머리글이 비었습니다.")
        return _not_body_heading(text, "머리글")


class Note(BaseModel):
    """주석 — 작은 글 한 단락 ("※ …")."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["note"] = "note"
    text: str

    @field_validator("text", mode="before")
    @classmethod
    def _text(cls, v: object) -> str:
        text = rules.clean_text(v, limit=MAX_NOTE_CHARS)
        if not text:
            raise ValueError("주석이 비었습니다.")
        return text


class Table(BaseModel):
    """테두리 표. 격자 0 번 행 = 열 제목, 그 아래가 `rows` (모듈 설명 참고)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["table"] = "table"
    columns: tuple[Column, ...] = Field(min_length=1, max_length=MAX_COLUMNS)
    header_rows: Literal[1, 2] = 1
    rows: tuple[tuple[str, ...], ...] = Field(default=(), max_length=MAX_ROWS)
    merges: tuple[tuple[int, int, int, int], ...] = ()
    caption: str = ""

    @field_validator("caption", mode="before")
    @classmethod
    def _caption(cls, v: object) -> str:
        return _not_body_heading(rules.clean_text(v, limit=MAX_CAPTION_CHARS), "표 설명")

    @field_validator("rows", mode="before")
    @classmethod
    def _rows(cls, v: object) -> object:
        if not isinstance(v, list | tuple):
            raise ValueError("rows 는 행의 목록입니다.")
        out = []
        for row in v:
            if not isinstance(row, list | tuple):
                raise ValueError("행은 칸 글의 목록입니다.")
            out.append(
                tuple(
                    rules.clean_text(
                        cell, limit=MAX_CELL_CHARS, multiline=True, max_lines=MAX_CELL_LINES
                    )
                    for cell in row
                )
            )
        return tuple(out)

    @model_validator(mode="after")
    def _shape(self) -> Table:
        n_cols = len(self.columns)
        for i, row in enumerate(self.rows):
            if len(row) != n_cols:
                raise ValueError(
                    f"{i + 1}번째 행의 칸 수({len(row)})가 열 수({n_cols})와 다릅니다."
                )
        if self.header_rows - 1 > len(self.rows):
            raise ValueError("머리 행 수가 행 수보다 많습니다.")
        for row in self.rows[: self.header_rows - 1]:  # 두 줄 머리의 둘째 줄도 표 머리다
            for cell in row:
                _not_body_heading(cell, "열 제목")
        grid = self.grid
        merges = rules.check_merges(
            len(grid), n_cols, self.header_rows, self.merges, lambda r, c: not grid[r][c]
        )
        object.__setattr__(self, "merges", tuple(merges))
        return self

    @property
    def grid(self) -> list[tuple[str, ...]]:
        """격자 — 0 번 행이 열 제목, 그 아래가 rows."""
        return [tuple(c.title for c in self.columns), *self.rows]

    @property
    def cell_count(self) -> int:
        return len(self.columns) * (len(self.rows) + 1)


Block = Annotated[Heading | Note | Table, Field(discriminator="kind")]


class Appendix(BaseModel):
    """별첨 하나 — 제목과 구획들. 문서에는 새 쪽에서 "별첨  <제목>"(여럿이면 "별첨 n  <제목>")."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str
    blocks: tuple[Block, ...] = Field(default=(), max_length=MAX_BLOCKS)

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, v: object) -> str:
        text = rules.clean_text(v, limit=MAX_TITLE_CHARS)
        if not text:
            raise ValueError("별첨 제목이 비었습니다.")
        return text

    @model_validator(mode="after")
    def _caps(self) -> Appendix:
        tables = [b for b in self.blocks if isinstance(b, Table)]
        if len(tables) > MAX_TABLES:
            raise ValueError(f"별첨 하나의 표는 {MAX_TABLES}개까지입니다.")
        if sum(t.cell_count for t in tables) > MAX_CELLS:
            raise ValueError(f"별첨 하나의 칸은 모두 {MAX_CELLS}개까지입니다.")
        return self

    @property
    def tables(self) -> list[Table]:
        return [b for b in self.blocks if isinstance(b, Table)]
