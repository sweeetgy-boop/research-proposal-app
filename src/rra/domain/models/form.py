"""서식 등록 정보 (ADR 0090) — 규정의 별지 서식 하나를 "등록 정보"로 적은 것.

서식을 더할 때 코드가 아니라 `config/forms/<id>.yaml` 한 파일만 는다. 이 모델은 그 파일의 모양이다.

- `FormSpec`: 서식 번호·이름·근거 조항·개정일, 양식 원본 파일 이름, 항목(`sections`), 이어받는
  문서(`inherits`).
- `FormSection`: 항목 하나. `kind` 는 다섯 가지 —
  `text`(한 칸 한 줄) · `paragraphs`(여러 문장) · `table`(표: 행 반복 또는 정해진 행) ·
  `choice`(괄호·□ 표시) · `blank`(늘 비워 두는 칸 — 서명·날인·확정 등급. 어떤 값이 와도 채우지
  않는다. `domain/rules/forms` 가 강제한다).
- `FormAnchor`: 양식 원본에서 그 항목의 칸이 어디인지. 양식이 조금 바뀌어도 견디게 **머리글 글자**
  (`label` — 양식에 인쇄된 칸 이름)가 기본이고, 보조로 표 주소(`table`·`row`·`col`, 0부터)를 쓴다.
  원본이 없으면 쓰이지 않는다(항목 정리본).

값(`values`)의 모양은 `domain/rules/forms.normalize` 가 정한다: text → 글 한 줄, paragraphs → 글
목록, table → 행 목록(행 = {열 key: 글}), choice → 고른 선택지 key 목록, blank → 늘 빈칸.

규정 본문·작성요령 문장은 여기에 옮기지 않는다 — 번호·이름·조항 번호·칸 이름만.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

FormKind = Literal["text", "paragraphs", "table", "choice", "blank"]
FillSide = Literal["right", "below", "same", "before", "after"]
MarkStyle = Literal["box", "paren", "cell"]
# form_fill: 원본이 있으면 칸 채우기, 없으면 항목 정리본 / proposal: 제안서 렌더러(HwpxRenderer)가
# 만든다 — 등록 정보는 메타·항목 구조만 / outline: 채워 넣는 양식이 아닌 서식(구성 기준) — 늘 정리본
RendererKind = Literal["form_fill", "proposal", "outline"]

FORM_KINDS: tuple[str, ...] = ("text", "paragraphs", "table", "choice", "blank")
KIND_LABEL: dict[str, str] = {
    "text": "한 줄",
    "paragraphs": "여러 문장",
    "table": "표",
    "choice": "선택",
    "blank": "비워 둠",
}

# 식별자는 fullmatch 로만 본다 — `$` 는 끝의 줄바꿈 앞에서도 맞는다("abc\n" 통과)
_KEY = re.compile(r"[a-z][a-z0-9_]{0,39}")
_FORM_ID = re.compile(r"[a-z][a-z0-9_]{1,39}")
_ORIGINAL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\.hwpx")
MAX_TITLE = 80


def is_form_id(value: object) -> bool:
    """서식 id 꼴인가 — 소문자·숫자·밑줄(파일 이름·주소 조각으로 안전)."""
    return isinstance(value, str) and _FORM_ID.fullmatch(value) is not None


def _key(value: str, what: str) -> str:
    if not _KEY.fullmatch(value or ""):
        raise ValueError(f"{what} key 는 소문자로 시작하는 소문자·숫자·밑줄 40자까지: {value!r}")
    return value


def _title(value: str, what: str) -> str:
    text = " ".join((value or "").split())
    if not text:
        raise ValueError(f"{what} 이름(title)이 비었습니다.")
    if len(text) > MAX_TITLE:
        raise ValueError(f"{what} 이름은 {MAX_TITLE}자까지입니다 — 규정 문장을 옮기지 않습니다.")
    return text


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


class FormAnchor(_Model):
    """양식 원본에서 칸을 찾는 방법.

    머리글 기준(기본): `label` 이 든 단락을 찾고(`occurrence` 번째, 공백은 무시하고 견준다)
    `fill` 로 칸을 정한다 —
    `right`(머리글 칸의 오른쪽 칸) · `below`(머리글 칸의 아래 칸) · `same`(머리글과 같은 단락,
    머리글 글자 뒤 — `until` 글자 앞까지) · `before`(같은 단락, 머리글 글자 바로 앞의 빈칸) ·
    `after`(머리글 단락 바로 뒤. `take` = 그 뒤에 이미 있는 채움용 단락 수: 그 단락들을 값으로
    바꾼다. 0 이면 새 단락을 끼워 넣는다).
    표 주소 기준(보조): `row`·`col`(칸 주소, 0부터)을 적으면 그 표의 그 칸이다. 표는 `label` 이 든
    표(머리글과 함께 적을 때) 또는 `table`(문서 순서, 0부터)로 고른다. 표 항목에서는 `row` 가
    첫 자료 행이다.
    `sample`: 원본 칸에 예시 글자가 들어 있다 — 값이 비어도 예시를 지운다(기본은 값이 비면
    손대지 않는다).
    `sample_rows`: 표 항목의 자료 행에 예시 글자가 들어 있다 — 값을 적은 줄에서만 비운 칸의 예시를
    지운다(적은 값으로 읽히지 않게). 줄이 하나도 없으면 원본 그대로 (ADR 0120).
    `clear_tail`: `after` 의 머리글 뒤에 안내 글이 이어 인쇄돼 있다 — 값이 있을 때만 지운다.
    `footer_rows`: 표 항목에서 맨 아래 n 행은 자료 행이 아니다(합계 등).
    """

    label: str = ""
    fill: FillSide = "right"
    occurrence: int = Field(default=1, ge=1, le=99)
    until: str = ""
    take: int = Field(default=0, ge=0, le=50)
    sample: bool = False
    sample_rows: bool = False
    clear_tail: bool = False
    table: int | None = Field(default=None, ge=0, le=999)
    row: int | None = Field(default=None, ge=0, le=999)
    col: int | None = Field(default=None, ge=0, le=999)
    footer_rows: int = Field(default=0, ge=0, le=99)

    @field_validator("label", "until")
    @classmethod
    def _trim(cls, value: str) -> str:
        return (value or "").strip()

    @model_validator(mode="after")
    def _one_way(self) -> FormAnchor:
        if bool(self.label) == (self.table is not None):
            raise ValueError("anchor 는 label 또는 table 가운데 하나로 표·단락을 고릅니다.")
        if self.col is not None and self.row is None:
            raise ValueError("anchor 의 col 은 row 와 함께 적습니다.")
        if self.table is not None and self.row is None:
            raise ValueError("anchor 의 table 에는 row 가 있어야 합니다.")
        if self.until and self.fill != "same":
            raise ValueError("anchor 의 until 은 fill: same 일 때만 씁니다.")
        if self.take and self.fill != "after":
            raise ValueError("anchor 의 take 는 fill: after 일 때만 씁니다.")
        if self.clear_tail and self.fill != "after":
            raise ValueError("anchor 의 clear_tail 은 fill: after 일 때만 씁니다.")
        return self

    @property
    def by_address(self) -> bool:
        """칸을 주소(row·col)로 고르는가 — 표는 label 이 든 표 또는 table 순번."""
        return self.row is not None


class FormOption(_Model):
    """선택 항목의 선택지. `label` 은 양식에 인쇄된 글자. 표시가 칸 하나를 차지하는 서식
    (`mark: cell`)은 선택지마다 `anchor` 를 둔다."""

    key: str
    label: str
    anchor: FormAnchor | None = None

    @field_validator("key")
    @classmethod
    def _check_key(cls, value: str) -> str:
        return _key(value, "선택지")

    @field_validator("label")
    @classmethod
    def _check_label(cls, value: str) -> str:
        return _title(value, "선택지")


class FormColumn(_Model):
    """표 항목의 열. `col` 은 원본 표의 열 주소(0부터) — 없으면 행 안에서 차례대로."""

    key: str
    title: str
    col: int | None = Field(default=None, ge=0, le=999)

    @field_validator("key")
    @classmethod
    def _check_key(cls, value: str) -> str:
        return _key(value, "열")

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        return _title(value, "열")


class FormRow(_Model):
    """표 항목의 정해진 행(예: 비목). 있으면 행 수가 고정이고 행을 늘리지 않는다."""

    key: str
    title: str

    @field_validator("key")
    @classmethod
    def _check_key(cls, value: str) -> str:
        return _key(value, "행")

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        return _title(value, "행")


class FormSection(_Model):
    """서식의 항목 하나 (양식에 인쇄된 칸)."""

    key: str
    title: str
    kind: FormKind
    required: bool = False
    group: str = ""  # 묶음 머리글(양식의 큰 제목) — 항목 정리본·화면에서 묶어 보인다
    anchor: FormAnchor | None = None
    columns: tuple[FormColumn, ...] = ()
    rows: tuple[FormRow, ...] = ()
    options: tuple[FormOption, ...] = ()
    multiple: bool = False  # choice: 여러 개 고를 수 있다
    mark: MarkStyle = "box"  # choice: □ → ■ / 괄호 안 ○ / 선택지 칸에 ○
    bullet: str = ""  # paragraphs: 문장 앞 머리표 (예 "- ")
    personal: bool = False  # 사람 이름·연락처를 적는 칸 — 편집 화면이 AI 로 보내지 않는다

    @field_validator("key")
    @classmethod
    def _check_key(cls, value: str) -> str:
        return _key(value, "항목")

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        return _title(value, "항목")

    @field_validator("group")
    @classmethod
    def _check_group(cls, value: str) -> str:
        text = " ".join((value or "").split())
        if len(text) > MAX_TITLE:
            raise ValueError(f"묶음 이름은 {MAX_TITLE}자까지입니다.")
        return text

    @field_validator("bullet")
    @classmethod
    def _check_bullet(cls, value: str) -> str:
        if len(value or "") > 4:
            raise ValueError("머리표(bullet)는 4자까지입니다.")
        return value or ""

    def column(self, key: str) -> FormColumn | None:
        return next((c for c in self.columns if c.key == key), None)

    def option(self, key: str) -> FormOption | None:
        return next((o for o in self.options if o.key == key), None)


class FormInherit(_Model):
    """이어받는 문서 — `from` 종류의 문서에서 `map {원본 항목: 이 서식 항목}` 대로 값을 옮긴다."""

    source: str = Field(alias="from")
    map: dict[str, str]

    @field_validator("source")
    @classmethod
    def _check_source(cls, value: str) -> str:
        return _key(value, "이어받는 문서(from)")

    @field_validator("map")
    @classmethod
    def _check_map(cls, value: dict[str, str]) -> dict[str, str]:
        if not value:
            raise ValueError("inherits 의 map 이 비었습니다.")
        for src, dst in value.items():
            _key(src, "이어받는 원본 항목")
            _key(dst, "이어받는 대상 항목")
        return value


class FormSpec(_Model):
    """서식 하나의 등록 정보. 파일 이름(`config/forms/<id>.yaml`) = `id`."""

    id: str
    number: str  # "세칙 별지 제3호서식"
    name: str  # 양식에 인쇄된 서식 이름
    regulation: str = ""  # 서식이 실린 규정 이름
    basis: str = ""  # 근거 조항 번호 (모르면 빈칸 — 지어내지 않는다)
    revised: str = ""  # 서식 개정일 (모르면 빈칸)
    original: str = ""  # 양식 원본 파일 이름 (data/templates/ 아래, 미커밋)
    renderer: RendererKind = "form_fill"
    # 채운 값의 글자 모양 — form: 그 칸의 것 그대로 / plain: 기울임을 빼고 검정으로(크기·글꼴은
    # 그대로). 빈칸에 안내 글의 모양(회색 기울임)이 남아 있는 양식에 쓴다 (ADR 0120)
    fill_style: Literal["form", "plain"] = "form"
    doc_kind: str = ""  # 이 서식으로 만드는 문서 종류 (과제 폴더의 문서 종류 이름)
    sections: tuple[FormSection, ...]
    inherits: tuple[FormInherit, ...] = ()

    @field_validator("id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        if not is_form_id(value):
            raise ValueError(f"서식 id 는 소문자·숫자·밑줄입니다: {value!r}")
        return value

    @field_validator("number", "name")
    @classmethod
    def _check_names(cls, value: str) -> str:
        return _title(value, "서식")

    @field_validator("regulation", "basis", "revised")
    @classmethod
    def _one_line(cls, value: str) -> str:
        text = " ".join((value or "").split())
        if len(text) > MAX_TITLE:
            raise ValueError(f"서식 정보 한 줄은 {MAX_TITLE}자까지입니다.")
        return text

    @field_validator("original")
    @classmethod
    def _check_original(cls, value: str) -> str:
        if value and not _ORIGINAL.fullmatch(value):
            raise ValueError("original 은 폴더 없는 .hwpx 파일 이름만 적습니다.")
        return value or ""

    @field_validator("doc_kind")
    @classmethod
    def _check_doc_kind(cls, value: str) -> str:
        return _key(value, "문서 종류(doc_kind)") if value else ""

    @field_validator("sections")
    @classmethod
    def _has_sections(cls, value: tuple[FormSection, ...]) -> tuple[FormSection, ...]:
        if not value:
            raise ValueError("서식에 항목(sections)이 하나도 없습니다.")
        return value

    def section(self, key: str) -> FormSection | None:
        return next((s for s in self.sections if s.key == key), None)

    def keys(self) -> list[str]:
        return [s.key for s in self.sections]
