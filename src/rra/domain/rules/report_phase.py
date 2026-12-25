"""보고서(세칙 별지 제6호서식 「연구완료 (중간) 보고서」)의 중간·완료 구분 (ADR 0106 덧붙임,
2026-12-21 소유자 결정).

한 서식을 중간 보고서와 완료 보고서가 함께 쓰고 서식 안에 둘을 가르는 칸이 없다 — 사용자가 과제
폴더에서
보고서를 붙일 때 "중간 보고서 / 완료 보고서"를 고르고, 고른 값은 문서 content 의 한
칸(`report_phase`)에
둔다(나중에 바꿀 수 있다). 판정 순서(`phase_of`):

1. 고른 값이 있으면 그대로.
2. 없으면(고르기가 생기기 전의 문서) 제목 규칙 — "중간"만 있으면 중간, "완료"·"최종"만 있으면 완료.
3. 제목으로 둘 다이거나 둘 다 없으면 알 수 없음(None) — 연구과제 홍보문 화면이 사용자에게 묻고,
고르면 그
   문서에도 저장한다(다음에 다시 묻지 않게).

공용 문서 경로(`POST /v1/projects/{id}/docs`·`PUT /v1/docs/{id}`)는 `report_content` 로 그 칸을
정리한다 —
모르는 값은 거절, 보내지 않으면 지금 값을 둔다(문서 내용을 통째로 보내는 경로라 고른 값이 사라지지
않게).

선택 칸·표 값(ADR 0114): 화면이 보고서의 선택 칸·표를 고친다. 서식이 붙은 보고서의 값은 공용
경로가 서식 규칙(`forms.normalize_value`)으로 맞춘다. `report_content` 는 그 위에 보고서만의 규칙
둘을 건다 — ① 표 칸 하나도 글 칸과 같은 5,000자 상한(`check_table_cells` — 거절 문구에 표 이름과
몇 번째 줄인지), ② **서식 없이 붙인 보고서**의 값도 보고서 서식(별지 제6호, `REPORT_FORM`)의
모양이어야 한다(`check_shapes` — 모르는 선택지·하나만 고르는 칸에 둘·행 수 초과·모르는 열은 거절).
둘 다 **새로 넣거나 바꾼 값만** 본다(`_changed` — JSON 지문으로 견준다: `1` 과 `true` 는 다른 값) —
이미 저장된 값을 그대로 보내는 저장(중간·완료만 바꾸기 등)은 막지 않는다(기존 자료가 저장되지 않는
일이 없게). **문서의 지금 내용에서 만든 내용을 넘길 때는 반드시 `current` 를 함께 준다** — 주지
않으면 모든 값을 새 값으로 본다(새 문서를 만들 때만 그렇게 부른다).

분야 칸(ADR 0124): `with_confirmed_field` — 한글 파일로 내보낼 값에서 "분야"가 비어 있을 때만
사용자가 확인한 과제 분야를 채운다. 저장된 값은 바꾸지 않는다.
순수 함수.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, Literal

from rra.domain.models.form import FormSpec
from rra.domain.rules import forms as form_rules

ReportPhase = Literal["interim", "final"]
PHASES: tuple[ReportPhase, ...] = ("interim", "final")
PHASE_KEY = "report_phase"
REPORT_KIND = "report"
LABELS: dict[str, str] = {"interim": "중간 보고서", "final": "완료 보고서"}
BAD_PHASE = "보고서 종류는 '중간 보고서'·'완료 보고서' 가운데 하나입니다."
MAX_FIELD_CHARS = 5000  # 보고서 글 칸 하나의 글자 수 상한(문단 칸은 문단을 합친 길이)
LONG_FIELD = "보고서 칸 하나는 5,000자까지입니다."
VALUES_KEY = "values"
REPORT_FORM = "bylaw_annex06"  # 보고서 값의 서식(세칙 별지 제6호) — 서식 없이 붙인 보고서도 이 모양
BAD_VALUES = "보고서 항목 값의 모양이 올바르지 않습니다."
FIELD_KEY = "field"  # 별지 제6·7호서식의 "분야 □경영 □기술" 칸
HowFound = Literal["chosen", "title", "unknown"]


class ReportPhaseError(ValueError):
    """화면에 보일 문구를 담은 거절(422)."""


def chosen_phase(content: Mapping[str, Any] | None) -> ReportPhase | None:
    value = (content or {}).get(PHASE_KEY) if isinstance(content, Mapping) else None
    return value if value in PHASES else None  # type: ignore[return-value]


def title_phase(title: object) -> ReportPhase | None:
    """제목 규칙 — 고른 값이 없는 문서에만 쓴다."""
    flat = "".join(str(title or "").split())
    interim = "중간" in flat
    final = "완료" in flat or "최종" in flat
    if interim and not final:
        return "interim"
    if final and not interim:
        return "final"
    return None


def phase_of(
    content: Mapping[str, Any] | None, title: object
) -> tuple[ReportPhase | None, HowFound]:
    """(중간·완료·None, 어떻게 정했나)."""
    chosen = chosen_phase(content)
    if chosen is not None:
        return chosen, "chosen"
    by_title = title_phase(title)
    if by_title is not None:
        return by_title, "title"
    return None, "unknown"


def clean_phase(value: object) -> ReportPhase:
    if value not in PHASES:
        raise ReportPhaseError(BAD_PHASE)
    return value  # type: ignore[return-value]


def report_content(
    kind: str,
    submitted: Mapping[str, Any],
    current: Mapping[str, Any] | None = None,
    *,
    spec: FormSpec | None = None,
) -> dict[str, Any]:
    """공용 문서 경로의 정리 — 보고서가 아니면 그대로. 보고서면 `report_phase` 를 확인하고(모르는
    값은
    ReportPhaseError), 보내지 않았으면 지금 값을 둔다. 빈 값(None·"")을 보내면 지운다.

    `current` 는 그 문서의 지금 내용 — 있는 문서를 고칠 때는 꼭 준다(이미 저장된 값은 다시 검사하지
    않는다). `spec` 은 값을 견줄 서식 — 문서에 붙은 서식, 없으면 보고서 서식(별지 제6호). 서식이
    붙은 보고서는 공용 경로가 이미 서식 규칙으로 맞춘 값을 넘기므로 모양 확인이 걸리는 것은 서식
    없이 붙인 보고서뿐이고, 표 칸 상한의 거절 문구는 이 서식에서 표 이름을 읽는다."""
    out = dict(submitted)
    if kind != REPORT_KIND:
        return out
    before = current.get(VALUES_KEY) if isinstance(current, Mapping) else None
    check_field_lengths(out.get(VALUES_KEY))
    check_table_cells(out.get(VALUES_KEY), before, spec)
    if spec is not None:
        check_shapes(spec, out.get(VALUES_KEY), before)
    if PHASE_KEY in out:
        value = out[PHASE_KEY]
        if value in (None, ""):
            out.pop(PHASE_KEY)
        else:
            out[PHASE_KEY] = clean_phase(value)
        return out
    kept = chosen_phase(current)
    if kept is not None:
        out[PHASE_KEY] = kept
    return out


def field_chars(value: object) -> int:
    """글 칸 하나의 글자 수 — 글은 그대로, 문단 목록은 문단 글자 수의 합."""
    if isinstance(value, str):
        return len(value)
    if isinstance(value, list):
        return sum(len(v) for v in value if isinstance(v, str))
    return 0


def check_field_lengths(values: object) -> None:
    """보고서 값의 글 칸마다 5,000자 상한 — 넘으면 ReportPhaseError(LONG_FIELD, 422)."""
    if not isinstance(values, Mapping):
        return
    for value in values.values():
        if field_chars(value) > MAX_FIELD_CHARS:
            raise ReportPhaseError(LONG_FIELD)


def long_cell_rows(value: object) -> list[int]:
    """표 값(행 목록 — 행은 {열: 글})에서 5,000자를 넘는 칸이 있는 줄 번호(1부터). 표가 아니면
    빈 목록."""
    if not isinstance(value, list | tuple):
        return []
    return [
        n
        for n, row in enumerate(value, start=1)
        if isinstance(row, Mapping)
        and any(isinstance(v, str) and len(v) > MAX_FIELD_CHARS for v in row.values())
    ]


def long_cell(title: str, row: int) -> str:
    """표 칸 상한의 거절 문구 — 표 이름(서식의 항목 제목)과 몇 번째 줄인지."""
    return f"'{title}' 표 {row}번째 줄의 칸 하나가 {MAX_FIELD_CHARS:,}자를 넘습니다. 줄여 주십시오."


def _mark(value: object) -> str:
    """값의 JSON 지문 — '같은 값인가'를 견줄 때만 쓴다(파이썬의 `1 == True` 에 속지 않게)."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _changed(values: Mapping[str, Any], before: object) -> list[str]:
    """새로 넣었거나 지금 값과 다른 항목의 key — 이미 저장된 값은 그대로 지나간다."""
    old = before if isinstance(before, Mapping) else {}
    return [str(k) for k, v in values.items() if k not in old or _mark(old[k]) != _mark(v)]


def check_table_cells(values: object, before: object = None, spec: FormSpec | None = None) -> None:
    """표 칸 하나도 5,000자 상한(글 칸과 같은 값) — 새로 넣거나 바꾼 표만 본다. 넘으면
    ReportPhaseError(422): 서식에서 표 이름을 알면 "'<표 이름>' 표 n번째 줄 …", 모르면
    LONG_FIELD."""
    if not isinstance(values, Mapping):
        return
    for key in _changed(values, before):
        rows = long_cell_rows(values[key])
        if rows:
            section = spec.section(key) if spec is not None else None
            raise ReportPhaseError(long_cell(section.title, rows[0]) if section else LONG_FIELD)


def bad_value(spec: FormSpec, title: str) -> str:
    """거절 문구 — 서식 이름과 항목 제목만(서식 id·항목 key 같은 내부 이름은 쓰지 않는다)."""
    return f"{spec.name} — '{title}' 항목의 값을 확인해 주십시오."


def check_shapes(spec: FormSpec, values: object, before: object = None) -> None:
    """보고서 값의 모양(서식이 붙은 보고서는 이미 맞춰져 있어 서식 없이 붙인 보고서에서만
    걸린다) — 서식의 항목이면 그 종류의 모양이어야 한다(모르는
    선택지·하나만 고르는 칸에 둘·행 수 초과·모르는 열·모양이 다른 값은 ReportPhaseError). 새로
    넣거나 바꾼 값만 본다. 서식에 없는 key 는 보지 않는다(서식 없는 문서의 다른 칸은 종전 그대로).
    값을 고쳐 쓰지는 않는다 — 확인만 한다."""
    if values is None:
        return
    if not isinstance(values, Mapping):
        if _mark(values) != _mark(before):
            raise ReportPhaseError(BAD_VALUES)
        return
    for key in _changed(values, before):
        section = spec.section(key)
        if section is None:
            continue
        try:
            form_rules.normalize_value(section, values[key])
        except form_rules.FormValueError:
            raise ReportPhaseError(bad_value(spec, section.title)) from None


def with_confirmed_field(
    spec: FormSpec, kind: str, values: Mapping[str, Any], confirmed: str | None
) -> dict[str, Any]:
    """내보낼 값(서식 규칙으로 맞춘 것) — 보고서의 분야 칸이 **비어 있을 때만** 사용자가 확인한 과제
    분야를 채운다. 보고서에서 고른 값은 덮지 않는다. 그 칸이나 선택지가 없는 서식은 그대로."""
    out = dict(values)
    section = spec.section(FIELD_KEY)
    if kind != REPORT_KIND or section is None or section.kind != "choice" or out.get(FIELD_KEY):
        return out
    if confirmed in {o.key for o in section.options}:
        out[FIELD_KEY] = [confirmed]
    return out
