"""서식 등록 정보의 규칙 (ADR 0090) — 순수 함수.

- 등록 정보 검증: `spec_problems`·`registry_problems`(문제 문장 목록) / `check_spec`·
  `check_registry`(문제가 있으면 `FormSpecError`).
- 값의 모양: `normalize`(항목 종류대로 맞춘다. **blank 항목은 어떤 값이 와도 빈칸** — 서명·날인·확정
  등급은 앱이 채우지 않는다), `is_empty`, `empty_value`.
- 필수 항목 누락: `missing_required`.
- 이어받기: `carry_over` — 등록 정보의 `inherits` 대로 다른 문서의 항목 값을 옮긴다. 없는 값은 빈칸
  (지어내지 않는다).

값의 모양(`normalize` 결과): text → str · paragraphs → list[str] · table → list[dict[열 key, str]]
(정해진 행이 있는 표는 행 순서대로, 행 key 로 묶은 dict 도 받는다) · choice → list[선택지 key] ·
blank → "".
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from rra.domain.models.form import FormSection, FormSpec

MAX_TABLE_ROWS = 200  # 표 항목 한 개의 행 수 상한 (행 반복 표)
MAX_LINES = 400  # 여러 문장 항목의 문장 수 상한


class FormSpecError(ValueError):
    """등록 정보(config/forms/*.yaml)가 규칙에 맞지 않는다."""


class FormValueError(ValueError):
    """서식에 넣을 값이 등록 정보와 맞지 않는다 (모르는 항목·열·선택지, 모양이 다른 값)."""


# ── 등록 정보 검증 ─────────────────────────────────────────
def _duplicates(keys: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for key in keys:
        if key in seen and key not in out:
            out.append(key)
        seen.add(key)
    return out


def _section_problems(s: FormSection) -> list[str]:
    out: list[str] = []
    where = f"항목 {s.key}"
    if s.kind != "table" and (s.columns or s.rows):
        out.append(f"{where}: columns·rows 는 kind: table 에만 씁니다.")
    if s.kind != "choice" and s.options:
        out.append(f"{where}: options 는 kind: choice 에만 씁니다.")
    if s.kind != "paragraphs" and s.bullet:
        out.append(f"{where}: bullet 은 kind: paragraphs 에만 씁니다.")
    if s.kind == "table":
        if not s.columns:
            out.append(f"{where}: 표 항목에 열(columns)이 없습니다.")
        for dup in _duplicates([c.key for c in s.columns]):
            out.append(f"{where}: 열 key 가 겹칩니다: {dup}")
        for dup in _duplicates([r.key for r in s.rows]):
            out.append(f"{where}: 행 key 가 겹칩니다: {dup}")
        if s.anchor and s.anchor.fill in ("same", "before", "after"):
            out.append(f"{where}: 표 항목의 anchor 는 머리행 글자 또는 table·row 주소입니다.")
    if s.kind == "choice":
        if not s.options:
            out.append(f"{where}: 선택 항목에 선택지(options)가 없습니다.")
        for dup in _duplicates([o.key for o in s.options]):
            out.append(f"{where}: 선택지 key 가 겹칩니다: {dup}")
        if s.mark == "cell":
            for o in s.options:
                if o.anchor is None:
                    out.append(f"{where}: mark: cell 은 선택지마다 anchor 가 필요합니다: {o.key}")
                elif o.anchor.fill in ("same", "before", "after"):
                    out.append(f"{where}: 선택지 {o.key} 의 anchor 는 칸(right·below·주소)입니다.")
                elif o.anchor.by_address and o.anchor.col is None:
                    out.append(f"{where}: 선택지 {o.key} 의 주소 anchor 에 col 이 없습니다.")
        elif any(o.anchor for o in s.options):
            out.append(f"{where}: 선택지 anchor 는 mark: cell 일 때만 씁니다.")
    if s.kind == "blank" and s.required:
        out.append(f"{where}: 비워 두는 칸(blank)은 필수(required)가 될 수 없습니다.")
    if s.kind in ("text", "paragraphs") and s.anchor:
        if s.anchor.by_address and s.anchor.col is None:
            out.append(f"{where}: 주소 anchor 에 col 이 없습니다.")
        if s.kind == "paragraphs" and s.anchor.fill in ("same", "before"):
            out.append(f"{where}: 여러 문장 항목은 fill: same·before 를 쓸 수 없습니다.")
    if s.kind != "table" and s.anchor and s.anchor.footer_rows:
        out.append(f"{where}: footer_rows 는 표 항목에만 씁니다.")
    if s.kind != "table" and s.anchor and s.anchor.sample_rows:
        out.append(f"{where}: sample_rows 는 표 항목에만 씁니다.")
    return out


def spec_problems(spec: FormSpec) -> list[str]:
    """등록 정보 한 건의 문제 문장 목록 (없으면 빈 목록)."""
    out: list[str] = []
    for dup in _duplicates(spec.keys()):
        out.append(f"항목 key 가 겹칩니다: {dup}")
    for s in spec.sections:
        out.extend(_section_problems(s))
    for inh in spec.inherits:
        for src, dst in inh.map.items():
            target = spec.section(dst)
            if target is None:
                out.append(f"이어받기({inh.source}): 대상 항목이 없습니다: {dst} (원본 항목 {src})")
            elif target.kind == "blank":
                out.append(f"이어받기({inh.source}): 비워 두는 칸에는 옮길 수 없습니다: {dst}")
    if spec.renderer == "form_fill" and not spec.original:
        out.append("원본 파일 이름(original)이 없습니다 — 원본이 아직 없어도 받을 이름은 적습니다.")
    return [f"{spec.id}: {p}" for p in out]


def registry_problems(specs: Mapping[str, FormSpec]) -> list[str]:
    """등록 정보 전체의 문제 — 서식별 문제 + 서식 사이 문제(id·문서 종류 겹침·이어받기 원본)."""
    out: list[str] = []
    by_kind: dict[str, FormSpec] = {}
    for form_id, spec in specs.items():
        if form_id != spec.id:
            out.append(f"{form_id}: 등록 이름과 id 가 다릅니다: {spec.id}")
        out.extend(spec_problems(spec))
        if spec.doc_kind:
            if spec.doc_kind in by_kind:
                out.append(
                    f"{spec.id}: 문서 종류 {spec.doc_kind} 가 {by_kind[spec.doc_kind].id} 와 겹침"
                )
            else:
                by_kind[spec.doc_kind] = spec
    for spec in specs.values():
        for inh in spec.inherits:
            source = by_kind.get(inh.source)
            if source is None:
                continue  # 서식이 없는 문서 종류(예: 동향 보고서)에서도 이어받을 수 있다
            for src in inh.map:
                if source.section(src) is None:
                    out.append(
                        f"{spec.id}: 이어받기({inh.source}) 원본 항목이 {source.id} 에 없음: {src}"
                    )
    return out


def check_spec(spec: FormSpec) -> FormSpec:
    problems = spec_problems(spec)
    if problems:
        raise FormSpecError("; ".join(problems))
    return spec


def check_registry(specs: Mapping[str, FormSpec]) -> None:
    problems = registry_problems(specs)
    if problems:
        raise FormSpecError("; ".join(problems))


# ── 값의 모양 ──────────────────────────────────────────────
def empty_value(section: FormSection) -> Any:
    """그 항목의 빈칸 값."""
    return [] if section.kind in ("paragraphs", "table", "choice") else ""


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        raise FormValueError("참·거짓 값은 글 칸에 넣을 수 없습니다.")
    if isinstance(value, str | int | float):
        return str(value).strip()
    raise FormValueError("글 칸에는 글자만 넣습니다.")


def _lines(value: Any) -> list[str]:
    if value is None:
        return []
    items = value if isinstance(value, list | tuple) else [value]
    out: list[str] = []
    for item in items:
        out.extend(ln.strip() for ln in _text(item).splitlines() if ln.strip())
    if len(out) > MAX_LINES:
        raise FormValueError(f"문장이 너무 많습니다 (최대 {MAX_LINES}).")
    return out


def _row(section: FormSection, raw: Any) -> dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise FormValueError(f"{section.key}: 표의 행은 {{열: 글}} 꼴입니다.")
    known = {c.key for c in section.columns}
    unknown = sorted(str(k) for k in raw if k not in known)
    if unknown:
        raise FormValueError(f"{section.key}: 모르는 열: {', '.join(unknown)}")
    row = {c.key: _text(raw.get(c.key)) for c in section.columns}
    return {k: v for k, v in row.items() if v}


def _table(section: FormSection, value: Any) -> list[dict[str, str]]:
    if value is None or value == "":
        return []
    if section.rows and isinstance(value, Mapping):
        known = {r.key for r in section.rows}
        unknown = sorted(str(k) for k in value if k not in known)
        if unknown:
            raise FormValueError(f"{section.key}: 모르는 행: {', '.join(unknown)}")
        value = [value.get(r.key) for r in section.rows]
    if not isinstance(value, list | tuple):
        raise FormValueError(f"{section.key}: 표 값은 행 목록입니다.")
    rows = [_row(section, raw) for raw in value]
    while rows and not rows[-1]:
        rows.pop()  # 끝의 빈 행은 없는 것
    limit = len(section.rows) if section.rows else MAX_TABLE_ROWS
    if len(rows) > limit:
        raise FormValueError(f"{section.key}: 행이 너무 많습니다 (최대 {limit}).")
    return rows


def _choice(section: FormSection, value: Any) -> list[str]:
    if value is None or value == "":
        return []
    items = list(value) if isinstance(value, list | tuple | set | frozenset) else [value]
    known = {o.key for o in section.options}
    picked: list[str] = []
    for item in items:
        if not isinstance(item, str) or item not in known:
            raise FormValueError(f"{section.key}: 모르는 선택지: {item!r}")
        if item not in picked:
            picked.append(item)
    if len(picked) > 1 and not section.multiple:
        raise FormValueError(f"{section.key}: 하나만 고를 수 있습니다.")
    order = [o.key for o in section.options]
    return sorted(picked, key=order.index)


def normalize_value(section: FormSection, value: Any) -> Any:
    """값 하나를 항목 종류의 모양으로. **blank 는 무엇이 와도 빈칸.** 모양이 맞지 않으면
    FormValueError."""
    if section.kind == "blank":
        return ""
    if section.kind == "text":
        if isinstance(value, list | tuple):
            return " ".join(_lines(value))
        return " ".join(_text(value).split())
    if section.kind == "paragraphs":
        return _lines(value)
    if section.kind == "table":
        return _table(section, value)
    return _choice(section, value)


def normalize(spec: FormSpec, values: Mapping[str, Any] | None) -> dict[str, Any]:
    """서식 전체 값 → {모든 항목 key: 맞춘 값}. 없는 항목은 빈칸, 모르는 항목은 FormValueError.
    비워 두는 칸(blank)은 값이 와도 빈칸으로 돌려준다."""
    values = values or {}
    unknown = sorted(str(k) for k in values if spec.section(str(k)) is None)
    if unknown:
        raise FormValueError(f"{spec.id}: 모르는 항목: {', '.join(unknown)}")
    return {s.key: normalize_value(s, values.get(s.key)) for s in spec.sections}


def is_empty(section: FormSection, value: Any) -> bool:
    """맞춘 값이 빈칸인가. 표는 모든 행이 비었으면 빈칸."""
    if section.kind == "table":
        return not any(value or [])
    return not value


def blank_keys(spec: FormSpec) -> list[str]:
    """늘 비워 두는 칸의 key (서명·날인·확정 등급)."""
    return [s.key for s in spec.sections if s.kind == "blank"]


def missing_required(spec: FormSpec, values: Mapping[str, Any] | None) -> list[str]:
    """필수 항목 가운데 값이 빈 것의 key (등록 순서)."""
    clean = normalize(spec, values)
    return [s.key for s in spec.sections if s.required and is_empty(s, clean[s.key])]


# ── 이어받기 ───────────────────────────────────────────────
def _fit(section: FormSection, value: Any) -> Any:
    """다른 문서에서 온 값을 이 항목에 맞춘다 — 맞지 않는 조각(모르는 열·선택지)은 버린다."""
    if section.kind == "choice":
        items = value if isinstance(value, list | tuple | set | frozenset) else [value]
        known = {o.key for o in section.options}
        kept = [v for v in items if isinstance(v, str) and v in known]
        return kept if section.multiple else kept[:1]
    if section.kind == "table" and isinstance(value, list | tuple):
        known = {c.key for c in section.columns}
        rows = [
            {k: v for k, v in row.items() if k in known}
            for row in value
            if isinstance(row, Mapping)
        ]
        return rows[: len(section.rows)] if section.rows else rows
    if section.kind in ("text", "paragraphs") and isinstance(value, list | tuple):
        return [v for v in value if isinstance(v, str | int | float) and not isinstance(v, bool)]
    return value


def carry_over(spec: FormSpec, sources: Mapping[str, Mapping[str, Any]] | None) -> dict[str, Any]:
    """이어받는 문서들의 값 → 이 서식의 값 {모든 항목 key: 값}.

    `sources` 는 {문서 종류: 그 문서의 항목 값}. 등록 정보의 `inherits` 순서대로 옮긴다. 같은 항목에
    여러 원본이 걸리면 여러 문장 항목은 차례로 잇고(같은 문장은 한 번), 그 밖의 항목은 먼저 채운
    값이 남는다. 원본에 없는 값·모양이 맞지 않는 값은 **빈칸**이다(지어내지 않는다). 비워 두는 칸
    (blank)은 옮기지 않는다.
    """
    sources = sources or {}
    out: dict[str, Any] = {s.key: empty_value(s) for s in spec.sections}
    for inh in spec.inherits:
        source = sources.get(inh.source) or {}
        for src_key, dst_key in inh.map.items():
            section = spec.section(dst_key)
            if section is None or section.kind == "blank":
                continue
            filled = not is_empty(section, out[dst_key])
            if filled and section.kind != "paragraphs":
                continue
            try:
                value = normalize_value(section, _fit(section, source.get(src_key)))
            except FormValueError:
                continue
            if filled:
                value = out[dst_key] + [ln for ln in value if ln not in out[dst_key]]
            out[dst_key] = value
    return out
