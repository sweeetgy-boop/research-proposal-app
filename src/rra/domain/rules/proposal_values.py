"""제안서 → 세칙 별지 제2호서식 항목 값 (ADR 0094) — 순수 함수.

- `from_draft`: 앱 제안서(초안 섹션 + 제안 입력 + 확정 선택) → 항목 값. 섹션 key 는 서식 항목 key 와
  같다(`config/templates/proposal_korail.rules.yaml` = `config/forms/bylaw_annex02.yaml`). 선택 칸은
  **확정한 값만**(렌더러와 같다), 제안자·부서장 개인정보는 run 에 없으니 늘 빈칸.
- `from_lines`: 올린 HWPX 의 글줄 → 항목 값. 항목 **제목**(번호가 붙어 있어도 된다)으로 칸을 찾고,
  다음 제목까지를 그 항목의 글로 본다. 제목을 못 찾은 항목은 빈칸 + `not_found`. 개인정보 칸
  (성명·직급·연락처·날인)과 제안일자는 읽지 않는다. 올린 글은 비신뢰 텍스트 — 여기서는 옮기기만
  한다.
- `search_fields`: 유사과제 엔진(PrecheckOverlap)에 넘길 제안 입력 칸 — 올린 제안서는 ② 입력이 없어
  항목 글을 그 칸에 옮긴다(엔진의 판정 기준·검색 방식은 그대로).
- `is_blank_text`: 양식의 예시 글자("00", "-")·기호뿐인 글은 빈칸으로 본다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from rra.domain.models.draft import Section
from rra.domain.models.form import FormSpec
from rra.domain.models.request import SHORT_MAX, SLOT_MAX, ProposalRequest
from rra.domain.models.selection import Confirmation
from rra.domain.rules import forms as form_rules

# 제안자 표의 개인정보·날짜 칸 — 올린 파일에서 읽지 않는다(앱 제안서에도 없다)
PERSONAL_KEYS: frozenset[str] = frozenset(
    {
        "proposed_on",
        "proposer_rank",
        "proposer_name",
        "proposer_phone",
        "head_rank",
        "head_name",
        "head_phone",
        "seal",
    }
)
MAX_ITEM_LINES = 200  # 한 항목에 옮기는 글줄 상한 (서식 규칙 MAX_LINES 400 안)
MAX_LINE_CHARS = 2000  # 한 줄 상한
MAX_INPUT_LINES = 20_000  # 읽는 글줄 상한

# ── 빈칸 판정 ─────────────────────────────────────────────
_ONLY_MARKS = re.compile(r"^[\s\-–—·•○●◦□■※*_.,:;()（）\[\]0０]*$")


_NOTHING = re.compile(
    r"^[\s\-–—·•○●:：]*(?:없음|없다|해당\s*없음|해당\s*사항\s*없음|n\s*/?\s*a)[\s.。]*$", re.I
)


def is_blank_text(text: object) -> bool:
    """빈칸으로 볼 글인가 — 공백·기호·양식 예시의 '0' 만으로 된 글("00", "- 00", "( )"), 그리고
    "없음"·"해당 없음" 한 마디. 숫자 0 하나뿐인 금액도 빈칸이다(양식 예시와 구별할 수 없다)."""
    if text is None:
        return True
    value = str(text)
    return bool(_ONLY_MARKS.match(value) or _NOTHING.match(value))


def _lines_of(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        items = value.splitlines()
    elif isinstance(value, list | tuple):
        items = [str(v) for v in value if isinstance(v, str | int | float)]
    else:
        return []
    return [" ".join(v.split()) for v in items if not is_blank_text(v)]


def item_text(values: Mapping[str, Any], key: str) -> str:
    """항목 값 → 한 덩이 글 (여러 문장은 줄바꿈). 빈칸·예시 글자는 빈 글."""
    value = values.get(key)
    if isinstance(value, list | tuple) and value and all(isinstance(v, str) for v in value):
        return "\n".join(_lines_of(value))
    if isinstance(value, str):
        return "" if is_blank_text(value) else " ".join(value.split())
    return ""


# 근거가 될 수 없는 항목 — 제목·제안부서·개인정보·제안일자 (본문이 아니다)
NON_BODY_KEYS: frozenset[str] = frozenset({"title", "department"}) | PERSONAL_KEYS
# 본문 판정에서 빼는 항목 — 특이사항만 적힌 파일은 제안서 본문이 아니다
NOT_BODY_FOR_PRESENCE: frozenset[str] = NON_BODY_KEYS | {"overlap_review"}
# 초안이 있는 제안서 상태 (run 상태 — 생성 전·생성 중·실패는 아니다)
DRAFT_READY: frozenset[str] = frozenset(
    {"drafted", "draft_reviewing", "editing", "final_reviewing", "final_reviewed", "finalized"}
)


def has_body(spec: FormSpec, values: Mapping[str, Any]) -> bool:
    """본문 항목(여러 문장 칸 — 제목·제안부서·개인정보 칸 제외)이 하나라도 적혀 있는가."""
    return any(
        s.kind == "paragraphs" and s.key not in NOT_BODY_FOR_PRESENCE and filled(values, s.key)
        for s in spec.sections
    )


def filled(values: Mapping[str, Any], key: str) -> bool:
    """그 항목에 글(또는 선택)이 있는가 — 예시 글자뿐이면 없음."""
    value = values.get(key)
    if isinstance(value, list | tuple):
        return any(not is_blank_text(v) for v in value)
    return not is_blank_text(value)


# ── 앱 제안서 ─────────────────────────────────────────────
def format_amount(amount_thousand_krw: int | None) -> str:
    """금액(천원) — 천 단위 쉼표만(단위 글자는 서식에 있다). 비면 빈칸."""
    return f"{amount_thousand_krw:,}" if amount_thousand_krw is not None else ""


def _sentences(section: Section) -> list[str]:
    return [t for t in (" ".join(s.text.split()) for s in section.sentences) if t]


# ── 값 꼴이 맞지 않는 칸 — 그 칸만 빈칸 + "확인 필요" ─────────────
UNCLEAR_MULTIPLE = "multiple_marks"  # 하나만 고르는 칸에 표시가 둘 이상
UNCLEAR_VALUE = "bad_value"  # 그 밖의 값 꼴 오류(문장이 너무 많음 등)
UNCLEAR_NO_MARK = "no_mark"  # 선택 칸 글은 있는데 알아볼 수 있는 표시가 없음
UNCLEAR_LABELS: dict[str, str] = {
    UNCLEAR_MULTIPLE: "표시가 둘 이상이라 비웠습니다",
    UNCLEAR_NO_MARK: "표시를 찾지 못해 비웠습니다",
    UNCLEAR_VALUE: "내용을 읽지 못해 비웠습니다",
}


def normalize_lenient(
    spec: FormSpec, raw: Mapping[str, Any]
) -> tuple[dict[str, Any], dict[str, str]]:
    """`forms.normalize` 와 같은 모양을 내되, 값 꼴이 맞지 않는 칸은 예외 대신 **그 칸만 빈칸**으로
    두고 {항목 key: 사유 코드} 로 알린다(파일 전체를 거절하지 않는다). 모르는 항목 key 는 버린다."""
    values: dict[str, Any] = {}
    unclear: dict[str, str] = {}
    for section in spec.sections:
        value = raw.get(section.key)
        if (
            section.kind == "choice"
            and not section.multiple
            and isinstance(value, list | tuple)
            and len({v for v in value if isinstance(v, str)}) > 1
        ):
            values[section.key] = form_rules.empty_value(section)
            unclear[section.key] = UNCLEAR_MULTIPLE
            continue
        try:
            values[section.key] = form_rules.normalize_value(section, value)
        except form_rules.FormValueError:
            values[section.key] = form_rules.empty_value(section)
            unclear[section.key] = UNCLEAR_VALUE
    return values, unclear


def from_draft(
    spec: FormSpec,
    sections: Sequence[Section],
    *,
    request: ProposalRequest | None = None,
    confirmation: Confirmation | None = None,
) -> dict[str, Any]:
    """앱 제안서 → {모든 항목 key: 맞춘 값}. 확정하지 않은 선택 칸·개인정보·제안일자는 빈칸."""
    return read_draft(spec, sections, request=request, confirmation=confirmation)[0]


def read_draft(
    spec: FormSpec,
    sections: Sequence[Section],
    *,
    request: ProposalRequest | None = None,
    confirmation: Confirmation | None = None,
) -> tuple[dict[str, Any], dict[str, str]]:
    """`from_draft` 와 같고 확인 필요 칸({항목 key: 사유 코드})도 함께 — 꼴이 맞지 않는 칸은
    빈칸."""
    raw: dict[str, Any] = {}
    confirmed = dict(confirmation.choices) if confirmation else {}
    for section in sections:
        target = spec.section(section.key)
        if target is None or target.kind not in ("text", "paragraphs"):
            continue
        lines = _sentences(section)
        raw[section.key] = " ".join(lines) if target.kind == "text" else lines
    if request is not None:
        if not raw.get("title") and request.title_hint:
            raw["title"] = request.title_hint
        if request.remarks and spec.section("overlap_review") is not None:
            raw["overlap_review"] = [*raw.get("overlap_review", []), request.remarks]
        if request.budget is not None:
            raw["budget_account"] = request.budget.account
            raw["budget_amount"] = format_amount(request.budget.amount_thousand_krw)
        raw["department"] = request.department
    choice_map = {"task_type": "task_type", "utilization": "utilization_methods"}
    for source, key in choice_map.items():
        section = spec.section(key)
        if section is None or section.kind != "choice":
            continue
        known = [o.key for o in section.options]
        picked = [c for c in confirmed.get(source, []) if c in known]
        raw[key] = picked if section.multiple else picked[:1]
    raw = {k: v for k, v in raw.items() if spec.section(k) is not None and k not in PERSONAL_KEYS}
    return normalize_lenient(spec, raw)


# ── 올린 HWPX ─────────────────────────────────────────────
# 항목 제목(같은 뜻의 다른 표기 포함). 위에서부터 맞춰 본다 — 긴 제목을 먼저.
HEADINGS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("title", ("연구과제명",)),
    ("budget", ("소요예산",)),
    ("task_type", ("과제유형",)),
    ("policy_importance", ("정책적 중요도",)),
    ("tech_importance", ("기술적 중요도",)),
    (
        "strategy_alignment",
        ("공사 경영전략과의 정합성 등", "공사 경영전략과의 정합성", "경영전략과의 정합성"),
    ),
    ("strategy_direction", ("전략방향",)),
    ("strategy_task", ("전략과제",)),
    ("objective", ("연구목적",)),
    ("method", ("연구 방법 및 주요내용", "연구방법 및 주요내용", "연구 방법")),
    (
        "expected_management",
        ("기대효과 (경영혁신 측면)", "기대효과 경영혁신 측면", "경영혁신 측면"),
    ),
    (
        "expected_technology",
        ("기대효과 (기술혁신 측면)", "기대효과 기술혁신 측면", "기술혁신 측면"),
    ),
    ("expected_standing", ("기대효과 (대외위상 측면)", "기대효과 대외위상 측면", "대외위상 측면")),
    ("utilization", ("실용화 계획",)),
    ("overlap_review", ("특이사항",)),
    ("department", ("제안부서",)),
)
# 항목이 아닌 머리글 — 여기서 앞 항목의 글이 끝난다
STOPS: tuple[str, ...] = (
    "연구과제 제안서",
    "연구개요",
    "연구배경 및 목적",
    "연구배경 및 필요성",
    "기대효과",
    "연구결과 활용계획",
    "제안일자",
    "제안부서장",
    "제안자",
    "연락처",
    "직급",
    "성명",
)
_CLOSING = ("위와같이연구과제를제안합니다", "귀하")  # 제안 문장·수신 — 앞 항목의 끝
_NUMBERING = re.compile(
    r"^\s*(?:\d+\s*-\s*[가-하](?:\s*-\s*\(\s*\d+\s*\))?|\d+\s*[.)]|[가-하]\s*[.)]"
    r"|\(\s*\d+\s*\)|\d+(?=\s))\s*"
)
_BULLET = re.compile(r"^\s*[\-–—·•○●◦▪▶□■*]+\s*")
_PAREN_HEAD = re.compile(r"^\s*[(（][^)）]{0,40}[)）]")
_COLON = re.compile(r"^\s*[:：]")
_MARKED = re.compile(r"[○●◎✓✔√☑■VvOo]")
_SQUEEZE = re.compile(r"[\s·ㆍ.,:：()（）\[\]「」\-–]")


def _squeeze(text: str) -> str:
    return _SQUEEZE.sub("", text)


def _pattern(alias: str) -> re.Pattern[str]:
    chars = [re.escape(c) for c in alias if not c.isspace()]
    return re.compile(r"\s*".join(chars))


_HEAD_PATTERNS = [(key, [_pattern(a) for a in aliases]) for key, aliases in HEADINGS]
_STOP_PATTERNS = [_pattern(s) for s in STOPS]


def _strip_numbering(line: str) -> tuple[str, bool]:
    body, numbered = line, False
    for _ in range(3):  # "2. 가. (1)" 처럼 겹친 번호
        m = _NUMBERING.match(body)
        if not m or m.end() == 0:
            break
        body, numbered = body[m.end() :], True
    return body, numbered


def _heading(line: str) -> tuple[str, str] | None:
    """제목 줄이면 (항목 key 또는 "stop", 같은 줄의 값), 아니면 None."""
    body, numbered = _strip_numbering(line)
    body = _BULLET.sub("", body) if not numbered else body
    for key, patterns in _HEAD_PATTERNS:
        for pat in patterns:
            m = pat.match(body)
            if m is None:
                continue
            rest = _PAREN_HEAD.sub("", body[m.end() :], count=1)
            colon = bool(_COLON.match(rest))
            rest = _COLON.sub("", rest, count=1).strip()
            if numbered or colon or not rest:
                return key, rest
    squeezed = _squeeze(body)
    if any(c in squeezed for c in _CLOSING):
        return "stop", ""
    for pat in _STOP_PATTERNS:
        m = pat.match(body)
        if m is not None and (numbered or len(body) - m.end() <= 12):
            return "stop", ""
    return None


def _option_marks(spec: FormSpec, key: str, text: str) -> tuple[list[str], bool]:
    """선택 칸 글 → (표시된 선택지 key, 선택지 글자를 하나라도 찾았나). 괄호 안에 ○·✓ 같은 표시가
    있으면 고른 것. 괄호가 없고 글이 선택지 이름 하나뿐이면 그것."""
    section = spec.section(key)
    if section is None:
        return [], False
    picked: list[str] = []
    seen = False
    for option in section.options:
        label = _strip_numbering(option.label)[0]
        pat = _pattern(label)
        for m in pat.finditer(text):
            after = text[m.end() : m.end() + 40]
            paren = re.match(r"\s*[(（]([^)）]{0,20})[)）]", after)
            if paren is None:  # 괄호 칸이 붙은 것만 선택지 줄로 본다
                continue
            seen = True
            if _MARKED.search(paren.group(1)):
                picked.append(option.key)
                break
    if not picked:
        bare = _squeeze(text)
        for option in section.options:
            if bare and bare == _squeeze(_strip_numbering(option.label)[0]):
                picked.append(option.key)
    return picked, seen


_MARKED_PAREN = re.compile(r"[(（]([^)）]{0,20})[)）]")


def choice_unclear(spec: FormSpec, key: str, text: str) -> str | None:
    """선택 칸 글을 읽었는데 고른 것을 알 수 없으면 사유 코드 — 글이 있는데 표시된 선택지가 없고,
    (선택지 괄호가 하나도 없거나 이름을 모르는 괄호에 표시가 있으면) `no_mark`. 선택지 괄호가 모두
    비어 있는 빈 양식은 그냥 빈칸(확인 필요 아님)."""
    if is_blank_text(scrub_guidance(text)):
        return None
    picked, seen = _option_marks(spec, key, text)
    if picked:
        return None
    marked = any(_MARKED.search(m.group(1)) for m in _MARKED_PAREN.finditer(text))
    return UNCLEAR_NO_MARK if (not seen or marked) else None


def _budget(text: str) -> tuple[str, str]:
    """소요예산 줄 → (예산과목, 금액). '예산과목'·'금액' 말 뒤의 글만 — 없으면 빈칸."""
    account = amount = ""
    m = re.search(r"예\s*산\s*과\s*목\s*[:：]?\s*(.*?)\s*(?:금\s*액|$)", text)
    if m:
        account = m.group(1).strip(" _:：")
    m = re.search(r"금\s*액\s*[:：]?\s*([\d,]+)", text)
    if m:
        amount = m.group(1).strip(",")
    return ("" if is_blank_text(account) else account), ("" if is_blank_text(amount) else amount)


# 빈 양식에 인쇄된 안내 글(칸의 내용이 아니다) — 지우고 남는 글이 없으면 빈칸
GUIDE_PHRASES: tuple[str, ...] = (
    "구체적으로 작성",
    "필요시 별지 추가",
    "공사 중장기 전략경영과 연계하여 작성",
    "중장기 전략경영과 연계하여 작성",
    "해당사항에 체크",
    "(중복)체크 후, 내용 작성",
    "체크 후 내용 작성",
)
_GUIDE_PATTERNS = [
    re.compile(r"[(（]?\s*" + _pattern(p).pattern + r"\s*[)）]?") for p in GUIDE_PHRASES
]


def scrub_guidance(text: str) -> str:
    """양식 안내 글을 지운 글 (안내뿐이면 빈 글)."""
    for pat in _GUIDE_PATTERNS:
        text = pat.sub(" ", text)
    text = " ".join(text.split()).strip(" ,:：")
    return "" if is_blank_text(text) else text


def _clean_line(line: str) -> str:
    text = scrub_guidance(" ".join(_BULLET.sub("", line).split()))
    return text[:MAX_LINE_CHARS]


@dataclass(frozen=True)
class LinesRead:
    """`read_lines` 결과 — values(모든 항목 key), not_found(제목을 못 찾은 항목 key),
    unclear({항목 key: 사유 코드} — 제목은 찾았는데 값 꼴이 맞지 않아 비운 칸)."""

    values: dict[str, Any]
    not_found: list[str]
    unclear: dict[str, str]


def from_lines(spec: FormSpec, lines: Iterable[str]) -> tuple[dict[str, Any], list[str]]:
    """종전 모양 (values, not_found) — 확인 필요 칸은 빈칸으로만 남는다. 새 코드는 `read_lines`."""
    found = read_lines(spec, lines)
    return found.values, found.not_found


def read_lines(spec: FormSpec, lines: Iterable[str]) -> LinesRead:
    """올린 제안서의 글줄 → ({모든 항목 key: 맞춘 값}, 제목을 못 찾은 항목 key). 항목 순서가 서식과
    달라도 제목으로 찾는다. 같은 제목이 두 번 나오면 처음 것만."""
    regions: dict[str, list[str]] = {}
    inline: dict[str, str] = {}
    current: str | None = None
    option_text: list[str] = []
    for n, raw in enumerate(lines):
        if n >= MAX_INPUT_LINES:
            break
        line = " ".join(str(raw).split())
        if not line or line.startswith("※"):
            continue
        option_text.append(line)
        found = _heading(line)
        if found is not None:
            key, rest = found
            if key == "stop" or key in regions:
                current = None
                continue
            current = key
            regions[key] = []
            inline[key] = rest
            continue
        if current is not None and len(regions[current]) < MAX_ITEM_LINES:
            regions[current].append(line)
    raw: dict[str, Any] = {}
    choice_codes: dict[str, str] = {}
    for key, body in regions.items():
        head = inline.get(key, "")
        if key == "budget":
            account, amount = _budget(" ".join([head, *body]))
            raw["budget_account"], raw["budget_amount"] = account, amount
            continue
        if key == "department":
            first = _clean_line(head or (body[0] if body else ""))
            raw[key] = "" if is_blank_text(first) else first[:SHORT_MAX]
            continue
        section = spec.section(key)
        if section is None:
            continue
        if section.kind == "choice":
            text = " ".join([head, *body])
            raw[key] = _option_marks(spec, key, text)[0]
            if (code := choice_unclear(spec, key, text)) is not None:
                choice_codes[key] = code
            continue
        texts = [_clean_line(t) for t in ([head] if head else []) + body]
        texts = [t for t in texts if not is_blank_text(t)]
        raw[key] = " ".join(texts) if section.kind == "text" else texts
    found_keys = set(regions) | (
        {"budget_account", "budget_amount"} if "budget" in regions else set()
    )
    util = spec.section("utilization_methods")
    if util is not None:
        picked, seen = _option_marks(spec, "utilization_methods", " ".join(option_text))
        if seen:
            found_keys.add("utilization_methods")
            raw["utilization_methods"] = picked if util.multiple else picked[:1]
    raw = {k: v for k, v in raw.items() if spec.section(k) is not None and k not in PERSONAL_KEYS}
    values, unclear = normalize_lenient(spec, raw)
    unclear = {**choice_codes, **unclear}
    not_found = [
        s.key
        for s in spec.sections
        if s.kind != "blank" and s.key not in PERSONAL_KEYS and s.key not in found_keys
    ]
    return LinesRead(values=values, not_found=not_found, unclear=unclear)


# ── 유사과제 엔진 입력 ─────────────────────────────────────
SEARCH_ORDER: tuple[tuple[str, str], ...] = (
    ("current_state", "tech_importance"),
    ("root_cause", "policy_importance"),
    ("limitation", "method"),
    ("goal", "objective"),
)


def search_fields(values: Mapping[str, Any]) -> dict[str, str] | None:
    """올린 제안서 → 유사과제 엔진이 받는 제안 입력 칸(가제·현황·원인·한계·목표). 칸마다 맞는 항목
    글을 옮기고, 빈 칸은 다른 항목 글로 채운다. 옮길 글이 하나도 없으면 None(검색하지 않는다)."""
    pool = [item_text(values, k) for _, k in SEARCH_ORDER]
    pool += [item_text(values, k) for k in ("expected_technology", "utilization")]
    spare = [t for t in pool if t]
    if not spare:
        return None
    out: dict[str, str] = {}
    for i, (slot, key) in enumerate(SEARCH_ORDER):
        text = item_text(values, key) or spare[i % len(spare)]
        out[slot] = text[:SLOT_MAX]
    title = item_text(values, "title")
    if title:
        out["title_hint"] = title[:SHORT_MAX]
    return out


def all_texts(values: Mapping[str, Any]) -> list[str]:
    """제안서의 모든 글 (지어낸 수치 검사의 허용 글)."""
    out: list[str] = []
    for value in values.values():
        if isinstance(value, str) and value:
            out.append(value)
        elif isinstance(value, list | tuple):
            out.extend(v for v in value if isinstance(v, str) and v)
    return out
