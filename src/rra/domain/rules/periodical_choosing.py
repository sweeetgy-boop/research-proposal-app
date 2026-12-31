"""연구 칸에 실을 자료 고르기 (ADR 0150) — 앱은 차례와 까닭만 내고 고르는 것은 담당자다. 순수 함수.

관련성은 같은 기술이나 그 소식 기술의 핵심 장치를 다루는가로 본다. 같은 과제에서 나왔는지는 따지지
않는다. 판정하지 못한 후보도 버리지 않고 까닭과 함께 보인다.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass

from rra.domain.models.periodical import NewsItem, Period, SourceDate, Study
from rra.domain.rules import periodical_period as periods
from rra.domain.rules import periodical_research as research

NO_WHY = "대표 소식과 같은 기술인 까닭을 적지 않아 저절로 싣지 않습니다."
OTHER = "대표 소식과 다른 기술입니다: {why}"
NO_BASIS = "핵심 장치라는 근거 없음"
UNREAD = "초록이나 요약을 읽지 못했습니다."


@dataclass(frozen=True)
class Offer:
    """담당자에게 보이는 후보 한 줄."""

    item: NewsItem
    study: Study
    usable: bool  # 저절로 실을 수 있는가 — 담당자는 아닌 것도 고를 수 있다
    notes: tuple[str, ...] = ()


def _day(item: NewsItem) -> SourceDate:
    return research.dated(item.study, item.published)


def offers(
    found: Sequence[NewsItem],
    period: Period,
    taken: Collection[str] = (),
    orgs: Collection[str] = (),
) -> list[Offer]:
    """후보 모두를 고를 차례로. `taken` 은 다른 자리에 실은 번호, `orgs` 는 이미 고른 기관.

    관련성이 비슷하면 그 기간에 나온 것 → 결과가 분명한 것 → 다른 기관의 것이 먼저다."""
    rows = [_offer(i, i.study, period, taken) for i in found if i.study]

    def rank(o: Offer) -> tuple:
        study = o.study
        fit = study.fit
        return (
            not o.usable,
            not (fit and fit.same),
            study.kind == "project" or not periods.within(_day(o.item), period),
            not (fit and fit.clear),
            bool(study.org) and study.org in orgs,
        )

    return sorted(rows, key=rank)


def _offer(item: NewsItem, study: Study, period: Period, taken: Collection[str]) -> Offer:
    stops, notes = [], []
    fit = study.fit
    if fit is None or not fit.why:
        stops.append(NO_WHY)
    elif not fit.same:
        stops.append(OTHER.format(why=fit.why))
    if fit and fit.device and not (fit.device.title and fit.device.link and fit.device.quote):
        notes.append(NO_BASIS)
    if old := research.too_old(study, item.published, period):
        stops.append(old)
    if research.key(study) in taken:
        stops.append(research.TWICE)
    if not item.summary:
        stops.append(UNREAD)
    return Offer(item, study, not stops, (*stops, *notes))


def automatic(rows: Sequence[Offer], most: int) -> list[NewsItem]:
    """저절로 실을 것 — 종류와 기관이 겹치지 않는 것을 먼저. 모자라도 채우지 않는다."""
    left = [r for r in rows if r.usable]
    out: list[Offer] = []
    while left and len(out) < most:
        kinds = {r.study.kind for r in out if r.study.side == "home"}
        orgs = {r.study.org for r in out}
        best = min(left, key=lambda r: (r.study.kind in kinds, r.study.org in orgs))
        out.append(best)
        left.remove(best)
    return [r.item for r in out]
