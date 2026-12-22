"""올린 보고서 한글 파일을 읽은 결과 (ADR 0110) — 세칙 별지 제6호서식 「연구완료 (중간) 보고서」.

- `Layout`: 파일의 **짜임**(단락·표·칸 주소) — 격리 자식 파서가 돌려준 것을 옮긴 순수 자료.
  칸 찾기 규칙은 `domain/rules/report_upload`(순수 함수).
- `ReportRead`: 서식 항목 값(`domain/rules/forms.normalize` 모양)과 칸별 결과.
  · `read`: 값을 읽은 항목 key · `not_found`: 칸(머리글)을 찾지 못한 항목 key
  · `unclear`: 칸은 찾았는데 값 꼴이 맞지 않아 **그 칸만 비운** 항목 {key: 사유 코드}
  · `too_long`: 글자 수 상한(칸 하나 5,000자)을 넘어 **자르지 않고 비운** 항목 key
  · `caution`: 값은 넣었지만 **확인할** 항목 {key: 사유 코드} — 머리글이 고쳐져 글이 섞였을 수 있다
  모르는 값은 빈칸이다(지어내지 않는다). 올린 글은 비신뢰 텍스트다.
- `ReportsSettings`: `config/reports.yaml`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ReportLayout = Literal["form", "outline"]  # 양식 원본을 채운 파일 / 앱의 항목 정리본


@dataclass(frozen=True)
class Para:
    """단락 하나 — 자신의 글과 그 단락에 든 표."""

    text: str = ""
    tables: tuple[Table, ...] = ()


@dataclass(frozen=True)
class Cell:
    row: int
    col: int
    row_span: int = 1
    col_span: int = 1
    paras: tuple[Para, ...] = ()


@dataclass(frozen=True)
class Table:
    cells: tuple[Cell, ...] = ()


@dataclass(frozen=True)
class Layout:
    paras: tuple[Para, ...] = ()
    truncated: bool = False


@dataclass(frozen=True)
class RawRead:
    """칸에서 읽은 그대로(빈칸·안내 글을 거르기 전) — 빈 양식을 읽은 것이 '바탕'이 된다."""

    layout: ReportLayout = "form"
    found: frozenset[str] = frozenset()  # 칸을 찾은 항목 key
    texts: dict[str, list[str]] = field(default_factory=dict)  # 글 칸 → 글줄
    tables: dict[str, list[dict[str, str]]] = field(default_factory=dict)  # 표 → 행
    choices: dict[str, list[str]] = field(default_factory=dict)  # 선택 칸 → 표시된 선택지 key
    unclear: dict[str, str] = field(default_factory=dict)  # 선택 칸의 표시를 알 수 없음
    caution: dict[str, str] = field(default_factory=dict)  # 값은 읽었지만 글이 섞였을 수 있음
    # 주소 anchor 항목의 머리글 칸 [행, 열, 행 병합, 열 병합] — 빈 양식의 것이 상대 위치의 기준
    anchors: dict[str, list[int]] = field(default_factory=dict)
    # 단락 머리글 항목이 든 자리(그 자리 첫 단락의 문서 순서) — 빈 양식에서 같은 칸인지 본다
    containers: dict[str, int] = field(default_factory=dict)
    # 머리글 단락의 글(공백 뺀 것) — 빈 양식의 것과 똑같은 단락이 머리글이다(후보가 여럿일 때)
    label_texts: dict[str, str] = field(default_factory=dict)
    title_line: str = ""  # 서식 이름이 적힌 줄 (중간·완료 표시를 볼 때만 쓴다)
    truncated: bool = False


class ReportRead(BaseModel):
    model_config = ConfigDict(frozen=True)

    values: dict[str, Any] = Field(default_factory=dict)
    read: list[str] = Field(default_factory=list)
    not_found: list[str] = Field(default_factory=list)
    unclear: dict[str, str] = Field(default_factory=dict)
    caution: dict[str, str] = Field(
        default_factory=dict
    )  # 값은 넣었지만 확인할 칸 {key: 사유 코드}
    too_long: list[str] = Field(default_factory=list)
    layout: ReportLayout = "form"
    recognized: bool = False  # 별지 제6호서식의 칸 머리글이 충분히 있는가
    file_phase: Literal["interim", "final"] | None = None  # 파일에 **확실히** 적힌 중간·완료
    truncated: bool = False
    guides_unfiltered: bool = False  # 양식 원본(바탕)이 없어 인쇄된 안내 글을 거르지 못했다
    title: str = ""  # 연구과제명 (문서 제목용)


class ReportsSettings(BaseModel):
    """`config/reports.yaml`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = True
    max_upload_bytes: int = Field(default=20 * 1024 * 1024, ge=1024, le=20 * 1024 * 1024)
    # 격리 자식이 파일을 읽고 칸을 찾는 시간 상한(초) — 넘으면 "읽지 못했습니다"
    parse_timeout_sec: float = Field(default=30.0, gt=0, le=120)
    # 격리 자식을 동시에 몇 개까지 띄우나 — 넘는 요청은 차례를 기다린다
    max_parallel: int = Field(default=2, ge=1, le=16)
    # 차례를 기다리는 시간 상한(초) — 넘으면 "지금 올리는 파일이 많습니다"(503)
    queue_wait_sec: float = Field(default=20.0, gt=0, le=120)
