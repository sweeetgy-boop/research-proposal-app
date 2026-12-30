"""자료마다 다른 숫자 찾기 (ADR 0137) — 순수 함수. **좁게** 찾는다.

같은 항목이라고 볼 수 있는 자리만 견준다. 잘못 짚은 알림이 많으면 아무도 읽지 않는다.
- 글: 수 바로 앞이나 뒤에서 무엇의 수인지 말하는 문장만 — "막힘 건수는 52건", "막힘이 52건 발생",
  "막힘 건수: 52건", "47곳에서 막힘이 생겼다". 항목의 말과 붙은 말(연도 등)이 모두 같고, 자리(장·절
  이름)까지 같거나 항목이 세 낱말 이상이면 "다르다". 붙은 말이 한쪽에만 있거나 자리가 일부만 같으면
  "같은 항목인지 확인"(`sure=False`) — 문장을 막지 않고 표시한다.
- "…을 90cm 로 하였다"·"높이 90cm"·"6주마다 교체한다"(교체 주기)도 항목을 말하는 꼴이다.
- 항목의 이름이 자료마다 다르게 적혔으면("진동 기준"·표의 "진동, 기준값(mm/s)") 재는 것·단위·무엇의
  값인지가 맞을 때 확실하지 않은 것으로 알린다. 자료마다 맞는 값이 하나뿐이어야 한다.
- 표: 제목·줄 이름·칸 이름이 모두 같은 칸. 글과 표는 글이 그 줄과 칸을 함께 말할 때.
- 한 자료 안: 같은 자리에서 세 낱말 이상인 항목은 "다르다", 자리가 다르면 확실하지 않다.
- 이름을 말하지 않은 수("4.5mm/s 이상이면 멈춘다", "교체까지 여섯 주")는 같은 문장·앞 문장·제목에서
  대상을 찾아, 다른 자료의 그 항목과 견준다. 이것도 언제나 확실하지 않다.
- 단위를 바꾸어 같은 값, "약 1,200" 과 "1,234" 처럼 어림으로 맞는 값은 다른 숫자가 아니다.
- 수와 단위는 `number_words` 로 읽는다(붙여 쓴 영문 단위·"47곳"·"열한 곳"·"세 해"·"초당 4.5mm").
  앱은 어느 것이 맞는지 고르지 않는다.
- 목록에는 본문이 쓴 것부터 `limit` 개를 보이고, 나머지는 `hidden` 으로 남겨 문장에 표시한다.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from functools import lru_cache

from rra.domain.models.final_report import Ref
from rra.domain.models.final_report_work import NumberConflict, NumberSide
from rra.domain.models.source_doc import SourceBlock, SourceDoc
from rra.domain.rules import edit_measures, number_words
from rra.domain.rules.edit_measures import Measure
from rra.domain.rules.invented_claims import stem
from rra.domain.rules.source_refs import bare_title, one_line, ref_of

# 문장 사이 — "…하였다.” 다음" 처럼 닫는 따옴표·괄호 뒤도 문장의 끝이다
SENTENCE_GAP = re.compile(r"(?<=[^\d\s][.!?])\s+|(?<=[^\d\s][.!?][”’\"')\]）」』])\s+")
_SENTENCE = SENTENCE_GAP
_ABOUT = re.compile(r"(?:약|대략|거의)\s*\Z")
_ABOUT_AFTER = re.compile(r"\s*(?:여\s|가량|정도|내외|안팎)")
_FILL = re.compile(r"(?:\s*(?:약|대략|거의|총|모두|각각|평균))*\s*\Z")
# 수 앞의 "<항목>은", "<항목>:" — 다른 말이 끼면 무엇의 수인지 확실하지 않다
_NAMED = re.compile(r"(?P<item>[^,;:]{2,60}[가-힣A-Za-z)])(?:(?:은|는|이|가)\s+|\s*:\s*)\Z")
# 수 뒤의 "에서 막힘이" · "의 막힘이"
_AFTER = re.compile(r"(?:에서|의)\s+(?P<item>[가-힣A-Za-z ]{2,30}?)(?:은|는|이|가)\s")
# 수 앞의 "<항목>을" — 뒤에 "로"가 와야 그 항목의 값이다("높이를 90cm 로 정하였다")
_SET_TO = re.compile(r"(?P<item>[^,;:]{2,60}[가-힣A-Za-z)])(?:을|를)\s+\Z")
_TO = re.compile(r"\s*(?:으로|로)(?![가-힣])")
# "높이 90cm", "교체 주기 6주" — 재는 것의 이름 바로 뒤의 수
_MEASURED = re.compile(
    r"(?P<item>(?:[가-힣A-Za-z]+\s+){0,3}[가-힣]*"
    r"(?:높이|길이|너비|폭|두께|깊이|간격|거리|면적|무게|중량|속도|온도|습도|압력|전압|전류|농도|주기|기간|시간"
    r"|기준|기준치|기준값|한도|횟수|건수|개수|인원|비율|비용|단가|금액|수명|용량|세기|강도))\s+\Z"
)
# "필터는 6주마다 교체한다" — 교체 주기
_EVERY = re.compile(
    r"\s*(?:마다|에\s*한\s*번(?:씩)?)\s+(?P<act>[가-힣]{2,6}?)(?:을|를)?\s*(?:하|한|해|했|실시)"
)
_TOPIC = re.compile(r"(?P<item>[^,;:]{1,40}?)(?:은|는|을|를)\s+(?:약\s*)?\Z")
# "20% 가운데", "52건 이상" 의 수는 항목의 값이 아니라 범위나 바탕이다
_BASE = re.compile(
    r"\s*(?:가운데|중(?:에서|에|의)?[는도만]?(?![가-힣])|이상|이하|미만|초과|이내|까지|부터|에서\s*\d|[~∼–-]\s*\d|마다)"
)
# "18.5% 낮았다" — 값이 아니라 차이다
_CHANGE = re.compile(r"\s*(?:포인트|더\s|덜\s|높|낮|늘|줄|증가|감소|절감|상승|하락|많|적[었은])")
_YEAR = re.compile(r"(?:19|20)\d{2}(?=\s*년|\b)")
_HEAD_UNIT = re.compile(r"[(（\[]([^()（）\[\]]{1,12})[)）\]]\s*\Z")
# "110cm 높이에 설치한다" · "4.5mm/s 를 관리 기준으로 한다" — 재는 것의 이름이 수 뒤에
_LATER = re.compile(
    r"\s*(?:(?:의\s*)?(?P<near>높이|길이|너비|폭|두께|깊이|간격|주기)(?:에|로|으로)(?![가-힣])"
    r"|(?:을|를)\s+(?P<far>(?:[가-힣]+\s+){0,2}[가-힣]*(?:기준|기준값|기준치|한도|주기|목표))"
    r"(?:으로|로)(?![가-힣]))"
)
_FAR_TOPIC = re.compile(
    r"(?P<item>(?:[가-힣A-Za-z]+\s+){0,2}[가-힣A-Za-z]+?)(?:은|는|의)\s[^,;:]{0,20}\Z"
)
# "11개 역을 조사하였다" · "역 11곳을 점검하였다"
_SURVEYED = re.compile(
    r"\s*(?:의\s*)?(?P<item>[가-힣]{1,8}?|)(?:을|를)\s+(?:모두\s+)?"
    r"(?P<act>조사|점검|측정|분석|설문|시험|관찰|방문|살)(?=[하한했해을를]|[펴폈핀])"
)
_BARE = re.compile(r"(?<![가-힣])(?P<item>[가-힣]{1,8})\s+\Z")
_OF = re.compile(r"\s*(?:가운데|중(?:에서|에|의)?[는도만]?(?![가-힣])|에서\s*\d|[~∼–-]\s*\d)")
# "4.5mm/s 이상이면" — 그 값이 기준이다
_LIMIT = re.compile(
    r"\s*(?:[을를이가]\s*)?(?:이상|이하|초과|미만|넘|밑돌|웃돌)[가-힣]*?(?:면|때|경우)(?![가-힣])"
)
_TABLE_UNIT = re.compile(
    r"[(（\[<]?\s*단\s*위\s*[:：]\s*([^()（）\[\]<>]{1,20}?)\s*(?:[)）\]>]|\Z)"
)
# 무엇을 재는가 — 자료마다 달리 부르는 이름을 하나로
_KINDS = {
    "기준": ("기준값", "기준치", "기준", "허용값", "허용치", "관리값", "관리치", "권고값", "권장값",
             "한도"),
    "주기": ("주기",),
    "비용": ("비용", "금액", "공사비", "단가"),
    "기간": ("기간", "수명"),
    **{k: (k,) for k in "높이 길이 너비 폭 두께 깊이 간격 거리 면적 무게 속도 온도 습도 압력 전압"
                        " 전류 농도 용량 세기 강도 목표".split()},
}  # fmt: skip
_KIND = re.compile(
    "|".join(sorted((n for names in _KINDS.values() for n in names), key=len, reverse=True))
    + r"|(?:개소|건|횟|개|인원)?\s*수(?=\s|\Z)|비율"
)
_COUNTS = frozenset("곳 개 명 건 회 대 편성 칸 권 부 팀 가구".split())
_PLACES = frozenset(("곳", "개"))  # "11개 역" 과 "역 11곳"
_DONE = re.compile(r"(?:하는|되는|하던|한|된|할)\Z")
# 무엇의 값인지 가르지 못하는 말
_WEAK = frozenset(
    "관리 권장 권고 제안 정한 정하 설치 설정 적용 이번 연구 대상 전체 모두 항목 내용 값 구분"
    " 비고 평균 실제 현재 최종 개선 주요 해당 부품 살핀 살 결과 현황 개요 사항 치수 방안"
    " 규모 종류".split()
)
_SMALL = frozenset("그 이 저 및 와 과 의 등 총 전체 모든 각 또 또한 그리고 따라서 결과".split())
_UNCOUNTED = frozenset(("year", "월", "ord", "시", "분수", "단계", "등급", "호선"))
NEAR = 90  # 수 앞을 이만큼만 거슬러 본다


@dataclass(frozen=True)
class Stated:
    """한 자료가 말한 숫자 하나."""

    source: str
    words: frozenset[str]  # 항목의 말
    marks: frozenset[str]  # 붙은 말 — 연도
    place: tuple[str, ...]  # 장·절 이름
    item: str
    shown: str
    unit: str
    value: Fraction
    step: Fraction  # 어림한 수가 뜻하는 한 눈금 ("약 1,200" → 100). 어림이 아니면 0
    ref: Ref
    kind: str = ""  # 항목의 끝말 — 무엇을 재는가("기준")
    cell: tuple[frozenset[str], frozenset[str], bool] | None = None  # 표: 줄·칸의 말, 칸이 하나인가
    titles: tuple[str, ...] = ()  # 장·절 이름 그대로
    near: str = ""  # 이름을 뽑지 못한 수 — 그 수가 든 문장. 대상은 이 글과 앞 문장·제목에서 찾는다
    before: str = ""  # 그 앞 문장


def _tight(text: str) -> str:
    return "".join(text.split())


def _word(token: str) -> str:
    """조사를 뗀 말. "손잡이는"·"손잡이" 가 "손잡이"·"손잡" 으로 갈리지 않게 끝의 "이" 도 뗀다."""
    word = stem(token)
    return word[:-1] if len(word) > 2 and word[-1] == "이" else word


def _words(text: str) -> frozenset[str]:
    found = (_word(w) for w in re.findall(r"[가-힣A-Za-z0-9]+", _YEAR.sub(" ", text)))
    return frozenset(w for w in found if w and w not in _SMALL and w != "년")


def _step(m: Measure) -> Fraction:
    """적힌 수의 마지막 자리 하나의 크기 — "1,200" → 100, "1.5" → 0.1 (단위를 곱한 값)."""
    if not m.raw:
        return Fraction(0)
    n, unit = abs(m.raw), Fraction(1)
    while n % unit:
        unit /= 10
    while n % (unit * 10) == 0:
        unit *= 10
    return unit * abs(m.value / m.raw)


def _place(block: SourceBlock) -> tuple[str, ...]:
    return tuple(_tight(bare_title(p)) for p in block.path)


def stated(source: str, doc: SourceDoc) -> list[Stated]:
    out: list[Stated] = []
    captions = {b.id: b for b in doc.blocks if b.kind == "caption"}
    for n, block in enumerate(doc.blocks):
        if block.kind in ("paragraph", "list_item"):
            out.extend(_in_text(source, block))
        elif block.table is not None:
            caption = captions.get(block.caption or "")
            title = caption.label.title if caption and caption.label else ""
            title = _TABLE_UNIT.sub("", title).strip() or bare_title((block.path or [""])[-1])
            if title:
                near = [b.text for b in doc.blocks[max(0, n - 2) : n + 2] if b.kind != "table"]
                out.extend(_in_table(source, block, title, _table_unit(near)))
    return out


def _table_unit(near: Iterable[str]) -> str:
    """표 옆이나 제목의 "(단위: 주)" — 단위가 하나일 때만."""
    found = {m[1].strip() for t in near if len(t) < 80 and (m := _TABLE_UNIT.search(t))}
    return found.pop() if len(found) == 1 and not re.search(r"[,·、]", next(iter(found))) else ""


def _in_text(source: str, block: SourceBlock) -> Iterable[Stated]:
    place = _place(block)
    before = ""
    for sentence in _SENTENCE.split(one_line(block.text)):
        last, before = before, sentence
        for m in number_words.measures(sentence):
            item = _item(sentence, m)
            if m.unit in _UNCOUNTED or (m.native and m.raw < 3):
                continue
            if not item:
                if (found := _unnamed(source, block, sentence, last, m)) is not None:
                    yield found
                continue
            words = _words(item)
            if not words:
                continue
            before = sentence[: m.start]
            years = _YEAR.findall(item) or _YEAR.findall(before)[-1:]
            about = _ABOUT.search(before[-NEAR:]) or _ABOUT_AFTER.match(sentence, m.end)
            yield Stated(
                source, words, frozenset(years), place,
                f"{bare_title(block.path[0])} — {item}" if block.path else item,
                m.shown, f"{m.unit}/{m.per}" if m.per else m.unit, m.value,
                _step(m) if about else Fraction(0), ref_of(source, block), _word(item.split()[-1]),
                titles=tuple(map(bare_title, block.path)),
            )  # fmt: skip


def _unnamed(
    source: str, block: SourceBlock, sentence: str, before: str, m: Measure
) -> Stated | None:
    """무엇의 수인지 이름으로 말하지 않은 수 — "4.5mm/s 이상이면 멈춘다", "교체까지 여섯 주". 다른
    자료가 이름을 붙여 말한 것과 견줄 때만 쓴다."""
    if not m.unit or _OF.match(sentence, m.end) or _CHANGE.match(sentence, m.end):
        return None
    titles = tuple(map(bare_title, block.path))
    limit = _LIMIT.match(sentence, m.end) is not None
    words = _about(sentence[: m.start] + " " + sentence[m.end :])
    if not words:
        return None
    from_, to = max(0, m.start - 30), m.end + 20
    shown = one_line(f"{titles[0]} — …{sentence[from_:to]}…" if titles else sentence[from_:to])
    return Stated(
        source, words, frozenset(_YEAR.findall(sentence)), _place(block), shown, m.shown,
        f"{m.unit}/{m.per}" if m.per else m.unit, m.value, Fraction(0), ref_of(source, block),
        "기준" if limit else _kind_of(sentence, m.unit), titles=titles, near=sentence,
        before=before,
    )  # fmt: skip


def _item(sentence: str, m: Measure) -> str:
    """그 수가 무엇의 수인지 말하는 글. 확실하지 않으면 빈 글."""
    if (late := _LATER.match(sentence, m.end)) is not None:
        topic = _FAR_TOPIC.search(sentence[max(0, m.start - NEAR) : m.start])
        return one_line(f"{topic['item'] if topic else ''} {late['near'] or late['far']}")
    if (seen := _SURVEYED.match(sentence, m.end)) is not None:
        named = _BARE.search(sentence[max(0, m.start - NEAR) : m.start])
        if thing := seen["item"] or (named["item"] if named else ""):
            return one_line(f"{seen['act']} {thing}")
    if (every := _EVERY.match(sentence, m.end)) is not None:
        topic = _TOPIC.search(sentence[max(0, m.start - NEAR) : m.start])
        return one_line(f"{topic['item'] if topic else ''} {every['act']} 주기")
    if _BASE.match(sentence, m.end) or _CHANGE.match(sentence, m.end):
        return ""
    before = _FILL.sub(" ", sentence[max(0, m.start - NEAR) : m.start])
    if found := _MEASURED.search(before):
        return one_line(found["item"])
    if found := _NAMED.search(before):
        return one_line(re.sub(r"\A\S*\d[^\s]*\s", "", found["item"]))
    if (found := _SET_TO.search(before)) and _TO.match(sentence, m.end):
        return one_line(found["item"])
    if found := _AFTER.match(sentence, m.end):
        return one_line(found["item"])
    return ""


def _in_table(source: str, block: SourceBlock, title: str, common: str = "") -> Iterable[Stated]:
    table = block.table
    if table is None:
        return
    cells = {(c.row, c.col): c for c in table.cells}
    heads = [_simple(cells.get((0, c))) for c in range(table.cols)]
    names = [_simple(cells.get((r, 0))) for r in range(table.rows)]
    place = _place(block)
    for (r, c), cell in cells.items():
        if not r or not c or cell.row_span > 1 or cell.col_span > 1:
            continue
        row, col, text = names[r], heads[c], one_line(cell.text)
        if not row or not col or names.count(row) > 1 or heads.count(col) > 1:
            continue
        found = number_words.measures(text)
        if len(found) != 1 or _tight(found[0].shown) != _tight(text):
            continue
        value, unit = found[0].value, found[0].unit
        # "건수(건)" — 단위는 칸이나 줄의 이름에, 아니면 표 옆에
        named = _HEAD_UNIT.search(col) or _HEAD_UNIT.search(row)
        if not unit and (worn := named[1] if named else common):
            worded = number_words.measures(f"{text}{worn}")
            if len(worded) == 1:
                value, unit = worded[0].value, worded[0].unit
        yield Stated(
            source, frozenset(map(_tight, (title, row, col))), frozenset(), place,
            f"{title} — {row}, {col}", text, unit, value, Fraction(0), ref_of(source, block),
            "", (_words(row) | frozenset(_YEAR.findall(row)), _words(_HEAD_UNIT.sub("", col)),
             table.cols == 2), tuple(map(bare_title, block.path)),
        )  # fmt: skip


def _simple(cell) -> str:
    if cell is None or cell.row_span > 1 or cell.col_span > 1:
        return ""
    return one_line(cell.text)


def _close(a: Stated, b: Stated) -> bool:
    """같은 값이거나, 어림한 쪽의 자리에서 맞는 값."""
    return a.value == b.value or abs(a.value - b.value) < max(a.step, b.step)


def _same_unit(a: str, b: str) -> bool:
    return edit_measures.same_unit(a, b)


def _same_item(a: Stated, b: Stated, alone: bool) -> bool | None:
    """True 같은 항목 · None 확실하지 않음 · False 다른 항목.
    alone: 두 자료가 저마다 이 항목을 한 번씩만 말한다 — 장 이름이 달라도 같은 항목일 수 있다."""
    if a.words != b.words or not _same_unit(a.unit, b.unit):
        return False
    here = a.place[-1:] == b.place[-1:] and a.place[:1] == b.place[:1]
    if a.source == b.source:
        if a.marks != b.marks or a.ref.block == b.ref.block:
            return False  # 한 문단 안의 두 수는 앞뒤를 견준 것이기 쉽다
        if here:
            return True if a.cell is not None or len(a.words) >= 3 else None
        # 장마다 되풀이되는 "셋째 해의 건수" 는 다른 항목이다
        same_chapter = a.place[:1] == b.place[:1]
        return None if a.cell is not None or len(a.words) >= (3 if same_chapter else 4) else False
    if a.cell is not None:
        return True
    if a.marks != b.marks:
        return None if (a.marks <= b.marks or b.marks <= a.marks) and _share(a, b) else False
    if here:
        return True
    if not alone:  # 장마다 되풀이되는 "셋째 해의 건수" — 다른 장의 것은 다른 항목이다
        return False
    if len(a.words) >= 3:
        return True
    return None if len(a.words) == 2 or _share(a, b) else False


def _tells_cell(text: Stated, cell: Stated) -> bool:
    """글이 말한 항목이 표의 그 칸인가 — 줄 이름을 다 말하고, 칸 이름도 말하고, 남는 말이 없다."""
    if cell.cell is None or text.cell is not None:
        return False
    row, col, only = cell.cell
    said = text.words | text.marks
    if not row or not row <= said or (cell.unit and not _same_unit(text.unit, cell.unit)):
        return False
    title = _words(cell.item.split(" — ")[0])
    if not (col and col <= said or only) or not said <= row | col | title:
        return False
    return bool((said - row) & (col | title))


def _share(a: Stated, b: Stated) -> bool:
    return bool(set(a.place) & set(b.place))


@dataclass
class _Group:
    first: Stated
    sure: bool
    sides: list[Stated] = field(default_factory=list)


def find(docs: Mapping[str, SourceDoc]) -> list[NumberConflict]:
    """올린 자료의 다른 숫자 모두 — 자료 사이와 한 자료 안, 표와 글 사이."""
    every = [s for sid, doc in docs.items() for s in stated(sid, doc)]
    by_words: dict[tuple[bool, frozenset[str]], list[Stated]] = {}
    named = [s for s in every if not s.near]
    for s in named:
        by_words.setdefault((s.cell is not None, s.words), []).append(s)
    groups = [g for found in by_words.values() for g in _groups(found)]
    groups += _with_tables(named)
    groups += _looser(every, groups)
    groups.sort(key=lambda g: (not g.sure, g.first.ref.source, g.first.ref.block))
    _attach(every, groups)
    out: list[NumberConflict] = []
    seen: dict[tuple, dict[Fraction, NumberSide]] = {}
    at: dict[tuple, list[dict[Fraction, NumberSide]]] = {}  # (자료, 조각, 값) → 그 자리를 담은 항목
    for group in groups:
        sides = _sides(group.sides)
        # 표의 칸과 그것을 말하는 문장은 한 번에 고른다
        said = tuple(sorted({(s.source, s.value) for s in group.sides}))
        key = (group.sure, group.first.place[:1], said)
        old = seen.get(key)
        if old is None and not group.sure:  # 같은 값들을 같은 자리에서 다시 말할 뿐이다
            spots = [(s.source, s.ref.block, s.value) for s in group.sides]
            near = (have for spot in spots for have in at.get(spot, ()))
            old = next((have for have in near if sides.keys() <= have.keys()), None)
        if old is not None:  # 되풀이는 지우지 않고 그 자리를 이미 있는 항목에 더한다
            for value, more in sides.items():
                old[value].refs.extend(r for r in more.refs if r not in old[value].refs)
        else:
            made = NumberConflict(
                id=_id(group.first, {c.id for c in out}),
                item=group.first.item[:120],
                sides=list(sides.values()),
                sure=group.sure,
            )
            out.append(made)
            old = {v: made.sides[n] for n, v in enumerate(sides)}
            seen[key] = old
        for s in group.sides:
            have = at.setdefault((s.source, s.ref.block, s.value), [])
            if all(h is not old for h in have):
                have.append(old)
    return out


def _attach(every: Sequence[Stated], groups: Sequence[_Group]) -> None:
    """이름 없이 같은 값을 말한 자리("18곳 가운데 11곳에서 …")를 그 항목에 더한다 — 더하지 않으면
    다른 값을 골라도 그 자리를 옮긴 문장이 말없이 남는다. 새 항목은 만들지 않는다."""
    by_value: dict[tuple[Fraction, str], list[_Said]] = {}
    for s in every:
        if s.near:
            by_value.setdefault((s.value, _family(s.unit)), []).append(_said(s))
    for g in groups:
        have = {(s.source, s.ref.block, s.value) for s in g.sides}
        for y in [_said(s) for s in g.sides if not s.near]:
            for x in by_value.get((y.at.value, _family(y.at.unit)), ()):
                spot = (x.at.source, x.at.ref.block, x.at.value)
                if spot not in have and x.marks <= y.marks and (_names(x, y) or _inflected(x, y)):
                    have.add(spot)
                    g.sides.append(x.at)


def _groups(found: Sequence[Stated]) -> Iterable[_Group]:
    taken: set[int] = set()
    alone = max(Counter(s.source for s in found).values()) == 1
    for i, a in enumerate(found):
        if i in taken:
            continue
        group = _Group(a, True, [a])
        for j in range(i + 1, len(found)):
            if j in taken:
                continue
            same = _same_item(a, found[j], alone)
            if same is False:
                continue
            group.sides.append(found[j])
            group.sure = group.sure and same is True
            taken.add(j)
        if any(not _close(a, b) for b in group.sides):
            yield group


@dataclass(frozen=True)
class _Said:
    """느슨하게 견줄 때의 항목 — 무엇의(core) 무엇을(kind). extra 는 표 제목과 장·절 이름의 말."""

    at: Stated
    kind: str
    core: frozenset[str]
    extra: frozenset[str]
    marks: frozenset[str]
    size: float  # 값의 크기 — 자릿수만 견준다


_ANY = "?"  # 무엇을 재는지 말하지 않았다


def _kind_of(text: str, unit: str) -> str:
    """무엇을 재는 수인가 — "허용값"·"기준치" 는 모두 기준이다."""
    if unit in _COUNTS:
        return "수"
    if unit == "%":
        return "비율"
    found = [m for m in _KIND.finditer(text)]
    return next((k for k, names in _KINDS.items() if found[-1][0] in names), "") if found else ""


def _said(s: Stated) -> _Said:
    """줄 이름과 칸 이름("진동", "기준값")은 자료마다 달리 나누어 적는다 — 함께 읽는다."""
    size = abs(float(s.value))
    if s.near:
        return _Said(
            s, s.kind or _ANY, s.words, _about(" ".join((s.before, *s.titles))), s.marks, size
        )
    parts = s.item.split(" — ", 1)
    if s.cell is None:
        what, title = parts[-1], ""
    else:
        what, title = _HEAD_UNIT.sub("", parts[1]), parts[0]
    kind = _kind_of(what, s.unit) or _kind_of(title, s.unit) or s.kind
    around = " ".join((title, *s.titles))
    return _Said(
        s,
        kind,
        _about(what),
        _about(around),
        s.marks if s.cell is None else frozenset(_YEAR.findall(f"{title} {what}")),
        size,
    )


def _about(text: str) -> frozenset[str]:
    """무엇의 값인가 — "조사한 역" 과 "조사 역" 은 같은 말이다."""
    found = (_DONE.sub("", w) if len(w) > 2 else w for w in _words(_KIND.sub(" ", text)))
    return frozenset(w for w in found if w not in _WEAK)


def _looser(every: Sequence[Stated], groups: Sequence[_Group]) -> list[_Group]:
    """이름이 자료마다 다르게 적힌 항목 — 재는 것과 단위가 같고, 무엇의 값인지 말하는 낱말이 한쪽에
    모두 들어 있을 때("진동 기준" ↔ "교량 받침의 진동 관리 기준"). 글과 표를 가리지 않는다. 맞는
    값이 하나뿐일 때만 짝짓는다. 언제나 확실하지 않은 것이다."""
    said = [x for x in map(_said, every) if x.kind]
    named: dict[tuple[str, str], list[int]] = {}
    unnamed: dict[tuple[str, str], list[int]] = {}
    for n, x in enumerate(said):
        for w in x.core or x.extra:
            (unnamed if x.at.near else named).setdefault((w, _family(x.at.unit)), []).append(n)
    paired: dict[int, list[int]] = {}

    def pairs(n: int) -> list[int]:
        if n not in paired:
            x = said[n]
            keys = [(w, _family(x.at.unit)) for w in x.core | x.extra]
            near = {m for k in keys for m in named.get(k, ())}
            for found in (unnamed.get(k, ()) for k in keys):
                if len(found) <= COMMON or not x.at.near:  # 흔한 말로는 이름 없는 둘을 잇지 않는다
                    near.update(found)
            fits = {m: way for m in sorted(near) if (way := _alike(x, said[m]))}
            # 덜 확실하게 맞는 것은, 그 자료에 더 확실하게 맞는 것이 없을 때만
            best: dict[str, int] = {}
            for m, way in fits.items():
                best[said[m].at.source] = max(way, best.get(said[m].at.source, 0))
            paired[n] = [m for m, way in fits.items() if way == best[said[m].at.source]]
        return paired[n]

    out: list[_Group] = []
    known: dict[tuple[str, str, Fraction], list[_Group]] = {}

    def remember(group: _Group) -> None:
        for s in group.sides:
            known.setdefault((s.source, s.ref.block, s.value), []).append(group)

    for g in groups:
        remember(g)
    for n, x in enumerate(said):
        a, others = x.at, [m for m in pairs(n) if n in pairs(m)]
        if not others or all(_close(a, said[m].at) for m in others):
            continue
        if not all(_one_value(said[m].at for m in others if said[m].at.source == src)
                   for src in {said[m].at.source for m in others}):  # fmt: skip
            continue
        back = [said[k].at for m in others for k in pairs(m) if said[k].at.source == a.source]
        if not _one_value(back):
            continue  # 같은 자료의 다른 항목도 들어맞는다 — 어느 것인지 알 수 없다
        sides = [said[m].at for m in sorted((n, *others))]
        values = {s.value for s in sides}
        had = [g for g in known.get((a.source, a.ref.block, a.value), ())
               if values <= {s.value for s in g.sides}]  # fmt: skip
        if had:  # 이미 찾은 다른 숫자 — 같은 값을 적은 자리만 더한다
            had[0].sides.extend(s for s in sides if s not in had[0].sides)
            remember(had[0])
            continue
        made = _Group(a, False, sides)
        remember(made)
        out.append(made)
    for n, x in enumerate(said):  # 이미 찾은 값과 같은 값을 적은 다른 자료도 함께 보인다
        for g in known.get((x.at.source, x.at.ref.block, x.at.value), ()):
            have = {s.source for s in g.sides}
            g.sides.extend(
                said[m].at
                for m in pairs(n)
                if said[m].at.source not in have and said[m].at.value == x.at.value
            )
    return out


COMMON = 50


def _family(unit: str) -> str:
    """서로 견줄 수 있는 단위의 묶음."""
    return {"곳": "개", "건": "개", "종": "개", "°C": "도", "°": "도"}.get(unit, unit)


def _one_value(found: Iterable[Stated]) -> bool:
    rows = list(found)
    return all(_close(rows[0], s) for s in rows[1:])


def _alike(x: _Said, y: _Said) -> int:
    """0 다른 항목 · 1 한쪽이 이름을 말하지 않았다 · 2 제목의 말까지 보면 같다 · 3 이름만으로
    같다."""
    a, b = x.at, y.at
    if a.source == b.source or x.marks != y.marks:
        return 0
    if a.near or b.near:
        if a.unit in _COUNTS or b.unit in _COUNTS or _far_apart(x, y):
            return 0  # 무엇을 센 것인지 이름이 없으면 단위만 같은 남이다
        return int(_fits(x, y) if a.near else _fits(y, x))
    if x.kind != y.kind:
        return 0
    if (a.cell is None) == (b.cell is None) and a.words == b.words:
        return 0  # 이름이 같은 것은 앞에서 자리까지 보고 가렸다
    if not (_same_unit(a.unit, b.unit) or {a.unit, b.unit} <= _PLACES):
        return 0
    if _far_apart(x, y):
        return 0
    less, more = (x, y) if len(x.core) <= len(y.core) else (y, x)
    if not less.core:  # "높이" 뿐이면 같은 자리에서 말할 때만
        return 2 * (_share(a, b) or bool(more.core) and more.core <= less.extra)
    if less.core <= more.core:
        return 3
    if less.core & more.core and less.core <= more.core | more.extra:
        return 2 if a.unit not in _COUNTS else 0
    return int(_same_family(less, more))


FAR = 10  # 같은 항목을 이만큼 달리 적는 일은 드물다 — 이름이 같을 때만 견준다


def _far_apart(x: _Said, y: _Said) -> bool:
    return x.size >= y.size * FAR or y.size >= x.size * FAR


def _same_family(x: _Said, y: _Said) -> bool:
    """ "배수펌프" 와 "배수시설" — 앞 두 글자가 같은 합친 말이 하나씩 다르고, 다른 말도 겹칠 때."""
    if x.at.unit in _COUNTS or not x.kind:
        return False
    only_x, only_y = x.core - y.core, y.core - x.core
    if len(only_x) != 1 or len(only_y) != 1:
        return False
    (a,), (b,) = only_x, only_y
    if min(len(a), len(b)) < 3 or a[:2] != b[:2]:
        return False
    return bool((x.core & y.core) | (x.extra & y.extra) - {a, b})


def _fits(x: _Said, y: _Said) -> bool:
    """이름을 말하지 않은 수 x 가 y 를 말하는가 — 재는 것과 단위가 어긋나지 않고, 무엇의 값인지
    말하는 낱말이 그 문장이나 앞 문장·제목에 모두 있다."""
    a, b = x.at, y.at
    if not (_same_unit(a.unit, b.unit) or {a.unit, b.unit} <= _PLACES):
        return False
    if x.kind != y.kind and _ANY not in (x.kind, y.kind):
        return False
    if b.near:  # 둘 다 이름이 없으면 말이 많이 겹쳐야 한다
        few = min(len(x.core), len(y.core))
        return a.unit not in _COUNTS and len(x.core & y.core) >= max(2, few * 2 / 3)
    return _names(x, y)


# 무엇을 하는 주기·기간인지 말하는 말 — 한쪽이 말하지 않았을 수 있다
_ACTS = frozenset("교체 점검 청소 세척 보수 정비 시험 측정 조사 도색 순회 교환".split())


def _names(x: _Said, y: _Said) -> bool:
    """y 의 이름이 x 의 문장·앞 문장·제목에 모두 있는가. 하는 일은 x 가 다른 일을 말하지 않았으면
    빠져도 된다("거름망은 여섯 주가 지나면" ↔ "거름망 교체 주기")."""
    said = x.core | x.extra
    if not (y.core - _ACTS) & x.core and not (y.core <= _ACTS and y.core & x.core):
        return False
    missing = y.core - said
    return not missing or (missing <= _ACTS and not x.core & _ACTS)


def _inflected(x: _Said, y: _Said) -> bool:
    """값과 단위가 같을 때만 쓴다 — 이름의 풀이말을 달리 적었는가("물이 고인 역" ↔ "역 11곳에서
    물이 고였다"). 이름의 낱말 셋 가운데 둘 이상이 그대로 있고, 나머지는 첫 글자가 같다."""
    said = x.core | x.extra
    missing = y.core - said
    heads = {w[0] for w in said}
    same = len(y.core & x.core)
    return same >= 2 * len(missing) > 0 and all(w[0] in heads for w in missing)


def _with_tables(every: Sequence[Stated]) -> Iterable[_Group]:
    """글이 말한 표의 칸 — 값이 다르면. 여러 칸에 들어맞으면 무엇을 말하는지 몰라 뺀다."""
    by_word: dict[str, list[Stated]] = {}
    for s in every:
        if s.cell is not None:
            for w in s.cell[0]:
                by_word.setdefault(w, []).append(s)
    for text in every:
        if text.cell is not None:
            continue
        near = {id(c): c for w in text.words | text.marks for c in by_word.get(w, ())}.values()
        cells = [c for c in near if _tells_cell(text, c)]
        if len({c.words for c in cells}) != 1 or any(_close(text, c) for c in cells):
            continue
        yield _Group(cells[0], text.place[:1] == cells[0].place[:1], [*cells[:1], text])


def arrange(
    found: Sequence[NumberConflict],
    texts: Iterable[tuple[str, Iterable[tuple[str, str]]]],
    limit: int,
) -> list[NumberConflict]:
    """보일 것과 넘친 것(`hidden`)을 가른다 — 고른 것, 본문이 쓴 수, 확실한 것 차례로."""
    used: set[str] = set()
    for text, blocks in texts:
        used |= {c.id for c in _near(text, blocks, found)}
    order = sorted(found, key=lambda c: (c.chosen is None, c.id not in used, not c.sure))
    return [c.model_copy(update={"hidden": n >= limit}) for n, c in enumerate(order)]


def _id(first: Stated, taken: set[str]) -> str:
    """항목에서 정해지는 번호 — 자료를 더하거나 빼도 같은 항목이면 같다. 차례로 매기면 문단에
    적어 둔 번호가 다른 항목을 가리키게 된다."""
    parts = (
        "표" if first.cell is not None else "글",
        *sorted(first.words),
        first.unit,
        *sorted(first.marks),
        *first.place[:1],
        *first.place[-1:],
    )
    base = "n" + hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:10]
    name, n = base, 1
    while name in taken:
        n += 1
        name = f"{base}-{n}"
    return name


def _sides(found: Sequence[Stated]) -> dict[Fraction, NumberSide]:
    sides: dict[Fraction, NumberSide] = {}
    for s in found:
        side = sides.setdefault(s.value, NumberSide(value=s.shown))
        if s.ref not in side.refs:
            side.refs.append(s.ref)
    return sides


def keep_choices(new: list[NumberConflict], old: Sequence[NumberConflict]) -> list[NumberConflict]:
    """파일을 더 올려 다시 찾았을 때 이미 고른 것을 잇는다 (항목과 값이 그대로일 때만)."""

    def key(c: NumberConflict) -> tuple:
        return c.item, tuple(sorted(s.value for s in c.sides))

    chosen = {key(c): c for c in old if c.chosen is not None or c.cleared}
    return [
        c.model_copy(update={k: getattr(chosen[key(c)], k) for k in ("chosen", "cleared")})
        if key(c) in chosen
        else c
        for c in new
    ]


# ── 문장과 견주기 ──────────────────────────────────────────
def _like_unit(a: str, b: str) -> bool:
    return _same_unit(a, b) or {a, b} <= _PLACES


def has(text: str, value: str) -> bool:
    """글에 그 값이 있는가 — 표의 "52" 를 "52건" 으로 쓴 것도. 단위가 양쪽에 있으면 단위도 같아야
    한다("9곳" 은 "9%" 가 아니다)."""
    want = number_words.measures(value)
    have = number_words.measures(text)
    return any(
        w.value == h.value and _like_unit(w.unit, h.unit) if w.unit and h.unit else w.raw == h.raw
        for w in want
        for h in have
    )


@lru_cache(maxsize=4096)
def _amounts(text: str) -> frozenset[Fraction]:
    """단위를 보지 않은 수 — `has` 를 부르기 전에 볼 것이 있는지 싸게 가른다."""
    return frozenset(v for m in number_words.measures(text) for v in (m.value, m.raw))


def mentioned(text: str, conflicts: Iterable[NumberConflict]) -> list[NumberConflict]:
    """그 글에 어느 쪽 값이든 있을 수 있는 항목."""
    here = _amounts(text)
    if not here:
        return []
    return [
        c
        for c in conflicts
        if any(not here.isdisjoint(_amounts(s.value)) for s in c.sides)
        or (c.chosen and not here.isdisjoint(_amounts(c.chosen)))
    ]


def tells(sentence: str, before: str, conflict: NumberConflict) -> bool:
    """그 문장이 그 항목을 말하는가 — 값만 같은 다른 것의 수일 수 있다. 앞 문장이 대상을 말했을
    수도 있다."""
    words = _about(conflict.item.split(" — ", 1)[-1]) or _words(conflict.item)
    said = _words(sentence) | _words(before)
    return any(w in s or s in w for w in words for s in said if len(s) > 1 or w == s)


def lost_values(conflicts: Iterable[NumberConflict], ids: Collection[str]) -> list[str]:
    """고르지 않은 값들."""
    mine = [c for c in conflicts if c.id in ids and c.chosen is not None]
    return [s.value for c in mine for s in c.sides if s.value != c.chosen]


# 재는 것이 뚜렷이 다른 말 — "높이 90cm" 와 "폭 90cm" 는 같은 수가 아니다. "기준"·"주기" 는 무엇의
# 기준인지 말하지 않으므로 넣지 않는다
_PLAIN_KINDS = frozenset(
    "높이 길이 너비 폭 두께 깊이 간격 거리 면적 무게 속도 온도 습도 압력 전압 전류 농도 용량"
    "".split()
)


def concerns(sentence: str, before: str, c: NumberConflict) -> bool | None:
    """그 문장의 수가 그 항목의 수인가 — True 항목의 말이 모두 있다 · False 재는 것이 다르다 ·
    None 글자로는 알 수 없다."""
    name = c.item.split(" — ", 1)[-1]
    want = {k for k, names in _KINDS.items() if k in _PLAIN_KINDS and any(n in name for n in names)}
    measured = 0  # 재는 것도 항목의 말 하나다("난간" + "높이")
    if want:
        said = {k for k in _PLAIN_KINDS if any(n in sentence for n in _KINDS[k])}
        measured = len(said & want)
        if said and not said & want:
            return False
    words = _about(name) or _words(name)
    here, near = _words(sentence), _words(before)

    def told(w: str, said: Iterable[str]) -> bool:
        return any(w == s or len(s) > 1 and (w in s or s in w) for s in said)

    mine = [w for w in words if told(w, here)]
    if len(words) + measured > 1 and mine and all(w in mine or told(w, near) for w in words):
        return True
    return None


def _cited(side: NumberSide, blocks: Collection[tuple[str, str]]) -> bool:
    return any((r.source, r.block) in blocks for r in side.refs)


def left_values(
    text: str,
    before: str,
    blocks: Collection[tuple[str, str]],
    c: NumberConflict,
    known: bool = False,
) -> Iterator[str]:
    """고른 항목의 것으로 말한 고르지 않은 값. 그 항목의 말이 있거나, 그 값이 적힌 조각을 근거로
    삼았다. 자료에서 짝을 찾지 못한 자리도 여기서 잡는다. 근거가 다르고 재는 것도 다르면 아니다.
    known: 그 항목을 말하는 문장임을 이미 안다(옮겨 온 문장)."""
    for side in c.sides if c.chosen is not None else ():
        if side.value == c.chosen or not has(text, side.value) or has(c.chosen or "", side.value):
            continue
        if known or _belongs(text, before, blocks, c, side):
            yield side.value


def _belongs(
    text: str, before: str, blocks: Collection[tuple[str, str]], c: NumberConflict, side: NumberSide
) -> bool:
    return _cited(side, blocks) or (
        tells(text, before, c) and concerns(text, before, c) is not False
    )


def says(text: str, before: str, blocks: Collection[tuple[str, str]], c: NumberConflict) -> bool:
    """그 항목의 어느 쪽 값이든 말하는 문장인가 — 고르기 앞에도 본다. 단위까지 같아야 한다."""
    return any(has(text, s.value) and _belongs(text, before, blocks, c, s) for s in c.sides)


def uses(text: str, before: str, blocks: Collection[tuple[str, str]], c: NumberConflict) -> bool:
    """고르지 않은 항목의 숫자를 썼는가 — 이미 쓴 문장에 표시할 때. 그 값이 적힌 조각을 근거로
    그 항목을 말하거나, 근거가 달라도 항목의 말이 모두 있을 때."""
    return any(
        has(text, s.value)
        and ((_cited(s, blocks) and tells(text, before, c)) or concerns(text, before, c) is True)
        for s in c.sides
    )


def maybe(text: str, before: str, blocks: Collection[tuple[str, str]], c: NumberConflict) -> bool:
    """표시가 붙을 문장인데(고르기 앞이면 붙을 수 있는데) 그 항목의 수인지 글자로는 모르는가."""
    here = [s for s in c.sides if s.value != c.chosen and has(text, s.value)]
    same = concerns(text, before, c) if here else True
    return same is not True and any(
        _cited(s, blocks) or (same is None and tells(text, before, c)) for s in here
    )


def picked(conflicts: Iterable[NumberConflict]) -> list[NumberConflict]:
    """고른 뒤에 쓸 목록 — 사용자가 골랐으면 같은 항목이라고 본 것이다."""
    return [
        c.model_copy(update={"sure": True}) if c.chosen is not None and not c.sure else c
        for c in conflicts
    ]


def _near(
    text: str, blocks: Iterable[tuple[str, str]], conflicts: Iterable[NumberConflict]
) -> list[NumberConflict]:
    """그 근거의 숫자를 문장이 쓴 항목."""
    mine = set(blocks)
    return [
        c
        for c in conflicts
        if any((r.source, r.block) in mine for s in c.sides for r in s.refs)
        and any(has(text, s.value) for s in c.sides)
    ]


def doubt(
    text: str, blocks: Iterable[tuple[str, str]], conflicts: Iterable[NumberConflict]
) -> list[str]:
    """막지 않고 표시할 까닭 — 같은 항목인지 확실하지 않거나(unsure_number) 목록에 보이지 못한
    항목(hidden_number)의 숫자를 썼다."""
    left = [c for c in _near(text, blocks, conflicts) if c.chosen is None]
    out = ["hidden_number"] if any(c.hidden for c in left) else []
    return out + (["unsure_number"] if any(not c.sure and not c.hidden for c in left) else [])


def without_lost(text: str, block: tuple[str, str], conflicts: Iterable[NumberConflict]) -> str:
    """고르지 않은 쪽 숫자를 말한 문장을 뺀 근거 글 — 그 값에 딸린 집계 방법이나 견줌을 고른 값에
    붙여 쓰지 않게. block: 그 글의 (파일, 조각)."""
    lost = [
        s.value
        for c in conflicts
        if c.chosen is not None and c.sure
        for s in c.sides
        if s.value != c.chosen and any((r.source, r.block) == block for r in s.refs)
    ]
    if not lost:
        return text
    return " ".join(t for t in _SENTENCE.split(text) if not any(has(t, v) for v in lost))


def blocks_of(
    conflicts: Iterable[NumberConflict], ids: Iterable[str]
) -> tuple[list[tuple[str, str]], set[tuple[str, str]]]:
    """(고른 값이 적힌 조각들, 고르지 않은 값이 적힌 조각들) — 고른 뒤 다시 쓸 때."""
    want, won, lost = set(ids), [], []
    for c in conflicts:
        if c.id in want and c.chosen is not None:
            for s in c.sides:
                (won if s.value == c.chosen else lost).extend((r.source, r.block) for r in s.refs)
    return list(dict.fromkeys(won)), set(lost) - set(won)


def involved(
    text: str, blocks: Iterable[tuple[str, str]], conflicts: Iterable[NumberConflict]
) -> tuple[list[str], list[str]]:
    """그 문장에 걸린 것 — (아직 고르지 않은 항목의 id, 고르지 않은 쪽 값을 쓴 항목의 id).
    blocks: 문장이 근거로 삼은 (파일, 조각)."""
    waiting: list[str] = []
    wrong: list[str] = []
    for c in _near(text, blocks, conflicts):
        if not c.sure or c.hidden:
            continue
        if c.chosen is None:
            waiting.append(c.id)
        elif not has(text, c.chosen):
            wrong.append(c.id)
    return waiting, wrong
