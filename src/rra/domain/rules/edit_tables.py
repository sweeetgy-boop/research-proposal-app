"""칸 표 (ADR 0136) — 편집 화면이 다루는 작업 문서마다, 내용의 어느 자리가 어떤 모양의 칸인가.

문서 종류를 더할 때 어댑터를 더하지 않고 여기에 표 하나를 적는다. 칸의 이름·순서·보기만 하는 칸의
글은 그 문서의 **파일을 만드는 규칙**(서식 등록·`…_FORM`·`…_hwpx`·`promo_file`·`deck_text`)에서,
잠그는 칸은 그 문서의 **저장 규칙**이 쓰는 상수에서 가져온다. 무엇을 받을지는 여기서 정하지 않는다 —
저장은 늘 그 문서의 저장 규칙을 지난다. 순수 함수.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from pydantic import BaseModel

from rra.domain.models import patents as pm
from rra.domain.models import promo as pro
from rra.domain.models import slides as sl
from rra.domain.models.edit_doc import CellState
from rra.domain.models.form import FormColumn, FormRow, FormSection, FormSpec
from rra.domain.models.project import WorkDoc
from rra.domain.models.trend_report import ReportContent, TrendSection
from rra.domain.rules import edit_cells, refine, report_phase
from rra.domain.rules import forms as form_rules
from rra.domain.rules import patent_terms as terms
from rra.domain.rules import patents as pat
from rra.domain.rules import promo as promo_rules
from rra.domain.rules import slides as slide_rules
from rra.domain.rules import trend_report as trend
from rra.domain.rules.edit_cells import CellRules
from rra.domain.rules.edit_slots import (
    TEXTS,
    Clean,
    Codec,
    Layout,
    Note,
    Origin,
    Path,
    Slot,
    Written,
    owned_rows,
    sourced,
)

LayoutOf = Callable[[WorkDoc], Layout]

NO_SENTENCES = (
    "출처가 확인된 문장이 없는 구획입니다. 연구동향보고서 화면에서 출처를 골라 적을 수 있습니다."
)
NO_SOURCE_HERE = (
    "이 화면에서는 출처를 새로 달 수 없습니다 — 이전 버전으로 되돌리거나 연구동향보고서 화면에서 "
    "문장과 출처를 고르십시오. 이 칸의 글을 지우면 다른 칸의 고침은 저장됩니다."
)
EMPTIED = (
    "비어 있는 구획이 있습니다 — {titles}. 여기에 새로 쓴 글은 출처가 없어 저장되지 않습니다. "
    "이전 버전으로 되돌리거나 연구동향보고서 화면에서 고르십시오."
)
FROM_MATERIALS = "검색 결과와 과제에서 앱이 가져온 칸이라 볼 수만 있습니다."
CHECKED_AGAIN = "저장할 때마다 앱이 다시 점검하는 칸입니다."
NO_PATENT_ROWS = "대비할 선행 특허가 없습니다."
PERSONAL_BLANK = "제안자 정보 칸이라 비워 둡니다. 내려받은 파일에서 직접 적어 주십시오."
PRESENTER_BLANK = "내려받은 파일에서 직접 적는 칸입니다."
CLAIM_NUMBER_CLEANED = "청구항 번호는 앱이 붙이므로 글 앞의 번호를 지우고 저장했습니다."
CLAIM_HINT = "앞의 청구항을 인용할 때는 문단 맨 앞에 '제1항에 있어서,'처럼 한 항만 적어 주십시오."
CLAIM_SHIFTED = "claim_shifted"
CLAIM_SHIFTED_MESSAGE = (
    "청구항이 늘거나 줄어 번호가 바뀌었습니다. 이 항이 인용한 번호가 맞는지 확인해 주십시오."
)


def _fixed(section: FormSection, value: Any, reason: str = edit_cells.BY_APP) -> Slot:
    return Slot(section, value=value, state=CellState.FIXED, reason=reason)


def _notice(lines: Sequence[str]) -> Slot:
    """파일 맨 앞에 나가는 안내."""
    return _fixed(FormSection(key="banner", title="안내", kind="paragraphs"), list(lines))


def _dump(model: type[BaseModel], content: Mapping[str, Any]) -> dict[str, Any] | None:
    try:
        return model.model_validate(dict(content)).model_dump(mode="json")
    except ValueError:
        return None


UNREADABLE = Layout(content={}, slots=(), readable=False)


# ── 서식 값을 그대로 두는 문서 ───────────────────────────────
def form_slots(
    sections: Sequence[FormSection],
    rules: CellRules,
    at: str = "values",
    clean: Clean | None = None,
) -> list[Slot]:
    out: list[Slot] = []
    for section in sections:
        state, reason = edit_cells.form_cell(section, rules)
        out.append(Slot(section, path=(at, section.key), state=state, reason=reason, clean=clean))
    return out


def form_layout(spec: FormSpec, rules: CellRules | None = None, **kw: Any) -> LayoutOf:
    slots = tuple(form_slots(spec.sections, rules or CellRules()))
    return lambda doc: Layout(content=doc.content, slots=slots, **kw)


def report_layout(forms: Mapping[str, FormSpec]) -> LayoutOf:
    """연구완료(중간) 보고서 — 붙은 서식, 없으면 보고서 서식."""
    made = {k: form_layout(spec, carry=("values",)) for k, spec in forms.items()}
    return lambda doc: made.get(doc.form_id or "", made[report_phase.REPORT_FORM])(doc)


def review_layout(spec: FormSpec) -> LayoutOf:
    """타당성 검토서 — 확정 등급(비워 두는 칸)은 검토자가 정한다."""
    reasons = dict.fromkeys(form_rules.blank_keys(spec), edit_cells.CONFIRMED)
    return form_layout(spec, CellRules(reasons=reasons), carry=("values",))


def refined_layout(spec: FormSpec) -> LayoutOf:
    """다듬는 제안서 — 최종 글. 올린 원문에 표시가 둘 이상인 선택 칸은 그대로 보인다."""
    loose = refine.lenient_spec(spec)
    rules = CellRules(
        signature=refine.SKIPPED, reasons=dict.fromkeys(refine.SKIPPED, PERSONAL_BLANK)
    )

    def layout(doc: WorkDoc) -> Layout:
        final = doc.content.get("final")
        final = final if isinstance(final, Mapping) else {}
        sections = [
            many if _several(final.get(one.key)) else one
            for one, many in zip(spec.sections, loose.sections, strict=True)
        ]
        return Layout(
            content=doc.content, slots=tuple(form_slots(sections, rules, "final")), carry=("final",)
        )

    return layout


def _several(value: Any) -> bool:
    return isinstance(value, list) and len(value) > 1


# ── 연구동향보고서 ──────────────────────────────────────────
def _marks(raw: Any) -> list[str]:
    return [trend.cite_marks(s["sources"]) for s in raw or []]


SOURCED = sourced(_marks)


def trend_layout(doc: WorkDoc) -> Layout:
    if _dump(ReportContent, doc.content) is None:
        return UNREADABLE
    catalog = trend.read_catalog(doc.meta)
    content = trend.verified(trend.read_content(doc.content), catalog)
    shown = trend.hwpx_values(content, catalog)
    parts = {s.key: s for s in content.sections}
    slots: list[Slot] = []
    emptied: list[str] = []
    for section in trend.REPORT_FORM.sections:
        part = parts.get(section.key)  # type: ignore[call-overload]
        if part is None:
            slots.append(_fixed(section, shown[section.key]))
        elif not part.sentences and not _emptied(content, part):
            slots.append(_fixed(section, shown[section.key], NO_SENTENCES))
        else:
            if not part.sentences:
                emptied.append(section.title)
            slots.append(
                Slot(
                    section,
                    path=("sections", ("key", section.key), "sentences"),
                    codec=SOURCED,
                    clean=lambda _, text: trend.clean_text(text),
                    empty=_when_empty(content, section.key),
                    refused=NO_SOURCE_HERE,
                )
            )
    return Layout(
        content=content.model_dump(mode="json"),
        slots=tuple(slots),
        carry=("sections", "sources"),
        own_ground=True,
        notices=(EMPTIED.format(titles=", ".join(emptied)),) if emptied else (),
    )


def _emptied(content: ReportContent, part: TrendSection) -> bool:
    """사람이 문장을 모두 지운 구획 — 다시 열어도 잠기지 않는다. 자료를 찾지 못했거나 AI 가 실패한
    구획은 처음부터 글이 없던 것이라 볼 수만 있다."""
    return content.edited and part.status == "no_grounded"


def _when_empty(content: ReportContent, key: str) -> str:
    """그 구획의 문장을 모두 지웠을 때 파일에 나가는 글."""
    left = trend.renumber(
        content.model_copy(
            update={
                "sections": [
                    s.model_copy(update={"sentences": []}) if s.key == key else s
                    for s in content.sections
                ]
            }
        )
    )
    return trend.section_lines(left, next(s for s in left.sections if s.key == key))[0]


# ── 특허 문서 ──────────────────────────────────────────────
def _one_line(_: str, text: str) -> str:
    return pat.one_line(text)


def prior_art_layout(doc: WorkDoc) -> Layout:
    content = _dump(pm.PriorArtContent, doc.content)
    if content is None:
        return UNREADABLE
    parsed = pat.read_prior_art(content)
    shown = pat.prior_art_hwpx(parsed)
    slots = [_notice([pm.REVIEW_BANNER, *pat.prior_art_notices(parsed, None)])]
    for section in pat.PRIOR_ART_FORM.sections:
        if section.key == "summary":
            slots.append(Slot(section, path=("summary",), clean=_one_line))
        elif section.key == "comparisons" and parsed.patents:
            slots.append(_comparisons(section, parsed.patents))
        elif section.key == "comparisons":
            slots.append(_fixed(section, [], NO_PATENT_ROWS))
        else:
            slots.append(_fixed(section, shown[section.key], FROM_MATERIALS))
    return Layout(content=content, slots=tuple(slots), carry=("summary", "comparisons"))


def _comparisons(section: FormSection, patents: Sequence[pm.PriorArtPatent]) -> Slot:
    rows = tuple(
        FormRow(key=f"r{i}", title=f"{i}. {p.title}"[: edit_cells.MAX_NAME])
        for i, p in enumerate(patents, start=1)
    )
    columns = tuple(c for c in section.columns if c.key != "no")
    return Slot(
        section.model_copy(update={"rows": rows, "columns": columns}),
        path=("comparisons",),
        codec=owned_rows("ref", [p.ref for p in patents]),
        clean=_one_line,
        empty=pat.NO_COMPARISON,
    )


def disclosure_layout(doc: WorkDoc) -> Layout:
    content = _dump(pm.DisclosureContent, doc.content)
    if content is None:
        return UNREADABLE
    parsed = pat.read_disclosure(content)
    rules = CellRules(
        app=frozenset(pat.DISCLOSURE_APP_KEYS),
        reasons=dict.fromkeys(pat.DISCLOSURE_APP_KEYS, FROM_MATERIALS)
        | {k: pat.DISCLOSURE_HINTS[k] for k in pat.DISCLOSURE_BLANK_KEYS},
    )
    return Layout(
        content={**content, "values": pat.disclosure_shown(parsed)},
        slots=(
            _notice([pm.REVIEW_BANNER, *pat.disclosure_notices(parsed, None)]),
            *form_slots(pat.DISCLOSURE_FORM.sections, rules, clean=_one_line),
        ),
        carry=("values",),
    )


def _write_claims(raw: Any, value: Any, origins: Sequence[Origin]) -> Written:
    """글 앞의 "제n항에 있어서," 가 인용이다. 번호가 밀려도 인용을 바꿔 쓰지 않고(기존 화면과 같다)
    알리기만 한다 — 뜻을 정하는 것은 사람이다."""
    old = [pm.Claim.model_validate(c) for c in raw or []]
    moved = {o.ref + 1: n for n, o in enumerate(origins, 1) if o.ref is not None and not o.split}
    out: list[dict[str, Any]] = []
    notes: list[Note] = []
    for n, (line, origin) in enumerate(zip(value, origins, strict=True), start=1):
        kind, refers, text = pat.read_claim(line)
        was = old[origin.ref] if origin.ref is not None and not origin.split else None
        if refers is None and was is not None and was.kind == "dependent" and not was.refers:
            kind = "dependent"  # 인용이 비어 있던 종속항 — 독립항으로 바꾸지 않는다(규칙이 알린다)
        out.append({"n": n, "kind": kind, "refers": refers, "text": text})
        before = old[origin.ref].refers if origin.ref is not None else None
        if refers is not None and refers == before and moved.get(refers) != refers:
            notes.append(Note(n - 1, CLAIM_SHIFTED, CLAIM_SHIFTED_MESSAGE, line))
    return Written(out, notes)


CLAIMS = Codec(
    read=lambda raw: [pat.claim_body(pm.Claim.model_validate(c)) for c in raw or []],
    write=_write_claims,
)


def _clean_claim(_: str, text: str) -> str:
    kind, refers, body = pat.read_claim(text)
    if not body:
        return ""
    return pat.claim_body(pm.Claim(n=1, kind=kind, refers=refers, text=body))  # type: ignore[arg-type]


def _clean_sign(column: str, text: str) -> str:
    return terms.normalize_sign(text) if column == "sign" else pat.one_line(text)


def spec_layout(settings: pm.PatentsSettings) -> LayoutOf:
    def layout(doc: WorkDoc) -> Layout:
        content = _dump(pm.SpecContent, doc.content)
        if content is None:
            return UNREADABLE
        parsed = pat.read_spec(content)
        slots = [_notice([pm.REVIEW_BANNER, *pat.spec_notices(parsed, None)])]
        for section in pat.SPEC_FORM.sections:
            if section.key in pat.SPEC_KEYS:
                slots.append(Slot(section, path=("sections", section.key), clean=_one_line))
            elif section.key == "reference_signs":
                slots.append(
                    Slot(
                        section,
                        path=("reference_signs",),
                        clean=_clean_sign,
                        max_blocks=settings.max_signs,
                        max_chars=pat.MAX_SIGN_NAME,
                    )
                )
            elif section.key == "claims":
                slots.append(
                    Slot(
                        section,
                        path=("claims",),
                        codec=CLAIMS,
                        clean=_clean_claim,
                        cleaned=CLAIM_NUMBER_CLEANED,
                        bullet="【청구항 {n}】",
                        max_blocks=settings.max_claims,
                        max_chars=pat.MAX_CLAIM_CHARS,
                        hint=CLAIM_HINT,
                        ai=False,  # 낱말 하나가 권리 범위를 바꾸고, 나누면 항이 늘어난다
                    )
                )
            else:
                shown = pat.spec_hwpx(parsed)[section.key]
                slots.append(_fixed(section, shown, CHECKED_AGAIN))
        return Layout(
            content=content,
            slots=tuple(slots),
            carry=("sections", "reference_signs", "claims"),
        )

    return layout


# ── 연구과제 홍보문 ─────────────────────────────────────────
# (갈래, 이름, 칸 제목, 모양) — 파일(`promo_file`)의 순서와 이름
PROMO_CELLS: tuple[tuple[str, str, str, str], ...] = (
    ("press", "title", "제목", "text"),
    ("press", "subtitle", "부제", "text"),
    ("press", "body", "본문", "paragraphs"),
    ("press", "contact", "문의처", "blank"),
    ("news", "title", "제목", "text"),
    ("news", "body", "본문", "paragraphs"),
    ("video", "scenes", "장면", "table"),
)
SCENE_COLUMNS = tuple(
    FormColumn(key=key, title=title)
    for key, title in zip(pro.VideoScene.model_fields, promo_rules.VIDEO_COLUMNS[1:], strict=True)
)


def promo_layout(doc: WorkDoc) -> Layout:
    content = _dump(pro.PromoContent, doc.content)
    if content is None:
        return UNREADABLE
    parsed = promo_rules.read_content(content)
    file = promo_rules.promo_file(
        parsed, promo_rules.read_source(doc.meta), promo_rules.stage_meta(doc.meta)
    )
    slots = [_notice(file.lines)]
    for part, name, title, kind in PROMO_CELLS:
        if content.get(part) is None:
            continue
        section = FormSection(
            key=f"{part}_{name}",
            title=title,
            kind=kind,  # type: ignore[arg-type]
            group=pro.KIND_LABELS[part],
            columns=SCENE_COLUMNS if kind == "table" else (),
        )
        if kind == "blank":
            reason = promo_rules.CONTACT_EDIT
            slots.append(Slot(section, state=CellState.SIGNATURE, reason=reason))
        elif part not in parsed.kinds:
            slots.append(_fixed(section, content[part][name]))
        else:
            slots.append(
                Slot(section, path=(part, name), clean=lambda _, text: promo_rules.clean_text(text))
            )
    return Layout(
        content=content,
        slots=tuple(slots),
        carry=tuple(pro.PROMO_KINDS),
        own_ground=True,
        same=("stage", "kinds"),
    )


# ── 보고회 발표자료 ─────────────────────────────────────────
def slides_layout(doc: WorkDoc) -> Layout:
    content = _dump(sl.SlidesContent, doc.content)
    if content is None:
        return UNREADABLE
    parsed = slide_rules.read_content(content)
    deck = slide_rules.deck_text(parsed)
    presenter = FormSection(key="presenter", title=" · ".join(sl.PRESENTER_FIELDS), kind="blank")
    slots = [
        _notice([deck.notice, deck.order_note]),
        Slot(presenter, state=CellState.SIGNATURE, reason=PRESENTER_BLANK),
    ]
    for n, slide in enumerate(parsed.slides, start=1):
        group = f"{n}. {slide.title}"[: edit_cells.MAX_NAME]
        path: Path = ("slides", ("key", slide.key), "bullets")
        slots.append(
            Slot(
                FormSection(key=slide.key, title="글머리", kind="paragraphs", group=group),
                path=path,
                codec=TEXTS,
                clean=lambda _, text: slide_rules.sanitize(text),
                bullet="•",
                empty=slide.placeholder,
            )
        )
        if slide.table is not None:
            slots.append(_slide_table(slide.key, slide.table, group))
    return Layout(content=content, slots=tuple(slots), carry=("slides",), own_ground=True)


def _slide_table(key: str, table: sl.SlideTable, group: str) -> Slot:
    columns = tuple(
        FormColumn(key=f"c{i}", title=(name.strip() or f"{i + 1}열")[: edit_cells.MAX_NAME])
        for i, name in enumerate(table.columns)
    )
    section = FormSection(
        key=f"{key}_table",
        title=(table.title.strip() or "표")[: edit_cells.MAX_NAME],
        kind="table",
        group=group,
        columns=columns,
    )
    rows = [{f"c{i}": v for i, v in enumerate(row[: len(columns)])} for row in table.rows]
    return _fixed(section, rows, FROM_MATERIALS)


__all__ = [
    "LayoutOf",
    "disclosure_layout",
    "form_layout",
    "prior_art_layout",
    "promo_layout",
    "refined_layout",
    "report_layout",
    "review_layout",
    "slides_layout",
    "spec_layout",
    "trend_layout",
]
