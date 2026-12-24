"""유사과제 연구비 참고 규칙 (ADR 0118) — 순수 함수. 유사과제 판정·차단에는 쓰지 않는다.

1. `pick_rows`: ② 유사과제 표의 행 가운데 볼 것 — [유사함]으로 본 행과, 나머지 행(접힌 행과
   제안자가 직접 [관련 없음]으로 고른 행은 뺀다).
2. `build_reference`: 사내 자료(own 티어의 사내 과제 목록·공시 요약문)의 `raw.budget_krw`(원)만.
   - 쓰는 값 = 정수이고 하한 이상 상한 이하. 0·음수·범위 밖은 통계에서 빼고 적힌 금액과 "연구비 값
     확인 필요"를, 글자·모양이 다른 값은 "읽을 수 없는 값"을 보인다. 값이 없으면 건수만 알린다.
   - 같은 과제는 한 번: 제목이 같거나 연도·차수만 다른 것(`series.group_key`)을 한 과제로 묶고,
     대표 값은 **가장 최근 연도**의 값, 같은 판이 두 자료에 있으면 **사내 과제 목록** 값이 먼저다
     (공시 요약문은 글에서 읽어 더한 값이라 덜 믿는다). 연도 = 연구기간 → 제목의 연도 → 발행
     연도이고, 목록 값이 있으면 발행 연도뿐인 요약문은 앞서지 못한다. 다른 값은 함께 보인다.
   - [유사함] 과제의 쓰는 값이 3건 미만이면 표에 나온 나머지 사내 과제까지 넓힌다(구분해 표시).
   - 통계(최소·최대·중간값)는 쓰는 값이 3건 이상일 때만. 평균은 내지 않는다.
3. `view`: 화면 문구. 문서 번호는 내보내지 않는다. 금액 칸을 채우는 값이 아니라 참고다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from pydantic import ValidationError

from rra.domain.models import Document, OverlapAlert
from rra.domain.models.budget_reference import (
    BudgetReference,
    ReferenceItem,
    ReferenceStats,
    ReferenceValue,
    ValueState,
)
from rra.domain.rules.overlap import STATUS_LABELS
from rra.domain.rules.precheck_levels import folded
from rra.domain.rules.series import display_title, group_key, title_year
from rra.domain.rules.similar_choice import title_key

META_KEY = "budget_reference"  # 문서 meta 의 칸 — 공유받은 사람에게 나가지 않는 자리
MIN_FOR_RANGE = 3  # 이보다 적으면 범위·중간값을 내지 않는다 (소유자 요구)
MAX_ITEMS = 30
MAX_OTHERS = 10
MAX_TITLE = 200
MAX_TEXT = 60
KIND_LABELS: dict[str, str] = {"own": "사내 과제 목록", "alio": "공시 요약문"}
_KIND_ORDER = {"own": 0, "alio": 1}

SIMILAR_LABEL = "유사함"
TABLE_LABEL = "표에 나온 사내 과제"
CHECK_LABEL = "연구비 값 확인 필요"
UNREADABLE_LABEL = "읽을 수 없는 값"
MAX_SHOWN_KRW = 10**18  # 이보다 큰 수는 금액으로 보이지 않는다
TOO_FEW = "참고할 과제가 3건보다 적어 범위를 내지 않습니다."
NONE_FOUND = "연구비 값이 있는 유사 과제가 없습니다."
NO_ROWS = "유사과제 확인에서 비슷한 과제를 찾지 못했습니다."
CAUTIONS = (
    "참고 자료입니다 — 금액을 정해 주는 것이 아니며, 아래 금액 칸은 채우지 않습니다.",
    "과제마다 연구기간과 연도가 달라 그대로 견줄 수 없습니다.",
)
FAILED = "유사과제를 확인하지 못했습니다. 잠시 뒤 다시 찾아 주십시오."
NO_REQUEST = "제안서 입력을 읽지 못해 유사과제를 찾지 못했습니다."


@dataclass(frozen=True)
class PickedRow:
    """유사과제 표의 행 하나 — 볼 문서 번호(대표 먼저, 연작·같은 제목으로 묶인 것 다음)."""

    doc_ids: tuple[str, ...]
    similar: bool


@dataclass(frozen=True)
class SourceRow:
    """행 하나에서 읽은 문서들."""

    docs: tuple[Document, ...]
    similar: bool
    unread: int = 0  # 상한을 넘어 읽지 않은 문서 (연작으로 묶인 판)


# ── 어느 행을 보는가 ────────────────────────────────────────
def _user_rejected(
    alert: OverlapAlert, choices: Mapping[str, str], sources: Mapping[str, str]
) -> bool:
    """제안자가 직접 [관련 없음]으로 골랐는가 — 화면이 미리 고른 값(ai_prefill)은 아니다."""
    for i in (alert.doc_id, *alert.merged_ids):
        if i in choices:
            return choices[i] == "unrelated" and sources.get(i, "user") == "user"
    return False


def pick_rows(
    alerts: Sequence[OverlapAlert],
    similar_ids: Collection[str],
    choices: Mapping[str, str],
    sources: Mapping[str, str],
) -> list[PickedRow]:
    """표의 순서 그대로. similar_ids = [유사함]으로 본 행의 대표 번호(`similar_rows`)."""
    out: list[PickedRow] = []
    for a in alerts:
        similar = a.doc_id in similar_ids
        if not similar and (folded(a) or _user_rejected(a, choices, sources)):
            continue
        out.append(PickedRow(tuple(dict.fromkeys([a.doc_id, *a.merged_ids])), similar))
    return out


# ── 값 ──────────────────────────────────────────────────────
def thousand(won: int) -> int:
    """원 → 천원 (천원 미만 버림)."""
    return won // 1000


def usable(value: Any, *, min_krw: int, max_krw: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and min_krw <= value <= max_krw


def _raw_year(value: Any) -> int | None:
    try:
        return date.fromisoformat(value).year if isinstance(value, str) else None
    except ValueError:
        return None


# 연도 범위 — "2025~2045", "(2026-55)", "2025년부터 2045년": 대개 예측·계획 기간이다
_YEAR_RANGE = re.compile(
    r"(?:19|20)\d{2}\s*년?\s*(?:[~∼～〜∽\-–—]|부터|에서)\s*[’'‘]?(?:(?:19|20)\d{2}|\d{2})(?!\d)\s*년?"
)


def _title_year(doc: Document, this_year: int) -> int | None:
    """제목에 적힌 연구 연도. 연도 범위는 보지 않고, 발행 연도(없으면 찾은 해)보다 뒤인 연도도 쓰지
    않는다 — "2045년 수요 예측"·"2050 탄소중립"의 연도는 연구한 해가 아니다."""
    year = title_year(_YEAR_RANGE.sub(" ", doc.title))
    latest = doc.pub_date.year if doc.pub_date else this_year
    return year if year is not None and year <= latest else None


def _known_year(doc: Document, this_year: int) -> int | None:
    """연구기간 끝 → 시작 → 제목의 연구 연도. 없으면 None."""
    if doc.project_period:
        return doc.project_period[1].year
    found = _raw_year(doc.raw.get("end")) or _raw_year(doc.raw.get("start"))
    return found or _title_year(doc, this_year)


def year_of(doc: Document, this_year: int) -> int | None:
    """연구기간 끝 → 시작 → 제목의 연구 연도 → 발행 연도 → 모름. 발행 연도가 맨 뒤인 까닭: 요약문은
    연구가 끝난 다음 해에도 나온다."""
    return _known_year(doc, this_year) or (doc.pub_date.year if doc.pub_date else None)


def _short(text: Any, limit: int) -> str:
    line = " ".join(text.split()) if isinstance(text, str) else ""
    return line if len(line) <= limit else line[: limit - 1] + "…"


@dataclass(frozen=True)
class _Value:
    doc: Document
    raw: Any
    state: ValueState
    year: int | None
    recent: int  # 견주는 연도 (모르면 0)
    published_only: bool  # 발행 연도밖에 모르는 공시 요약문

    @property
    def ok(self) -> bool:
        return self.state == "ok"

    def dump(self) -> ReferenceValue:
        d = self.doc
        status = d.raw.get("status")
        return ReferenceValue(
            doc_id=d.doc_id,
            title=_short(display_title(d.title), MAX_TITLE),
            year=self.year,
            kind=KIND_LABELS[d.source],
            amount=thousand(self.raw) if self.ok else None,
            checked_krw=self.raw if self.state == "check" else None,
            budget_text=_short(d.raw.get("budget_text"), MAX_TEXT),
            status=STATUS_LABELS.get(status, "") if isinstance(status, str) else "",
            state=self.state,
        )


def _state(value: Any, min_krw: int, max_krw: int) -> ValueState:
    if usable(value, min_krw=min_krw, max_krw=max_krw):
        return "ok"
    number = isinstance(value, int) and not isinstance(value, bool)
    return "check" if number and abs(value) <= MAX_SHOWN_KRW else "unreadable"


_STATE_ORDER: dict[ValueState, int] = {"ok": 0, "check": 1, "unreadable": 2}


@dataclass
class _Project:
    """같은 과제 하나 (제목이 같거나 연도·차수만 다른 것)."""

    similar: bool = False
    docs: dict[str, Document] = field(default_factory=dict)
    unread: int = 0

    def values(self, min_krw: int, max_krw: int, this_year: int) -> list[_Value]:
        """좋은 것 먼저 — 쓸 수 있는 값, 최근 연도, 사내 과제 목록. 값이 없는 문서는 뺀다.

        같은 판(제목이 같다)에 목록 문서가 있으면 요약문의 연도는 그 문서의 것으로 맞춘다 — 목록이
        없는 판은 문서마다 자기 연도. 쓸 수 있는 목록 값이 하나라도 있으면 발행 연도밖에 모르는
        요약문은 그 뒤로 간다."""
        listed = {
            _edition(d): year
            for d in self.docs.values()
            if d.source == "own" and (year := year_of(d, this_year)) is not None
        }
        found: list[_Value] = []
        for d in self.docs.values():
            raw = d.raw.get("budget_krw")
            if raw is None or raw == "":
                continue
            year = year_of(d, this_year)
            published_only = (
                d.source != "own"
                and _edition(d) not in listed
                and _known_year(d, this_year) is None
            )
            state = _state(raw, min_krw, max_krw)
            recent = listed.get(_edition(d)) or year or 0
            found.append(_Value(d, raw, state, year, recent, published_only))
        has_list = any(v.ok and v.doc.source == "own" for v in found)
        return sorted(
            found,
            key=lambda v: (
                _STATE_ORDER[v.state],
                has_list and v.published_only,
                -v.recent,
                _KIND_ORDER[v.doc.source],
            ),
        )


def _edition(doc: Document) -> str:
    return title_key(display_title(doc.title)) or doc.doc_id


def _projects(rows: Sequence[SourceRow], is_own: Callable[[Document], bool]) -> list[_Project]:
    """행 → 과제. 사내 자료가 아닌 문서는 뺀다. 같은 과제는 처음 나온 자리에 한 번만."""
    order: dict[str, _Project] = {}
    for row in rows:
        touched: _Project | None = None
        for doc in row.docs:
            if doc.source not in KIND_LABELS or not is_own(doc):
                continue
            project = order.setdefault(group_key(doc.title) or f"d:{doc.doc_id}", _Project())
            project.docs.setdefault(doc.doc_id, doc)
            project.similar = project.similar or row.similar
            touched = project
        if touched is not None:
            touched.unread += row.unread
    return list(order.values())


def median_krw(values: Sequence[int]) -> int:
    """중간값(원) — 짝수면 가운데 둘의 평균(원 미만 버림)."""
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) // 2


def stats_of(values: Sequence[int]) -> ReferenceStats | None:
    """쓰는 값(원)들의 통계(천원) — 3건 미만이면 None."""
    if len(values) < MIN_FOR_RANGE:
        return None
    return ReferenceStats(
        count=len(values),
        min=thousand(min(values)),
        max=thousand(max(values)),
        median=thousand(median_krw(values)),
    )


def build_reference(
    rows: Sequence[SourceRow],
    *,
    is_own: Callable[[Document], bool],
    min_krw: int,
    max_krw: int,
    found_at: str,
    any_rows: bool = True,
    chosen_unread: int = 0,
) -> BudgetReference:
    """읽은 행 → 참고 결과. found_at 은 ISO 시각(찾은 해가 제목 연도의 끝이다). any_rows=False 면
    유사과제 표가 비어 있었다."""
    this_year = int(found_at[:4])
    found = [(p, p.values(min_krw, max_krw, this_year)) for p in _projects(rows, is_own)]
    similar_ok = sum(1 for p, v in found if p.similar and v and v[0].ok)
    has_others = any(not p.similar for p, _ in found)
    widened = similar_ok < MIN_FOR_RANGE and has_others
    shown = [(p, v) for p, v in found if p.similar or widened]
    listed = [(p, v) for p, v in shown if v]
    used = [(p, v[0].raw) for p, v in listed if v[0].ok]
    items: list[ReferenceItem] = []
    for project, values in listed[:MAX_ITEMS]:
        best = values[0]
        others = [v for v in values[1:] if not _same_value(v, best)]
        items.append(
            ReferenceItem(
                **best.dump().model_dump(),
                similar=project.similar,
                others=[v.dump() for v in others[:MAX_OTHERS]],
                others_hidden=max(0, len(others) - MAX_OTHERS) + project.unread,
            )
        )
    return BudgetReference(
        found_at=found_at,
        status="found" if any_rows else "no_rows",
        items=items,
        stats=stats_of([won for _, won in used]),
        similar_used=sum(1 for p, _ in used if p.similar),
        table_used=sum(1 for p, _ in used if not p.similar),
        widened=widened,
        excluded=sum(1 for _, v in listed if v[0].state == "check"),
        unreadable=sum(1 for _, v in listed if v[0].state == "unreadable"),
        partly_checked=sum(1 for _, v in listed if v[0].ok and any(not o.ok for o in v)),
        items_hidden=max(0, len(listed) - MAX_ITEMS),
        chosen_unread=chosen_unread,
        without_value=len(shown) - len(listed),
        min_krw=min_krw,
        max_krw=max_krw,
    )


def _same_value(value: _Value, best: _Value) -> bool:
    """같은 판의 두 자료에 같은 금액이 적혀 있다 — 한 번만 보인다."""
    return value.ok and value.raw == best.raw and _edition(value.doc) == _edition(best.doc)


# ── 화면 ────────────────────────────────────────────────────
def read_reference(meta: Mapping[str, Any] | None) -> BudgetReference | None:
    """저장된 `meta.budget_reference` — 없거나 꼴이 맞지 않으면 None."""
    raw = meta.get(META_KEY) if isinstance(meta, Mapping) else None
    if not isinstance(raw, Mapping):
        return None
    try:
        return BudgetReference.model_validate(raw)
    except ValidationError:
        return None


def _amount_text(value: ReferenceValue) -> str:
    if value.state == "ok" and value.amount is not None:
        return f"{value.amount:,}천원"
    if value.state == "check" and value.checked_krw is not None:
        won = value.checked_krw
        # 천원으로 떨어지지 않는 값은 원으로 — 버리면 "0천원"처럼 다른 값으로 보인다
        written = f"{won // 1000:,}천원" if won % 1000 == 0 else f"{won:,}원"
        return f"{written} — {CHECK_LABEL}"
    return UNREADABLE_LABEL


def _value_view(value: ReferenceValue) -> dict[str, Any]:
    ok = value.state == "ok" and value.amount is not None
    return {
        "title": value.title,
        "year": value.year,
        "kind": value.kind,
        "amount": value.amount if ok else None,
        "amount_text": _amount_text(value),
        "budget_text": value.budget_text,
        "status": value.status,
        "check": not ok,
    }


def _subject(ref: BudgetReference) -> str:
    """통계가 무엇의 연구비인지 — 유사하다고 고르지 않은 과제가 섞이면 제목 줄에서 밝힌다."""
    if not ref.table_used:
        return f"유사 과제 {ref.similar_used}건"
    table = f"표에 나온 사내 과제 {ref.table_used}건"
    return f"유사하다고 고른 과제 {ref.similar_used}건과 {table}" if ref.similar_used else table


def _notes(ref: BudgetReference) -> list[str]:
    notes: list[str] = []
    used = ref.similar_used + ref.table_used
    if used and ref.widened:
        notes.append(
            f"유사하다고 고른 과제 {ref.similar_used}건 + 표에 나온 사내 과제 {ref.table_used}건 "
            "— 유사하다고 고른 과제가 3건보다 적어 유사과제 표의 나머지 사내 과제까지 넓혔습니다."
        )
    elif used:
        notes.append(f"유사하다고 고른 과제 {ref.similar_used}건입니다.")
    if ref.excluded:
        notes.append(
            f"값이 지나치게 작거나 커서 뺀 과제 {ref.excluded}건 — "
            f"{thousand(ref.min_krw):,}천원보다 작거나 {thousand(ref.max_krw):,}천원보다 큰 값은 "
            "단위를 잘못 읽었을 수 있어 쓰지 않습니다. 맞는 값인지 직접 확인해 주십시오."
        )
    if ref.unreadable:
        notes.append(f"적힌 연구비를 숫자로 읽을 수 없어 뺀 과제 {ref.unreadable}건")
    if ref.partly_checked:
        notes.append(
            f"다른 연도·자료의 값은 확인이 필요한 과제 {ref.partly_checked}건 — "
            "쓸 수 있는 값만 넣었습니다."
        )
    if ref.without_value:
        notes.append(f"연구비가 적혀 있지 않아 뺀 과제 {ref.without_value}건")
    if ref.items_hidden:
        notes.append(f"과제가 많아 {len(ref.items)}건만 보입니다(외 {ref.items_hidden}건).")
    if ref.chosen_unread:
        notes.append(
            f"유사하다고 고른 과제가 많아 일부는 읽지 않았습니다(외 {ref.chosen_unread}건)."
        )
    return notes


def view(ref: BudgetReference | None) -> dict[str, Any] | None:
    """화면 응답 — 문구는 여기서 만들고 문서 번호는 싣지 않는다."""
    if ref is None:
        return None
    if ref.stats is not None:
        s = ref.stats
        headline = (
            f"{_subject(ref)}의 연구비: 최소 {s.min:,} ~ 최대 {s.max:,}천원, "
            f"중간값 {s.median:,}천원"
        )
    elif ref.status == "no_rows":
        headline = NO_ROWS
    else:
        headline = TOO_FEW if ref.similar_used + ref.table_used else NONE_FOUND
    return {
        "found_at": ref.found_at,
        "headline": headline,
        "stats": ref.stats.model_dump() if ref.stats is not None else None,
        "notes": _notes(ref),
        "cautions": list(CAUTIONS),
        "items": [
            {
                **_value_view(i),
                "similar": i.similar,
                "similar_label": SIMILAR_LABEL if i.similar else TABLE_LABEL,
                "others": [_value_view(o) for o in i.others],
                "others_hidden": i.others_hidden,
            }
            for i in ref.items
        ],
    }
