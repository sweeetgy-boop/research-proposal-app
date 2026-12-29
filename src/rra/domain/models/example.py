"""예시 과제 (ADR 0130) — 지어낸 과제 하나로 미리 써 둔 문서 묶음의 모양.

- 자료(`ExampleSource`): `config/examples/<id>/` 의 파일을 그대로 옮긴 것. 문서마다 서식 항목 값
  (`values` — `config/forms` 의 key)과, 서식에 없는 화면용 표·글(`sections`)을 적는다.
- 보기(`ExampleView`): 화면이 그대로 그리는 중립 모양. 서식·기능의 모양을 모른다 — 새 문서 종류를
  더해도 화면 코드가 늘지 않는다.
- 설정(`ExamplesSettings`): `config/examples.yaml`. 보여 줄 문서 종류·비워 둘 칸·표시 문구.

예시는 제안서·과제·문서 저장소와 자료 DB 어디에도 들어가지 않는다. 검증은 `domain/rules/examples`.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ID_PATTERN = r"^[a-z][a-z0-9-]{0,39}$"
KEY_PATTERN = r"^[a-z][a-z0-9_]{0,39}$"

ExampleKind = Literal["text", "paragraphs", "table", "choice", "blank"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# ── 설정 (config/examples.yaml) ─────────────────────────────
class ExampleDocKind(_Model):
    """묶음마다 꼭 있어야 하는 문서 하나."""

    kind: str = Field(pattern=KEY_PATTERN)
    label: str = Field(min_length=1, max_length=40)
    form: str = Field(default="", max_length=40)  # 서식 등록 id — 비면 화면용 글·표만
    title_key: str = Field(default="", max_length=40)  # 과제명 칸 — 표시가 들어 있어야 한다
    blank: tuple[str, ...] = ()  # 늘 비워 두는 칸(서명·확정·성명) — 서식의 blank 항목은 저절로


class ExamplesSettings(_Model):
    """파일이 없으면 꺼짐."""

    enabled: bool = False
    mark: str = Field(default="지어낸 예시", min_length=2, max_length=20)
    notice: str = Field(default="", max_length=300)
    blank_note: str = Field(default="비워 둔 칸", min_length=1, max_length=80)
    empty_note: str = Field(default="빈칸", min_length=1, max_length=80)
    blank_columns: tuple[str, ...] = ()  # 어느 표에서든 늘 비워 두는 열 key (성명)
    kinds: tuple[ExampleDocKind, ...] = ()


# ── 자료 ───────────────────────────────────────────────────
class ExampleTable(_Model):
    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...] = ()
    row_titles: bool = False  # 첫 열이 줄 이름


class ExampleBlock(_Model):
    """서식에 없는 화면용 구획 — 글(`lines`)과 표 가운데 하나 이상."""

    group: str = ""
    title: str
    lines: tuple[str, ...] = ()
    table: ExampleTable | None = None


class ExampleDoc(_Model):
    values: dict[str, Any] = Field(default_factory=dict)
    sections: tuple[ExampleBlock, ...] = ()


class ExampleSource(_Model):
    id: str = Field(pattern=ID_PATTERN)
    title: str = Field(min_length=1, max_length=120)
    summary: str = Field(min_length=1, max_length=300)
    documents: dict[str, ExampleDoc] = Field(default_factory=dict)  # {문서 종류: 문서}


# ── 보기 ───────────────────────────────────────────────────
class ExampleOption(_Model):
    label: str
    checked: bool = False


class ExampleSection(_Model):
    group: str = ""
    title: str
    kind: ExampleKind
    text: str = ""
    lines: tuple[str, ...] = ()
    table: ExampleTable | None = None
    options: tuple[ExampleOption, ...] = ()
    note: str = ""  # 빈칸(표는 비워 둔 열)의 안내 문구


class ExampleDocView(_Model):
    kind: str
    label: str
    title: str  # 표시가 붙은 제목
    form: str = ""  # "세칙 별지 제2호서식"
    sections: tuple[ExampleSection, ...] = ()


class ExampleView(_Model):
    id: str
    mark: str
    notice: str
    title: str
    summary: str
    documents: tuple[ExampleDocView, ...] = ()
