"""다 만든 호를 표로 살핀다 (ADR 0153) — 확정하기 전에 사람이 읽을 자료. 순수 함수.

`Review.counts` 는 건수뿐이라 화면에 찍어도 되고, 글이 든 `sections` 는 정한 폴더의 파일에만 쓴다.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from rra.domain.models.periodical import Issue, Problem
from rra.domain.models.periodical_records import Trail
from rra.domain.models.periodical_sheet import PeriodicalSheet
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_research as research
from rra.domain.rules import periodical_seats as seats
from rra.domain.rules import periodical_trail as trails
from rra.domain.rules.periodical_costs import KIND_LABELS, IssueCost
from rra.domain.rules.periodical_period import label as period_label

COLUMNS = {
    "넘침": ("overflow",),
    "숫자": ("number", "figure", "diagram_value", "condition", "compare_needed"),
    "출처": ("no_source", "unknown_source", "dropped_source", "foot"),
    "기간": ("week", "event_day", "ahead", "old"),
    "담당자 확인": ("unchecked", "name", "item_title"),
}
OTHER = "그 밖"
UNFIT = "관련 없는 연구"
STATUS = {"done": "마침", "stopped": "멈춤", "failed": "끝내지 못함", "interrupted": "도중에 꺼짐"}
HOW = {"changed": "고침", "added": "더함", "removed": "뺌"}
NO_TRAIL = (
    "AI 가 쓴 글의 기록이 없는 호입니다(기록을 시작하기 전에 만들었습니다). 견줄 수 없습니다."
)
# 칸이 아니라 묶음이나 쪽의 이름
_NOT_CELLS = ("page.", "sources", "notes")


# ── 검사 ─────────────────────────────────────────────────
def foot_problems(sheet: PeriodicalSheet, pages: Sequence[str]) -> list[Problem]:
    """본문이 단 출처가 그 쪽 아래에 번호와 함께 찍혔는가. `pages` 는 찍힌 PDF 의 쪽마다 빈칸 없는
    글 — 없으면 찍을 자료만 본다."""
    if sheet.layout != fields.STUDIED:
        return []  # 앞의 모양에는 쪽 아래 출처가 없다
    out = []
    for page, ids in layout.cited_on(sheet.content).items():
        wanted = {sheet.numbers[i] for i in ids if i in sheet.numbers}
        feet = {f.number: "".join(f.text.split()) for f in sheet.feet.get(page, ())}
        missing = wanted - feet.keys()
        if pages:
            body = pages[page - 1] if page <= len(pages) else ""
            missing |= {n for n, text in feet.items() if text not in body}
        out += [
            Problem(code="foot", text=f"출처 {n}번이 쪽 아래에 없습니다.", slot=f"page.{page}")
            for n in sorted(missing)
        ]
    return out


def study_problems(issue: Issue) -> list[Problem]:
    """실은 연구 가운데 기간을 벗어났거나 대표 소식과 다른 기술로 판정된 것."""
    if issue.content is None:
        return []
    items = {i.id: i for i in issue.studies if i.study}
    out = []
    for slot, box in research.boxes(issue.content):
        for item in (items[e.item] for e in box.entries if e.item in items):
            if late := research.too_old(item.study, item.published, issue.period):
                out.append(Problem(code="old", text=late, slot=slot))
            if item.study.fit is not None and not item.study.fit.same:
                out.append(Problem(code="unfit", text=UNFIT, slot=slot))
    return out


def by_page(problems: Iterable[Problem], issue: Issue) -> dict[int, Counter]:
    """쪽 → 검사 → 건수."""
    last = fields.last_page(issue.content) if issue.content else 1
    rows = {n: Counter() for n in range(1, last + 1)}
    for p in problems:
        name = next((k for k, codes in COLUMNS.items() if p.code in codes), OTHER)
        rows.setdefault(_page(p, issue), Counter())[name] += 1
    return rows


def _page(p: Problem, issue: Issue) -> int:
    head, _, n = p.slot.partition(".")
    if head == "page" and n.isdigit():
        return int(n)
    return layout.page_of(issue.kind, issue.content, p.slot)


def page_lines(rows: Mapping[int, Counter]) -> list[str]:
    names = [*COLUMNS, OTHER]
    return [
        " | ".join(["쪽", *names]),
        *(" | ".join([str(n), *(str(row[k]) for k in names)]) for n, row in sorted(rows.items())),
    ]


# ── 칸 ───────────────────────────────────────────────────
def cells(issue: Issue) -> dict[str, tuple[str, int]]:
    """칸 → (화면의 이름, 글자 수). 글이 없는 칸은 0."""
    if issue.content is None:
        return {}
    lines = trails.lines_of(issue.content, issue.cover)
    named = {
        s: name for s, name in layout.slots(issue.content).items() if not s.startswith(_NOT_CELLS)
    }
    if issue.layout == fields.STUDIED:  # 뺀 연구 칸도 빈 칸으로 보인다
        for p in issue.content.field_pages:
            if not research.shown(p.research):
                named[fields.slot(p, "research")] = f"{p.label or p.field} 연구 칸"
        named = {s: n for s, n in named.items() if not s.endswith(".meaning") or s in lines}
    if issue.content.field_pages:  # 이 모양의 종이에는 없는 묶음
        named = {
            s: n
            for s, n in named.items()
            if s in lines or (s != "insights" and not s.endswith(".elsewhere"))
        }
        if not getattr(issue.content, "proposals", None):
            named.pop("proposals", None)
    out: dict[str, tuple[str, int]] = {}
    for slot in dict.fromkeys((*named, *lines)):
        own = [k for k in lines if k == slot or (slot in named and k.startswith(f"{slot}."))]
        if len(own) > 1 or (own and own[0] != slot):  # 묶음의 이름 — 안의 칸으로 센다
            continue
        size = sum(len("".join(t.split())) for k in own for t in lines[k])
        out[slot] = (named.get(slot) or layout.place(issue, slot), size)
    return out


# ── 모으기 ───────────────────────────────────────────────
@dataclass(frozen=True)
class Section:
    title: str
    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    empty: str = "없음"


@dataclass(frozen=True)
class Looked:
    """호 하나를 찍어 보고 얻은 것."""

    issue: Issue
    problems: Sequence[Problem]
    advice: Sequence[str]
    pages: int  # 찍힌 쪽
    trail: Trail | None  # None = 읽지 못했거나 기록 전의 호
    edits: Sequence[trails.HandEdit]
    cost: IssueCost


@dataclass(frozen=True)
class Review:
    counts: dict[str, tuple[str, ...]]  # 이름 → 이 호(와 견줄 호)의 값
    sections: list[Section] = field(default_factory=list)


def review(one: Looked, other: Looked | None = None) -> Review:
    both = [one, *([other] if other else [])]
    counted = [_counts(x) for x in both]
    counts = {name: tuple(c[name] for c in counted) for name in counted[0]}
    titles = tuple(period_label(x.issue.period) for x in both)
    return Review(
        counts,
        [
            Section("한눈에", ("항목", *titles), tuple((k, *v) for k, v in counts.items())),
            _pages(one),
            _problems(one),
            _studies(one.issue),
            _edits(one),
            _steps(one),
            _sizes(one.issue, other.issue if other else None, titles),
            Section("알림", ("내용",), tuple((a,) for a in one.advice)),
        ],
    )


def _counts(x: Looked) -> dict[str, str]:
    issue, found = x.issue, Counter(p.code for p in x.problems)
    sized = cells(issue)
    boxes = [research.shown(b) for _, b in research.boxes(issue.content)] if issue.content else []
    sums = {name: sum(found[c] for c in codes) for name, codes in COLUMNS.items()}
    steps = x.trail.steps if x.trail else []
    return {
        "찍힌 쪽": str(x.pages),
        "글자 수(빈칸 빼고)": str(sum(n for _, n in sized.values())),
        "글이 있는 칸": str(sum(n > 0 for _, n in sized.values())),
        "빈 칸": str(sum(n == 0 for _, n in sized.values())),
        "고른 소식": str(len(issue.picks)),
        "실은 연구": str(sum(map(len, boxes))),
        **{f"검사 — {name}": str(n) for name, n in sums.items()},
        "검사 — 관련 없는 연구": str(found["unfit"]),
        f"검사 — {OTHER}": str(len(x.problems) - sum(sums.values()) - found["unfit"]),
        "사람이 고친 칸": str(len(x.edits)) if x.trail and x.trail.texts else "기록 없음",
        "AI 비용": _usd(x.cost.usd),
        "값을 모르는 AI 호출": str(x.cost.unpriced),
        "AI 단계의 시간": _time(sum(s.seconds for s in steps)) if steps else "기록 없음",
    }


def _usd(n: float) -> str:
    return f"${n:.2f}"


def _time(seconds: float) -> str:
    return f"{int(seconds // 60)}분 {int(seconds % 60)}초"


def _pages(x: Looked) -> Section:
    names = (*COLUMNS, OTHER)
    rows = by_page(x.problems, x.issue)
    return Section(
        "쪽마다 검사에 걸린 건수",
        ("쪽", *names),
        tuple((str(n), *(str(row[k]) for k in names)) for n, row in sorted(rows.items())),
    )


def _problems(x: Looked) -> Section:
    return Section(
        "검사에 걸린 것",
        ("쪽", "칸", "까닭", "걸린 글"),
        tuple(
            (str(_page(p, x.issue)), p.label or layout.place(x.issue, p.slot), p.text, p.quote)
            for p in x.problems
        ),
    )


def _studies(issue: Issue) -> Section:
    rows = []
    named = {s.slot: s.label for s in seats.spots(issue.content)}
    items = {i.id: i for i in issue.studies if i.study}
    for slot, box in research.boxes(issue.content) if issue.content else ():
        for item in (items[e.item] for e in box.entries if e.item in items):
            fit, said = item.study.fit, research.said_study(item)
            rows.append(
                (
                    named.get(slot, slot),
                    said.label or ("해외 논문" if item.study.side == "world" else "논문"),
                    item.title,
                    said.line,
                    research.too_old(item.study, item.published, issue.period) or "기간 안",
                    "판정 없음" if fit is None else "같은 기술" if fit.same else UNFIT,
                    fit.why if fit else "",
                    item.study.method_basis,
                    item.url,
                )
            )
    return Section(
        "실은 연구",
        ("자리", "종류", "제목", "기관·날짜·상태", "기간", "관련", "까닭", "방법의 근거", "링크"),
        tuple(rows),
    )


def _edits(x: Looked) -> Section:
    known = x.trail is not None and bool(x.trail.texts)
    named = {s: name for s, (name, _) in cells(x.issue).items()}
    return Section(
        "사람이 고친 칸",
        ("칸", "어떻게", "AI 가 쓴 글", "지금 글"),
        tuple(
            (
                named.get(e.slot) or layout.place(x.issue, e.slot),
                HOW[e.how],
                " / ".join(e.ai),
                " / ".join(e.written),
            )
            for e in x.edits
        )
        if known
        else (),
        "없음" if known else NO_TRAIL,
    )


def _steps(x: Looked) -> Section:
    rows = [
        (
            KIND_LABELS.get(s.kind, OTHER),
            STATUS.get(s.status, OTHER),
            s.at,
            _time(s.seconds),
            f"${s.usd:.4f}",
        )
        for s in (x.trail.steps if x.trail else ())
    ]
    return Section(
        "단계마다 시간과 비용",
        ("단계", "결과", "시작(UTC)", "걸린 시간", "비용"),
        tuple(rows),
        "기록 없음",
    )


def _sizes(one: Issue, other: Issue | None, titles: Sequence[str]) -> Section:
    mine, theirs = cells(one), cells(other) if other else {}
    rows = []
    for slot in dict.fromkeys((*mine, *theirs)):
        name = (mine.get(slot) or theirs[slot])[0]
        sizes = [str(found[slot][1]) if slot in found else "-" for found in (mine, theirs)]
        rows.append((name, *sizes[: len(titles)]))
    return Section("칸마다 글자 수(0 은 빈 칸)", ("칸", *titles), tuple(rows))


def markdown(title: str, found: Review) -> str:
    """표 파일 하나."""
    out = [f"# {title}", ""]
    for s in found.sections:
        out += [f"## {s.title}", ""]
        if s.rows:
            out += [_row(s.columns), _row(["---"] * len(s.columns)), *map(_row, s.rows), ""]
        else:
            out += [s.empty, ""]
    return "\n".join(out)


def _row(cells_: Sequence[str]) -> str:
    return "| " + " | ".join(" ".join(c.replace("|", "\\|").split()) for c in cells_) + " |"
