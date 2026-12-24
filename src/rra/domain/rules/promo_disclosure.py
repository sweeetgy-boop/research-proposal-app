"""원문공개 확인 채우기 — 알리오 자료로 맞추기 (ADR 0107). 순수 함수만(I/O 없음).

원문공개 칸이 없는 공시 요약문을 앱에 이미 들어온 알리오 자료(알리오 요약 inbox 로 적재된 문서·공시
목록 CSV 행)의 공개 여부와 맞춘다. **확실히 맞는 것만** 채운다:

1. 과제명 — 공백·문장부호·전각/반각·대소문자만 정규화한 **완전 일치**(`title_key`). 괄호 속 부제·
   "연구" 같은 꼬리말은 지우지 않는다(지우면 다른 과제가 같아진다). 숫자와 숫자 사이의 기호
   ("1.5단계"·"3-1공구")와 `+`·`#`("C++")는 뜻을 가르므로 남긴다.
2. 연도 — 알리오 항목에 **연구기간 끝 연도**가 있으면 요약문의 연구기간 끝 연도와 같아야 한다.
   알리오 항목에 **공시·발행 연도만** 있으면(공시 목록 행) 그 연도가 요약문 끝 연도이거나 그 다음
   해이고, 그 제목이 요약문 쪽과 알리오 쪽 모두에서 **모든 연도를 통틀어 하나뿐**일 때만 맞춘다
   (연구가 끝난 다음 해에 공시되는 일이 흔해, 같은 제목의 전년도 과제와 섞일 수 있다). 요약문에
   연구기간이 없으면 맞추지 않는다.
3. 양쪽에서 유일 — 제목·연도가 같은 요약문이 둘 이상이거나 알리오 항목이 둘 이상이면 맞추지 않는다.
   연구기간 끝 연도로 맞은 항목이 있어도 같은 제목의 항목 가운데 연도가 확실하지 않은 것(공시
   연도만·연도 없음)이 있으면 맞추지 않는다. 같은 공시를 가리키는 자료(요약 문서와 목록 행의 공시
   번호가 같음)는 하나로 묶고, 묶인 자료의 공개 여부가 엇갈리면 맞추지 않는다.
4. 기관 — 양쪽에 기관 표시가 있는데 겹치지 않으면 다른 기관의 보고서로 보고 후보에서 뺀다.

채우기(`plan_fill`)는 지금 확실히 맞는 것만 반영한다 — 맞는 자료가 없어졌다고 전에 채운 것을
되돌리지 않는다(공시 목록 파일을 바꿔 넣어도 전에 확인한 것이 꺼지지 않게). 지금 자료가 반대라고
확실히 말할 때만 바꾼다. 관리자가 손으로 켜거나 끈 것은 건드리지 않는다. 다시 돌려도 결과가 같다.

처음 상태로 되돌리기 (ADR 0112) — 관리자가 요약문을 켬 목록과 근거 기록에서 지워 처음 상태(기본
제외·출처 없음·잠금 없음)로 돌린다(`reset_step`). 어느 상태에서든 된다. 되돌린 요약문은 알리오
항목과 여전히 맞으므로, 되돌린 기록(doc_id → 날짜, 새 파일)이 있고 **지금도 처음 상태**인 요약문
(`reset_since`)은 채우기가 **관리자가 고른 것만** 채운다(공시 연도 기준 줄과 같은 취급 — 연구기간
끝 연도로 맞아도). 고른 채움이 반영되거나 관리자가 손으로 **켜면** 그 기록은 지운다. 되돌린 요약문을
손으로 **끄는 것은 아무것도 바꾸지 않는다**(이미 꺼져 있다 — 근거 기록을 쓰지 않고 되돌린 기록도
그대로다. '관리자가 끔'으로 남기면 알리오 비공개로 맞을 때 채우기가 고르지 않아도 다시 잠근다).
되돌린다고 켜지는 것은 아니다 — 잠금이 풀려도 기본 제외 그대로다. 되돌린 기록을 읽지 못하는 동안
(`reset_lost`)에는 지금 처음 상태인 요약문을 모두 골라야 채운다(닫힌 쪽으로 실패).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from rra.domain.models import Document
from rra.domain.models.catalog import CatalogEntry
from rra.domain.models.promo_disclosure import (
    AlioItem,
    AlioRef,
    DisclosureEvidence,
    Match,
    OpenState,
)

OWN_DOCS_ORIGIN = "own_docs"
_MADE_ID = re.compile(r"h[0-9a-f]{15}")  # 번호 열이 없는 목록 행에 앱이 붙인 id
SUMMARY_SOURCE = "alio"
CLOSED_WORDS: frozenset[str] = frozenset({"비공개", "원문비공개", "전체비공개"})
OPEN_WORDS: frozenset[str] = frozenset({"공개", "전체공개", "원문공개"})
MAX_BULK = 500  # 한 번에 켜고 끌 수 있는 요약문 수
PREVIEW_ROWS = 200  # 미리보기 목록에 싣는 줄 수(건수는 전부 센다)

LOCKED = "알리오에서 원문 비공개로 확인된 요약문입니다. 공개 확인을 켤 수 없습니다."
NOTE_ALIO_OPEN = "알리오에서 공개 확인"
NOTE_ALIO_CLOSED = "알리오에서 비공개 확인(켤 수 없음)"
NOTE_ADMIN_ON = "관리자가 켬"
NOTE_ADMIN_OFF = "관리자가 끔"
NOTE_ADMIN_OFF_ALIO = "관리자가 끔(알리오에서는 공개)"
NOTE_RESET = "되돌린 적 있음({day}) — 알리오 자료로 채울 때 골라야 채웁니다"
PICK_RESET = "되돌린 적 있음 — 골라야 채웁니다"
PICK_RESET_LOST = "되돌린 기록을 읽지 못함 — 골라야 채웁니다"
KIND_LABELS: dict[str, str] = {"summary": "알리오 요약 자료", "catalog": "알리오 공시 목록"}
STATUS_LABELS: dict[str, str] = {"open": "공개", "closed": "비공개"}
REASON_LABELS: dict[str, str] = {
    "many_summaries": "제목과 연도가 같은 요약문이 둘 이상입니다",
    "many_items": "제목과 연도가 같은 알리오 항목이 둘 이상입니다",
    "conflict": "알리오 자료끼리 공개 여부가 다릅니다",
    "other_years": "제목이 같은 다른 연도의 과제가 있어 어느 것인지 가를 수 없습니다",
}
NO_ALIO = (
    "앱에 들어온 알리오 자료가 없습니다 — 원문 공개 여부 열이 있는 알리오 공시 목록(CSV)을 넣은 뒤 "
    "다시 눌러 주십시오."
)
NO_ALIO_STATUS = (
    "앱에 들어온 알리오 자료 {seen}건에 공개 여부가 적혀 있지 않습니다 — 공개 여부가 적힌 자료를 "
    "넣은 뒤 다시 눌러 주십시오."
)
ALIO_UNREADABLE = "알리오 공시 목록 파일을 읽지 못했습니다. 파일을 확인한 뒤 다시 눌러 주십시오."


# ── 정규화 ────────────────────────────────────────────────
_KEPT_SIGNS = frozenset("+#")  # 글자로 센다 — "C++"·"C#"·"C" 는 다른 제목
_DOT_LIKE = frozenset("·・‧∙•")
# 가운뎃점으로 쓰는 아래아("ㆍ" U+318D)는 NFKC 뒤 한글 자모(글자)가 된다 — 먼저 가운뎃점으로 바꾼다
_MIDDLE_DOTS = str.maketrans({"\u318d": "·", "\u119e": "·", "\uff65": "·"})


def _kept(ch: str) -> bool:
    return ch.isalnum() or ch in _KEPT_SIGNS


def _between_digits(run: str) -> str:
    """숫자와 숫자 사이에 있던 기호 묶음 → 남길 표식. 공백은 버리고(공백뿐이면 `_`), 줄표 종류는
    `-`, 가운뎃점 종류는 `·` 로 맞춘다 — "1.5"·"1-5"·"1 5"·"15" 가 서로 다르게 남는다."""
    out = []
    for ch in run:
        if ch.isspace():
            continue
        if unicodedata.category(ch) == "Pd" or ch in "‐‑‒–—―−":
            ch = "-"
        elif ch in _DOT_LIKE:
            ch = "·"
        if not out or out[-1] != ch:
            out.append(ch)
    return "".join(out) or "_"


def title_key(title: object) -> str:
    """과제명 비교 키 — 전각/반각·호환 문자를 맞추고(NFKC) 대소문자를 없앤 뒤 글자·숫자(와 `+`·
    `#`)만 남긴다(공백·문장부호 차이만 무시). 낱말은 하나도 지우지 않는다. 숫자와 숫자 사이의
    기호는 표식으로 남긴다 — "1.5단계"≠"15단계", "3-1공구"≠"31공구", "1·2호선"≠"12호선"."""
    text = unicodedata.normalize("NFKC", str(title or "").translate(_MIDDLE_DOTS)).casefold()
    out: list[str] = []
    gap = ""
    for ch in text:
        if _kept(ch):
            if gap and out and out[-1].isdigit() and ch.isdigit():
                out.append(_between_digits(gap))
            out.append(ch)
            gap = ""
        else:
            gap += ch
    return "".join(out)


_REASON = re.compile(r"^(?P<word>[^()\[\]]+)[(\[](?P<reason>[^()\[\]]*)[)\]]$")
# 사유에 흔한 말 — "공개"로 세지 않는다
_LAW_NAMES = ("정보공개법", "정보공개에관한법률", "정보공개")
_NOT_PLAIN = ("공개", "아님", "아니", "없음", "해제", "제외", "예외", "일부", "부분")


def read_status(text: object) -> OpenState | None:
    """공개 여부 글 → open/closed. 글 전체가 그 뜻 하나뿐일 때만 읽는다 — "공개"(·"전체공개"·
    "원문공개")는 open, "비공개"(·"원문비공개"·"전체비공개")는 closed(띄어쓰기 무시). 비공개는 뒤에
    괄호로 사유가 붙어도 읽는다("비공개(정보공개법 제9조)") — 사유에 "공개"·"일부"·"아님" 같은 말이
    없을 때만. 그 밖(빈칸·"부분공개"·"비공개 아님"·"공개/비공개"·"공개(일부 비공개)"·모르는 표기)은
    None — 추측하지 않는다."""
    if not isinstance(text, str):
        return None
    flat = "".join(unicodedata.normalize("NFKC", text).split())
    if flat in CLOSED_WORDS:
        return "closed"
    if flat in OPEN_WORDS:
        return "open"
    if (m := _REASON.match(flat)) and m.group("word") in CLOSED_WORDS:
        reason = m.group("reason")
        for law in _LAW_NAMES:
            reason = reason.replace(law, "")
        if not any(word in reason for word in _NOT_PLAIN):
            return "closed"
    return None


def unread_text(text: object) -> bool:
    """공개 여부 글이 있는데 읽히지 않았나 — 빈칸(정보 없음)과 구별한다."""
    return isinstance(text, str) and bool(text.strip()) and read_status(text) is None


def summary_year(doc: Document) -> int | None:
    """요약문의 연도 — 연구기간 끝 연도만(없으면 맞추지 않는다)."""
    return doc.project_period[1].year if doc.project_period is not None else None


def is_own_summary(doc: Document) -> bool:
    return doc.source == SUMMARY_SOURCE and (doc.raw or {}).get("origin") == OWN_DOCS_ORIGIN


# ── 알리오 항목 ────────────────────────────────────────────
def summary_item(doc: Document) -> AlioItem | None:
    """알리오 요약 inbox 로 적재된 문서 → 맞출 상대. 사내 공시완료 폴더의 요약문(own_docs)과
    공개 여부 칸 자체가 없는 문서(원문 파일 적재 등)는 상대가 아니다."""
    raw = doc.raw or {}
    if doc.source != SUMMARY_SOURCE or raw.get("origin") == OWN_DOCS_ORIGIN:
        return None
    disclosure = raw.get("disclosure")
    if not isinstance(disclosure, Mapping):
        return None
    if doc.project_period is not None:
        year, basis = doc.project_period[1].year, "period"
    elif doc.pub_date is not None:
        year, basis = doc.pub_date.year, "published"
    else:
        year, basis = None, None
    number = raw.get("catalog_id")
    return AlioItem(
        kind="summary",
        id=doc.doc_id,
        number=number.strip()[:80] if isinstance(number, str) else "",
        title=doc.title or "",
        year=year,
        year_basis=basis,  # type: ignore[arg-type]
        status=read_status(disclosure.get("status")),
        unread=unread_text(disclosure.get("status")),
        orgs=tuple(o for o in doc.orgs if isinstance(o, str) and o),
    )


def catalog_item(entry: CatalogEntry, status_text: object) -> AlioItem:
    """공시 목록(카탈로그 CSV) 한 행 → 맞출 상대. 연도는 공시·발행 연도."""
    return AlioItem(
        kind="catalog",
        id=entry.catalog_id,
        number=entry.catalog_id[:80],
        title=entry.title,
        year=entry.published.year if entry.published else None,
        year_basis="published" if entry.published else None,
        status=read_status(status_text),
        unread=unread_text(status_text),
        orgs=(entry.institution_tag,) if entry.institution_tag else (),
    )


def catalog_items(
    entry: CatalogEntry, texts: Sequence[object] = (), *, made: bool = False
) -> list[AlioItem]:
    """공시 목록에서 같은 번호로 묶인 줄들(`texts` = 줄마다 읽은 공개 여부 글) → 맞출 상대.

    - 진짜 공시 번호: 한 항목. 줄마다 읽힌 값이 서로 다르면(공개/비공개, 한 줄만 읽힘 포함)
      `conflict` — 첫 줄의 값만 쓰지 않는다.
    - 앱이 만든 번호(`made` — 번호 열이 없어 기관·제목·공시일로 만든 값)가 겹친 줄은 같은 공시라고
      볼 근거가 없다 — 줄마다 따로 된 항목으로 낸다(제목·연도가 같은 항목이 둘 → 맞추지 않는다)."""
    rows = list(texts) or [""]
    if made and len(rows) > 1:
        return [
            catalog_item(entry, text).model_copy(
                update={"id": f"{entry.catalog_id}#{n}", "number": ""}
            )
            for n, text in enumerate(rows, 1)
        ]
    item = catalog_item(entry, rows[0])
    if len({read_status(text) for text in rows}) > 1:
        return [item.model_copy(update={"status": None, "conflict": True})]
    return [item]


def merge_items(items: Iterable[AlioItem]) -> list[AlioItem]:
    """같은 공시를 가리키는 자료(공시 번호가 같음)를 하나로 묶는다 — 요약 문서를 앞세우고, 연도는
    연구기간 끝 연도가 있는 쪽, 공개 여부는 읽힌 값이 하나일 때만(엇갈리면 `conflict`). 묶인 자료
    가운데 공개 여부 글이 **있는데 읽히지 않은** 것이 하나라도 있으면 그것도 `conflict` — "비공개,
    영업비밀"(못 읽음) + "공개" 를 "공개"로 보지 않는다(글이 아예 없는 자료만 '정보 없음'이다)."""
    groups: dict[str, list[AlioItem]] = {}
    for item in items:
        groups.setdefault(item.key, []).append(item)
    out: list[AlioItem] = []
    for group in groups.values():
        base = next((i for i in group if i.kind == "summary"), group[0])
        dated = next((i for i in group if i.year_basis == "period"), None) or next(
            (i for i in group if i.year is not None), None
        )
        statuses = {i.status for i in group if i.status is not None}
        unread = any(i.unread for i in group)
        conflict = (
            len(statuses) > 1 or any(i.conflict for i in group) or (unread and len(group) > 1)
        )
        orgs = tuple(dict.fromkeys(o for i in group for o in i.orgs))
        out.append(
            base.model_copy(
                update={
                    "year": dated.year if dated else None,
                    "year_basis": dated.year_basis if dated else None,
                    "status": next(iter(statuses)) if len(statuses) == 1 and not conflict else None,
                    "unread": unread,
                    "conflict": conflict,
                    "orgs": orgs,
                }
            )
        )
    return out


def usable_count(items: Sequence[AlioItem]) -> int:
    """공개 여부를 읽은(맞출 수 있는) 알리오 항목 수."""
    return sum(1 for i in items if i.status is not None and not i.conflict)


# ── 맞추기 ────────────────────────────────────────────────
def _same_org(doc: Document, item: AlioItem) -> bool:
    mine = {o for o in doc.orgs if o}
    return not mine or not item.orgs or bool(mine & set(item.orgs))


def _settle(found: Sequence[AlioItem]) -> Match:
    """후보가 하나로 좁혀진 뒤 — 엇갈림·읽히지 않음·맞음."""
    item = found[0]
    if item.conflict:
        return Match(result="ambiguous", reason="conflict", item=item, candidates=1)
    if item.status is None:
        return Match(result="none", reason="no_status", item=item, candidates=1)
    result = "matched_open" if item.status == "open" else "matched_closed"
    return Match(result=result, reason="matched", item=item, candidates=1)


def match_all(summaries: Sequence[Document], items: Sequence[AlioItem]) -> dict[str, Match]:
    """요약문마다 맞춘 결과. `summaries` 는 사내 공시 요약문 전부(유일한지 보려면 전부가 필요하다),
    `items` 는 알리오 항목(묶기 전이어도 된다).

    같은 제목의 알리오 항목(기관이 맞는 것)을 연도가 확실한 것(연구기간 끝 연도)과 확실하지 않은 것
    (공시 연도만·연도 없음)으로 나눠 본다:
    1. 연구기간 끝 연도가 요약문과 같은 항목이 있으면 — 요약문·항목이 각각 하나이고, 같은 제목에
       연도가 확실하지 않은 항목이 없을 때만 맞춘다.
    2. 없으면 공시 연도만 가진 항목 가운데 공시 연도가 요약문 끝 연도이거나 그 다음 해인 것 —
       그 제목이 요약문 쪽·알리오 쪽 모두에서 모든 연도를 통틀어 하나뿐일 때만 맞춘다."""
    by_title: dict[str, list[AlioItem]] = {}
    for item in merge_items(items):
        if key := title_key(item.title):
            by_title.setdefault(key, []).append(item)
    same_year: dict[tuple[str, int], int] = {}
    same_title: dict[str, int] = {}
    keys: dict[str, tuple[str, int | None]] = {}
    for doc in summaries:
        key, year = title_key(doc.title), summary_year(doc)
        keys[doc.doc_id] = (key, year)
        if key:
            same_title[key] = same_title.get(key, 0) + 1
            if year is not None:
                same_year[(key, year)] = same_year.get((key, year), 0) + 1
    out: dict[str, Match] = {}
    for doc in summaries:
        key, year = keys[doc.doc_id]
        if not key:
            out[doc.doc_id] = Match(result="none", reason="no_title")
            continue
        if year is None:
            out[doc.doc_id] = Match(result="none", reason="no_year")
            continue
        titled = [i for i in by_title.get(key, ()) if _same_org(doc, i)]
        sure = [i for i in titled if i.year_basis == "period" and i.year == year]
        loose = [i for i in titled if i.year_basis != "period"]
        if sure:
            if same_year[(key, year)] > 1:
                match = Match(result="ambiguous", reason="many_summaries", candidates=len(sure))
            elif len(sure) > 1:
                match = Match(result="ambiguous", reason="many_items", candidates=len(sure))
            elif loose:
                # 같은 제목의 공시 연도만 가진 항목 — 이 과제의 것인지 다른 해 과제의 것인지 모른다
                match = Match(result="ambiguous", reason="other_years", candidates=1 + len(loose))
            else:
                match = _settle(sure)
        else:
            near = [i for i in loose if i.year_basis == "published" and i.year in (year, year + 1)]
            if not near:
                match = Match(result="none", reason="no_item")
            elif same_title[key] > 1:
                match = Match(result="ambiguous", reason="many_summaries", candidates=len(near))
            elif len(near) > 1:
                match = Match(result="ambiguous", reason="many_items", candidates=len(near))
            elif len(titled) > 1:
                match = Match(result="ambiguous", reason="other_years", candidates=len(titled))
            else:
                match = _settle(near)
        out[doc.doc_id] = match
    return out


def ref_of(item: AlioItem) -> AlioRef:
    return AlioRef(
        kind=item.kind, id=item.id[:200], number=item.number, year=item.year, basis=item.year_basis
    )


# ── 지금 상태 ─────────────────────────────────────────────
def is_locked(evidence: DisclosureEvidence | None) -> bool:
    """알리오에서 비공개로 확인된 요약문 — 관리자도 켤 수 없다."""
    return evidence is not None and evidence.source == "alio" and evidence.status == "closed"


def locked_ids(evidence: Mapping[str, DisclosureEvidence]) -> frozenset[str]:
    return frozenset(doc_id for doc_id, ev in evidence.items() if is_locked(ev))


def held_off(since: str | None, evidence: DisclosureEvidence | None) -> bool:
    """손으로 끈 것 — 꺼져 있는데 근거 기록이 남아 있다: '관리자가 끔' 기록이거나, 켠 기록만
    남은 것(직전 버전 코드에서 끈 경우 — 그 코드는 근거 기록을 모른다). 자동 채우기가 다시 켜지
    않는다."""
    return since is None and evidence is not None and not is_locked(evidence)


def is_initial(since: str | None, evidence: DisclosureEvidence | None) -> bool:
    """처음 상태 — 켬 목록에도 근거 기록에도 없다(기본 제외·출처 없음·잠금 없음)."""
    return since is None and evidence is None


def reset_since(
    since: str | None, evidence: DisclosureEvidence | None, mark: str | None
) -> str | None:
    """'되돌린 적 있음'의 날짜(없으면 None) — 되돌린 기록이 있고 **지금도 처음 상태**일 때만.
    그 뒤에 켬 목록이나 근거 기록이 생겼으면(손으로 켜거나 끔·골라 채움·되돌린 옛 코드가 채움)
    기록이 남아 있어도 세지 않는다 — 지금 상태가 이긴다."""
    return mark if mark and is_initial(since, evidence) else None


@dataclass(frozen=True)
class RowState:
    on: bool
    source: str | None  # alio | admin | None
    locked: bool
    note: str | None
    reset_at: str | None = None  # 처음 상태로 되돌린 날짜(되돌린 적 있음 — 채우기는 골라야 채운다)


def row_state(
    since: str | None, evidence: DisclosureEvidence | None, mark: str | None = None
) -> RowState:
    """목록 한 줄의 상태 — 켬 목록(`disclosure_ok.json`)과 근거 기록을 함께 본다. 잠금이 이긴다.
    근거 없이 켜져 있는 것(이 기능 전에 켠 것·직전 버전에서 켠 것)은 관리자가 켠 것이다. `mark` =
    되돌린 기록의 날짜 — 지금도 처음 상태일 때만 '되돌린 적 있음'으로 보인다(`reset_since`)."""
    if is_locked(evidence):
        return RowState(False, "alio", True, NOTE_ALIO_CLOSED)
    if since is not None:
        if evidence is not None and evidence.source == "alio" and evidence.status == "open":
            return RowState(True, "alio", False, NOTE_ALIO_OPEN)
        return RowState(True, "admin", False, NOTE_ADMIN_ON)
    if evidence is not None:  # held_off
        note = NOTE_ADMIN_OFF_ALIO if evidence_alio_status(evidence) == "open" else NOTE_ADMIN_OFF
        return RowState(False, "admin", False, note)
    if day := reset_since(since, evidence, mark):
        return RowState(False, None, False, NOTE_RESET.format(day=day), day)
    return RowState(False, None, False, None)


def manual_evidence(
    on: bool,
    since: str | None,
    evidence: DisclosureEvidence | None,
    day: str,
) -> DisclosureEvidence | None:
    """관리자가 손으로 켜거나 끈 뒤의 근거 기록(None = 기록 없음 — 한 번도 켜진 적 없는 것).
    잠긴 것을 켜려는지는 부르는 쪽이 먼저 본다(`is_locked`) — 잠금 기록은 여기서 바뀌지 않는다.
    끈 것은 '관리자가 끔'으로 남는다(알리오로 켠 것이든 손으로 켠 것이든) — 자동 채우기가 다시
    켜지 않는다. 알리오로 켠 것을 끄면 그 알리오 항목도 함께 남는다. 처음 상태(켜진 적 없음 —
    되돌린 적 있는 것 포함)를 끄면 기록을 남기지 않는다."""
    if is_locked(evidence):
        return evidence
    alio_open = evidence is not None and evidence.source == "alio" and evidence.status == "open"
    if on:
        if alio_open and since is not None:
            return evidence  # 알리오로 이미 켜져 있다 — 그대로
        return DisclosureEvidence(source="admin", status="open", at=day)
    if evidence is not None and evidence.source == "admin" and evidence.status == "closed":
        return evidence  # 이미 '관리자가 끔'
    if since is None and evidence is None:
        return None  # 켜진 적이 없다
    alio = evidence.alio if evidence is not None and alio_open else None
    return DisclosureEvidence(source="admin", status="closed", alio=alio, at=day)


def manual_clears_reset(on: bool, mark: str | None) -> bool:
    """관리자가 손으로 **켠** 요약문의 되돌린 기록은 지운다 — 손으로 정한 것이 이긴다(그 뒤로는
    '관리자가 켠 것은 그대로' 규칙이 지킨다). **끄는 것은 지우지 않는다**: 되돌린 요약문은 이미 꺼져
    있어 바뀌는 것이 없고, 기록을 지우면 다음 채우기가 고르지 않아도 다시 켜거나 잠근다('관리자가
    끔' 기록을 남겨도 알리오 비공개로 맞으면 채우기가 잠근다 — ADR 0107 의 동작)."""
    return on and mark is not None


# ── 처음 상태로 되돌리기 (ADR 0112) ─────────────────────────
@dataclass(frozen=True)
class ResetStep:
    """요약문 한 건을 처음 상태로 되돌릴 때 할 일. `changed` 가 거짓이면 이미 처음 상태다."""

    changed: bool
    drop_on: bool  # 켬 목록에서 지운다
    drop_evidence: bool  # 근거 기록에서 지운다
    mark: str | None  # 남길 되돌린 기록의 날짜(None = 기록 없음 그대로)


def reset_step(
    since: str | None, evidence: DisclosureEvidence | None, mark: str | None, day: str
) -> ResetStep:
    """처음 상태로 되돌리기 — 어느 상태에서든(켜짐·알리오로 켬·관리자가 끔·잠김) 켬 목록과 근거
    기록에서 지우고 되돌린 기록(오늘 날짜)을 남긴다. 이미 처음 상태면 아무것도 바꾸지 않는다(되돌린
    기록도 있던 그대로 — 손대지 않은 요약문에 '되돌린 적 있음'을 새로 달지 않는다)."""
    if is_initial(since, evidence):
        return ResetStep(False, False, False, mark)
    return ResetStep(True, since is not None, evidence is not None, day)


# ── 채우기 계획 ────────────────────────────────────────────
@dataclass(frozen=True)
class FillPlan:
    """자동 채우기가 할 일. `turn_on`·`turn_off` 는 켬 목록의 변경, `evidence` 는 고쳐 쓸 근거 기록.
    나머지는 보고용 묶음(요약문 doc_id)."""

    turn_on: tuple[str, ...] = ()
    turn_off: tuple[str, ...] = ()
    evidence: dict[str, DisclosureEvidence] = field(default_factory=dict)
    matched_open: tuple[str, ...] = ()
    matched_closed: tuple[str, ...] = ()
    ambiguous: tuple[str, ...] = ()
    unmatched: tuple[str, ...] = ()
    new_locks: tuple[str, ...] = ()  # 새로 비공개로 잠그는 것
    admin_conflict: tuple[str, ...] = ()  # 관리자가 켰는데 알리오에서는 비공개 — 건드리지 않는다
    kept_off: tuple[str, ...] = ()  # 손으로 끈 것인데 알리오에서는 공개 — 건드리지 않는다
    # 관리자가 골라야 반영되는 것(고르지 않아 이번에는 반영하지 않는다) — 공시 연도 기준으로 맞은
    # 것과 처음 상태로 되돌린 적 있는 것
    pending: tuple[str, ...] = ()
    # `pending` 가운데 되돌린 적이 있어서 골라야 하는 것(연구기간 끝 연도로 맞았어도)
    reset_pending: tuple[str, ...] = ()
    # 되돌린 적 있는 것을 관리자가 골라 이번에 반영한다 — 그 되돌린 기록을 지운다
    reset_done: tuple[str, ...] = ()
    # 되돌린 기록을 읽지 못했다 — 지금 처음 상태인 요약문을 모두 골라야 채우는 줄로 다뤘다
    reset_lost: bool = False

    @property
    def changes(self) -> bool:
        return bool(self.turn_on or self.turn_off or self.evidence)


def by_published(match: Match | None) -> bool:
    """공시 연도 기준으로 맞춘 것인가(연구기간 끝 연도로 맞춘 것이 아니다) — 같은 제목의 다른 해
    과제일 수 있어 사람이 골라야 채운다."""
    return (
        match is not None
        and match.item is not None
        and match.result in ("matched_open", "matched_closed")
        and match.item.year_basis != "period"
    )


def plan_fill(
    targets: Sequence[str],
    matches: Mapping[str, Match],
    on: Collection[str],
    evidence: Mapping[str, DisclosureEvidence],
    day: str,
    chosen: Collection[str] = frozenset(),
    reset: Collection[str] = frozenset(),
    *,
    reset_lost: bool = False,
) -> FillPlan:
    """원문공개 칸이 없는 요약문(`targets`)에 지금 맞춘 결과를 반영하는 계획. 멱등 — 계획을 반영한
    상태로 다시 부르면 바꿀 것이 없다. 손으로 켜거나 끈 것은 건드리지 않는다.

    **연구기간 끝 연도로 맞춘 것만 그냥 반영한다.** 공시 연도 기준으로 맞춘 것(`by_published`)은
    관리자가 고른 것(`chosen`)만 반영하고, 고르지 않은 것은 `pending` 에 둔다(켜지도 잠그지도
    않는다).

    `reset` = 되돌린 기록이 있는 요약문(ADR 0112). 그 가운데 지금도 처음 상태인 것(`reset_since`)은
    연구기간 끝 연도로 맞아도 **고른 것만** 반영한다 — 고르지 않으면 `pending`·`reset_pending`,
    골라서 반영하면 `reset_done`(부르는 쪽이 그 되돌린 기록을 지운다).

    `reset_lost` = 되돌린 기록을 읽지 못했다(파일이 깨져 옮겼고 아직 새로 써지지 않았다). 어느
    요약문을 되돌렸는지 모르므로 **지금 처음 상태인 요약문을 모두** 되돌린 적 있는 것처럼 다룬다 —
    고르지 않은 채우기가 되돌렸던 것을 다시 켜거나 잠그지 않게(닫힌 쪽으로 실패)."""
    turn_on: list[str] = []
    turn_off: list[str] = []
    changed: dict[str, DisclosureEvidence] = {}
    names = (
        "matched_open",
        "matched_closed",
        "ambiguous",
        "unmatched",
        "new_locks",
        "admin_conflict",
        "kept_off",
        "pending",
        "reset_pending",
        "reset_done",
    )
    groups: dict[str, list[str]] = {k: [] for k in names}
    for doc_id in targets:
        match = matches.get(doc_id)
        now = evidence.get(doc_id)
        is_on = doc_id in on
        matched = (
            match is not None
            and match.item is not None
            and match.result in ("matched_open", "matched_closed")
        )
        # 되돌린 적 있음 — 되돌린 기록이 있고 지금도 처음 상태(`reset_since` 와 같은 뜻)
        held = (doc_id in reset or reset_lost) and not is_on and now is None
        allowed = matched and ((not by_published(match) and not held) or doc_id in chosen)
        opening = allowed and match is not None and match.result == "matched_open"
        if is_on and is_locked(now) and not opening:
            turn_off.append(doc_id)  # 잠긴 것이 켬 목록에 남아 있다(옛 버전에서 손으로 켬)
        if not matched or match is None or match.item is None:
            ambiguous = match is not None and match.result == "ambiguous"
            groups["ambiguous" if ambiguous else "unmatched"].append(doc_id)
            continue
        groups[match.result].append(doc_id)
        ref = ref_of(match.item)
        by_alio = now is not None and now.source == "alio"
        # 이 요약문에 할 일 — (켬 목록 변경: True 켬·False 끔·None 그대로, 고쳐 쓸 근거, 새 잠금?)
        switch: bool | None = None
        record: DisclosureEvidence | None = None
        lock = False
        if match.result == "matched_open":
            wanted = DisclosureEvidence(source="alio", status="open", alio=ref, at=day)
            if is_locked(now):  # 비공개였던 것이 알리오에서 공개로 바뀌었다
                record, switch = wanted, (None if is_on else True)
            elif is_on:
                if by_alio and now is not None and now.alio != ref:
                    record = wanted.model_copy(update={"at": now.at or day})
                # 관리자가 켠 것은 그대로(출처를 바꾸지 않는다)
            elif held_off(None, now):
                groups["kept_off"].append(doc_id)  # 손으로 끈 것
            else:
                record, switch = wanted, True
        else:
            wanted = DisclosureEvidence(source="alio", status="closed", alio=ref, at=day)
            if is_locked(now):
                if now is not None and now.alio != ref:
                    record = wanted.model_copy(update={"at": now.at or day})
            elif is_on and not by_alio:
                groups["admin_conflict"].append(doc_id)  # 관리자가 켠 것은 끄지 않는다
            else:
                record, lock = wanted, True
                switch = False if is_on else None  # 알리오로 켰던 것이 비공개로 바뀌었다
        if not allowed:
            # 공시 연도 기준·되돌린 적 있음 — 고르지 않았으면 반영하지 않는다(상태가 바뀔 것만
            # '고를 것'으로 센다)
            moves = record is not None and (
                now is None or (now.source, now.status) != (record.source, record.status)
            )
            if switch is not None or moves:
                groups["pending"].append(doc_id)
                if held:
                    groups["reset_pending"].append(doc_id)
            continue
        if held and (record is not None or switch is not None):
            groups["reset_done"].append(doc_id)  # 골라서 채웠다 — 되돌린 기록을 지운다
        if record is not None:
            changed[doc_id] = record
        if switch is True:
            turn_on.append(doc_id)
        elif switch is False:
            turn_off.append(doc_id)
        if lock:
            groups["new_locks"].append(doc_id)
    return FillPlan(
        turn_on=tuple(turn_on),
        turn_off=tuple(dict.fromkeys(turn_off)),
        evidence=changed,
        reset_lost=reset_lost,
        **{k: tuple(v) for k, v in groups.items()},
    )


def alio_notice(seen: int, usable: int, *, failed: bool = False) -> str | None:
    """알리오 자료가 없거나 쓸 수 없을 때의 안내 — 채울 수 있으면 None."""
    if failed and usable == 0:
        return ALIO_UNREADABLE
    if seen == 0:
        return NO_ALIO
    if usable == 0:
        return NO_ALIO_STATUS.format(seen=seen)
    return None


def shown_number(number: str) -> str:
    """화면에 보일 공시 번호 — 공시 목록에 번호 열이 없어 앱이 만든 값(`h` + 16진수 15자,
    `catalog_id_for`)은 공시 번호가 아니므로 보이지 않는다."""
    return "" if _MADE_ID.fullmatch(number or "") else number


BASIS_LABELS: dict[str, str] = {"period": "연구 종료", "published": "공시"}
PUBLISHED_NOTE = "공시 연도 기준 — 같은 제목의 다른 해 과제가 아닌지 확인해 주십시오"


def year_label(ref: AlioRef) -> str:
    """연도와 그 기준 — "연구 종료 2024" / "공시 2025". 연도가 없으면 빈 글."""
    if ref.year is None:
        return ""
    return f"{BASIS_LABELS.get(ref.basis or '', '')} {ref.year}".strip()


def alio_view(
    ref: AlioRef | None,
    status: str | None,
    *,
    title: str | None = None,
    summary_year: int | None = None,
) -> Any:
    """화면에 보일 알리오 항목 — 종류 이름·공시 번호·연도와 그 기준·공개 여부(문서 번호는 내보내지
    않는다). 공시 연도 기준으로 맞춘 것에는 확인 안내(`check_note`)를, 요약문의 연구 종료 연도를
    알면 둘을 나란히 적은 줄(`years_line`)을 싣는다."""
    if ref is None:
        return None
    label = year_label(ref)
    view: dict[str, Any] = {
        "kind": ref.kind,
        "kind_label": KIND_LABELS.get(ref.kind, ""),
        "number": shown_number(ref.number),
        "year": ref.year,
        "basis": ref.basis,
        "year_label": label,
        "years_line": (
            f"요약문 연구 종료 {summary_year} · 알리오 {label}" if summary_year and label else None
        ),
        "check_note": PUBLISHED_NOTE if ref.basis == "published" else None,
        "status": status,
        "status_label": STATUS_LABELS.get(status or "", ""),
    }
    if title is not None:
        view["title"] = title
    return view


# ── 응답 문구 ─────────────────────────────────────────────
ACTION_TURN_ON = "새로 켬"
ACTION_ALREADY_ON = "이미 켜짐"
ACTION_KEPT_OFF = "관리자가 끔 — 그대로 둠"
ACTION_LOCK = "새로 잠금(비공개)"
ACTION_ALREADY_LOCKED = "이미 잠김(비공개)"
ACTION_ADMIN_CONFLICT = "관리자가 켬 — 그대로 둠(직접 확인해 주십시오)"
ACTION_PICK_ON = "고르면 켬"
ACTION_PICK_LOCK = "고르면 잠금(비공개)"
SKIP_LABELS: dict[str, str] = {
    "locked": "알리오에서 비공개로 확인됨",
    "not_unknown": "이 목록의 요약문이 아님",
    "missing": "없는 요약문",
}


def open_action(doc_id: str, plan: FillPlan) -> str:
    if doc_id in plan.pending:
        return ACTION_PICK_ON
    if doc_id in plan.turn_on:
        return ACTION_TURN_ON
    return ACTION_KEPT_OFF if doc_id in plan.kept_off else ACTION_ALREADY_ON


def closed_action(doc_id: str, plan: FillPlan) -> str:
    if doc_id in plan.pending:
        return ACTION_PICK_LOCK
    if doc_id in plan.new_locks:
        return ACTION_LOCK
    return ACTION_ADMIN_CONFLICT if doc_id in plan.admin_conflict else ACTION_ALREADY_LOCKED


def fill_counts(plan: FillPlan) -> dict[str, int]:
    return {
        "matched_open": len(plan.matched_open),
        "matched_closed": len(plan.matched_closed),
        "ambiguous": len(plan.ambiguous),
        "unmatched": len(plan.unmatched),
        "turned_on": len(plan.turn_on),
        "locked": len(plan.new_locks),
        "turned_off": len(plan.turn_off),
        "admin_conflict": len(plan.admin_conflict),
        "kept_off": len(plan.kept_off),
        "awaiting_pick": len(plan.pending),
    }


def fill_notice(plan: FillPlan, *, applied: bool) -> str:
    """채우기 결과(또는 미리보기) 한 줄 — 건수만."""
    on, locks = len(plan.turn_on), len(plan.new_locks)
    if applied:
        head = (
            f"공개 확인 {on}건을 켜고 {locks}건을 비공개로 잠갔습니다."
            if on or locks
            else "새로 채울 요약문이 없습니다."
        )
    else:
        head = (
            f"알리오 자료와 확실히 맞는 요약문 가운데 {on}건을 켜고 {locks}건을 비공개로 잠급니다."
            if on or locks
            else "새로 채울 요약문이 없습니다."
        )
    tail = []
    by_year = len(plan.pending) - len(plan.reset_pending)
    if by_year > 0:
        tail.append(f"공시 연도 기준이라 골라야 채우는 것 {by_year}건")
    if plan.reset_pending and plan.reset_lost:
        tail.append(
            f"처음 상태로 되돌린 기록을 읽지 못해 모두 골라야 채우는 것 {len(plan.reset_pending)}건"
        )
    elif plan.reset_pending:
        tail.append(f"처음 상태로 되돌린 적이 있어 골라야 채우는 것 {len(plan.reset_pending)}건")
    if plan.ambiguous:
        tail.append(f"후보가 여럿이라 맞추지 않은 것 {len(plan.ambiguous)}건")
    if plan.admin_conflict:
        tail.append(
            f"관리자가 켰는데 알리오에서는 비공개인 것 {len(plan.admin_conflict)}건(그대로 둠)"
        )
    if plan.kept_off:
        tail.append(f"관리자가 꺼서 그대로 둔 것 {len(plan.kept_off)}건")
    return head + (" " + ", ".join(tail) + "." if tail else "")


def bulk_notice(on: bool, changed: int, same: int, skipped: Mapping[str, int]) -> str:
    """여러 건 켜기·끄기 결과 한 줄 — 건너뛴 것은 사유별 건수."""
    verb = "켰습니다" if on else "껐습니다"
    parts = [f"공개 확인 {changed}건을 {verb}."]
    if same:
        parts.append(f"이미 그 상태인 것 {same}건.")
    skips = [f"{SKIP_LABELS[k]} {n}건" for k, n in skipped.items() if n and k in SKIP_LABELS]
    if skips:
        parts.append("건너뛴 것 — " + ", ".join(skips) + ".")
    return " ".join(parts)


RESET_SKIP_LABELS: dict[str, str] = {
    "not_unknown": SKIP_LABELS["not_unknown"],
    "missing": SKIP_LABELS["missing"],
}


def reset_notice(changed: int, same: int, skipped: Mapping[str, int]) -> str:
    """처음 상태로 되돌리기 결과 한 줄 — 건수만. 건너뛴 것은 사유별 건수."""
    parts = [
        f"{changed}건을 처음 상태(기본 제외)로 되돌렸습니다. 알리오 자료로 채울 때는 다시 골라야 "
        "채워집니다."
        if changed
        else "처음 상태로 되돌린 요약문이 없습니다."
    ]
    if same:
        parts.append(f"이미 처음 상태인 것 {same}건.")
    skips = [
        f"{RESET_SKIP_LABELS[k]} {n}건" for k, n in skipped.items() if n and k in RESET_SKIP_LABELS
    ]
    if skips:
        parts.append("건너뛴 것 — " + ", ".join(skips) + ".")
    return " ".join(parts)


def evidence_alio_status(evidence: DisclosureEvidence | None) -> OpenState | None:
    """근거 기록에 남은 알리오 항목이 말한 공개 여부 — '관리자가 끔'은 알리오에서는 공개였다."""
    if evidence is None or evidence.alio is None:
        return None
    if evidence.source == "admin":
        return "open" if evidence.status == "closed" else None
    return evidence.status
