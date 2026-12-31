"""정기 보고서의 흐름 (ADR 0147) — 누가 무엇을, 지금 어디까지, 확정할 수 있는가. 순수 함수."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from rra.domain.models.periodical import (
    DEFAULT_COVER,
    Cover,
    Issue,
    NewsItem,
    NotAName,
    Overflow,
    Problem,
    SeenName,
)
from rra.domain.models.periodical_content import Content, MonthlyContent, WeeklyContent
from rra.domain.models.periodical_diagram import Bars
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.models.periodical_sheet import PeriodicalSheet
from rra.domain.models.principal import Principal
from rra.domain.rules import periodical_choice as choice
from rra.domain.rules import periodical_compare as compare
from rra.domain.rules import periodical_drawing as drawing
from rra.domain.rules import periodical_field_text as field_text
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules import periodical_items as found_items
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_month as month
from rra.domain.rules import periodical_month_parts as month_parts
from rra.domain.rules import periodical_polish as polish
from rra.domain.rules import periodical_proper as proper
from rra.domain.rules import periodical_relations as relations
from rra.domain.rules import periodical_text as texts

Action = Literal["see_fixed", "make"]
_ALLOWED: dict[Action, tuple[str, ...]] = {
    "see_fixed": ("guest", "staff", "admin"),
    "make": ("admin",),  # 만들기·고치기·확정·다시 고치기와 작업용 읽기 — 직원은 보기만
}
COMMAND_OWNER = "server"  # 서버 컴퓨터의 명령(`rra periodicals put`)이 고친 호의 `updated_by`
SCHEDULE_OWNER = "schedule"  # 예약 실행이 만든 호의 `created_by` — 어느 사람의 소유자 키도 아니다

FIXED = "확정한 호입니다. 고치려면 [다시 고치기]를 눌러 주십시오."
NOT_FIXED = "아직 확정하지 않은 호입니다."
NO_PICKS = "먼저 소식을 골라 주십시오."
UNKNOWN_PICK = "이 호에 없는 소식입니다. 화면을 새로 고쳐 주십시오."
NO_TOPIC = "먼저 표지 주제를 골라 주십시오."
OTHER_TOPIC = (
    "심층 글이 고른 주제와 다릅니다. [모자란 묶음만 이어 쓰기]로 심층 주제를 새로 쓰거나 전에 쓴 "
    "주제를 다시 골라 주십시오."
)
NOT_COMPARED = "원문과 견주지 않았습니다. 수와 까닭이 자료와 맞는지 직접 확인해 주십시오."
COPIED = "저장된 요약과 거의 같은 글이 있습니다. 월간의 말로 다시 써 주십시오: {where}"
NOT_BARS = (
    "{at}: 단위가 다르거나 한 수로 볼 수 없는 값이 있어 막대가 그려지지 않습니다. 값을 맞추거나 "
    "다른 꼴의 도해로 바꿔 주십시오."
)
NO_PICTURES_LEFT = (
    "이 호에서 그릴 수 있는 {max}장을 모두 그렸습니다. 그린 그림이나 기본 표지를 골라 주십시오."
)


def allows(who: Principal, action: Action) -> bool:
    return who.kind in _ALLOWED[action]


def reads_draft(who: Principal, issue: Issue, cfg: PeriodicalSettings) -> bool:
    """만드는 사람이 아닌데도 확정 전 초안을 읽는가 — 완성된 쪽과 내려받기만. 한 번이라도 확정한
    호는 다시 고치는 동안에도 확정본을 읽고, 아직 글이 없는 호는 읽을 것이 없다."""
    return (
        cfg.staff_sees_draft
        and who.kind == "staff"
        and not issue.published
        and issue.content is not None
    )


@dataclass(frozen=True)
class Step:
    key: str
    label: str
    state: Literal["done", "now", "todo"]


_STEPS = (
    ("period", "기간 고르기"),
    ("find", "자료 찾기"),
    ("pick", "소식 고르기"),
    ("cover", "표지 고르기"),
    ("edit", "고치기"),
    ("fix", "확정하고 발행"),
)
_MONTHLY = {"find": "주간호 모으기", "pick": "핵심과 심층 주제 고르기"}


def steps(issue: Issue) -> list[Step]:
    """여섯 단계 — 저장하지 않고 내용에서 안다. 하지 않은 첫 단계가 '지금'이다."""
    plan = issue.plan
    names = [(k, _MONTHLY.get(k, x) if issue.kind == "monthly" else x) for k, x in _STEPS]
    done = {
        "period": True,
        "find": bool(issue.found_at) and not month.waiting(issue),
        "pick": bool(plan and plan.picks and plan.topic)
        if issue.kind == "monthly"
        else bool(issue.picks),
        "cover": bool(issue.cover.image and issue.cover.title) and not title_suggested(issue.cover),
        "edit": issue.content is not None and not text_problems(issue),
        "fix": issue.status == "fixed",
    }
    if done["fix"]:
        return [Step(k, label, "done") for k, label in names]
    now = next((k for k, _ in names if not done[k]), "fix")
    return [
        Step(k, label, "now" if k == now else "done" if done[k] else "todo") for k, label in names
    ]


def scheduled(issue: Issue) -> bool:
    """예약 실행이 만든, 아직 한 번도 확정하지 않은 초안."""
    return issue.created_by == SCHEDULE_OWNER and not issue.published


def pictures_left(issue: Issue, cfg: PeriodicalSettings) -> int:
    return max(0, cfg.cover.max_images - issue.cover.drawn)


def cost(issue: Issue) -> tuple[float, int]:
    """(지금까지 든 표지 비용, 단가를 몰라 넣지 못한 장수)."""
    known = [i.cost_usd for i in issue.cover.images if i.cost_usd is not None]
    return round(sum(known) + issue.cover.lost_usd, 4), issue.cover.drawn - len(known)


def picked(issue: Issue) -> list[NewsItem]:
    """고른 차례대로 — 글의 바탕으로 쓸 수 있는 소식."""
    order = {i: n for n, i in enumerate(issue.picks)}
    return sorted((i for i in issue.items if i.id in order), key=lambda i: order[i.id])


def basis(issue: Issue) -> list[NewsItem]:
    """글을 견줄 자료 모두 — 고른 소식과 연구 칸의 자료."""
    return [*picked(issue), *issue.studies]


def _written_by_ai(issue: Issue, cfg: PeriodicalSettings) -> set[str] | None:
    """AI 가 쪽을 쓰는 분야 가운데 그 쪽에 쓸 소식이 있는 것. 그런 모양이 아니면 None. 고른 소식이
    모두 심층 주제에 실린 분야는 쓸 것이 없다."""
    if not fields.by_ai(issue):
        return None
    ids = {f.id for f in fields.written_fields(cfg, issue)}
    used = fields.main_items(issue.content) if issue.content else {}
    return {i.field for i in picked(issue) if i.field in ids and i.id not in used}


def to_write(issue: Issue, cfg: PeriodicalSettings) -> list[str]:
    """월간에서 이어 쓸 묶음."""
    return month_parts.to_write(issue.content, issue.plan, _written_by_ai(issue, cfg))


def unwritten(issue: Issue, cfg: PeriodicalSettings) -> str:
    return month_parts.unwritten(issue.content, _written_by_ai(issue, cfg))


def next_number(taken: Mapping[int, str], issue_id: str) -> int:
    """이 호의 호수 — 이미 잡은 번호가 있으면 그것, 없으면 가장 큰 번호의 다음."""
    own = [n for n, owner in taken.items() if owner == issue_id]
    return min(own) if own else max(taken, default=0) + 1


def default_picks(issue: Issue, cfg: PeriodicalSettings) -> list[str]:
    """사람이 고르기 전의 기본 선택."""
    ids = [f.id for f in fields.written_fields(cfg, issue)]
    return choice.default_picks(issue.items, cfg, ids, cfg.field_pages.picks)


# ── 확정할 수 있는가 ─────────────────────────────────────
class _Problems:
    def __init__(self, names: Mapping[str, str]):
        self.names = names
        self.found: list[Problem] = []

    def add(self, code: str, slot: str, text: str) -> None:
        if not any(p.code == code and p.slot == slot for p in self.found):
            name = self.names.get(slot, "")
            self.found.append(Problem(code=code, slot=slot, label=name, text=text.format(at=name)))

    def need(self, slot: str, value: object) -> None:
        if not value:
            self.add("empty", slot, "{at}: 비어 있습니다.")


def text_problems(issue: Issue) -> list[Problem]:
    """글에서 확정을 막는 것 — 출처 없음, 빈 자리, 확인하지 않은 제안. 수와 조건은
    `periodical_text.recheck` 가 본다."""
    content = issue.content
    if content is None:
        return [Problem(code="no_content", text="아직 글을 쓰지 않았습니다.")]
    out = _Problems(layout.slots(content))
    picks = {*issue.picks, *(i.id for i in issue.studies)}
    for slot, text, sources in layout.sentences_of(content):
        if not text:
            continue
        if not sources:
            out.add("no_source", slot, "{at}: 출처 없는 글이 있습니다.")
        elif not set(sources) <= picks:
            out.add("dropped_source", slot, "{at}: 지금은 고르지 않은 소식을 가리킵니다.")
    if not content.highlights:
        out.add("empty", "page.2", "한눈에 실을 소식이 없습니다.")
    for h in content.highlights:
        slot = f"highlights.{h.id}"
        out.need(slot, h.title.text and h.body)
        if not (h.figure.measure.value or h.figure.word):
            out.add("empty_figure", slot, "{at}: 큰 숫자나 낱말이 비어 있습니다.")
    if isinstance(content, WeeklyContent):
        lead = content.lead
        out.need("lead.title", lead.title.text)
        out.need("lead.body", lead.body)
        out.need("lead.diagram", lead.diagram)
        out.need("lead.figure", lead.figure.measure.value or lead.figure.word)
        if issue.layout != fields.STUDIED:
            out.need("lead.meaning", lead.meaning.sentences)
    else:
        deep = content.deep
        out.need("flow", any(w.lines for w in content.flow.weeks))
        out.need("deep.title", deep.title.text)
        out.need("deep.body", deep.body)
        for stage in deep.stages:
            out.need(f"deep.stages.{stage.id}", stage.name and stage.cases)
        if not deep.diagrams:
            out.add("empty", "page.5", "심층 주제의 도해가 없습니다.")
        for slot, note in layout.notes_of(deep):
            if slot != "deep.dark" or note.title.text or note.body:
                out.need(slot, note.title.text and note.body)
        if month_parts.other_topic(content, issue.plan):
            out.add("other_topic", "deep.title", OTHER_TOPIC)
        if issue.layout == fields.STUDIED:
            out.need("implications", content.implications and content.implications.rows)
        for p in content.proposals:
            out.need(f"proposals.{p.id}", p.title and p.basis and p.work and p.use)
    for row in content.news:
        out.need(f"news.{row.id}", row.title.text and row.body)
    for slot, why in field_text.problems(issue):
        out.add("field", slot, f"{{at}}: {why}")
    for slot, p in layout.proposals_of(content):
        if layout.proposal_text(p) and not p.checked:
            out.add("unchecked", slot, "AI 제안을 아직 확인하지 않았습니다: {at}")
    return out.found


def fix_problems(
    issue: Issue, cfg: PeriodicalSettings, overflows: Iterable[Overflow] = ()
) -> list[Problem]:
    """확정할 수 없는 까닭 모두. 비면 확정할 수 있다."""
    out = text_problems(issue)
    base = texts.ground(basis(issue), cfg, content=issue.content)
    skip = {(p.code, p.slot) for p in out} | {
        ("unknown_source", p.slot) for p in out if p.code == "dropped_source"
    }
    out += [
        p
        for p in texts.recheck(issue.content, issue.cover, base, cfg)
        if (p.code, p.slot) not in skip
    ]
    if isinstance(issue.content, MonthlyContent):
        names = layout.slots(issue.content)
        for slot, text in month.misplaced(
            issue.content, issue, base.items, month.event_days(issue.content)
        ):
            told = texts.problem("week", slot, text)
            out.append(told.model_copy(update={"label": names.get(slot, "한 달의 흐름")}))
    out += name_problems(issue) + compare.problems(issue, base, cfg)
    if not issue.picks:
        out.insert(0, Problem(code="no_picks", text=NO_PICKS))
    if text := month.waiting_text(issue):
        out.insert(0, Problem(code="weeks", text=text))
    if not issue.cover.image:
        text = "표지 그림을 고르지 않았습니다. 기본 표지를 골라도 됩니다."
        out.append(Problem(code="no_cover", slot="cover.image", label="표지 그림", text=text))
    if title_suggested(issue.cover):
        text = "담당자가 고르기 전의 제목입니다. 표지 주제를 골라 주십시오."
        out.append(
            Problem(code="cover_suggested", slot="cover.title", label="표지 제목", text=text)
        )
    if not issue.cover.title:
        text = "표지 제목이 비어 있습니다."
        out.append(Problem(code="no_cover_title", slot="cover.title", label="표지 제목", text=text))
    return out + overflow_problems(issue, overflows)


def title_suggested(cover: Cover) -> bool:
    """AI 의 주제 후보로 미리 채운 제목 — 담당자가 고르거나 고쳐 쓰기 전."""
    return not cover.topic and any(
        (t.title, t.subtitle) == (cover.title, cover.subtitle) for t in cover.topics
    )


def _suspects(issue: Issue) -> Iterator[tuple[str, str, list[SeenName]]]:
    """(자리, 글, 사람 이름으로 보이는 말) — 종이에 찍히는 글과 마지막 쪽의 출처 줄 모두. 직접 넣은
    기사는 고르기만 했어도 본다. 출처의 자리는 `items.<번호>`."""
    printed = texts.cited_items(issue.content) & {i.id for i in basis(issue)}
    rows = texts.every_text(issue.content, issue.cover)
    rows += [
        (f"items.{i.id}", text)
        for i in issue.known.values()
        if i.id in printed or i.origin == "entered" and i.id in issue.picks
        for text in (i.title, i.outlet, i.short_title, i.study.org if i.study else "")
        if text
    ]
    for slot, text in rows:
        if seen := texts.seen_names(slot, text):
            yield slot, text, seen


def name_problems(issue: Issue) -> list[Problem]:
    """사람 이름으로 보이는데 담당자가 확인하지 않은 말 — 하나라도 있으면 확정할 수 없다."""
    out = []
    for slot, text, seen in _suspects(issue):
        if names := [n for n in seen if n.key not in issue.cleared]:
            found = ", ".join(dict.fromkeys(n.word for n in names))
            told = texts.problem("item_title" if slot.startswith("items.") else "name", slot, text,
                                 found=found)  # fmt: skip
            out.append(told.model_copy(update={"names": names, "label": layout.place(issue, slot)}))
    return out


def cleared_names(issue: Issue) -> list[tuple[str, SeenName]]:
    """이름이 아니라고 확인한 말 가운데 지금 글에 있는 것 — (자리의 이름, 말)."""
    return [
        (layout.place(issue, slot), n)
        for slot, _, seen in _suspects(issue)
        for n in seen
        if n.key in issue.cleared
    ]


def with_name(issue: Issue, key: str, checked: bool, by: str, at: str) -> Issue | None:
    """이름이 아니라고 확인하거나 그 확인을 되돌린다. 지금 글에 없는 말이면 None."""
    found = next(((slot, n) for slot, _, s in _suspects(issue) for n in s if n.key == key), None)
    if found is None or checked == (key in issue.cleared):
        return None
    slot, seen = found
    row = NotAName(**seen.model_dump(), slot=slot, checked=checked, by=by, at=at)
    return issue.model_copy(update={"not_names": [*issue.not_names, row]})


def nearly_empty(content: Content | None) -> bool:
    """핵심 기사(월간은 심층 주제)나 한눈에의 글이 하나도 없는가 — 썼다고 할 수 없다."""
    if content is None or not content.highlights:
        return True
    main = content.lead if isinstance(content, WeeklyContent) else content.deep
    return not (main.title.text and main.body)


def thin(content: Content, cfg: PeriodicalSettings, studied: bool = False) -> list[str]:
    """구성이 모자란 곳. 자료가 적은 때도 있으므로 막지 않는다."""
    own = cfg.weekly if isinstance(content, WeeklyContent) else cfg.monthly
    out = []

    def few(name: str, n: int, most: int) -> None:
        if n < most:
            out.append(f"{name}: {most}가지 가운데 {n}가지만 있습니다.")

    few("핵심 소식", len(content.highlights), own.highlights)
    if (n := len(content.highlights)) > own.highlights:
        out.append(f"핵심 소식이 {own.highlights}가지보다 많은 {n}가지입니다. 줄여 주십시오.")
    empty = []
    if isinstance(content, WeeklyContent):
        if not content.lead.figure_note:
            empty.append("핵심 기사 큰 숫자의 설명")
        if not studied and not content.lead.meaning.heading:
            empty.append("우리 연구원에 주는 의미의 제목")
    else:
        deep = content.deep
        few("심층 주제의 단계", len(deep.stages), cfg.monthly.stages)
        few("심층 주제의 도해", len(deep.diagrams), cfg.monthly.diagrams)
        few("심층 주제의 짧은 글", len(deep.notes), cfg.monthly.notes)
        if not studied and not content.insights:
            out.append("시사점이 없습니다.")
        if not studied and not content.proposals:
            out.append("과제 제안이 없습니다.")
        if (n := len(content.proposals)) > cfg.monthly.proposals:
            out.append(
                f"과제 제안이 {cfg.monthly.proposals}건보다 많은 {n}건입니다. 줄여 주십시오."
            )
        if not content.flow.lead:
            empty.append("한 달의 흐름의 첫 글")
        empty += [f"{s.name}의 설명" for s in deep.stages if s.name and not s.note]
        if not (deep.dark.title.text or deep.dark.body):
            empty.append("심층 주제의 어두운 상자")
    if not (content.news or content.field_pages):
        empty.append("분야별 소식")
    if empty:
        out.append(f"비어 있는 칸: {', '.join(empty)}")
    return out


def advice(issue: Issue, cfg: PeriodicalSettings) -> list[str]:
    """확정을 막지 않고 담당자에게 알리는 것."""
    refilled = month.refilled(issue) if issue.kind == "monthly" else ""
    out = [refilled] if refilled else []
    content = issue.content
    if gone := unwritten(issue, cfg):
        out.append(gone)
    out += [f"그 주의 핵심 소식 ‘{i.title[:60]}’: {why}." for i, why in month.unused_leads(issue)]
    if content is not None:
        out += thin(content, cfg, issue.layout == fields.STUDIED) + field_text.advice(issue, cfg)
    names = layout.slots(content) if content is not None else {}
    base = texts.ground(picked(issue), cfg, content=issue.content)
    written = [
        (names.get(slot) or _COVER.get(slot, "글"), text)
        for slot, text in texts.every_text(content, issue.cover)
    ]
    written += [
        ("쪽 아래 출처의 짧은 제목", i.short_title)
        for i in basis(issue)
        if i.short_title not in i.title
    ]
    written += [("연구 칸의 기관 이름", i.study.org) for i in issue.studies if i.study]
    out += proper.notices(written, cfg.proper_names)
    out += [
        f"{names.get(slot) or _COVER.get(slot, '글')}: 자료에서 찾지 못한 말입니다(‘{word}’)."
        " 맞는지 확인해 주십시오."
        for slot, word in texts.unsupported(content, issue.cover, base)
    ]
    whole = texts.ground(basis(issue), cfg, content=content)
    out += [
        f"{names.get(slot, '글')}: 자료의 요약에는 앞으로의 일로 적혀 있습니다(‘{word}’)."
        " 이미 한 일인지 원문에서 확인해 주십시오."
        for slot, word in texts.maybe_ahead(content, whole)
    ]
    if isinstance(content, WeeklyContent) and (written := content.lead.title.sources):
        if issue.lead and issue.lead not in written:
            out.append(
                "핵심 기사로 고른 소식이 바뀌었습니다. 글을 다시 써야 핵심 기사와"
                " ‘이번 주 한눈에’에 반영됩니다."
            )
        elif content.highlights and not set(written) & set(content.highlights[0].title.sources):
            out.append("핵심 기사의 소식이 ‘이번 주 한눈에’의 첫 줄에 없습니다.")
    if isinstance(content, WeeklyContent) and not relations.note_tells(content.lead):
        out.append(
            f"핵심 기사의 큰 숫자({content.lead.figure.measure.text}) 아래 설명이 그 수를 말하지"
            " 않습니다. 설명이나 숫자를 고쳐 주십시오."
        )
    if isinstance(content, MonthlyContent) and content.deep.title.text:
        if not any(note.limit for _, note in layout.notes_of(content.deep)):
            out.append(cfg.wording.no_limits)
        if copied := polish.copied(content, picked(issue), cfg.monthly.copied_ratio):
            where = ", ".join(dict.fromkeys(names.get(slot, "그 밖의 글") for slot in copied))
            out.append(COPIED.format(where=where))
    out += [
        NOT_BARS.format(at=names[slot])
        for slot, d in layout.diagrams_of(content)
        if isinstance(d, Bars) and not drawing.drawable(d)
    ]
    bare = [i for i in picked(issue) if not i.summary]
    if bare:
        out.append(f"요약하지 못한 소식 {len(bare)}건은 제목만 보고 씁니다.")
    out += [
        f"출처 제목을 고침: ‘{i.title_before[:80]}’ → ‘{i.title[:80]}’"
        for i in picked(issue)
        if i.retitled
    ]
    return out + found_items.look_alikes(picked(issue), found_items.sameness(cfg))


def left_out(content: Content, dropped: Iterable[str]) -> str:
    """뺀 글이 어느 칸의 것인지("핵심 기사 글 2곳") — `content` 는 빼고 남은 내용."""
    names = layout.slots(content)
    said = Counter(
        names.get(slot) or _GONE.get(slot.partition(".")[0], "그 밖의 글") for slot in dropped
    )
    return ", ".join(f"{name} {n}곳" for name, n in said.items())


# 글이 하나도 남지 않아 칸째 사라진 자리
_GONE = {
    "highlights": "한눈에 실리지 않은 소식",
    "news": "실리지 않은 분야별 소식",
    "fields": "실리지 않은 분야별 소식",
    "proposals": "실리지 않은 과제 제안",
    "flow": "한 달의 흐름",
    "deep": "심층 주제",
}


_COVER = {"cover.title": "표지 제목", "cover.subtitle": "표지 부제"}


def missing_glyphs(sheet: PeriodicalSheet, chars: Iterable[str]) -> list[str]:
    """글꼴에 없는 글자가 어느 칸에 있는지. 막지 않고 알린다."""
    names = layout.slots(sheet.content)
    said = {"표지": f"{sheet.cover_title}\n{sheet.cover_subtitle}"}
    for slot, text in texts.said_by_slot(sheet.content).items():
        label = names.get(slot, "그 밖의 글")
        said[label] = f"{said.get(label, '')}\n{text}"
    said["출처"] = "\n".join(s.text for s in sheet.sources)
    wanted = set(chars)
    found = {label: [c for c in dict.fromkeys(text) if c in wanted] for label, text in said.items()}
    return [
        f"{label}: 글꼴에 없는 글자가 있습니다({' '.join(cs)}). 다른 글자로 바꿔 주십시오."
        for label, cs in found.items()
        if cs
    ]


def overflow_problems(issue: Issue, overflows: Iterable[Overflow]) -> list[Problem]:
    names = layout.slots(issue.content) if issue.content else {}
    return [
        Problem(
            code="overflow",
            slot=o.slot,
            label=names.get(o.slot, ""),
            text=f"{names.get(o.slot, '글')}: 칸을 넘칩니다. 글을 줄여 주십시오."
            + (
                f" 이 쪽에서 가장 긴 칸은 ‘{names[o.longest]}’입니다."
                if o.longest in names and o.longest != o.slot
                else ""
            ),
        )
        for o in overflows
    ]


def knows_image(issue: Issue, image: str) -> bool:
    return image in ("", DEFAULT_COVER) or any(i.sha == image for i in issue.cover.images)


def reopened(issue: Issue) -> Issue:
    """같은 호수의 다음 판. 확정본은 그대로 남는다."""
    return issue.model_copy(
        update={"status": "draft", "edition": issue.published + 1, "fixed_at": ""}
    )


def clean_picks(issue: Issue, picks: Sequence[str]) -> list[str] | None:
    """고른 소식 — 겹친 것은 하나로. 이 호에 없는 것이 있으면 None."""
    have = {i.id for i in issue.items}
    out = list(dict.fromkeys(picks))
    return out if set(out) <= have else None


def confirmed(issue: Issue, slot: str, checked: bool) -> Content | None:
    """AI 제안 하나의 확인 표시를 바꾼 내용. 그런 제안이 없거나 비었으면 None."""
    content = issue.content
    found = dict(layout.proposals_of(content)).get(slot)
    if content is None or found is None or not layout.proposal_text(found):
        return None
    done = found.model_copy(update={"checked": checked})
    if slot.startswith("fields."):
        pages = [
            p.model_copy(update={"meaning": done}) if slot == fields.slot(p, "meaning") else p
            for p in content.field_pages
        ]
        return content.model_copy(update={"field_pages": pages})
    if isinstance(content, WeeklyContent):
        lead = content.lead.model_copy(update={"meaning": done})
        return content.model_copy(update={"lead": lead})
    if slot == "insights":
        return content.model_copy(update={"insights_checked": checked})
    if content.implications and slot.startswith("implications."):
        rows = [done if r.id == found.id else r for r in content.implications.rows]
        implied = content.implications.model_copy(update={"rows": rows})
        return content.model_copy(update={"implications": implied})
    rows = [done if p.id == found.id else p for p in content.proposals]
    return content.model_copy(update={"proposals": rows})
