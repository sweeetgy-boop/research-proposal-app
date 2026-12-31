"""연구 칸·시사점·쪽 아래 출처의 규칙 (ADR 0150). 순수 함수.

연구 칸에는 논문·국가 과제·특허를 두 건 이상일 때만 찍는다. 기관·날짜·종류 이름은 자료의 서지에서
만들고, 사람이 쓰는 것은 제목 한 줄과 두 문장이다. 건수 통계나 순위는 두지 않는다.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Iterator, Mapping
from datetime import date

from rra.domain.models.periodical import Issue, NewsItem, Period, SourceDate, Study
from rra.domain.models.periodical_content import (
    Content,
    Implication,
    Implications,
    MonthlyContent,
    Research,
    StudyEntry,
    WeeklyContent,
)
from rra.domain.models.periodical_sheet import SheetFoot, SheetStudy
from rra.domain.rules import periodical_period as periods
from rra.domain.rules.periodical_names import unnamed
from rra.domain.rules.periodical_numbers import unknown_numbers

LEAST = 2  # 이보다 적으면 칸을 찍지 않는다
IMPLICATIONS = "시사점"
IMPLIED_NOTE = "색칠한 부분은 공개 자료를 바탕으로 한 편집자의 해석이다."
SIDES = {"world": "해외 최신 논문", "home": "국내 연구"}
_LABELS = {
    ("home", "paper"): "국내 논문",
    ("home", "project"): "국가 과제",
    ("world", "patent"): "해외 특허",
}
_STATUS = {"opened": "공개", "registered": "등록"}
_MONTHS = {"world": 6, "home": 12}  # 논문·특허. 국가 과제는 끝난 지 24달까지

ONE_SOURCE = "연구 한 건의 글에는 그 자료를 출처로 답니다. 함께 다는 것도 연구 자료여야 합니다."
TWICE = "이미 다른 자리에 실은 연구입니다."
CLAIMS = {
    "patent": (
        re.compile(r"등록[된한됐했]|등록되었|등록을 마"),
        "공개된 특허를 등록된 것처럼 적을 수 없습니다.",
    ),
    "project": (re.compile(r"완료|마쳤|마친|끝났|끝낸"),
                "아직 끝나지 않은 과제를 끝난 것처럼 적을 수 없습니다."),
}  # fmt: skip
IN_USE = "특허의 기술을 현장에서 쓰고 있는 것처럼 적을 수 없습니다."
_IN_USE = re.compile(
    r"실용화|상용화|현장에서 (?:쓰|사용|운영)|도입(?:됐|했|되었|하였)|운영 중|쓰이고 있"
)
UNDER_WAY = "연구기간이 끝난 과제를 진행 중인 것처럼 적을 수 없습니다."
_UNDER_WAY = re.compile(
    r"진행 중|(?:하고|되고|추진하고|개발하고) 있(?:다|는|으며)|(?:할|될) (?:예정|계획)"
)
NO_RESULT = "과제 요약에 결과가 없습니다. 한 일이 아니라 목표로 적어 주십시오."
_RESULT = re.compile(
    r"(?:개발|구축|확보|제작|검증|입증|확인|달성|도출|정립|완성|제시|마련|향상|개선|단축|절감)"
    r"(?:을|를)?\s?(?:했|하였|됐|되었|함(?![가-힣])|완료)"
)
METHODS = {
    "수식 계산": re.compile("수식 계산"),
    "최적화 계산": re.compile("최적화"),
    "모의실험": re.compile("모의|시뮬레이션"),
    "실험실 시험": re.compile("실험실|실내 (?:시험|실험)"),
    "현장 시험": re.compile("현장 ?(?:시험|실험)|실차 ?시험"),
}
OTHER_METHOD = "초록에서 확인한 연구 방법({known})과 다르게 적었습니다."
NO_BASIS = "연구 방법은 초록에 그대로 있는 구절을 근거로 정해 주십시오. 알 수 없으면 비워 두십시오."
COUNTED = "특허나 보고서의 건수는 적지 않습니다. 내용을 적어 주십시오."
_COUNTED = re.compile(r"(?:특허|보고서|논문)[^.\d]{0,8}\d[\d,]*\s*(?:건|편)")
OPINION = "평가나 의견은 적지 않습니다. 자료에 있는 내용만 적어 주십시오."
_OPINION = re.compile(
    r"우리 연구원|(?:해|되어|돼|하여)야\s*(?:한다|할 것)|획기적|주목할|바람직|시사한다|기대된다"
)
DUTY = (
    "우리 연구원이 할 일이나 과제 이름은 적지 않습니다. 이 호의 사실이 뜻하는 바만 적어 주십시오."
)
_DUTY = re.compile(r"우리 연구원|연구[원처소][^.]{0,40}야\s*한다|할 일\s*[:은]|쓰임\s*[:은]|과제명")
_ONE_TWO = re.compile(r"(?:한|두|세) 가지|한곳")  # 위의 사실을 묶어 부르는 말
NEW_NUMBER = "해석의 수는 위의 사실에 적힌 것만 쓸 수 있습니다: {found}"
LONE = "제목, 사실, 해석이 모두 있어야 합니다."


# ── 연구 칸 ──────────────────────────────────────────────
def heading(kind: str, research: Research) -> str:
    if kind == "weekly":
        return "이번 주 새 연구"
    return "세계와 국내의 연구" + (f": {research.topic}" if research.topic else "")


def shown(research: Research | None) -> list[StudyEntry]:
    """찍는 것 — 두 건보다 적으면 칸을 통째로 뺀다."""
    rows = [e for e in research.entries if e.title.text and e.body] if research else []
    return rows if len(rows) >= LEAST else []


def boxes(content: Content) -> Iterator[tuple[str, Research]]:
    """(자리, 연구 칸) — 주간은 핵심 기사에도 있다."""
    if isinstance(content, WeeklyContent) and content.lead.research:
        yield "lead.research", content.lead.research
    for p in content.field_pages:
        if p.research:
            yield f"fields.{p.field}.research", p.research


def said_study(item: NewsItem) -> SheetStudy:
    """기관과 날짜 줄. 과제는 연구기간을 적는다 — 공개일이 아니다."""
    study = item.study
    if study is None:
        return SheetStudy(side="world")
    if study.kind == "project":
        when = "~".join(_month(d) for d in (study.started, study.ended) if d)
        if study.started and not study.ended:
            when += "~"
    else:
        when = _day(item)
        when += "년" if when.isdigit() else ""
        if study.kind == "patent":
            when += f" {_STATUS[study.status]}"
    label = kind_label(study)
    line = " · ".join(x for x in (study.org, when) if x)
    return SheetStudy(side=study.side, label=label, line=line)


def kind_label(study: Study) -> str:
    """ "국내 논문"·"등록 특허". 해외 논문은 칸의 머리글이 말하므로 빈칸."""
    if (study.side, study.kind) == ("home", "patent"):
        return f"{_STATUS[study.status]} 특허"
    return _LABELS.get((study.side, study.kind), "")


def dated(study: Study | None, published: SourceDate) -> SourceDate:
    """나온 날. 특허는 그 상태의 날짜다."""
    if study and (day := study.status_day):
        return SourceDate(raw=day.isoformat(), value=day, precision="day")
    return published


def _day(item: NewsItem) -> str:
    found = dated(item.study, item.published)
    if item.study and found.value and found.precision == "year":
        return str(found.value.year)  # 학위논문은 해만 알 때가 있다
    return periods.date_label(found)


def _month(day: date) -> str:
    return f"{day.year}. {day.month}."


def _back(day: date, months: int) -> date:
    """몇 달 앞의 같은 날. 그 달에 없는 날이면 그 달의 끝."""
    at = day.year * 12 + day.month - 1 - months
    return periods.day_in_month(at // 12, at % 12 + 1, day.day)


def since(period: Period) -> dict[str, date]:
    """월간에서 논문·특허를 찾을 첫날 — 나라 안팎마다."""
    return {side: _back(period.end, months) for side, months in _MONTHS.items()}


def too_old(study: Study, published: SourceDate, period: Period) -> str:
    """이 호에 실을 수 없는 까닭. 실을 수 있으면 빈칸."""
    published = dated(study, published)
    if period.kind == "weekly":
        if study.kind != "project" and periods.within(published, period):
            return ""
        return "주간에는 그 주에 나온 논문과 특허만 실을 수 있습니다."
    if study.kind == "project":
        recent = study.ended is None or study.ended >= _back(period.end, 24)
        if study.started and study.started <= period.end and recent:
            return ""
        return "진행 중이거나 끝난 지 2년이 넘지 않은 과제만 실을 수 있습니다."
    span = _MONTHS[study.side]
    if (
        published.value
        and published.value <= period.end
        and periods.latest(published) >= _back(period.end, span)
    ):
        return ""
    return f"나온 지 {span}달이 넘지 않은 자료만 실을 수 있습니다."


def misfits(content: Content, issue: Issue) -> Iterator[tuple[str, str]]:
    """저장할 수 없는 글 — (자리, 까닭)."""
    items = {i.id: i for i in issue.studies}
    seen: set[str] = set()
    for slot, box in boxes(content):
        for e in box.entries:
            at, said = f"{slot}.{e.id}", [s for s in (e.title, *e.body) if s.text]
            if not said:
                continue
            item = items.get(e.item)
            study = item.study if item else None
            if item is None or study is None or not all(
                e.item in s.sources and all(i in items for i in s.sources) for s in said
            ):  # fmt: skip
                yield at, ONE_SOURCE
                continue
            if item.id in seen:
                yield at, TWICE
            seen.add(item.id)
            for why in claims(study, " ".join(s.text for s in said), issue.period.end):
                yield at, why
    if isinstance(content, MonthlyContent) and content.implications:
        own = content.implications
        every = [f.text.text for r in own.rows for f in r.facts]
        rows = [("implications", f"{own.lead} {own.point}", every)]
        rows += [
            (f"implications.{r.id}", f"{r.title} {r.reading}", [f.text.text for f in r.facts])
            for r in own.rows
        ]
        for at, text, facts in rows:
            if _DUTY.search(text):
                yield at, DUTY
            if wrong := unknown_numbers(without_grouping(text), facts, ()):
                yield at, NEW_NUMBER.format(found=", ".join(wrong))


def preaches(text: str) -> bool:
    """할 일·과제·평가를 말하는가 — AI 의 시사점 후보에 쓴다. 사람의 글은 `_DUTY` 만 막는다."""
    return bool(_DUTY.search(text) or _OPINION.search(text))


def without_grouping(text: str) -> str:
    return _ONE_TWO.sub("", text)


def claims(study: Study, text: str, upto: date) -> Iterator[str]:
    """그 자료의 서지와 어긋나는 말."""
    word, why = CLAIMS.get(study.kind, (None, ""))
    over = study.kind == "project" and study.ended is not None and study.ended <= upto
    if word and not over and study.status != "registered" and word.search(text):
        yield why
    if study.kind == "patent" and _IN_USE.search(text):
        yield IN_USE
    if over and _UNDER_WAY.search(text):
        yield UNDER_WAY
    if study.kind == "project" and not study.results and _RESULT.search(text):
        yield NO_RESULT
    if study.kind == "paper":
        told = [name for name, words in METHODS.items() if words.search(text)]
        if any(name != study.method for name in told):
            yield OTHER_METHOD.format(known=study.method or "알 수 없음")
    if _COUNTED.search(text):
        yield COUNTED
    if _OPINION.search(text):
        yield OPINION


def has_results(summary: str) -> bool:
    """과제 요약에 결과가 적혀 있는가 — `Study.results` 를 정할 때."""
    return _RESULT.search(summary) is not None


def unfounded(study: Study, abstract: str) -> bool:
    """연구 방법의 근거가 초록에 없다."""
    basis = _flat(study.method_basis)
    return bool(study.method or basis) and not (study.method and basis and basis in _flat(abstract))


def _flat(text: str) -> str:
    return " ".join(text.split()).casefold()


def problems(content: Content) -> Iterator[tuple[str, str]]:
    """확정을 막는 것."""
    if isinstance(content, MonthlyContent) and content.implications:
        for r in content.implications.rows:
            if not (r.title and r.reading and r.facts and all(f.text.text for f in r.facts)):
                yield f"implications.{r.id}", LONE


def advice(content: Content, issue: Issue) -> list[str]:
    """막지 않고 알리는 것."""
    items = {i.id: i.study for i in issue.studies}
    out = []
    have = dict(boxes(content))
    slots = {f"fields.{p.field}.research": p.label or p.field for p in content.field_pages}
    if isinstance(content, WeeklyContent):
        slots = {"lead.research": "핵심 기사", **slots}
    drawn = {f"fields.{p.field}.research" for p in content.field_pages if p.infographic}
    for slot, name in slots.items():
        if slot in drawn:
            continue
        box = have.get(slot)
        rows = shown(box)
        if not rows:
            why = "두 건보다 적어 찍지 않습니다" if box and box.entries else "없습니다"
            out.append(f"{name}: 연구 칸이 {why}. 맞는 자료가 없으면 그대로 두십시오.")
            continue
        found = (items.get(e.item) for e in rows)
        home = [s.kind for s in found if s and s.side == "home"]
        if content.kind == "monthly" and len(home) > 1 and len(set(home)) == 1:
            out.append(f"{name}: 국내 연구가 모두 같은 종류입니다. 서로 다른 종류로 골라 주십시오.")
    return out


def taken(issues: Iterable[Issue]) -> dict[str, str]:
    """다른 호에 실은 연구의 번호 → 그 호."""
    out: dict[str, str] = {}
    for issue in issues:
        if issue.content is None:
            continue
        used = {e.item for _, box in boxes(issue.content) for e in box.entries}
        out |= {key(i.study): issue.id for i in issue.studies if i.study and i.id in used}
    return out


def key(study: Study) -> str:
    """겹침을 보는 번호 — DOI 는 앞의 주소를 떼고 견준다."""
    return re.sub(r"^https?://(?:dx\.)?doi\.org/", "", study.number.strip().lower())


# ── 시사점 ───────────────────────────────────────────────
def cited(row: Implication) -> list[str]:
    return list(dict.fromkeys(i for f in row.facts for i in f.text.sources))


def every_cited(own: Implications) -> list[str]:
    return list(dict.fromkeys(i for r in own.rows for i in cited(r)))


# ── 출처 ─────────────────────────────────────────────────
def foot_line(item: NewsItem, named: bool = True) -> str:
    """쪽 아래의 한 줄. `named` 가 거짓이면(출처가 많은 쪽) 짧은 제목을 뺀다."""
    study, day = item.study, _day(item)
    if study is None:
        parts = (item.outlet, item.short_title if named else "", day)
    elif study.kind == "paper":
        parts = (f"{item.outlet} {study.issue}".strip(), day)
    elif study.kind == "patent":
        parts = (f"{_STATUS[study.status]}특허 {study.number}", day)
    else:
        parts = ("NTIS", f"과제번호 {study.number}", item.short_title)
    return ", ".join(p for p in parts if p)


def source_line(item: NewsItem) -> str:
    """마지막 쪽의 온 줄 — 원래 제목까지."""
    study, day, title = item.study, _day(item), unnamed(item.title)
    parts = (item.outlet, title, day)
    if study and study.kind == "paper":
        parts = (f"{item.outlet} {study.issue}".strip(), title, day)
    elif study and study.kind == "patent":
        parts = (f"{_STATUS[study.status]}특허 {study.number}", title, day)
    elif study:
        parts = ("NTIS", f"과제번호 {study.number}", title)
    return ", ".join(p for p in parts if p)


def feet(
    on: Mapping[int, Collection[str]],
    items: Mapping[str, NewsItem],
    numbers: Mapping[str, int],
    most_named: int,
) -> dict[int, list[SheetFoot]]:
    """쪽 → 그 쪽의 글이 단 출처, 번호 차례로."""
    out = {}
    for page, found in on.items():
        ids = sorted((i for i in found if i in numbers), key=lambda i: numbers[i])
        if ids:
            named = len(ids) <= most_named
            out[page] = [SheetFoot(number=numbers[i], text=foot_line(items[i], named)) for i in ids]
    return out
