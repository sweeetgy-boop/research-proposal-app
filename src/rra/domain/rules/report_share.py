"""연구보고서를 공유받은 사람에게 나가는 것 (ADR 0125·0137) — 순수 함수.

출처는 글로 푼 것 하나만 남긴다("[2, 14쪽]" — 한글 파일과 같은 글). 조각 번호·원본 파일 이름·자료의
원문·확인하지 않은 숫자의 번호는 나가지 않는다. 결과는 그대로 `FinalReport` 로 읽힌다 — 푼 글은
`Ref.heading` 에 들고 나머지 칸은 빈칸이다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from rra.domain.models.final_report import FigureBlock, FinalReport, Paragraph, Ref, TableBlock
from rra.domain.models.final_report_settings import ReportLayout
from rra.domain.models.final_report_work import META_KEY, ReportWork, SourceEntry
from rra.domain.models.shares import ShareItem
from rra.domain.rules import report_edit, report_layout
from rra.domain.rules.report_layout import POINTER
from rra.domain.rules.report_notices import citation, reference_numbers

UNKNOWN_SOURCE = "올린 자료"
DROPPED_SOURCE = "뺀 자료"
GONE = "gone"  # 없어진 표·그림을 가리키는 자리
NOTHING_YET = "아직 적은 내용이 없습니다"
NEEDS_NUMBER = "(자료마다 숫자가 달라 확인하고 있는 문단입니다)"


def note(refs: Sequence[Ref], numbers: Mapping[str, int], titles: Mapping[str, str]) -> str:
    """출처 글 — 참고문헌 번호로, 아직 참고문헌이 없으면 자료의 제목으로."""
    if not refs:
        return ""
    if text := citation(refs, numbers).text:
        return text
    if solved := [r.heading for r in refs if not r.source and r.heading]:
        return solved[0]  # 이미 글로 푼 것(`shared`)
    out: list[str] = []
    for r in refs:
        where = f"{r.page}쪽" if r.page else (f"「{r.heading}」" if r.heading else "")
        name = titles.get(r.source, DROPPED_SOURCE) or UNKNOWN_SOURCE
        text = f"{name} {where}".strip()
        if text not in out:
            out.append(text)
    return "; ".join(out)


def notes(report: FinalReport, sources: Iterable[SourceEntry]) -> dict[str, str]:
    """문단·표·그림 번호 → 출처 글."""
    numbers = reference_numbers(report.references)
    titles = {s.id: s.title for s in sources}
    items: dict[str, Any] = {b.id: b for b in report_layout.reading_blocks(report)}
    items.update((p.id, p) for _, p in report_layout.paragraphs(report))
    return {i: text for i, b in items.items() if (text := note(b.refs, numbers, titles))}


def _object_names(report: FinalReport) -> dict[str, str]:
    """표·그림의 저장된 번호(자료의 조각 번호가 들어 있다) → 차례 번호."""
    taken = report_edit.all_ids(report)
    out: dict[str, str] = {}
    counts = {"table": 0, "figure": 0}
    for b in report_layout.reading_blocks(report):
        if isinstance(b, Paragraph):
            continue
        while True:
            counts[b.kind] += 1
            name = f"{b.kind}-{counts[b.kind]}"
            if name == b.id or name not in taken:
                break
        out[b.id] = name
    return out


def shared(content: Mapping[str, Any], meta: Mapping[str, Any]) -> dict[str, Any]:
    report = FinalReport.model_validate(content)
    work = ReportWork.model_validate(meta.get(META_KEY) or {})
    known = notes(report, work.sources)
    names = _object_names(report)

    def said(text: str) -> str:
        return POINTER.sub(lambda m: f"{{{{{m[1]}:{names.get(m[2], GONE)}}}}}", text)

    def refs(block_id: str) -> list[Ref]:
        return [Ref(source="", block="", heading=known[block_id])] if block_id in known else []

    def paragraph(p: Paragraph) -> Paragraph:
        return Paragraph(
            id=p.id, text=said(p.text), refs=refs(p.id),
            bold=[said(b) for b in p.bold if b in p.text],
            quote=p.quote, origin=p.origin,
            needs=["number"] if p.needs else [],
        )  # fmt: skip

    def block(b: Any) -> Any:
        if isinstance(b, Paragraph):
            return paragraph(b)
        if isinstance(b, TableBlock):
            rows = [[c.model_copy(update={"text": said(c.text)}) for c in row] for row in b.rows]
            return TableBlock(
                id=names[b.id], title=said(b.title), rows=rows, notes=[said(n) for n in b.notes],
                refs=refs(b.id),
            )  # fmt: skip
        return FigureBlock(
            id=names[b.id], title=said(b.title), image=b.image, width_mm=b.width_mm,
            height_mm=b.height_mm, notes=[said(n) for n in b.notes], refs=refs(b.id),
        )  # fmt: skip

    out = FinalReport.model_validate(
        {
            "report_kind": report.report_kind,
            "field": report.field,
            "front": report.front.model_dump(),
            "summary": {
                k: [paragraph(p) for p in getattr(report.summary, k)]
                for k in type(report.summary).model_fields
            },
            "chapters": [
                {
                    "id": c.id,
                    "title": c.title,
                    "status": c.status,
                    "sections": [
                        {
                            "id": s.id,
                            "title": s.title,
                            "level": s.level,
                            "blocks": [block(b) for b in s.blocks],
                        }
                        for s in c.sections
                    ],
                }
                for c in report.chapters
            ],
            "references": [
                {"id": f"r{n}", "text": r.text, "lang": r.lang}
                for n, r in enumerate(report_layout.ordered_references(report.references), 1)
            ],
            "practical": [paragraph(p) for p in report.practical],
            "appendices": [
                {"id": a.id, "title": a.title, "blocks": [block(b) for b in a.blocks]}
                for a in report.appendices
            ],
        }
    )
    return out.model_dump(mode="json")


# ── 공유 화면의 본문 ────────────────────────────────────────
SUMMARY, PRACTICAL = "요약문", "실용화 추진제안서"  # 자리의 이름 — 주인의 화면도 쓴다
_SUMMARY = {
    "title": "제목",
    "period": "연구기간",
    "purpose": "연구목적",
    "content": "연구내용",
    "result": "연구결과",
}
_FRONT = {
    "title": "연구과제명",
    "title_en": "영문 제목",
    "period": "연구기간",
    "year": "생산년도",
    "department": "부서명",
    "publisher": "발행인",
    "publish_date": "발행일",
    "printer": "인쇄처",
    "registration_no": "등록번호",
    "classification_no": "분류번호",
    "submit_date": "제출일자",
    "organization": "연구기관",
}


_PEOPLE = {
    "researchers": "연구진",
    "advisors": "자문",
    "participation": "연구참여 내역",
}


def labels(layout: ReportLayout) -> dict[str, dict[str, str]]:
    """칸의 이름 {key: 이름} — 보일 차례대로. 주인의 화면과 공유 화면이 같은 이름을 쓴다."""
    return {
        "front": {**_FRONT, **_PEOPLE},
        "summary": dict(_SUMMARY),
        # 번호까지 든 이름("(1) …") — 한글 파일과 같다
        "bibliographic": {
            key: label for key, label, _ in report_layout.bibliographic(FinalReport(), layout)
        },
    }


def share_items(content: Mapping[str, Any] | None, layout: ReportLayout) -> list[ShareItem]:
    """공유 화면의 항목 — 장·절마다 하나. 번호는 화면·한글 파일과 같다."""
    if not content:  # 읽지 못한 문서를 빈 보고서로 보이지 않는다
        raise ValueError("final report content is missing")
    report = FinalReport.model_validate(content)
    shown = report_layout.number(report, layout)

    def text(blocks: Iterable[Any]) -> str:
        return "\n".join(line for b in blocks for line in _lines(b, shown))

    front = [
        f"{label}: {value}" for k, label in _FRONT.items() if (value := getattr(report.front, k))
    ]
    front += [
        " ".join(
            t for t in (r.role, r.rank, r.name, f"({r.affiliation})" * bool(r.affiliation)) if t
        )
        for r in report.front.researchers
    ]
    front += [f"자문 {a.organization} {a.name}".strip() for a in report.front.advisors]
    front += [
        " · ".join(t for t in (p.name, p.part, p.note) if t) for p in report.front.participation
    ]
    front += [
        f"{label}: {value}"
        for key, label, value in report_layout.bibliographic(report, layout)
        if key in report.front.bibliographic and value
    ]
    known = {key for key, _, _ in report_layout.bibliographic(report, layout)}
    front += [v for k, v in report.front.bibliographic.items() if k not in known and v]
    items = [ShareItem(key="front", title="표지와 제출문", text="\n".join(front))]
    items += [
        ShareItem(
            key=f"summary_{k}", title=label, text=text(getattr(report.summary, k)), group=SUMMARY
        )
        for k, label in _SUMMARY.items()
        if getattr(report.summary, k)
    ]
    for c in report.chapters:
        items += [
            ShareItem(
                key=_key("sec", s.id),
                title=shown.headings.get(s.id, s.title),
                text=text(s.blocks) or NOTHING_YET,
                group=shown.headings.get(c.id, c.title),
            )
            for s in c.sections
        ]
    if report.practical:
        items.append(ShareItem(key="practical", title=PRACTICAL, text=text(report.practical)))
    if report.references:
        lines = [r.text for r in report_layout.ordered_references(report.references)]
        items.append(
            ShareItem(
                key="references",
                title="참고문헌",
                text="\n".join(f"{n}. {t}" for n, t in enumerate(lines, 1)),
            )
        )
    items += [
        ShareItem(
            key=_key("app", a.id), title=shown.headings.get(a.id, a.title), text=text(a.blocks)
        )
        for a in report.appendices
    ]
    return items


def _key(kind: str, block_id: str) -> str:
    return f"{kind}_{block_id.replace('-', '_')}"[:64]


def _lines(b: Any, shown: report_layout.Numbered) -> list[str]:
    source = next((r.heading for r in b.refs if r.heading), "") if b.refs else ""
    if isinstance(b, Paragraph):
        text = shown.text(b.text) if b.text else (NEEDS_NUMBER if b.needs else "")
        return [f"{text} {source}".strip()] if text else []
    out = [" ".join(shown.captions.get(b.id, b.title).split())]
    if isinstance(b, TableBlock):
        out += [" · ".join(t for c in row if (t := " ".join(c.text.split()))) for row in b.rows]
    out += [f"주: {shown.text(n)}" for n in b.notes if n]
    if source:
        out.append(f"출처: {source}")
    return [line for line in out if line]
