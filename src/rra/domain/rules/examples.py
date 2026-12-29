"""예시 과제의 검증과 보기 (ADR 0130) — 순수 함수.

- `problems`: 자료가 보여도 되는 것인가 — 설정한 문서 종류가 빠짐·남음 없이 있는가, 과제명에
  표시("지어낸 예시")가 있는가, 값이 서식 등록 정보와 맞는가(모르는 항목·열·선택지 없음, 필수 항목
  있음), 서명·확정·성명 칸이 비었는가. 하나라도 있으면 보이지 않는다.
- `build_view`: 서식 값 → 화면이 그대로 그릴 중립 모양. 항목 순서·이름은 서식 등록에서 온다.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from rra.domain.models.example import (
    ExampleBlock,
    ExampleDoc,
    ExampleDocKind,
    ExampleDocView,
    ExampleOption,
    ExampleSection,
    ExampleSource,
    ExamplesSettings,
    ExampleTable,
    ExampleView,
)
from rra.domain.models.form import FormSection, FormSpec
from rra.domain.rules import forms as form_rules

Forms = Mapping[str, FormSpec]


class ExampleInvalid(ValueError):
    """예시 자료가 규칙에 맞지 않는다 — 화면에 내지 않는다."""


# ── 설정 ───────────────────────────────────────────────────
def settings_problems(cfg: ExamplesSettings, forms: Forms) -> list[str]:
    out: list[str] = []
    if not cfg.kinds:
        out.append("보여 줄 문서 종류(kinds)가 없습니다.")
    names = [k.kind for k in cfg.kinds]
    if len(set(names)) != len(names):
        out.append("문서 종류(kinds)가 겹칩니다.")
    for k in cfg.kinds:
        if not k.form:
            if k.title_key or k.blank:
                out.append(f"{k.kind}: title_key·blank 는 서식(form)이 있을 때만 씁니다.")
            continue
        spec = forms.get(k.form)
        if spec is None:
            out.append(f"{k.kind}: 등록되지 않은 서식입니다: {k.form}")
            continue
        for key in (k.title_key, *k.blank):
            if spec.section(key) is None:
                out.append(f"{k.kind}: 서식에 없는 항목입니다: {key!r}")
    return out


# ── 자료 ───────────────────────────────────────────────────
def _filled(value: Any) -> bool:
    """맞추기 전의 값에 글이 있는가 — 비워 둘 칸에 적힌 값을 조용히 지우지 않고 알린다."""
    if isinstance(value, Mapping):
        return any(_filled(v) for v in value.values())
    if isinstance(value, list | tuple):
        return any(_filled(v) for v in value)
    return bool(str(value if value is not None else "").strip())


def _named_cells(value: Any, columns: tuple[str, ...]) -> list[str]:
    rows = value.values() if isinstance(value, Mapping) else value
    if not isinstance(rows, list | tuple) and not isinstance(value, Mapping):
        return []
    return [
        key for row in rows if isinstance(row, Mapping) for key in columns if _filled(row.get(key))
    ]


def _form_problems(
    kind: ExampleDocKind, spec: FormSpec, doc: ExampleDoc, cfg: ExamplesSettings
) -> list[str]:
    try:
        values = form_rules.normalize(spec, doc.values)
    except form_rules.FormValueError as exc:
        return [str(exc)]
    out = [f"필수 항목이 비었습니다: {k}" for k in form_rules.missing_required(spec, values)]
    for key in dict.fromkeys([*form_rules.blank_keys(spec), *kind.blank]):
        if _filled(doc.values.get(key)):
            out.append(f"비워 두는 칸에 값이 있습니다: {key}")
    for section in spec.sections:
        if section.kind == "table":
            for col in _named_cells(doc.values.get(section.key), cfg.blank_columns):
                out.append(f"비워 두는 열에 값이 있습니다: {section.key}.{col}")
    if kind.title_key and cfg.mark not in str(values.get(kind.title_key) or ""):
        out.append(f"과제명 칸에 '{cfg.mark}' 표시가 없습니다: {kind.title_key}")
    return out


def _block_problems(block: ExampleBlock) -> list[str]:
    if block.table is None:
        return [] if block.lines else [f"빈 구획입니다: {block.title}"]
    width = len(block.table.columns)
    if not width or any(len(row) != width for row in block.table.rows):
        return [f"표의 칸 수가 열 수와 다릅니다: {block.title}"]
    return []


def problems(source: ExampleSource, cfg: ExamplesSettings, forms: Forms) -> list[str]:
    """예시 묶음 하나의 문제 문장 목록 (없으면 빈 목록)."""
    out: list[str] = []
    if cfg.mark not in source.title:
        out.append(f"제목에 '{cfg.mark}' 표시가 없습니다.")
    wanted = [k.kind for k in cfg.kinds]
    out += [f"문서가 없습니다: {k}" for k in wanted if k not in source.documents]
    out += [f"설정에 없는 문서입니다: {k}" for k in source.documents if k not in wanted]
    for kind in cfg.kinds:
        doc = source.documents.get(kind.kind)
        if doc is None:
            continue
        spec = forms.get(kind.form) if kind.form else None
        found: list[str] = []
        if spec is not None:
            found += _form_problems(kind, spec, doc, cfg)
        elif doc.values:
            found.append("서식이 없는 문서에는 values 를 쓰지 않습니다.")
        elif not doc.sections:
            found.append("내용이 없습니다.")
        for block in doc.sections:
            found += _block_problems(block)
        out += [f"{kind.kind}: {p}" for p in found]
    return [f"{source.id}: {p}" for p in out]


# ── 보기 ───────────────────────────────────────────────────
def _table(section: FormSection, rows: list[dict[str, str]]) -> ExampleTable:
    """서식 표 → 줄 목록. 정해진 행이 있는 표(비목 등)는 행 이름을 첫 열로 둔다."""
    columns = tuple(c.title for c in section.columns)
    cells = [tuple(row.get(c.key, "") for c in section.columns) for row in rows]
    if not section.rows:
        return ExampleTable(columns=columns, rows=tuple(cells))
    blank = ("",) * len(columns)
    named = tuple(
        (r.title, *(cells[i] if i < len(cells) else blank)) for i, r in enumerate(section.rows)
    )
    return ExampleTable(columns=("구분", *columns), rows=named, row_titles=True)


def _section(
    section: FormSection, value: Any, *, blank: bool, cfg: ExamplesSettings
) -> ExampleSection:
    base = {"group": section.group, "title": section.title}
    if blank:
        return ExampleSection(**base, kind="blank", note=cfg.blank_note)
    if section.kind == "choice":
        picked = set(value)
        options = tuple(
            ExampleOption(label=o.label, checked=o.key in picked) for o in section.options
        )
        return ExampleSection(**base, kind="choice", options=options)
    if form_rules.is_empty(section, value):
        return ExampleSection(**base, kind="text", note=cfg.empty_note)
    if section.kind == "table":
        blanks = [c.title for c in section.columns if c.key in cfg.blank_columns]
        note = f"{'·'.join(blanks)}: {cfg.blank_note}" if blanks else ""
        return ExampleSection(**base, kind="table", table=_table(section, value), note=note)
    if section.kind == "paragraphs":
        return ExampleSection(**base, kind="paragraphs", lines=tuple(value))
    return ExampleSection(**base, kind="text", text=value)


def _block(block: ExampleBlock) -> ExampleSection:
    return ExampleSection(
        group=block.group,
        title=block.title,
        kind="table" if block.table is not None else "paragraphs",
        lines=block.lines,
        table=block.table,
    )


def _doc_view(
    kind: ExampleDocKind, doc: ExampleDoc, cfg: ExamplesSettings, forms: Forms
) -> ExampleDocView:
    spec = forms.get(kind.form) if kind.form else None
    sections: list[ExampleSection] = []
    if spec is not None:
        values = form_rules.normalize(spec, doc.values)
        blanks = {*form_rules.blank_keys(spec), *kind.blank}
        sections = [
            _section(s, values[s.key], blank=s.key in blanks, cfg=cfg) for s in spec.sections
        ]
    return ExampleDocView(
        kind=kind.kind,
        label=kind.label,
        title=f"[{cfg.mark}] {kind.label}",
        form=spec.number if spec is not None else "",
        sections=(*sections, *(_block(b) for b in doc.sections)),
    )


def build_view(source: ExampleSource, cfg: ExamplesSettings, forms: Forms) -> ExampleView:
    """검증을 지난 묶음 → 화면 모양. 문제가 있으면 ExampleInvalid."""
    found = problems(source, cfg, forms)
    if found:
        raise ExampleInvalid("; ".join(found))
    return ExampleView(
        id=source.id,
        mark=cfg.mark,
        notice=cfg.notice,
        title=source.title,
        summary=source.summary,
        documents=tuple(
            _doc_view(kind, source.documents[kind.kind], cfg, forms) for kind in cfg.kinds
        ),
    )
